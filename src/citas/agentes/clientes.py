"""Agente de clientes: un grafo de LangGraph con dos nodos que se alternan.

    START → agente ──(¿pide herramientas?)── no ──→ END
               ↑            │ sí
               └── herramientas

El estado (la lista de mensajes) se guarda en Postgres por conversación: el checkpointer.
"""

from datetime import date, datetime, timedelta
from pathlib import Path

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import Command
from psycopg_pool import AsyncConnectionPool

from citas import config
from citas.agentes.herramientas_clientes import crear_herramientas
from citas.dominio.horario import TZ

PROMPTS = Path(__file__).parent / "prompts"
CADUCIDAD_SESION = timedelta(days=1)  # sin escribir en un día, la conversación empieza de cero
_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _prompt_sistema(plantilla: str, restaurante: str, ahora: datetime) -> SystemMessage:
    """Las instrucciones, con la fecha de hoy y los próximos días ya calculados (al LLM se le dan mal las fechas)."""
    dias = [ahora.date() + timedelta(days=i) for i in range(1, 8)]
    return SystemMessage(
        plantilla.format(
            ahora=f"{_DIAS[ahora.weekday()]} {ahora:%d/%m/%Y %H:%M}",
            proximos_dias=", ".join(f"{_DIAS[d.weekday()]} {d.isoformat()}" for d in dias),
            restaurante=restaurante,
        )
    )


def crear_agente(pool: AsyncConnectionPool, memoria: AsyncPostgresSaver):
    """Monta el grafo y devuelve responder(chat_id, texto) -> respuesta, la función que usa telegram/bot.py."""
    herramientas = crear_herramientas(pool)
    # parallel_tool_calls=False: una herramienta cada vez. Con dos interrupt() a la vez el cliente recibiría
    # dos preguntas de confirmación juntas.
    llm = ChatAnthropic(model=config.MODELO, max_tokens=4096).bind_tools(herramientas, parallel_tool_calls=False)
    plantilla = (PROMPTS / "clientes.md").read_text()
    restaurante = (PROMPTS / "restaurante.md").read_text()

    async def agente(estado: MessagesState) -> dict:
        """Nodo 1: llama al LLM con las instrucciones y toda la conversación."""
        sistema = _prompt_sistema(plantilla, restaurante, datetime.now(TZ))
        respuesta = await llm.ainvoke([sistema, *estado["messages"]])
        return {"messages": [respuesta]}  # MessagesState la añade al final de la lista, no la sustituye

    grafo = StateGraph(MessagesState)
    grafo.add_node("agente", agente)
    grafo.add_node("herramientas", ToolNode(herramientas))  # nodo 2: ejecuta lo que pidió el LLM
    grafo.add_edge(START, "agente")
    # tools_condition mira el último mensaje: si trae tool_calls va a "tools" y si no, termina.
    grafo.add_conditional_edges("agente", tools_condition, {"tools": "herramientas", END: END})
    grafo.add_edge("herramientas", "agente")  # tras ejecutar, el LLM ve el resultado y decide qué decir
    app = grafo.compile(checkpointer=memoria)

    async def responder(chat_id: int, texto: str) -> str:
        thread_id = f"cliente-{chat_id}"
        cfg = {"configurable": {"thread_id": thread_id, "chat_id": chat_id}}

        estado = await app.aget_state(cfg)
        if estado.created_at and datetime.now(TZ) - datetime.fromisoformat(estado.created_at) > CADUCIDAD_SESION:
            await memoria.adelete_thread(thread_id)  # se olvida la charla (y una confirmación pendiente)
            estado = await app.aget_state(cfg)

        if estado.interrupts:  # había una pregunta "¿Confirmo...?" esperando: esto es la respuesta
            entrada = Command(resume=texto)
        else:
            entrada = {"messages": [HumanMessage(texto)]}

        salida = await app.ainvoke(entrada, cfg)
        if salida.get("__interrupt__"):  # una herramienta ha pausado para preguntar
            return salida["__interrupt__"][0].value
        return salida["messages"][-1].text

    return responder
