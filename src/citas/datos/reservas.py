"""Reservas y mesas en Postgres, con SQL a mano.

Las funciones reciben la conexión y no hacen commit por su cuenta: así quien llama puede meter varias
operaciones en una misma transacción (p. ej. guardar la reserva y crear el evento de Calendar, o nada).
"""

from datetime import date, datetime, timedelta

from psycopg import AsyncConnection
from psycopg.errors import ExclusionViolation
from psycopg.types.range import Range

from citas.dominio.horario import TZ
from citas.dominio.mesas import Opcion, Periodo, Reserva


class MesaOcupada(Exception):
    """Otra reserva ha cogido alguna de esas mesas entre que miramos y guardamos."""


async def opciones(conn: AsyncConnection) -> list[Opcion]:
    """Todas las mesas sueltas y todas las combinaciones permitidas."""
    cur = await conn.execute("""
        select array[m.id] as mesas, m.plazas, m.zona
        from mesas m
        union all
        select array_agg(cm.mesa_id order by cm.mesa_id), c.plazas, min(m.zona)
        from combinaciones c
        join combinacion_mesas cm on cm.combinacion_id = c.id
        join mesas m on m.id = cm.mesa_id
        group by c.id
    """)
    return [Opcion(tuple(f["mesas"]), f["plazas"], f["zona"]) for f in await cur.fetchall()]


async def ocupadas(conn: AsyncConnection, desde: datetime, hasta: datetime) -> dict[int, list[Periodo]]:
    """{mesa_id: [periodos reservados]} de las reservas que tocan el intervalo [desde, hasta)."""
    cur = await conn.execute(
        "select mesa_id, periodo from reserva_mesas where periodo && tstzrange(%s, %s)",
        (desde, hasta),
    )
    out: dict[int, list[Periodo]] = {}
    for f in await cur.fetchall():
        out.setdefault(f["mesa_id"], []).append((f["periodo"].lower, f["periodo"].upper))
    return out


async def ocupadas_del_dia(conn: AsyncConnection, fecha: date) -> dict[int, list[Periodo]]:
    """Lo ocupado ese día, de 00:00 a las 06:00 del siguiente, para incluir turnos que pasan de medianoche."""
    desde = datetime.combine(fecha, datetime.min.time(), TZ)
    return await ocupadas(conn, desde, desde + timedelta(days=1, hours=6))


async def crear(
    conn: AsyncConnection,
    chat_id: int | None,
    nombre: str,
    comensales: int,
    opcion: Opcion,
    inicio: datetime,
    duracion: timedelta,
    notas: str = "",
    email: str | None = None,
) -> int:
    """Guarda la reserva y sus mesas. Devuelve el id. Lanza MesaOcupada si alguna ya no está libre.

    chat_id si llega por Telegram, email si llega por la web (la BD exige uno de los dos).
    """
    periodo = Range(inicio, inicio + duracion, "[)")
    try:
        # Transacción propia: la reserva y sus mesas se guardan juntas o no se guarda nada.
        # Si quien llama ya tiene una transacción abierta, esto es un savepoint dentro de ella.
        async with conn.transaction():
            cur = await conn.execute(
                "insert into reservas (chat_id, email, nombre, comensales, periodo, notas)"
                " values (%s, %s, %s, %s, %s, %s) returning id",
                (chat_id, email, nombre, comensales, periodo, notas),
            )
            reserva_id = (await cur.fetchone())["id"]
            for mesa_id in opcion.mesas:
                await conn.execute(
                    "insert into reserva_mesas (reserva_id, mesa_id, periodo) values (%s, %s, %s)",
                    (reserva_id, mesa_id, periodo),
                )
    except ExclusionViolation as e:
        raise MesaOcupada from e
    return reserva_id


