"""Horario en Postgres (plantillas y cambios), con SQL a mano. Traduce filas a los tipos de citas.dominio.horario."""

from datetime import date, time, timedelta

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from citas.dominio.horario import Cambio, Dia, Turno, horario_del_dia


def _turnos(json: list[list[str]]) -> tuple[Turno, ...]:
    """[["13:00","16:00"]] -> ((time(13), time(16)),)"""
    return tuple((time.fromisoformat(a), time.fromisoformat(c)) for a, c in json)


def _json(turnos: tuple[Turno, ...]) -> Jsonb:
    """((time(13), time(16)),) -> [["13:00","16:00"]], para guardarlo en una columna jsonb."""
    return Jsonb([[a.strftime("%H:%M"), c.strftime("%H:%M")] for a, c in turnos])


def _minutos(d: timedelta) -> int:
    return int(d.total_seconds() // 60)


async def plantilla(conn: AsyncConnection, mes: date) -> dict[int, Dia] | None:
    """La plantilla de ese mes (mes = día 1), o None si el jefe no lo ha configurado."""
    cur = await conn.execute("select dia_semana, turnos, duracion_min from plantillas where mes = %s", (mes,))
    filas = await cur.fetchall()
    if not filas:
        return None
    return {f["dia_semana"]: Dia(_turnos(f["turnos"]), timedelta(minutes=f["duracion_min"])) for f in filas}


async def cambios(conn: AsyncConnection, desde: date, hasta: date) -> dict[date, tuple[Cambio, str]]:
    """{fecha: (cambio, motivo)} entre desde y hasta, ambos incluidos."""
    cur = await conn.execute(
        "select fecha, turnos, duracion_min, motivo from cambios where fecha between %s and %s order by fecha",
        (desde, hasta),
    )
    out = {}
    for f in await cur.fetchall():
        turnos = None if f["turnos"] is None else _turnos(f["turnos"])  # [] = cerrado, no es None
        duracion = timedelta(minutes=f["duracion_min"]) if f["duracion_min"] else None
        out[f["fecha"]] = (Cambio(turnos, duracion), f["motivo"])
    return out


async def horario(conn: AsyncConnection, fecha: date) -> Dia:
    """El horario que aplica a esa fecha: cambio > plantilla del mes > defecto."""
    cambio = (await cambios(conn, fecha, fecha)).get(fecha)
    return horario_del_dia(fecha, await plantilla(conn, fecha.replace(day=1)), cambio and cambio[0])


async def guardar_plantilla(conn: AsyncConnection, mes: date, dias: dict[int, Dia]) -> None:
    """Sustituye la plantilla del mes entera (los 7 días)."""
    async with conn.transaction():  # o se guardan los 7 días o ninguno
        await conn.execute("delete from plantillas where mes = %s", (mes,))
        for dia_semana, dia in sorted(dias.items()):
            await conn.execute(
                "insert into plantillas (mes, dia_semana, turnos, duracion_min) values (%s, %s, %s, %s)",
                (mes, dia_semana, _json(dia.turnos), _minutos(dia.duracion)),
            )


async def guardar_cambio(conn: AsyncConnection, fecha: date, cambio: Cambio, motivo: str = "") -> None:
    """Crea o sustituye el cambio de esa fecha."""
    await conn.execute(
        """
        insert into cambios (fecha, turnos, duracion_min, motivo) values (%s, %s, %s, %s)
        on conflict (fecha) do update
          set turnos = excluded.turnos, duracion_min = excluded.duracion_min, motivo = excluded.motivo
        """,
        (
            fecha,
            None if cambio.turnos is None else _json(cambio.turnos),
            None if cambio.duracion is None else _minutos(cambio.duracion),
            motivo,
        ),
    )


async def borrar_cambio(conn: AsyncConnection, fecha: date) -> bool:
    """Quita el cambio de esa fecha (vuelve a la plantilla). Devuelve si había alguno."""
    cur = await conn.execute("delete from cambios where fecha = %s returning fecha", (fecha,))
    return await cur.fetchone() is not None
