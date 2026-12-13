"""Las reservas, reflejadas en Google Calendar mediante el MCP oficial de Google (calendarmcp.googleapis.com).

Calendar es un espejo: la verdad está en Postgres. Los eventos nunca se borran: al cancelar se marcan como
cancelados (delete_event pide la aprobación de una persona en mitad de la llamada, y un bot no puede darla).

Autorización (OAuth), una sola vez:  uv run python -m citas.integraciones.calendario
Abre el navegador; al aceptar se guarda un refresh token en GOOGLE_TOKEN. Con él, el bot pide un access token
nuevo cada vez que caduca (duran 1 hora) sin volver a preguntar.
"""

import asyncio
import logging
from collections.abc import Callable, Coroutine
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from psycopg import AsyncConnection

from citas import config
from citas.datos import reservas
from citas.dominio.horario import TZ
from citas.dominio.mesas import Reserva

log = logging.getLogger(__name__)

URL = "https://calendarmcp.googleapis.com/mcp/v1"
ESPERAS = (1, 3)  # si Google falla: se reintenta 2 veces, tras 1 s y tras 3 s; luego queda en el log
CANCELADA = "❌ CANCELADA · "
_SIN_AVISOS = {"notificationLevel": "NONE"}  # que Google no mande correos (solo existe en las que escriben)

PERMISOS = [
    "https://www.googleapis.com/auth/calendar.events",  # crear, cambiar y borrar eventos
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",  # ver la lista de calendarios
]


def autorizar() -> None:
    """Pregunta en el navegador y guarda el refresh token."""
    from google_auth_oauthlib.flow import InstalledAppFlow  # solo hace falta aquí, no en el bot

    flujo = InstalledAppFlow.from_client_secrets_file(config.GOOGLE_OAUTH_CREDENTIALS, PERMISOS)
    # offline + consent: sin esto Google no da refresh token y habría que autorizar cada hora.
    credenciales = flujo.run_local_server(port=0, access_type="offline", prompt="consent")
    _guardar(credenciales)
    print(f"Autorizado. Token guardado en {config.GOOGLE_TOKEN}")


def token() -> str:
    """Un access token válido; si ha caducado, pide otro con el refresh token (llamada HTTP, bloquea)."""
    credenciales = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN, PERMISOS)
    if not credenciales.valid:
        credenciales.refresh(Request())
        _guardar(credenciales)
    return credenciales.token


def _guardar(credenciales: Credentials) -> None:
    ruta = Path(config.GOOGLE_TOKEN)
    ruta.write_text(credenciales.to_json())
    ruta.chmod(0o600)  # solo tu usuario puede leerlo


# --- Eventos ------------------------------------------------------------------------------------------------------


def evento(r: Reserva) -> dict:
    """Los campos del evento de una reserva (sin calendario ni id). Función pura: se prueba sin Google."""
    mesas = "+".join(map(str, r.mesas))
    contacto = f"Telegram (chat {r.chat_id})" if r.chat_id else f"web ({r.email})"
    return {
        "summary": f"{r.nombre} · {r.comensales} pers. · mesa {mesas}",
        "description": f"Reserva #{r.id}\nZona: {r.zona}\nContacto: {contacto}" + (f"\nNotas: {r.notas}" if r.notas else "")
        + (f"\nDESCUENTO FIDELIDAD: {r.descuento} %" if r.descuento else ""),
        "startTime": r.inicio.astimezone(TZ).strftime("%Y-%m-%dT%H:%M:%S"),
        "endTime": r.fin.astimezone(TZ).strftime("%Y-%m-%dT%H:%M:%S"),
        "timeZone": "Europe/Madrid",
    }


async def crear(r: Reserva) -> str | None:
    """Crea el evento y devuelve su id (lo elige Google), o None si Calendar no está configurado."""
    if not config.CALENDAR_ID:
        return None
    return (await _llamar("create_event", {**evento(r), **_SIN_AVISOS}))["id"]


