"""Tests de citas.dominio.mesas. Ejecutar: uv run pytest"""

from datetime import date, datetime, time, timedelta

from citas.dominio.horario import TZ, Dia
from citas.dominio.mesas import Opcion, huecos, mesas_para
from citas.dominio.mesas import elegibles as mesas_elegibles

MARTES = date(2027, 2, 2)
ANTES = datetime(2027, 1, 1, tzinfo=TZ)
DUR = timedelta(minutes=90)

# Un salón pequeño: mesas sueltas y combinaciones permitidas.
OPCIONES = [
    Opcion((1,), 2, "interior"),
    Opcion((2,), 2, "interior"),
    Opcion((5,), 4, "interior"),
    Opcion((9,), 6, "interior"),
    Opcion((12,), 2, "terraza"),
    Opcion((13,), 2, "terraza"),
    Opcion((14,), 4, "terraza"),
    Opcion((1, 2), 4, "interior"),
    Opcion((12, 13), 4, "terraza"),
]


def h(hhmm: str) -> datetime:
    return datetime.combine(MARTES, time.fromisoformat(hhmm), TZ)


def mesas(comensales: int, ocupadas: dict | None = None, zona=None, hora: str = "21:00"):
    o = mesas_para(h(hora), comensales, DUR, OPCIONES, ocupadas or {}, zona)
    return o and o.mesas


def ocupada(desde: str, hasta: str) -> list:
    return [(h(desde), h(hasta))]


def test_la_mesa_que_deja_menos_sitio_vacio():
    assert mesas(2) == (1,)
    assert mesas(3) == (5,)  # una de 4, no la de 6


def test_una_mesa_suelta_antes_que_juntar_dos():
    assert mesas(4) == (5,)


def test_junta_mesas_cuando_no_hay_una_suelta():
    llenas = {5: ocupada("20:30", "22:00"), 14: ocupada("20:30", "22:00")}
    assert mesas(4, llenas) == (1, 2)


def test_una_combinacion_exige_todas_sus_mesas_libres():
    llenas = {5: ocupada("20:30", "22:00"), 14: ocupada("20:30", "22:00"), 1: ocupada("21:00", "22:30")}
    assert mesas(4, llenas) == (12, 13)  # la (1, 2) tiene la 1 ocupada
    llenas[12] = ocupada("21:00", "22:30")
    assert mesas(4, llenas) == (9,)  # sin combinaciones libres de 4: la de 6


def test_respeta_la_zona():
    assert mesas(2, zona="terraza") == (12,)
    assert mesas(4, {14: ocupada("21:00", "22:30")}, zona="terraza") == (12, 13)
    assert mesas(5, zona="terraza") is None  # en la terraza no caben 5


def test_una_reserva_que_acaba_deja_la_mesa_libre():
    assert mesas(2, {1: ocupada("19:30", "21:00")}) == (1,)  # [19:30, 21:00) acaba justo a las 21:00
    assert mesas(2, {1: ocupada("19:30", "21:15")}) == (2,)


def test_no_cabe_en_ninguna():
    assert mesas(7) is None


def test_huecos():
    dia = Dia(turnos=((time(20), time(22)),), duracion=DUR)
    solo_terraza_de_4 = [Opcion((14,), 4, "terraza")]
    assert [t.strftime("%H:%M") for t in huecos(MARTES, 4, dia, solo_terraza_de_4, {}, ANTES)] == [
        "20:00", "20:15", "20:30",
    ]
    assert huecos(MARTES, 4, dia, solo_terraza_de_4, {}, ANTES, zona="interior") == []
    assert huecos(MARTES, 4, dia, solo_terraza_de_4, {14: ocupada("20:00", "21:30")}, ANTES) == []


def elegibles(comensales: int, ocupadas: dict | None = None, zona=None):
    return [o.mesas for o in mesas_elegibles(h("21:00"), comensales, DUR, OPCIONES, ocupadas or {}, zona)]


def test_elegibles_justo_y_el_tamano_siguiente_nunca_mas():
    # 2 personas: mesas de 2 y de 4 (sueltas o juntas), no la de 6.
    assert elegibles(2) == [(1,), (2,), (12,), (13,), (5,), (14,), (1, 2), (12, 13)]


def test_elegibles_empieza_por_lo_que_elegiria_el_bot():
    for n in range(1, 7):
        for zona in (None, "interior", "terraza"):
            primera = elegibles(n, zona=zona)[:1]
            assert primera == ([mesas(n, zona=zona)] if mesas(n, zona=zona) else [])


def test_elegibles_si_lo_pequeno_esta_ocupado_sube_de_tamano():
    todo = ocupada("20:00", "23:00")
    llenas = {m: todo for m in (1, 2, 12, 13)}
    assert elegibles(2, llenas) == [(5,), (14,), (9,)]
