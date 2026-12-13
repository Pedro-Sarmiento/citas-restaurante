"""Tickets de la caja (TPV) y el historial de asistencia de un cliente, con SQL a mano.

Como reservas.py: reciben la conexión y no hacen commit por su cuenta.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from psycopg import AsyncConnection

from citas.dominio.asistencia import MARGEN_TICKET, Historial

# Día de servicio en Madrid: una cena que se cobra a las 00:30 es del día anterior (mismo corte de las 06:00 que
# reservas.ocupadas_del_dia).
_DIA = "(({}) at time zone 'Europe/Madrid' - interval '6 hours')::date"


async def guardar(
    conn: AsyncConnection, ticket_id: str, mesa_id: int, cerrado: datetime, total: Decimal,
    margen: timedelta = MARGEN_TICKET,
) -> tuple[int | None, bool]:
    """Guarda el ticket asociado a la reserva que ocupaba esa mesa al cerrar la cuenta. Devuelve (reserva_id, nuevo).

    Idempotente por ticket_id: si la caja lo reenvía, no se duplica y devuelve lo que ya se guardó (nuevo=False).
    Sin reserva que encaje se guarda igual, con reserva_id null: alguien que vino sin reservar.
    Lanza ForeignKeyViolation si la mesa no existe.
    """
    # Encaja una reserva de esa mesa que ya había empezado y que terminó hace como mucho `margen`.
    # ponytail: si encajan dos (la de las 20:30 que acaba a las 22:00 y la de las 22:00), gana la que termina más
    # cerca de la hora del ticket: se paga al final. Mesas juntas con cuentas separadas dan dos tickets a la misma
    # reserva, y está bien: la reserva vino.
    async with conn.transaction():  # savepoint: si la mesa no existe, la transacción de quien llama sigue viva
        cur = await conn.execute(
            """
            insert into tickets (id, mesa_id, cerrado, total, reserva_id)
            values (%(id)s, %(mesa)s, %(cerrado)s, %(total)s, (
                select rm.reserva_id
                from reserva_mesas rm
                where rm.mesa_id = %(mesa)s
                  and lower(rm.periodo) <= %(cerrado)s and %(cerrado)s < upper(rm.periodo) + %(margen)s
                order by abs(extract(epoch from %(cerrado)s - upper(rm.periodo)))
                limit 1
            ))
            on conflict (id) do nothing
            returning reserva_id
            """,
            {"id": ticket_id, "mesa": mesa_id, "cerrado": cerrado, "total": total, "margen": margen},
        )
    if fila := await cur.fetchone():
        return fila["reserva_id"], True
    cur = await conn.execute("select reserva_id from tickets where id = %s", (ticket_id,))
    return (await cur.fetchone())["reserva_id"], False


async def historial(
    conn: AsyncConnection, chat_id: int | None = None, email: str | None = None, margen: timedelta = MARGEN_TICKET
) -> Historial:
    """Cuenta las reservas de un cliente: por chat_id (Telegram) o por email (web).

    Un no-show es una reserva terminada hace más de `margen` sin ticket. Pero solo cuenta si la caja funcionaba:
    - empezó después del primer ticket de la historia (las reservas de antes de la caja nunca tienen ticket);
    - ese día de servicio hubo algún ticket (un día sin ninguno, la caja estaba apagada o no se usó).
    """
    con_ticket = "exists (select 1 from tickets t where t.reserva_id = r.id)"
    cur = await conn.execute(
        f"""
        select
          count(*) filter (where {con_ticket}) as con_ticket,
          count(*) filter (where r.descuento > 0) as descontadas,
          count(*) filter (
            where not {con_ticket}
              and upper(r.periodo) + %(margen)s < now()
              and lower(r.periodo) >= (select min(cerrado) from tickets)
              and {_DIA.format("lower(r.periodo)")} in (select {_DIA.format("cerrado")} from tickets)
          ) as no_shows
        from reservas r
        where r.chat_id = %(chat_id)s or lower(r.email) = lower(%(email)s)
        """,
        {"chat_id": chat_id, "email": email, "margen": margen},
    )
    f = await cur.fetchone()
    return Historial(f["con_ticket"], f["descontadas"], f["no_shows"])
