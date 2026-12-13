"""Tests de citas.datos.admins contra el Postgres de docker compose (fixture en_bd en conftest.py)."""

from citas.datos import admins

JEFE = 424242


def test_sesion_del_jefe(en_bd):
    async def prueba(conn):
        assert await admins.sesion(conn, JEFE) is None  # nunca ha hecho login

        await admins.alta(conn, JEFE)
        assert await admins.sesion(conn, JEFE) == "activa"

        await conn.execute("update admins set desde = now() - interval '13 hours' where user_id = %s", (JEFE,))
        assert await admins.sesion(conn, JEFE) == "caducada"

        await admins.alta(conn, JEFE)  # volver a hacer login renueva las 12 horas
        assert await admins.sesion(conn, JEFE) == "activa"

        await admins.baja(conn, JEFE)
        assert await admins.sesion(conn, JEFE) is None

    en_bd(prueba)
