"""La web de reservas: una API pequeña y la página estática. Ejecutar: uv run citas-web

Como el bot, solo traduce: las reglas están en dominio/ y el SQL en datos/. Aquí se valida lo que llega del
navegador (que es de cualquiera) y se devuelve JSON.
"""

import hmac
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.errors import ForeignKeyViolation
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from citas import config
from citas.datos import reservas, tickets
from citas.datos.horario import horario
from citas.datos.reservas import MesaOcupada
from citas.integraciones import calendario
from citas.dominio.asistencia import bloqueado, descuento
from citas.dominio.horario import TZ, inicios
from citas.dominio.mesas import elegibles, huecos

Conexion = Callable[[], AbstractAsyncContextManager[AsyncConnection]]  # pool.connection en producción

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ESTATICOS = Path(__file__).parent / "static"


class Invalido(Exception):
    """Lo que ha llegado del navegador no vale. El texto se le enseña al cliente."""


def _fecha(texto: str | None) -> date:
    try:
        return date.fromisoformat(texto or "")
    except ValueError:
        raise Invalido("Fecha no válida.") from None


def _inicio(texto: str | None) -> datetime:
    try:
        t = datetime.fromisoformat(texto or "")
    except ValueError:
        raise Invalido("Hora no válida.") from None
    return t.replace(tzinfo=TZ) if t.tzinfo is None else t.astimezone(TZ)


def _personas(valor) -> int:
    try:
        n = int(valor)
    except (TypeError, ValueError):
        raise Invalido("Número de personas no válido.") from None
    if n < 1:
        raise Invalido("Número de personas no válido.")
    return n


def _zona(texto: str | None):
    if texto in (None, ""):
        return None
    if texto not in ("interior", "terraza"):
        raise Invalido("Zona no válida.")
    return texto


def _texto(valor, nombre: str, maximo: int, obligatorio: bool = True) -> str:
    t = valor.strip() if isinstance(valor, str) else ""
    if obligatorio and not t:
        raise Invalido(f"Falta {nombre}.")
    if len(t) > maximo:
        raise Invalido(f"{nombre.capitalize()} demasiado largo.")
    return t


def _opcion_json(o) -> dict:
    return {"mesas": list(o.mesas), "plazas": o.plazas, "zona": o.zona}


