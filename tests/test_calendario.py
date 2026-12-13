"""Lo que se manda a Google Calendar, sin llamar a Google."""

from dataclasses import replace
from datetime import datetime

from citas.dominio.horario import TZ
from citas.dominio.mesas import Reserva
from citas.integraciones.calendario import evento


def test_evento_de_una_reserva():
    r = Reserva(7, 123, "Ana", 4, datetime(2026, 12, 19, 21, 0, tzinfo=TZ), datetime(2026, 12, 19, 22, 30, tzinfo=TZ),
                (5, 6), "terraza", "trona")
    e = evento(r)
    assert e["summary"] == "Ana · 4 pers. · mesa 5+6"
    assert e["startTime"] == "2026-12-19T21:00:00" and e["endTime"] == "2026-12-19T22:30:00"  # hora local, sin desfase
    assert "Reserva #7" in e["description"] and "Telegram" in e["description"] and "trona" in e["description"]


def test_evento_web_da_el_email():
    r = Reserva(8, None, "Luis", 2, datetime(2026, 12, 19, 14, 0, tzinfo=TZ), datetime(2026, 12, 19, 15, 30, tzinfo=TZ),
                (1,), "interior", "", email="luis@example.com")
    assert "web (luis@example.com)" in evento(r)["description"]


def test_reintenta_dos_veces_y_luego_lo_deja_en_el_log(monkeypatch, caplog):
    import asyncio

    from citas.integraciones import calendario

    monkeypatch.setattr(calendario, "ESPERAS", (0, 0))
    intentos = []

    def google(fallos):
        async def llamada():
            intentos.append(1)
            if len(intentos) <= fallos:
                raise ConnectionError("Google caído")
            return "evento123"

        return llamada

    assert asyncio.run(calendario._con_reintentos("crear", google(fallos=2))) == "evento123"  # 3.º intento
    intentos.clear()
    assert asyncio.run(calendario._con_reintentos("crear", google(fallos=3))) is None  # 1 + 2 reintentos
    assert len(intentos) == 3 and "no se ha podido crear" in caplog.text


def test_evento_con_descuento_para_el_camarero():
    r = Reserva(9, 123, "Ana", 2, datetime(2026, 12, 19, 21, 0, tzinfo=TZ), datetime(2026, 12, 19, 22, 30, tzinfo=TZ),
                (1,), "interior", "", descuento=20)
    assert "DESCUENTO FIDELIDAD: 20 %" in evento(r)["description"]
    assert "DESCUENTO" not in evento(replace(r, descuento=0))["description"]
