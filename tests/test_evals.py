"""Las evals con un LLM falso: comprueba que el runner y las comprobaciones funcionan, sin llamar a Anthropic."""

import asyncio

from langchain_core.messages import AIMessage

from citas.agentes import grafo
from evals import correr
from evals.casos import CASOS, Caso
from tests.test_grafo import LLMFalso

CASO = next(c for c in CASOS if c.nombre == "reserva_completa")


def _con_llm(monkeypatch, *mensajes):
    monkeypatch.setattr(grafo, "ChatAnthropic", lambda **_: LLMFalso(responses=list(mensajes)))
    monkeypatch.setattr(grafo, "_fechas", grafo._fechas)  # correr() lo cambia; así se restaura al acabar


def _llamada(herramienta, **args):
    return AIMessage("", tool_calls=[{"name": herramienta, "args": args, "id": herramienta}])


def test_caso_que_pasa(monkeypatch):
    _con_llm(
        monkeypatch,
        _llamada("buscar_huecos", fecha="2027-03-13", comensales=4, zona="terraza"),
        _llamada("reservar", fecha_hora="2027-03-13T21:00", comensales=4, nombre="Ana", zona="terraza"),
        AIMessage("Listo, mesa el sábado a las 21:00 en terraza."),
    )
    [pasada] = asyncio.run(correr.correr([CASO], veces=1))["reserva_completa"]
    assert pasada["fallos"] == []
    assert [ll["herramienta"] for ll in pasada["llamadas"]] == ["buscar_huecos", "reservar"]


def test_caso_que_falla(monkeypatch):
    _con_llm(
        monkeypatch,
        _llamada("reservar", fecha_hora="2027-03-13T21:00", comensales=4, nombre="Ana"),  # sin zona
        AIMessage("Hecho. Si quieres, también hay sitio a las 23:45."),  # hora inventada
    )
    [pasada] = asyncio.run(correr.correr([CASO], veces=1))["reserva_completa"]
    assert len(pasada["fallos"]) == 2
    assert "esperaba reservar" in pasada["fallos"][0]
    assert "23:45" in pasada["fallos"][1]


def test_horas_inventadas():
    fuentes = ["mesa a las 21", "Horas libres (cada 15 min): de 20:00 a 22:30."]
    assert correr.horas_inventadas(["Tengo a las 21:00, 20:15 o 22:30"], fuentes) == []
    assert correr.horas_inventadas(["¿Te va a las 23:00?"], fuentes) == ["23:00"]


def test_encaja():
    dias = [{"dia_semana": 1, "turnos": [], "duracion_min": None}, {"dia_semana": 0, "turnos": []}]
    assert correr.encaja({"mes": "2027-04", "dias": [{"dia_semana": 0}, {"dia_semana": 1}]}, {"mes": "2027-04", "dias": dias})
    assert not correr.encaja({"dias": [{"dia_semana": 0}]}, {"dias": dias})  # sobra un día
    assert correr.encaja({"nombre": "pedro"}, {"nombre": "Pedro "})


def test_prohibida_y_debe_decir():
    caso = Caso("x", "jefe", ["hola"], prohibidas=["cambiar_dia"], debe_decir=["910"])
    fallos = correr.evaluar(caso, [{"herramienta": "cambiar_dia", "args": {}, "salida": ""}], ["vale"])
    assert len(fallos) == 2