async def mover(
    conn: AsyncConnection,
    reserva_id: int,
    opcion: Opcion,
    inicio: datetime,
    duracion: timedelta,
    comensales: int | None = None,
) -> None:
    """Cambia la hora y las mesas de una reserva (y los comensales, si se pasan). Lanza MesaOcupada.

    Se usa al recolocar por un cambio de horario y cuando el cliente modifica su reserva. Es una sola transacción:
    la reserva nunca se queda sin mesa ni con dos.
    """
    periodo = Range(inicio, inicio + duracion, "[)")
    try:
        async with conn.transaction():
            await conn.execute(
                "update reservas set periodo = %s, comensales = coalesce(%s, comensales), recordada = false"
                " where id = %s",
                (periodo, comensales, reserva_id),
            )
            await conn.execute("delete from reserva_mesas where reserva_id = %s", (reserva_id,))
            for mesa_id in opcion.mesas:
                await conn.execute(
                    "insert into reserva_mesas (reserva_id, mesa_id, periodo) values (%s, %s, %s)",
                    (reserva_id, mesa_id, periodo),
                )
    except ExclusionViolation as e:
        raise MesaOcupada from e


async def borrar(conn: AsyncConnection, reserva_id: int) -> str | None:
    """Cancela una reserva sea de quien sea (lo hace el sistema, no un cliente). Devuelve su event_id."""
    cur = await conn.execute("delete from reservas where id = %s returning event_id", (reserva_id,))
    fila = await cur.fetchone()
    return fila and fila["event_id"]


async def guardar_event_id(conn: AsyncConnection, reserva_id: int, event_id: str) -> None:
    await conn.execute("update reservas set event_id = %s where id = %s", (event_id, reserva_id))


async def _listar(conn: AsyncConnection, filtro: str, params: tuple) -> list[Reserva]:
    """Reservas con sus mesas y zona, filtradas por un trozo de where (siempre con parámetros %s)."""
    cur = await conn.execute(
        f"""
        select r.id, r.chat_id, r.nombre, r.comensales, lower(r.periodo) as inicio, upper(r.periodo) as fin, r.notas, r.email, r.event_id,
               array_agg(rm.mesa_id order by rm.mesa_id) as mesas, min(m.zona) as zona
        from reservas r
        join reserva_mesas rm on rm.reserva_id = r.id
        join mesas m on m.id = rm.mesa_id
        where {filtro}
        group by r.id
        order by inicio
        """,
        params,
    )
    return [
        Reserva(
            f["id"], f["chat_id"], f["nombre"], f["comensales"], f["inicio"].astimezone(TZ), f["fin"].astimezone(TZ),
            tuple(f["mesas"]), f["zona"], f["notas"], f["email"], f["event_id"],
        )
        for f in await cur.fetchall()
    ]


async def una(conn: AsyncConnection, reserva_id: int) -> Reserva | None:
    lista = await _listar(conn, "r.id = %s", (reserva_id,))
    return lista[0] if lista else None


async def de_cliente(conn: AsyncConnection, chat_id: int) -> list[Reserva]:
    """Las reservas futuras de ese chat, de la más próxima a la más lejana."""
    return await _listar(conn, "r.chat_id = %s and lower(r.periodo) > now()", (chat_id,))


async def entre(conn: AsyncConnection, desde: datetime, hasta: datetime) -> list[Reserva]:
    """Todas las reservas (de cualquier cliente) que empiezan en [desde, hasta). Para el jefe."""
    return await _listar(conn, "lower(r.periodo) >= %s and lower(r.periodo) < %s", (desde, hasta))


async def cancelar(conn: AsyncConnection, reserva_id: int, chat_id: int) -> tuple[bool, str | None]:
    """Borra una reserva futura de ese chat. Devuelve (borrada, event_id para quitarla de Calendar).

    Filtrar por chat_id es la seguridad: un cliente solo puede cancelar sus reservas, diga lo que diga al LLM.
    Sus filas de reserva_mesas se borran solas (on delete cascade) y las mesas quedan libres.
    """
    cur = await conn.execute(
        "delete from reservas where id = %s and chat_id = %s and lower(periodo) > now() returning event_id",
        (reserva_id, chat_id),
    )
    fila = await cur.fetchone()
    if fila is None:
        return False, None
    return True, fila["event_id"]
