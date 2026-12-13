"""Herramientas del agente del jefe contra Postgres, llamadas directamente: sin LLM ni grafo."""

from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace

from citas.agentes import herramientas_jefe
from citas.datos import tickets
from citas.dominio.asistencia import Historial
from tests.test_datos_tickets import DIA, YO, reserva


def marcar(conn, monkeypatch, respuesta: str):
    """marcar_asistencia con la confirmación (interrupt) contestada de antemano."""
    monkeypatch.setattr(herramientas_jefe, "interrupt", lambda pregunta: respuesta)

    @asynccontextmanager
    async def connection():
        yield conn

    todas = herramientas_jefe.crear_herramientas_jefe(SimpleNamespace(connection=connection), None)
    return next(t for t in todas if t.name == "marcar_asistencia")


def test_marcar_que_no_vino(en_bd, monkeypatch):
    async def prueba(conn):
        rid = await reserva(conn, DIA)
        salida = await marcar(conn, monkeypatch, "sí").ainvoke({"reserva_id": rid, "vino": False})
        assert "no se presentó" in salida
        assert await tickets.historial(conn, chat_id=YO) == Historial(vino=0, descontadas=0, no_shows=1)

    en_bd(prueba)


def test_sin_confirmar_no_se_apunta(en_bd, monkeypatch):
    async def prueba(conn):
        rid = await reserva(conn, DIA)
        salida = await marcar(conn, monkeypatch, "espera, no").ainvoke({"reserva_id": rid, "vino": False})
        assert "No se ha apuntado" in salida
        cur = await conn.execute("select asistio from reservas where id = %s", (rid,))
        assert (await cur.fetchone())["asistio"] is None

    en_bd(prueba)


def test_no_se_marca_una_futura_ni_una_que_no_existe(en_bd, monkeypatch):
    async def prueba(conn):
        futura = await reserva(conn, date(2030, 2, 5))
        herramienta = marcar(conn, monkeypatch, "sí")
        assert "aún no ha empezado" in await herramienta.ainvoke({"reserva_id": futura, "vino": False})
        assert "No existe" in await herramienta.ainvoke({"reserva_id": 999999999, "vino": False})

    en_bd(prueba)
