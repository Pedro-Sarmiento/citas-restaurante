"""Tests de citas.datos.horario contra el Postgres de docker compose.

Todo va en una transacción que se deshace al final: no deja datos.
Si Postgres no está levantado, se saltan (`docker compose up -d`).
"""

import asyncio
from datetime import date, time, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from citas.config import DATABASE_URL
from citas.datos.horario import horario

MARTES, MIERCOLES = date(2027, 2, 2), date(2027, 2, 3)


async def _comprobar():
    try:
        conn = await psycopg.AsyncConnection.connect(DATABASE_URL, row_factory=dict_row)
    except psycopg.OperationalError:
        pytest.skip("Postgres no está levantado")

    async with conn:
        assert (await horario(conn, MARTES)).turnos[1] == (time(20), time(0))  # sin datos: defecto

        comida = Jsonb([["13:00", "16:00"]])
        for d in (1, 3, 4, 5, 6):  # febrero: cerrado lunes y miércoles
            await conn.execute("insert into plantillas values ('2027-02-01', %s, %s, 90)", (d, comida))
        assert (await horario(conn, MIERCOLES)).turnos == ()
        assert (await horario(conn, MARTES)).turnos == ((time(13), time(16)),)

        await conn.execute("insert into cambios (fecha, duracion_min) values (%s, 120)", (MARTES,))
        dia = await horario(conn, MARTES)
        assert dia.duracion == timedelta(hours=2) and dia.turnos == ((time(13), time(16)),)

        await conn.rollback()


def test_horario_desde_bd():
    asyncio.run(_comprobar())