async def mover(event_id: str, r: Reserva) -> None:
    """Pone el evento con los datos actuales de la reserva (hora, personas, mesas...)."""
    if config.CALENDAR_ID and event_id:
        await _llamar("update_event", {"eventId": event_id, **evento(r), **_SIN_AVISOS})


async def cancelar(event_id: str) -> None:
    """Lo marca como cancelado: título tachado con ❌, color gris y hueco libre en el calendario."""
    if not (config.CALENDAR_ID and event_id):
        return
    titulo = (await _llamar("get_event", {"eventId": event_id}))["summary"]
    if not titulo.startswith(CANCELADA):
        titulo = CANCELADA + titulo
    await _llamar("update_event", {"eventId": event_id, "summary": titulo, "colorId": "8", "availability": "AVAILABILITY_FREE", **_SIN_AVISOS})


async def _llamar(herramienta: str, argumentos: dict) -> dict:
    """Una llamada al MCP de Google. Lanza ToolError si Google responde con error."""
    acceso = await asyncio.to_thread(token)  # puede ir a Google a renovarlo: fuera del bucle async
    transporte = StreamableHttpTransport(URL, headers={"Authorization": f"Bearer {acceso}"})
    # ponytail: una conexión por llamada; son pocas al día. Mantenerla abierta si alguna vez hay muchas.
    async with Client(transporte) as mcp:
        resultado = await mcp.call_tool(
            herramienta, {"calendarId": config.CALENDAR_ID, **argumentos}
        )
    return resultado.structured_content or {}


# --- Espejo: lo que llaman bot y web después de guardar en Postgres ---------------------------------------------

Conexion = Callable[[], AbstractAsyncContextManager[AsyncConnection]]  # pool.connection, por ejemplo
_orden = asyncio.Lock()  # de una en una y en orden: un "mover" no adelanta al "crear" de la misma reserva
_tareas: set[asyncio.Task] = set()


def en_segundo_plano(tarea: Coroutine) -> None:
    """Lanza el reflejo sin esperarlo: el cliente tiene su respuesta aunque Google tarde o falle."""
    t = asyncio.create_task(tarea)
    _tareas.add(t)  # si nadie guarda la tarea, Python puede borrarla a medias
    t.add_done_callback(_terminada)


def _terminada(t: asyncio.Task) -> None:
    _tareas.discard(t)
    if not t.cancelled() and t.exception():
        log.error("Fallo reflejando en Calendar", exc_info=t.exception())


async def reflejar(conexion: Conexion, reserva_id: int) -> None:
    """Pone el evento de la reserva como está en Postgres: lo crea si aún no tiene, o lo actualiza."""
    if not config.CALENDAR_ID:
        return
    async with _orden:
        async with conexion() as conn:
            r = await reservas.una(conn, reserva_id)
        if r is None:  # se canceló mientras esperaba turno
            return
        if r.event_id:
            await _con_reintentos(f"mover #{r.id}", lambda: mover(r.event_id, r))
            return
        event_id = await _con_reintentos(f"crear #{r.id}", lambda: crear(r))
        if event_id:
            async with conexion() as conn:
                await reservas.guardar_event_id(conn, r.id, event_id)


async def reflejar_cancelada(event_id: str | None) -> None:
    # ponytail: si se cancela antes de que su "crear" haya guardado el event_id, el evento queda sin marcar.
    if config.CALENDAR_ID and event_id:
        async with _orden:
            await _con_reintentos(f"cancelar {event_id}", lambda: cancelar(event_id))


async def _con_reintentos(que: str, llamada: Callable[[], Coroutine]):
    for espera in (*ESPERAS, None):
        try:
            return await llamada()
        except Exception:
            if espera is None:
                log.exception("Calendar: no se ha podido %s tras %d reintentos", que, len(ESPERAS))
                return None
            log.warning("Calendar: falla %s, reintento en %d s", que, espera)
            await asyncio.sleep(espera)


if __name__ == "__main__":
    autorizar()
