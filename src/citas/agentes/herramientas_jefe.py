"""Las herramientas del agente del jefe: ver y cambiar el horario, ver las reservas y decir si una vino.

Igual que las de clientes: devuelven texto para el LLM y todo lo que escribe pide confirmación con interrupt().
Si un cambio deja reservas fuera de horario, se recolocan en el hueco más cercano (o se cancelan si no hay sitio
en una semana) en la misma transacción que el cambio, y después se avisa a cada cliente.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta

from langchain_core.tools import BaseTool, tool
from langgraph.types import interrupt
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from citas.agentes.comun import DIAS, MESES, cuando, es_si
from citas.datos import horario as horario_bd
from citas.datos import reservas
from citas.datos.reservas import MesaOcupada
from citas.dominio.horario import DEFECTO, TZ, Cambio, Dia, Turno, cabe, horario_del_dia
from citas.integraciones import calendario
from citas.dominio.recolocar import DIAS_MAXIMOS, Movimiento, recolocar

log = logging.getLogger(__name__)

Avisar = Callable[[int, str], Awaitable[None]]  # (chat_id, texto): manda un mensaje a un cliente

SI_AL_GUARDAR = frozenset({"guarda", "guardalo", "aplica", "aplicalo", "cambialo", "cambia", "hazlo"})


class DiaNuevo(BaseModel):
    """Cómo queda un día de la semana en la plantilla del mes."""

    dia_semana: int = Field(ge=0, le=6, description="0 = lunes, 1 = martes ... 6 = domingo")
    turnos: list[tuple[str, str]] = Field(
        description='Turnos de apertura en HH:MM, p. ej. [["13:00", "16:00"], ["20:00", "00:00"]]. [] = cerrado.'
    )
    duracion_min: int | None = Field(
        default=None, ge=15, le=300, description="Minutos que dura cada reserva. Vacío = la que ya tenía."
    )


# --- Texto para el jefe -------------------------------------------------------------------------------------------


def _turnos_texto(turnos: tuple[Turno, ...]) -> str:
    return " y ".join(f"{a:%H:%M}–{c:%H:%M}" for a, c in turnos)


def describir_dia(dia: Dia) -> str:
    if not dia.turnos:
        return "cerrado"
    return f"{_turnos_texto(dia.turnos)}, reservas de {int(dia.duracion.total_seconds() // 60)} min"


def describir_cambio(cambio: Cambio) -> str:
    if cambio.turnos == ():
        return "cerrado"
    partes = ["horario de siempre" if cambio.turnos is None else _turnos_texto(cambio.turnos)]
    if cambio.duracion:
        partes.append(f"reservas de {int(cambio.duracion.total_seconds() // 60)} min")
    return ", ".join(partes)


def _plan(movimientos: list[Movimiento]) -> str:
    """Lo que se hará con las reservas afectadas, para que el jefe lo vea antes de confirmar."""
    if not movimientos:
        return ""
    lineas = []
    for m in movimientos:
        r = m.reserva
        antes = f"#{r.id} {r.nombre}, {r.comensales} pers., {cuando(r.inicio)}"
        if m.opcion:
            lineas.append(f"  · {antes} → {cuando(m.inicio)} ({m.opcion.zona})")
        else:
            lineas.append(f"  · {antes} → sin sitio en {DIAS_MAXIMOS} días: se cancela")
    return (
        f"\n{len(movimientos)} reserva(s) quedan fuera del horario nuevo. Se moverán así y se avisará a cada cliente:\n"
        + "\n".join(lineas)
    )


def mensaje_cliente(m: Movimiento) -> str:
    r = m.reserva
    if m.opcion is None:
        return (
            f"Hola, {r.nombre}. Lo sentimos mucho: por un cambio de horario del restaurante no podemos mantener tu "
            f"reserva para {r.comensales} personas {cuando(r.inicio)}, y no hemos encontrado un hueco cercano. "
            "Si quieres, dime otro día y te busco mesa."
        )
    zona = f", en {m.opcion.zona}" if m.opcion.zona != r.zona else ""
    return (
        f"Hola, {r.nombre}. Por un cambio de horario del restaurante hemos tenido que modificar tu reserva para "
        f"{r.comensales} personas {cuando(r.inicio)}: ahora es {cuando(m.inicio)}{zona}. "
        "Si te viene mal, dímelo y la cambiamos o la cancelamos."
    )


# --- Entrada del LLM -> tipos del dominio -------------------------------------------------------------------------


def _mes(texto: str) -> date:
    """"2027-02" -> date(2027, 2, 1). Lanza ValueError si no es válido."""
    return date.fromisoformat(texto[:7] + "-01")


def _ultimo_dia(mes: date) -> date:
    return (mes.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _turnos(pares: list[tuple[str, str]]) -> tuple[Turno, ...]:
    """[("13:00", "16:00")] -> ((time(13), time(16)),). Lanza ValueError si una hora no es válida."""
    out = tuple((time.fromisoformat(a), time.fromisoformat(c)) for a, c in pares)
    if any(a == c for a, c in out):
        raise ValueError("un turno no puede abrir y cerrar a la misma hora")
    return out


async def _horarios(
    conn: AsyncConnection,
    desde: date,
    hasta: date,
    plantillas: dict[date, dict[int, Dia] | None] | None = None,
    cambios: dict[date, Cambio | None] | None = None,
) -> dict[date, Dia]:
    """El horario de cada día entre desde y hasta, como quedaría con esas plantillas y cambios nuevos.

    plantillas: {mes: plantilla nueva}. cambios: {fecha: cambio nuevo, o None si se quita}. Lo que no se pase se lee
    de la BD (el periodo puede pasar al mes siguiente, que tiene su propia plantilla).
    """
    meses = dict(plantillas or {})
    todos = {f: c for f, (c, _) in (await horario_bd.cambios(conn, desde, hasta)).items()} | (cambios or {})
    out, f = {}, desde
    while f <= hasta:
        mes = f.replace(day=1)
        if mes not in meses:
            meses[mes] = await horario_bd.plantilla(conn, mes)
        out[f] = horario_del_dia(f, meses[mes], todos.get(f))
        f += timedelta(days=1)
    return out


async def _planificar(
    conn: AsyncConnection,
    desde: date,
    hasta: date,
    plantillas: dict[date, dict[int, Dia] | None] | None = None,
    cambios: dict[date, Cambio | None] | None = None,
) -> list[Movimiento]:
    """Qué reservas futuras entre desde y hasta quedarían fuera con el horario nuevo, y dónde moverlas."""
    dias = await _horarios(conn, desde, hasta + timedelta(days=DIAS_MAXIMOS), plantillas, cambios)
    ahora = datetime.now(TZ)
    inicio, fin = max(_inicio_del_dia(desde), ahora), _inicio_del_dia(hasta + timedelta(days=1))
    afectadas = [
        r for r in await reservas.entre(conn, inicio, fin)
        if not cabe(r.inicio.date(), dias[r.inicio.date()], r.inicio, r.fin)
    ]
    if not afectadas:
        return []
    opciones = await reservas.opciones(conn)
    ocupadas = await reservas.ocupadas(conn, _inicio_del_dia(desde), _inicio_del_dia(hasta + timedelta(days=DIAS_MAXIMOS + 2)))
    return recolocar(afectadas, dias, opciones, ocupadas, ahora)


def _inicio_del_dia(f: date) -> datetime:
    return datetime.combine(f, time(0), TZ)


def _confirmar(pregunta: str) -> str | None:
    """Pausa el grafo para que el jefe confirme. Devuelve None si confirma o el texto de su respuesta si no."""
    respuesta = interrupt(pregunta + "\n¿Lo guardo? Responde sí o no.")
    return None if es_si(respuesta, SI_AL_GUARDAR) else respuesta


def crear_herramientas_jefe(pool: AsyncConnectionPool, avisar: Avisar) -> list[BaseTool]:
    """Crea las herramientas del jefe. pool y avisar llegan desde main.py."""

    async def aplicar(guardar: Callable[[AsyncConnection], Awaitable[None]], movimientos: list[Movimiento]) -> str | None:
        """Guarda el cambio de horario y mueve/cancela las reservas afectadas, todo o nada. Luego avisa a los clientes.

        Devuelve un texto de error para el LLM si no se ha podido, o None si todo ha ido bien.
        """
        cancelados: list[str | None] = []  # event_id de las que se cancelan, para marcarlas en Calendar
        try:
            async with pool.connection() as conn, conn.transaction():
                await guardar(conn)
                for m in movimientos:
                    if m.opcion:
                        await reservas.mover(conn, m.reserva.id, m.opcion, m.inicio, m.duracion)
                    else:
                        cancelados.append(await reservas.borrar(conn, m.reserva.id))
        except MesaOcupada:
            # ponytail: alguien ha reservado mientras el jefe confirmaba; se deshace todo y se le pide repetir.
            return "Mientras confirmabas ha entrado una reserva nueva y el plan ya no vale. No se ha guardado nada: vuelve a pedírmelo."
        for m in movimientos:  # después del commit: Calendar y avisos solo de lo que de verdad ha cambiado
            if m.opcion:
                calendario.en_segundo_plano(calendario.reflejar(pool.connection, m.reserva.id))
        for event_id in cancelados:
            calendario.en_segundo_plano(calendario.reflejar_cancelada(event_id))
        for m in movimientos:
            if m.reserva.chat_id is None:
                # ponytail: las reservas de la web no reciben aviso; llegará cuando haya envío de correo.
                continue
            try:
                await avisar(m.reserva.chat_id, mensaje_cliente(m))
            except Exception:
                log.exception("No se pudo avisar al cliente de la reserva #%s", m.reserva.id)
        return None

    def hecho(texto: str, movimientos: list[Movimiento]) -> str:
        if not movimientos:
            return texto
        movidas = sum(1 for m in movimientos if m.opcion)
        return f"{texto} Recolocadas {movidas} reserva(s) y canceladas {len(movimientos) - movidas}; clientes avisados."

    @tool
    async def ver_horario(mes: str) -> str:
        """Horario de un mes: plantilla semanal y cambios de días concretos. mes: AAAA-MM."""
        try:
            m = _mes(mes)
        except ValueError:
            return "Mes no válido: usa el formato AAAA-MM."
        async with pool.connection() as conn:
            plantilla = await horario_bd.plantilla(conn, m)
            cambios = await horario_bd.cambios(conn, m, _ultimo_dia(m))
        origen = "plantilla propia" if plantilla else "sin configurar: se usa el horario por defecto"
        lineas = [f"{MESES[m.month - 1].capitalize()} {m.year} ({origen}):"]
        lineas += [f"- {DIAS[d]}: {describir_dia(dia)}" for d, dia in sorted((plantilla or DEFECTO).items())]
        if cambios:
            lineas.append("Cambios de días concretos:")
            lineas += [
                f"- {DIAS[f.weekday()]} {f:%d/%m}: {describir_cambio(c)}" + (f" ({motivo})" if motivo else "")
                for f, (c, motivo) in cambios.items()
            ]
        return "\n".join(lineas)

    @tool
    async def cambiar_plantilla(mes: str, dias: list[DiaNuevo]) -> str:
        """Cambia el horario semanal de un mes entero. Pide confirmación al jefe antes de guardar.

        mes: AAAA-MM. dias: solo los días de la semana que cambian; el resto se queda como estaba (o como el
        horario por defecto si el mes no estaba configurado).
        """
        try:
            m = _mes(mes)
            nuevos = {d.dia_semana: d for d in dias}
            turnos = {d: _turnos(nuevos[d].turnos) for d in nuevos}
        except ValueError as e:
            return f"Datos no válidos ({e}). Meses en AAAA-MM y horas en HH:MM."
        if _ultimo_dia(m) < datetime.now(TZ).date():
            return "Ese mes ya ha pasado."

        async with pool.connection() as conn:
            base = await horario_bd.plantilla(conn, m) or DEFECTO
            nueva = dict(base)
            for d, dn in nuevos.items():
                duracion = timedelta(minutes=dn.duracion_min) if dn.duracion_min else base[d].duracion
                nueva[d] = Dia(turnos[d], duracion)
            movimientos = await _planificar(conn, m, _ultimo_dia(m), plantillas={m: nueva})

        resumen = "\n".join(
            f"- {DIAS[d]}: {describir_dia(base[d])} → {describir_dia(nueva[d])}"
            for d in sorted(nuevos) if nueva[d] != base[d]
        )
        if not resumen:
            return "No cambia nada respecto a lo que ya hay."
        no = _confirmar(f"Horario de {MESES[m.month - 1]} {m.year}:\n{resumen}{_plan(movimientos)}")
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha guardado nada."

        error = await aplicar(lambda conn: horario_bd.guardar_plantilla(conn, m, nueva), movimientos)
        return error or hecho(f"Guardado el horario de {MESES[m.month - 1]} {m.year}.", movimientos)

    @tool
    async def cambiar_dia(
        fecha: str,
        cerrar: bool = False,
        turnos: list[tuple[str, str]] | None = None,
        duracion_min: int | None = None,
        motivo: str = "",
    ) -> str:
        """Cambia el horario de un día concreto sin tocar el resto del mes. Pide confirmación antes de guardar.

        fecha: AAAA-MM-DD. cerrar: true para cerrar ese día. turnos: turnos nuevos en HH:MM, p. ej.
        [["20:00", "00:00"]]; vacío = los de siempre. duracion_min: minutos de cada reserva ese día; vacío = la de
        siempre. motivo: por qué (avería, evento, un camarero más...).
        """
        try:
            f = date.fromisoformat(fecha)
            nuevos_turnos = None if turnos is None else _turnos(turnos)
        except ValueError as e:
            return f"Datos no válidos ({e}). Fechas en AAAA-MM-DD y horas en HH:MM."
        if f < datetime.now(TZ).date():
            return "Ese día ya ha pasado."
        if not cerrar and nuevos_turnos is None and duracion_min is None:
            return "No has indicado qué cambia ese día (cerrar, turnos o duración)."
        cambio = Cambio(
            turnos=() if cerrar else nuevos_turnos,
            duracion=timedelta(minutes=duracion_min) if duracion_min else None,
        )

        async with pool.connection() as conn:
            plantilla = await horario_bd.plantilla(conn, f.replace(day=1))
            antes = await horario_bd.horario(conn, f)
            movimientos = await _planificar(conn, f, f, cambios={f: cambio})
        despues = horario_del_dia(f, plantilla, cambio)

        no = _confirmar(
            f"{DIAS[f.weekday()].capitalize()} {f:%d/%m}: {describir_dia(antes)} → {describir_dia(despues)}"
            + (f" ({motivo})" if motivo else "")
            + _plan(movimientos)
        )
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha guardado nada."

        error = await aplicar(lambda conn: horario_bd.guardar_cambio(conn, f, cambio, motivo), movimientos)
        return error or hecho(f"Guardado el cambio del {DIAS[f.weekday()]} {f:%d/%m}.", movimientos)

    @tool
    async def quitar_cambio(fecha: str) -> str:
        """Quita el cambio de un día concreto: ese día vuelve al horario del mes. Pide confirmación. fecha: AAAA-MM-DD."""
        try:
            f = date.fromisoformat(fecha)
        except ValueError:
            return "Fecha no válida: usa el formato AAAA-MM-DD."
        async with pool.connection() as conn:
            if f not in await horario_bd.cambios(conn, f, f):
                return f"El {DIAS[f.weekday()]} {f:%d/%m} no tiene ningún cambio."
            plantilla = await horario_bd.plantilla(conn, f.replace(day=1))
            antes = await horario_bd.horario(conn, f)
            movimientos = await _planificar(conn, f, f, cambios={f: None})
        despues = horario_del_dia(f, plantilla, None)

        no = _confirmar(
            f"{DIAS[f.weekday()].capitalize()} {f:%d/%m} vuelve al horario del mes: "
            f"{describir_dia(antes)} → {describir_dia(despues)}" + _plan(movimientos)
        )
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha cambiado nada."

        error = await aplicar(lambda conn: horario_bd.borrar_cambio(conn, f), movimientos)
        return error or hecho(f"El {DIAS[f.weekday()]} {f:%d/%m} vuelve al horario del mes.", movimientos)

    @tool
    async def reservas_del_dia(fecha: str) -> str:
        """Todas las reservas de un día, de todos los clientes. fecha: AAAA-MM-DD."""
        try:
            f = date.fromisoformat(fecha)
        except ValueError:
            return "Fecha no válida: usa el formato AAAA-MM-DD."
        async with pool.connection() as conn:
            lista = await reservas.entre(conn, _inicio_del_dia(f), _inicio_del_dia(f + timedelta(days=1)))
        if not lista:
            return f"No hay reservas el {DIAS[f.weekday()]} {f:%d/%m}."
        return "\n".join(
            f"#{r.id} {r.inicio:%H:%M} · {r.nombre}, {r.comensales} pers. · mesa {'+'.join(map(str, r.mesas))} "
            f"({r.zona})" + (f" · {r.notas}" if r.notas else "") + (f" · {r.descuento} % dto." if r.descuento else "")
            for r in lista
        )

    @tool
    async def marcar_asistencia(reserva_id: int, vino: bool) -> str:
        """Apunta si una reserva vino o no, cuando el jefe lo dice ("la de las 21:00 no vino", "Ana sí vino").

        Busca antes el número con reservas_del_dia. Lo que dice el jefe manda sobre la caja: cuenta para bloquear a
        quien no se presenta y para el descuento por fidelidad. vino=false: no se presentó; vino=true: sí vino.
        """
        async with pool.connection() as conn:
            r = await reservas.una(conn, reserva_id)
        if r is None:
            return f"No existe la reserva #{reserva_id}. Búscala con reservas_del_dia."
        if r.inicio > datetime.now(TZ):
            return f"La reserva #{reserva_id} es {cuando(r.inicio)} y aún no ha empezado: no se puede marcar todavía."

        que = "vino" if vino else "no se presentó"
        no = _confirmar(f"Apunto que la reserva #{r.id} ({r.nombre}, {r.comensales} pers., {cuando(r.inicio)}) {que}.")
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha apuntado nada."

        async with pool.connection() as conn:
            await reservas.marcar_asistencia(conn, r.id, vino)
        return f"Apuntado: la reserva #{r.id} de {r.nombre} {que}."

    return [ver_horario, cambiar_plantilla, cambiar_dia, quitar_cambio, reservas_del_dia, marcar_asistencia]
