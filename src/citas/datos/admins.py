"""Quién es admin (el jefe) y si su sesión sigue viva. SQL a mano."""

from datetime import timedelta
from typing import Literal

from psycopg import AsyncConnection

SESION_JEFE = timedelta(hours=12)  # desde el /boss; luego hay que volver a hacerlo

Sesion = Literal["activa", "caducada"] | None  # None = nunca ha hecho login (o hizo /logout)


async def sesion(conn: AsyncConnection, user_id: int) -> Sesion:
    cur = await conn.execute(
        "select desde > now() - %s as activa from admins where user_id = %s", (SESION_JEFE, user_id)
    )
    fila = await cur.fetchone()
    if fila is None:
        return None
    return "activa" if fila["activa"] else "caducada"


async def alta(conn: AsyncConnection, user_id: int) -> None:
    """Login. Si ya había hecho login antes, las 12 horas vuelven a contar desde ahora."""
    await conn.execute(
        "insert into admins (user_id) values (%s) on conflict (user_id) do update set desde = now()",
        (user_id,),
    )


async def baja(conn: AsyncConnection, user_id: int) -> None:
    await conn.execute("delete from admins where user_id = %s", (user_id,))
