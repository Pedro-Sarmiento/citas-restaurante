"""Tests de citas.datos.reservas contra el Postgres de docker compose (fixture en_bd en conftest.py)."""

from datetime import date, datetime, time, timedelta

import pytest

from citas.datos import reservas
from citas.datos.reservas import MesaOcupada
from citas.dominio.horario import TZ
from citas.dominio.mesas import Opcion

DIA = date(2030, 2, 5)  # en el futuro, para que cuente como reserva pendiente
DUR = timedelta(minutes=90)
JUNTAS = Opcion((1, 2), 4, "interior")
MESA_1 = Opcion((1,), 2, "interior")


def h(hhmm: str) -> datetime:
    return datetime.combine(DIA, time.fromisoformat(hhmm), TZ)


def test_opciones_incluye_mesas_sueltas_y_combinaciones(en_bd):
    async def prueba(conn):
        ops = await reservas.opciones(conn)
        assert Opcion((12,), 2, "terraza") in ops
        assert JUNTAS in ops
        assert len(ops) == 15 + 6  # 15 mesas + 6 combinaciones del schema.sql

    en_bd(prueba)


def test_crear_ocupa_todas_las_mesas_de_la_combinacion(en_bd):
    async def prueba(conn):
        await reservas.crear(conn, 111, "Ana", 4, JUNTAS, h("21:00"), DUR)
        ocupadas = await reservas.ocupadas(conn, h("00:00"), h("23:59"))
        assert ocupadas == {1: [(h("21:00"), h("22:30"))], 2: [(h("21:00"), h("22:30"))]}

    en_bd(prueba)


def test_mesa_ocupada_no_deja_nada_a_medias(en_bd):
    async def prueba(conn):
        await reservas.crear(conn, 111, "Ana", 4, JUNTAS, h("21:00"), DUR)
        with pytest.raises(MesaOcupada):
            await reservas.crear(conn, 222, "Luis", 2, MESA_1, h("22:00"), DUR)
        assert [r.nombre for r in await reservas.de_cliente(conn, 222)] == []  # ni reserva sin mesa
        await reservas.crear(conn, 222, "Luis", 2, MESA_1, h("22:30"), DUR)  # justo cuando acaba Ana: sí

    en_bd(prueba)


def test_de_cliente_y_cancelar(en_bd):
    async def prueba(conn):
        rid = await reservas.crear(conn, 111, "Ana", 4, JUNTAS, h("21:00"), DUR, notas="trona")
        [r] = await reservas.de_cliente(conn, 111)
        assert (r.id, r.inicio, r.fin, r.mesas, r.zona, r.notas) == (
            rid, h("21:00"), h("22:30"), (1, 2), "interior", "trona",
        )
        assert [x.id for x in await reservas.entre(conn, h("00:00"), h("23:59"))] == [rid]  # el jefe la ve
        assert await reservas.entre(conn, h("22:00"), h("23:59")) == []  # empieza antes de ese rango

        assert await reservas.cancelar(conn, rid, chat_id=222) == (False, None)  # no es suya
        assert await reservas.cancelar(conn, rid, chat_id=111) == (True, None)
        assert await reservas.de_cliente(conn, 111) == []
        assert await reservas.ocupadas(conn, h("00:00"), h("23:59")) == {}  # las mesas quedan libres

    en_bd(prueba)


def test_mover_y_borrar(en_bd):
    async def prueba(conn):
        rid = await reservas.crear(conn, 111, "Ana", 2, MESA_1, h("21:00"), DUR)
        otra = await reservas.crear(conn, 222, "Luis", 4, JUNTAS, h("13:00"), DUR)

        with pytest.raises(MesaOcupada):  # la 1 está ocupada por Luis a las 13:00
            await reservas.mover(conn, rid, MESA_1, h("13:30"), DUR)
        [r] = await reservas.de_cliente(conn, 111)
        assert (r.inicio, r.mesas) == (h("21:00"), (1,))  # el intento fallido no ha tocado nada

        await reservas.mover(conn, rid, JUNTAS, h("20:00"), timedelta(hours=2), comensales=4)
        [r] = await reservas.de_cliente(conn, 111)
        assert (r.inicio, r.fin, r.mesas, r.comensales) == (h("20:00"), h("22:00"), (1, 2), 4)

        assert await reservas.borrar(conn, otra) is None  # sin evento de Calendar todavía
        assert await reservas.de_cliente(conn, 222) == []

    en_bd(prueba)


def test_por_recordar(en_bd):
    async def prueba(conn):
        # now() es la hora de inicio de la transacción del test, la misma en todas las consultas.
        ahora = (await (await conn.execute("select now() as t")).fetchone())["t"].astimezone(TZ)
        terraza = Opcion((12,), 2, "terraza")
        lejos = await reservas.crear(conn, 111, "Ana", 2, MESA_1, ahora + timedelta(hours=30), DUR)
        await reservas.crear(conn, 222, "Luis", 2, terraza, ahora + timedelta(hours=2), DUR)  # nace recordada
        await reservas.crear(conn, None, "Web", 2, terraza, ahora + timedelta(hours=30), DUR, email="a@b.es")

        def ids(lista):
            return [r.id for r in lista]

        assert ids(await reservas.por_recordar(conn)) == []  # la de 30 h aún no toca
        [r] = await reservas.por_recordar(conn, antes=timedelta(hours=48))  # ni Luis (<24 h) ni la web
        assert r.id == lejos

        await reservas.marcar_recordada(conn, r)
        assert ids(await reservas.por_recordar(conn, antes=timedelta(hours=48))) == []

        # Moverla a otro día la deja otra vez por recordar; moverla a dentro de 24 h, no.
        await reservas.mover(conn, lejos, MESA_1, ahora + timedelta(hours=40), DUR)
        assert ids(await reservas.por_recordar(conn, antes=timedelta(hours=48))) == [lejos]
        await reservas.mover(conn, lejos, MESA_1, ahora + timedelta(hours=5), DUR)
        assert ids(await reservas.por_recordar(conn, antes=timedelta(hours=48))) == []

    en_bd(prueba)


def test_marcar_recordada_no_marca_si_se_ha_movido(en_bd):
    async def prueba(conn):
        ahora = (await (await conn.execute("select now() as t")).fetchone())["t"].astimezone(TZ)
        rid = await reservas.crear(conn, 111, "Ana", 2, MESA_1, ahora + timedelta(hours=30), DUR)
        [vieja] = await reservas.por_recordar(conn, antes=timedelta(hours=48))
        await reservas.mover(conn, rid, MESA_1, ahora + timedelta(hours=40), DUR)  # se mueve mientras se envía
        await reservas.marcar_recordada(conn, vieja)
        assert [r.id for r in await reservas.por_recordar(conn, antes=timedelta(hours=48))] == [rid]

    en_bd(prueba)
