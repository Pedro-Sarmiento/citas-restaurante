"""Acceso a Postgres con SQL a mano. Traduce filas a los tipos de citas.dominio.horario."""

from datetime import date, time, timedelta

from psycopg import AsyncConnection

from citas.dominio.horario import Cambio, Dia, Turno, horario_del_dia


def _turnos(json: list[list[str]]) -> tuple[Turno, ...]:
    """[["13:00","16:00"]] -> ((time(13), time(16)),)"""
    return tuple((time.fromisoformat(a), time.fromisoformat(c)) for a, c in json)


async def horario(conn: AsyncConnection, fecha: date) -> Dia:
    """El horario que aplica a esa fecha: cambio > plantilla del mes > defecto."""
    cur = await conn.execute(
        "select dia_semana, turnos, duracion_min from plantillas where mes = %s",
        (fecha.replace(day=1),),
    )
    plantilla = {
        f["dia_semana"]: Dia(_turnos(f["turnos"]), timedelta(minutes=f["duracion_min"]))
        for f in await cur.fetchall()
    } or None  # mes sin configurar -> defecto

    cur = await conn.execute("select turnos, duracion_min from cambios where fecha = %s", (fecha,))
    fila = await cur.fetchone()
    cambio = None
    if fila:
        turnos = None if fila["turnos"] is None else _turnos(fila["turnos"])  # [] = cerrado, no es None
        duracion = timedelta(minutes=fila["duracion_min"]) if fila["duracion_min"] else None
        cambio = Cambio(turnos, duracion)
    return horario_del_dia(fecha, plantilla, cambio)
