"""Tests de citas.datos.tickets y del feedback de citas.datos.reservas contra el Postgres de docker compose."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import psycopg
import pytest

from citas.datos import reservas, tickets
from citas.dominio.asistencia import Historial
from citas.dominio.horario import TZ
from citas.dominio.mesas import Opcion

DIA = date(2025, 1, 14)  # en el pasado: las reservas ya han terminado y pueden ser no-shows
DUR = timedelta(minutes=90)
YO, OTRO = 900001, 900002  # chat_id de prueba


def h(dia: date, hhmm: str) -> datetime:
    return datetime.combine(dia, time.fromisoformat(hhmm), TZ)


async def reserva(conn, dia, hhmm="21:00", mesa=5, chat_id=YO, email=None, ticket=False, descuento=0) -> int:
    """Una reserva de 90 min; con ticket=True, la caja la cobra 10 min después de acabar."""
    rid = await reservas.crear(
        conn, chat_id, "Ana", 2, Opcion((mesa,), 4, "interior"), h(dia, hhmm), DUR, email=email, descuento=descuento
    )
    if ticket:
        await tickets.guardar(conn, f"test-{rid}", mesa, h(dia, hhmm) + DUR + timedelta(minutes=10), Decimal("40"))
    return rid


async def sin_reservar(conn, dia, hhmm="14:00") -> None:
    """Un ticket de alguien que vino sin reservar: basta para saber que la caja funcionaba ese día."""
    await tickets.guardar(conn, f"test-walkin-{dia}-{hhmm}", 3, h(dia, hhmm), Decimal("12.5"))


def test_ticket_se_asocia_a_la_reserva_de_esa_mesa(en_bd):
    async def prueba(conn):
        rid = await reserva(conn, DIA)  # mesa 5, 21:00–22:30
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:40"), Decimal("48.5")) == (rid, True)
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:40"), Decimal("48.5")) == (rid, False)  # reenviado
        assert await tickets.guardar(conn, "B", 5, h(DIA, "23:45"), Decimal("9")) == (None, True)  # ya tiene ticket
        assert await tickets.guardar(conn, "C", 5, h(DIA, "20:59"), Decimal("9")) == (None, True)  # aún no había llegado
        assert await tickets.guardar(conn, "D", 6, h(DIA, "22:00"), Decimal("9")) == (None, True)  # otra mesa
        cur = await conn.execute("select count(*) as n from tickets where id in ('A', 'B', 'C', 'D')")
        assert (await cur.fetchone())["n"] == 4  # sin reserva también se guardan, y "A" una sola vez

        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            await tickets.guardar(conn, "E", 99, h(DIA, "22:00"), Decimal("9"))
        assert await tickets.guardar(conn, "F", 6, h(DIA, "22:00"), Decimal("9")) == (None, True)  # la conexión sigue viva

    en_bd(prueba)


def test_ticket_entre_dos_reservas_va_a_la_que_acaba(en_bd):
    async def prueba(conn):
        primera = await reserva(conn, DIA, "20:30", chat_id=YO)  # acaba a las 22:00
        await reserva(conn, DIA, "22:00", chat_id=OTRO)  # se acaba de sentar
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:10"), Decimal("60")) == (primera, True)

    en_bd(prueba)


def test_el_segundo_de_la_mesa_se_lleva_el_suyo(en_bd):
    async def prueba(conn):
        primera = await reserva(conn, DIA, "20:30", chat_id=YO)
        segunda = await reserva(conn, DIA, "22:00", chat_id=OTRO)  # 22:00–23:30
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:10"), Decimal("60")) == (primera, True)
        assert await tickets.guardar(conn, "B", 5, h(DIA, "23:40"), Decimal("50")) == (segunda, True)

    en_bd(prueba)


def test_sobremesa_larga_sigue_siendo_suya(en_bd):
    async def prueba(conn):
        rid = await reserva(conn, DIA, "21:00")  # acaba a las 22:30
        siguiente = DIA + timedelta(days=1)
        assert await tickets.guardar(conn, "A", 5, h(siguiente, "00:30"), Decimal("70")) == (rid, True)  # mismo día de servicio
        await reserva(conn, DIA, "21:00", mesa=6)
        assert await tickets.guardar(conn, "B", 6, h(siguiente, "21:00"), Decimal("9")) == (None, True)  # otro día: no

    en_bd(prueba)


def test_cuenta_separada_no_cae_en_un_no_show_anterior(en_bd):
    async def prueba(conn):
        await reserva(conn, DIA, "18:00", chat_id=OTRO)  # no vino
        rid = await reserva(conn, DIA, "20:30")
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:10"), Decimal("30")) == (rid, True)
        # El segundo ticket de la misma cena: la de las 18:00 terminó antes de que se cobrara "A", así que no es suya.
        assert await tickets.guardar(conn, "B", 5, h(DIA, "22:12"), Decimal("30")) == (None, True)

    en_bd(prueba)


def test_si_el_jefe_dijo_que_no_vino_no_se_lleva_ticket(en_bd):
    async def prueba(conn):
        rid = await reserva(conn, DIA)
        await reservas.marcar_asistencia(conn, rid, False)
        assert await tickets.guardar(conn, "A", 5, h(DIA, "22:40"), Decimal("12")) == (None, True)

    en_bd(prueba)


def test_ticket_de_mesas_juntas(en_bd):
    async def prueba(conn):
        rid = await reservas.crear(conn, YO, "Ana", 4, Opcion((1, 2), 4, "interior"), h(DIA, "21:00"), DUR)
        assert await tickets.guardar(conn, "A", 2, h(DIA, "22:35"), Decimal("80")) == (rid, True)

    en_bd(prueba)


def test_historial_y_no_shows(en_bd):
    antes, despues = DIA - timedelta(days=1), DIA + timedelta(days=1)

    async def prueba(conn):
        await reserva(conn, antes, "13:00", mesa=6)  # sin ticket, pero antes del primer ticket: no cuenta
        await sin_reservar(conn, antes, "23:00")  # el primer ticket de la historia: aquí se instaló la caja
        await reserva(conn, DIA, ticket=True)  # vino
        await reserva(conn, DIA, "13:00", mesa=6)  # no vino, y ese día la caja funcionaba: no-show
        await reserva(conn, despues)  # sin ticket, pero ese día no hubo ninguno (caja apagada): no cuenta
        await reserva(conn, date(2030, 2, 5), descuento=20)  # futura, ya con su descuento
        await reserva(conn, DIA, "13:00", mesa=7, chat_id=OTRO)  # de otro cliente

        assert await tickets.historial(conn, chat_id=YO) == Historial(vino=1, descontadas=1, no_shows=1)
        assert await tickets.historial(conn, chat_id=OTRO) == Historial(0, 0, 1)

        await reserva(conn, DIA, "13:00", mesa=8, chat_id=None, email="Eva@Ejemplo.es")
        assert await tickets.historial(conn, email="eva@ejemplo.es") == Historial(0, 0, 1)  # sin distinguir mayúsculas

    en_bd(prueba)


def test_feedback_se_pide_una_vez_y_se_guarda_una_vez(en_bd):
    async def prueba(conn):
        mia = await reserva(conn, DIA)
        web = await reserva(conn, DIA, mesa=6, chat_id=None, email="eva@ejemplo.es")
        vieja = await reserva(conn, DIA, mesa=7)
        for rid, cerrado in ((mia, "now()"), (web, "now()"), (vieja, "now() - interval '2 days'")):
            await conn.execute(
                f"insert into tickets (id, mesa_id, cerrado, total, reserva_id) values (%s, 1, {cerrado}, 30, %s)",
                (f"test-{rid}", rid),
            )

        pendientes = [r.id for r in await reservas.por_valorar(conn) if r.id in (mia, web, vieja)]
        assert pendientes == [mia]  # la web no (no hay correo) y la de hace dos días tampoco
        assert await reservas.valorar(conn, YO, 4, "rico") is None  # aún no se le ha preguntado

        await reservas.marcar_feedback_pedido(conn, mia)
        assert mia not in [r.id for r in await reservas.por_valorar(conn)]
        assert await reservas.valorar(conn, OTRO, 1, "") is None  # no es suya
        assert await reservas.valorar(conn, YO, 4, "rico") == mia
        assert await reservas.valorar(conn, YO, 1, "cambio de opinión") is None  # no se pisa
        cur = await conn.execute("select nota, comentario from reservas where id = %s", (mia,))
        assert await cur.fetchone() == {"nota": 4, "comentario": "rico"}

    en_bd(prueba)


def test_lo_que_dice_el_jefe_manda(en_bd):
    async def prueba(conn):
        sin_caja = await reserva(conn, DIA)  # ningún ticket en la historia: por sí sola no contaría
        await reservas.marcar_asistencia(conn, sin_caja, False)
        assert await tickets.historial(conn, chat_id=YO) == Historial(vino=0, descontadas=0, no_shows=1)

        await sin_reservar(conn, DIA, "23:00")  # ya hay caja
        perdonada = await reserva(conn, DIA, "13:00", mesa=6)  # sin ticket: sería no-show...
        await reservas.marcar_asistencia(conn, perdonada, True)  # ...pero el jefe dice que vino
        assert await tickets.historial(conn, chat_id=YO) == Historial(vino=1, descontadas=0, no_shows=1)

    en_bd(prueba)


def test_hoy_no_es_no_show_hasta_que_acaba_el_dia(en_bd):
    async def prueba(conn):
        ahora = datetime.now(TZ)
        await tickets.guardar(conn, "test-hoy", 3, ahora - timedelta(minutes=5), Decimal("10"))  # la caja funciona hoy
        await reservas.crear(
            conn, YO, "Ana", 2, Opcion((5,), 4, "interior"), ahora - timedelta(seconds=61), timedelta(seconds=30)
        )  # ya terminó, sin ticket: puede ser una sobremesa que aún no ha pagado
        assert (await tickets.historial(conn, chat_id=YO)).no_shows == 0

    en_bd(prueba)
