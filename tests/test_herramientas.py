"""Tests de las funciones puras de citas.agentes.herramientas."""

from datetime import datetime

from citas.agentes.herramientas import SI_AL_CANCELAR, SI_AL_RESERVAR, es_si, resumir
from citas.dominio.horario import TZ


def test_es_si():
    for si in (
        "sí", "Si", "vale", "Sí, perfecto", "ok!", "confirmo", "¡Síííí!", "vaaale", "dale", "de acuerdo",
        "Por supuesto", "me parece bien", "correcto", "Correctooo", "👍", "✅ gracias", "sip", "venga, reserva",
    ):
        assert es_si(si), si
    for no in (
        "no", "", "mejor a las 22", "sí, pero cámbialo a las 22:00 por favor", "espera", "no gracias",
        "👎", "¿a qué hora era?", "mejor no",
    ):
        assert not es_si(no), no


def test_el_si_depende_de_la_pregunta():
    assert not es_si("cancela", SI_AL_RESERVAR)  # ante "¿confirmo la reserva?", "cancela" es que no
    assert es_si("cancélala", SI_AL_CANCELAR)
    assert not es_si("resérvala", SI_AL_CANCELAR)
    assert es_si("resérvala", SI_AL_RESERVAR)


def test_resumir():
    def h(hhmm):
        return datetime(2030, 2, 5, int(hhmm[:2]), int(hhmm[3:]), tzinfo=TZ)

    horas = [h("20:00"), h("20:15"), h("20:30"), h("22:00"), h("22:30"), h("22:45")]
    assert resumir(horas) == "de 20:00 a 20:30, a las 22:00, de 22:30 a 22:45"
    assert resumir([]) == ""
