"""Herramientas del agente de clientes contra Postgres, llamadas directamente: sin LLM."""

from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

from citas.agentes.herramientas_clientes import crear_herramientas
from citas.datos import reservas
from tests.test_datos_tickets import DIA, YO, reserva, sin_reservar

CONFIG = {"configurable": {"chat_id": YO}}


def herramientas(conn) -> dict:
    @asynccontextmanager
    async def connection():
        yield conn

    return {t.name: t for t in crear_herramientas(SimpleNamespace(connection=connection))}


def test_reservar_se_niega_tras_n_no_shows(en_bd):
    async def prueba(conn):
        for i in range(3):
            dia = DIA + timedelta(days=i)
            await sin_reservar(conn, dia)
            await reserva(conn, dia)  # sin ticket: no vino
        salida = await herramientas(conn)["reservar"].ainvoke(
            {"fecha_hora": "2030-02-05T21:00", "comensales": 2, "nombre": "Ana"}, CONFIG
        )
        assert "llame al restaurante" in salida  # y no ha llegado a preguntar "¿Confirmo...?"

    en_bd(prueba)


def test_valorar(en_bd):
    async def prueba(conn):
        rid = await reserva(conn, DIA, ticket=True)
        valorar = herramientas(conn)["valorar"]
        assert "No hay ninguna cena" in await valorar.ainvoke({"nota": 5}, CONFIG)  # no se le ha preguntado
        await reservas.marcar_feedback_pedido(conn, rid)
        assert "del 1 al 5" in await valorar.ainvoke({"nota": 7}, CONFIG)
        assert f"#{rid}" in await valorar.ainvoke({"nota": 5, "comentario": " todo genial "}, CONFIG)
        cur = await conn.execute("select nota, comentario from reservas where id = %s", (rid,))
        assert await cur.fetchone() == {"nota": 5, "comentario": "todo genial"}

    en_bd(prueba)
