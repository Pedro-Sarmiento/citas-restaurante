"""Utilidades compartidas por los tests. pytest carga este fichero solo."""

import asyncio
import os

import psycopg
import pytest
from psycopg.rows import dict_row

from citas import config
from citas.config import DATABASE_URL


@pytest.fixture(autouse=True)
def sin_calendar(monkeypatch):
    """Los tests no escriben en el Google Calendar de verdad aunque el .env tenga CALENDAR_ID."""
    monkeypatch.setattr(config, "CALENDAR_ID", "")


@pytest.fixture
def en_bd():
    """Ejecuta una prueba async con conexión a Postgres, dentro de una transacción que se deshace al final.

    Si Postgres no está levantado, el test se salta (`docker compose up -d`).
    Uso: def test_x(en_bd): en_bd(prueba)   donde   async def prueba(conn): ...
    """

    def ejecutar(prueba):
        async def run():
            try:
                conn = await psycopg.AsyncConnection.connect(DATABASE_URL, row_factory=dict_row)
            except psycopg.OperationalError:
                if os.getenv("CI"):  # en CI no vale saltarse los tests de BD: que falle
                    raise
                pytest.skip("Postgres no está levantado")
            # Transacción exterior que siempre se deshace. Las transaction() del código pasan a ser savepoints
            # dentro de ella; sin esto, la primera haría commit de verdad y dejaría datos en la BD.
            async with conn, conn.transaction(force_rollback=True):
                await prueba(conn)

        asyncio.run(run())

    return ejecutar
