"""El grafo con un LLM falso y memoria en RAM: sin Anthropic (no cuesta dinero) y sin Postgres."""

import asyncio
from datetime import timedelta

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt

from citas.agentes import grafo


class LLMFalso(FakeMessagesListChatModel):
    def bind_tools(self, *args, **kwargs):
        return self


def test_confirmacion_caducada_no_confirma(monkeypatch):
    respuestas_a_la_pregunta = []

    @tool
    def guardar() -> str:
        """Guarda algo tras confirmar."""
        respuestas_a_la_pregunta.append(interrupt("¿Confirmo?"))
        return "hecho"

    llm = LLMFalso(responses=[
        AIMessage("", tool_calls=[{"name": "guardar", "args": {}, "id": "1"}]),
        AIMessage("vale, no la guardo"),  # tras caducar: se descarta, no llega al cliente
        AIMessage("¿en qué te ayudo?"),  # respuesta al mensaje tardío, tratado como nuevo
    ])
    monkeypatch.setattr(grafo, "ChatAnthropic", lambda **_: llm)
    agente = grafo.crear_agente("t", [guardar], "Hoy es {ahora}. {proximos_dias}", InMemorySaver())

    async def prueba():
        assert await agente.responder(1, "guárdalo") == "¿Confirmo?"
        assert await agente.pendiente(1) is not None  # aún vigente: el bot programaría el recordatorio

        monkeypatch.setattr(grafo, "CADUCIDAD_CONFIRMACION", timedelta(0))  # como si pasaran los 15 min
        assert await agente.pendiente(1) is None  # el recordatorio ya no saltaría
        assert await agente.responder(1, "sí") == "¿en qué te ayudo?"
        assert respuestas_a_la_pregunta == [grafo.SIN_RESPUESTA]  # el "sí" tardío no llegó a la herramienta

    asyncio.run(prueba())
