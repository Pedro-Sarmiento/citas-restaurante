"""Tests de citas.dominio.horario. Ejecutar: uv run pytest"""

from datetime import date, datetime, time, timedelta

from citas.dominio.horario import TZ, Cambio, Dia, cabe, horario_del_dia, inicios

LUNES, MARTES, MIERCOLES = date(2027, 2, 1), date(2027, 2, 2), date(2027, 2, 3)
ANTES = datetime(2027, 1, 1, tzinfo=TZ)  # "ahora" muy anterior: no descarta nada por pasado


def h(fecha: date, hhmm: str) -> datetime:
    return datetime.combine(fecha, time.fromisoformat(hhmm), TZ)


def horas(ts: list[datetime]) -> list[str]:
    return [t.strftime("%H:%M") for t in ts]


def test_horario_por_defecto():
    assert inicios(LUNES, horario_del_dia(LUNES, None, None), ANTES) == []  # lunes cerrado
    martes = horas(inicios(MARTES, horario_del_dia(MARTES, None, None), ANTES))
    assert martes[0] == "08:00" and "15:30" in martes and "16:00" not in martes  # 15:30 + 1h30 = 17:00
    assert martes[-1] == "22:30"  # cierra a las 00:00: la última reserva empieza a las 22:30


def test_plantilla_del_mes_sustituye_al_defecto():
    abierto = Dia(turnos=((time(13), time(16)),), duracion=timedelta(minutes=90))
    febrero = {d: abierto for d in (1, 3, 4, 5, 6)}  # cerrado lunes (0) y miércoles (2)
    assert inicios(MIERCOLES, horario_del_dia(MIERCOLES, febrero, None), ANTES) == []
    assert horas(inicios(MARTES, horario_del_dia(MARTES, febrero, None), ANTES)) == [
        "13:00", "13:15", "13:30", "13:45", "14:00", "14:15", "14:30",  # 14:30 + 1h30 = 16:00, el cierre
    ]


def test_cambio_de_un_dia():
    dos_horas = horario_del_dia(MARTES, None, Cambio(duracion=timedelta(hours=2)))
    assert dos_horas.turnos == horario_del_dia(MARTES, None, None).turnos  # los turnos no cambian
    assert horas(inicios(MARTES, dos_horas, ANTES))[-1] == "22:00"
    assert inicios(MARTES, horario_del_dia(MARTES, None, Cambio(turnos=())), ANTES) == []  # cerrar ese día


def test_no_ofrece_horas_pasadas():
    ahora = h(MARTES, "21:10")
    assert horas(inicios(MARTES, horario_del_dia(MARTES, None, None), ahora)) == [
        "21:15", "21:30", "21:45", "22:00", "22:15", "22:30",
    ]



def test_cabe():
    dia = Dia(turnos=((time(13), time(16)), (time(20), time(0))), duracion=timedelta(minutes=90))
    assert cabe(MARTES, dia, h(MARTES, "14:00"), h(MARTES, "15:30"))
    assert cabe(MARTES, dia, h(MARTES, "22:30"), h(MARTES, "00:00") + timedelta(days=1))  # hasta medianoche
    assert not cabe(MARTES, dia, h(MARTES, "15:00"), h(MARTES, "16:30"))  # se pasa del cierre
    assert not cabe(MARTES, dia, h(MARTES, "17:00"), h(MARTES, "18:30"))  # entre turnos
    assert not cabe(MARTES, Dia(turnos=(), duracion=timedelta(minutes=90)), h(MARTES, "14:00"), h(MARTES, "15:30"))