def crear_app(conexion: Conexion, al_arrancar=None, al_parar=None) -> Starlette:
    """conexion() da una conexión a Postgres; en los tests, la de una transacción que se deshace."""

    async def info(request: Request) -> JSONResponse:
        async with conexion() as conn:
            opciones = await reservas.opciones(conn)
        return JSONResponse({
            "telegram": f"https://t.me/{config.TELEGRAM_BOT_USER}",
            "max_personas": max(o.plazas for o in opciones),
        })

    async def dia(request: Request) -> JSONResponse:
        """Horas libres de un día para N personas."""
        q = request.query_params
        fecha, personas, zona = _fecha(q.get("fecha")), _personas(q.get("personas")), _zona(q.get("zona"))
        async with conexion() as conn:
            d = await horario(conn, fecha)
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, fecha)
        horas = huecos(fecha, personas, d, opciones, ocupadas, datetime.now(TZ), zona)
        return JSONResponse({
            "cerrado": not d.turnos,
            "horas": [{"hora": f"{t:%H:%M}", "inicio": t.isoformat()} for t in horas],
        })

    async def mesas(request: Request) -> JSONResponse:
        """Las mesas (o mesas juntas) que se pueden elegir a esa hora, la mejor primero."""
        q = request.query_params
        inicio, personas, zona = _inicio(q.get("inicio")), _personas(q.get("personas")), _zona(q.get("zona"))
        async with conexion() as conn:
            d = await horario(conn, inicio.date())
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, inicio.date())
        if inicio not in inicios(inicio.date(), d, datetime.now(TZ)):
            return JSONResponse({"opciones": []})
        return JSONResponse(
            {"opciones": [_opcion_json(o) for o in elegibles(inicio, personas, d.duracion, opciones, ocupadas, zona)]}
        )

    async def reservar(request: Request) -> JSONResponse:
        try:
            datos = await request.json()
        except ValueError:
            raise Invalido("Petición no válida.") from None
        if not isinstance(datos, dict):
            raise Invalido("Petición no válida.")
        inicio, personas = _inicio(datos.get("inicio")), _personas(datos.get("personas"))
        nombre = _texto(datos.get("nombre"), "el nombre", 80)
        email = _texto(datos.get("email"), "el email", 254)
        notas = _texto(datos.get("notas"), "las notas", 300, obligatorio=False)
        if not EMAIL.match(email):
            raise Invalido("Ese email no parece válido.")
        try:
            pedidas = tuple(sorted(int(m) for m in datos.get("mesas") or []))
        except (TypeError, ValueError):
            raise Invalido("Mesa no válida.") from None

        async with conexion() as conn:
            # ponytail: en la web la identidad es el email, y con otro email se esquiva el bloqueo. Sin cuentas no
            # hay nada mejor; en Telegram el chat_id no se puede cambiar tan fácil.
            pasado = await tickets.historial(conn, email=email)
            if bloqueado(pasado):
                return JSONResponse(
                    {"error": "No podemos aceptar esta reserva online. Llámanos al 910 000 000 y lo vemos."}, 403
                )
            d = await horario(conn, inicio.date())
            if inicio not in inicios(inicio.date(), d, datetime.now(TZ)):
                raise Invalido("Esa hora no está disponible.")
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, inicio.date())
            # La misma regla que pinta el plano: si la mesa ya no es elegible, no se reserva.
            opcion = next((o for o in elegibles(inicio, personas, d.duracion, opciones, ocupadas) if o.mesas == pedidas), None)
            if opcion is None:
                return JSONResponse({"error": "Esa mesa ya no está libre para ese número de personas."}, 409)
            try:
                reserva_id = await reservas.crear(
                    conn, None, nombre, personas, opcion, inicio, d.duracion, notas, email=email,
                    descuento=descuento(pasado),
                )
            except MesaOcupada:
                return JSONResponse({"error": "Alguien acaba de reservar esa mesa. Elige otra."}, 409)
        calendario.en_segundo_plano(calendario.reflejar(conexion, reserva_id))
        return JSONResponse(
            {"id": reserva_id, "inicio": inicio.isoformat(), "personas": personas, "nombre": nombre,
             "mesas": list(opcion.mesas), "zona": opcion.zona, "descuento": descuento(pasado)},
            201,
        )

    async def ticket(request: Request) -> JSONResponse:
        """La caja avisa de una cuenta cerrada. Se asocia sola a la reserva de esa mesa a esa hora."""
        if not config.TPV_KEY:
            return JSONResponse({"error": "No encontrado."}, 404)  # desactivado: como si no existiera
        # compare_digest tarda lo mismo acierte o falle, como el /boss del bot.
        if not hmac.compare_digest(request.headers.get("x-tpv-key", "").encode(), config.TPV_KEY.encode()):
            return JSONResponse({"error": "Clave de caja incorrecta."}, 401)
        try:
            datos = await request.json()
        except ValueError:
            raise Invalido("Petición no válida.") from None
        if not isinstance(datos, dict):
            raise Invalido("Petición no válida.")
        ticket_id = _texto(datos.get("id"), "el id del ticket", 64)
        cerrado = _inicio(datos.get("cerrado"))
        try:
            mesa = int(datos.get("mesa"))
            total = Decimal(str(datos.get("total")))
        except (TypeError, ValueError, InvalidOperation):
            raise Invalido("Mesa o total no válidos.") from None
        if not total.is_finite() or not 0 <= total < 10**8:  # numeric(10, 2) en la BD
            raise Invalido("Total no válido.")
        async with conexion() as conn:
            try:
                reserva_id, nuevo = await tickets.guardar(conn, ticket_id, mesa, cerrado, total)
            except ForeignKeyViolation:
                raise Invalido("Esa mesa no existe.") from None
        return JSONResponse({"ticket": ticket_id, "reserva": reserva_id}, 201 if nuevo else 200)

    async def invalido(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, 400)

    @asynccontextmanager
    async def vida(app) -> AsyncIterator[None]:
        if al_arrancar:
            await al_arrancar()
        yield
        if al_parar:
            await al_parar()

    return Starlette(
        routes=[
            Route("/api/info", info),
            Route("/api/dia", dia),
            Route("/api/mesas", mesas),
            Route("/api/reservas", reservar, methods=["POST"]),
            Route("/tpv/ticket", ticket, methods=["POST"]),
            Mount("/", StaticFiles(directory=ESTATICOS, html=True)),
        ],
        exception_handlers={Invalido: invalido},
        lifespan=vida,
    )


def main() -> None:
    import uvicorn
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    # Cada petición es una transacción corta; crear() abre la suya propia.
    pool = AsyncConnectionPool(config.DATABASE_URL, open=False, kwargs={"autocommit": True, "row_factory": dict_row})
    uvicorn.run(crear_app(pool.connection, pool.open, pool.close), port=config.WEB_PORT)
