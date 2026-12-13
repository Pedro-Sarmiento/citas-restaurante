"""Tests de citas.dominio.recolocar. Ejecutar: uv run pytest"""

from datetime import date, datetime, time, timedelta

from citas.dominio.horario import TZ, Dia
from citas.dominio.mesas import Opcion, Reserva
from citas.dominio.recolocar import recolocar

MARTES = date(2030, 2, 5)
DUR = timedelta(minutes=90)
ANTES = datetime(2030, 1, 1, tzinfo=TZ)
NOCHE = Dia(((time(20), time(0)),), DUR)
SOLO_COMIDA = Dia(((time(13), time(16)),), DUR)
CERRADO = Dia((), DUR)


def h(dia: date, hhmm: str) -> datetime:
    return datetime.combine(dia, time.fromisoformat(hhmm), TZ)


def reserva(id: int, hhmm: str, comensales: int = 2, zona="interior", mesas=(1,), dia: date = MARTES) -> Reserva:
    return Reserva(id, 100 + id, f"cliente{id}", comensales, h(dia, hhmm), h(dia, hhmm) + DUR, mesas, zona, "")


def semana(martes: Dia, resto: Dia = NOCHE) -> dict[date, Dia]:
    return {MARTES + timedelta(days=i): (martes if i == 0 else resto) for i in range(8)}


def donde(mov) -> tuple:
    return None if mov.inicio is None else (mov.inicio.strftime("%a %H:%M"), mov.opcion.mesas)


def test_mismo_dia_a_la_hora_mas_cercana():
    # El martes se cierra por la noche y se abre a mediodía: la de las 21:00 va a lo más cercano, 14:30.
    r = reserva(1, "21:00")
    [mov] = recolocar([r], semana(SOLO_COMIDA), [Opcion((1,), 2, "interior")], {1: [(r.inicio, r.fin)]}, ANTES)
    assert donde(mov) == ("Tue 14:30", (1,))


def test_si_ese_dia_cierra_pasa_al_dia_siguiente_a_la_misma_hora():
    r = reserva(1, "21:00")
    [mov] = recolocar([r], semana(CERRADO), [Opcion((1,), 2, "interior")], {1: [(r.inicio, r.fin)]}, ANTES)
    assert donde(mov) == ("Wed 21:00", (1,))


def test_prefiere_su_zona_a_la_misma_hora():
    r = reserva(1, "21:00", zona="terraza", mesas=(12,))
    opciones = [Opcion((1,), 2, "interior"), Opcion((12,), 2, "terraza")]
    [mov] = recolocar([r], semana(CERRADO), opciones, {}, ANTES)
    assert donde(mov) == ("Wed 21:00", (12,))


def test_dos_afectadas_no_acaban_en_la_misma_mesa():
    a, b = reserva(1, "21:00"), reserva(2, "21:00", mesas=(2,))
    opciones = [Opcion((1,), 2, "interior")]  # el miércoles solo queda una mesa
    movs = recolocar([b, a], semana(CERRADO), opciones, {}, ANTES)
    por_id = {m.reserva.id: donde(m) for m in movs}
    assert por_id[1] == ("Wed 21:00", (1,))  # la más antigua elige primero
    assert por_id[2] == ("Wed 22:30", (1,))  # la siguiente, a la hora libre más cercana


def test_sin_sitio_en_una_semana_se_cancela():
    r = reserva(1, "21:00")
    todo_cerrado = {MARTES + timedelta(days=i): CERRADO for i in range(8)}
    [mov] = recolocar([r], todo_cerrado, [Opcion((1,), 2, "interior")], {}, ANTES)
    assert mov.inicio is None and mov.opcion is None


def test_no_recoloca_en_el_pasado():
    r = reserva(1, "21:00")
    ahora = h(MARTES, "15:00")  # el martes a mediodía ya ha pasado
    [mov] = recolocar([r], semana(SOLO_COMIDA), [Opcion((1,), 2, "interior")], {}, ahora)
    assert donde(mov) == ("Wed 21:00", (1,))
