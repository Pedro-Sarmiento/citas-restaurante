"""Tickets de la caja (TPV) y el historial de asistencia de un cliente, con SQL a mano.

Como reservas.py: reciben la conexión y no hacen commit por su cuenta.
"""

from datetime import datetime
from decimal import Decimal

from psycopg import AsyncConnection

from citas.dominio.asistencia import Historial

# Día de servicio en Madrid: una cena que se cobra a las 00:30 es del día anterior (mismo corte de las 06:00 que
# reservas.ocupadas_del_dia).
_DIA = "(({}) at time zone 'Europe/Madrid' - interval '6 hours')::date"


async def guardar(
    conn: AsyncConnection, ticket_id: str, mesa_id: int, cerrado: datetime, total: Decimal
) -> tuple[int | None, bool]:
    """Guarda el ticket asociado a la reserva que estaba en esa mesa al cerrar la cuenta. Devuelve (reserva_id, nuevo).

    Una reserva de esa mesa puede llevarse el ticket si:
    1. es del mismo día de servicio y ya había empezado;
    2. todavía no tiene ticket, ni el jefe ha dicho que no vino;
    3. desde que terminó no se ha cobrado otro ticket en esa mesa (si se cobró, la mesa ya se cerró después de ella).
    Si encajan varias, la que termina más cerca de la hora del ticket: se paga al final.

    Así una sobremesa larga sigue siendo de su reserva, y el segundo ticket de una cuenta separada no cae en un
    no-show de antes. Sin reserva que encaje se guarda igual, con reserva_id null: alguien que vino sin reservar.
    ponytail: quien se sienta sin reservar en la mesa de un no-show se la marca como asistida; lo corrige el jefe con
    marcar_asistencia. Lo exacto sería que la caja mandara el número de reserva.

    Idempotente por ticket_id: si la caja lo reenvía, no se duplica y devuelve lo que ya se guardó (nuevo=False).
    Lanza ForeignKeyViolation si la mesa no existe.
    """
    async with conn.transaction():  # savepoint: si la mesa no existe, la transacción de quien llama sigue viva
        cur = await conn.execute(
            f"""
            insert into tickets (id, mesa_id, cerrado, total, reserva_id)
            values (%(id)s, %(mesa)s, %(cerrado)s, %(total)s, (
                select rm.reserva_id
                from reserva_mesas rm
                join reservas r on r.id = rm.reserva_id
                where rm.mesa_id = %(mesa)s
                  and lower(rm.periodo) <= %(cerrado)s
                  and {_DIA.format("lower(rm.periodo)")} = {_DIA.format("%(cerrado)s::timestamptz")}
                  and r.asistio is not false
                  and not exists (select 1 from tickets t where t.reserva_id = rm.reserva_id)
                  and not exists (
                    select 1 from tickets t
                    where t.mesa_id = %(mesa)s and t.cerrado > upper(rm.periodo) and t.cerrado < %(cerrado)s
                  )
                order by abs(extract(epoch from %(cerrado)s - upper(rm.periodo)))
                limit 1
            ))
            on conflict (id) do nothing
            returning reserva_id
            """,
            {"id": ticket_id, "mesa": mesa_id, "cerrado": cerrado, "total": total},
        )
    if fila := await cur.fetchone():
        return fila["reserva_id"], True
    cur = await conn.execute("select reserva_id from tickets where id = %s", (ticket_id,))
    return (await cur.fetchone())["reserva_id"], False


async def historial(conn: AsyncConnection, chat_id: int | None = None, email: str | None = None) -> Historial:
    """Cuenta las reservas de un cliente: por chat_id (Telegram) o por email (web).

    Lo que diga el jefe (reservas.asistio) manda. Si no ha dicho nada, vino si tiene ticket, y es un no-show si
    ya acabó su día de servicio sin ticket, pero solo si la caja funcionaba:
    - empezó después del primer ticket de la historia (las reservas de antes de la caja nunca tienen ticket);
    - ese día de servicio hubo algún ticket (un día sin ninguno, la caja estaba apagada o no se usó).
    Esperar al final del día deja margen a una sobremesa larga antes de dar a nadie por no presentado.
    """
    tiene_ticket = "exists (select 1 from tickets t where t.reserva_id = r.id)"
    dia = _DIA.format("lower(r.periodo)")
    cur = await conn.execute(
        f"""
        select
          count(*) filter (where coalesce(r.asistio, {tiene_ticket})) as vino,
          count(*) filter (where r.descuento > 0) as descontadas,
          count(*) filter (
            where r.asistio is false
               or (r.asistio is null
                   and not {tiene_ticket}
                   and {dia} < {_DIA.format("now()")}
                   and lower(r.periodo) >= (select min(cerrado) from tickets)
                   and {dia} in (select {_DIA.format("cerrado")} from tickets))
          ) as no_shows
        from reservas r
        where r.chat_id = %(chat_id)s or lower(r.email) = lower(%(email)s)
        """,
        {"chat_id": chat_id, "email": email},
    )
    f = await cur.fetchone()
    return Historial(f["vino"], f["descontadas"], f["no_shows"])
