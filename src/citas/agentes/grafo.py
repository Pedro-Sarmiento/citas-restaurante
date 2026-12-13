"""El grafo de LangGraph que comparten los agentes de clientes y del jefe: dos nodos que se alternan.

    START → agente ──(¿pide herramientas?)── no ──→ END
               ↑            │ sí
               └── herramientas

Cada agente aporta su prompt y sus herramientas; esto pone el resto: memoria en Postgres por conversación,
caducidad de la sesión y la continuación tras un interrupt() de confirmación.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import Command

from citas import config
from citas.agentes.comun import DIAS
from citas.dominio.horario import TZ

CADUCIDAD_SESION = timedelta(days=1)  # sin escribir en un día, la conversación empieza de cero
CADUCIDAD_CONFIRMACION = timedelta(minutes=15)  # un "¿Confirmo...?" sin respuesta en 15 min ya no vale
SIN_RESPUESTA = "(sin respuesta: la confirmación ha caducado)"


@dataclass(frozen=True)
class Agente:
    responder: Callable[[int, str], Awaitable[str]]  # (chat_id, texto) -> respuesta
    anotar: Callable[[int, str], Awaitable[None]]  # mete un mensaje del bot en la conversación, sin llamar al LLM
    pendiente: Callable[[int], Awaitable[str | None]]  # id de la confirmación que espera respuesta, o None


def _fechas(ahora: datetime) -> dict[str, str]:
    """Hoy y los próximos días ya calculados: a los LLM se les dan mal las fechas."""
    dias = [ahora.date() + timedelta(days=i) for i in range(1, 8)]
    return {
        "ahora": f"{DIAS[ahora.weekday()]} {ahora:%d/%m/%Y %H:%M}",
        "proximos_dias": ", ".join(f"{DIAS[d.weekday()]} {d.isoformat()}" for d in dias),
    }


def crear_agente(
    nombre: str,
    herramientas: list[BaseTool],
    prompt: str,
    memoria: AsyncPostgresSaver,
    variables: dict[str, str] | None = None,
) -> Agente:
    """nombre separa las conversaciones de cada agente en la memoria (thread "cliente-123", "jefe-123").

    prompt es una plantilla con las claves de variables. Es fija durante toda la conversación: la fecha y la hora
    no van aquí sino al principio de cada mensaje del usuario (ver responder).
    """
    # El razonamiento (thinking) de cada respuesta queda ligado a todo lo enviado antes: prompt y mensajes. Si el
    # prompt cambia (una versión nueva desplegada), la API rechazaría el historial; con drop_block descarta ese
    # razonamiento viejo y sigue. Por eso el prompt no lleva la hora: cambiaría cada minuto.
    llm = ChatAnthropic(
        model=config.MODELO,
        max_tokens=4096,
        betas=["thinking-binding-controls-2026-08-01"],
        thinking={"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
    ).bind_tools(herramientas, parallel_tool_calls=False)  # una herramienta cada vez: dos interrupt() a la vez no
    sistema = SystemMessage(prompt.format(**(variables or {})))

    async def agente(estado: MessagesState) -> dict:
        """Nodo 1: llama al LLM con las instrucciones y toda la conversación."""
        return {"messages": [await llm.ainvoke([sistema, *estado["messages"]])]}  # se añade al final de la lista

    grafo = StateGraph(MessagesState)
    grafo.add_node("agente", agente)
    grafo.add_node("herramientas", ToolNode(herramientas))  # nodo 2: ejecuta lo que pidió el LLM
    grafo.add_edge(START, "agente")
    # tools_condition mira el último mensaje: si trae tool_calls va a "tools" y si no, termina.
    grafo.add_conditional_edges("agente", tools_condition, {"tools": "herramientas", END: END})
    grafo.add_edge("herramientas", "agente")  # tras ejecutar, el LLM ve el resultado y decide qué decir
    app = grafo.compile(checkpointer=memoria)

    def _cfg(chat_id: int) -> dict:
        return {"configurable": {"thread_id": f"{nombre}-{chat_id}", "chat_id": chat_id}}

    async def _estado_vigente(chat_id: int):
        """El estado de la conversación; si lleva más de CADUCIDAD_SESION sin moverse, se borra y empieza de cero."""
        estado = await app.aget_state(_cfg(chat_id))
        if estado.created_at and datetime.now(TZ) - datetime.fromisoformat(estado.created_at) > CADUCIDAD_SESION:
            await memoria.adelete_thread(f"{nombre}-{chat_id}")  # se olvida la charla y una confirmación pendiente
            estado = await app.aget_state(_cfg(chat_id))
        return estado

    def _caducada(estado) -> bool:
        return datetime.now(TZ) - datetime.fromisoformat(estado.created_at) > CADUCIDAD_CONFIRMACION

    async def responder(chat_id: int, texto: str) -> str:
        estado = await _estado_vigente(chat_id)
        if estado.interrupts and _caducada(estado):
            # Se contesta "no" en su nombre: la herramienta no guarda nada y el LLM queda enterado. Su respuesta no
            # se manda; el mensaje del cliente se trata como uno nuevo. Así un "sí" tardío no confirma nada.
            await app.ainvoke(Command(resume=SIN_RESPUESTA), _cfg(chat_id))
            estado = await app.aget_state(_cfg(chat_id))
        if estado.interrupts:  # había una pregunta "¿Confirmo...?" esperando: esto es la respuesta
            entrada = Command(resume=texto)
        else:
            f = _fechas(datetime.now(TZ))  # el mensaje se guarda tal cual: la conversación solo crece
            entrada = {"messages": [HumanMessage(f"[{f['ahora']}. Próximos días: {f['proximos_dias']}]\n{texto}")]}
        salida = await app.ainvoke(entrada, _cfg(chat_id))
        if salida.get("__interrupt__"):  # una herramienta ha pausado para preguntar
            return salida["__interrupt__"][0].value
        return salida["messages"][-1].text

    async def anotar(chat_id: int, texto: str) -> None:
        estado = await _estado_vigente(chat_id)
        if estado.interrupts:
            # ponytail: con una confirmación a medias no se toca el estado; el aviso le llega por Telegram igual.
            return
        # Como si lo hubiera dicho el nodo "agente": así, si el cliente contesta "cancélala", el LLM sabe de qué habla.
        await app.aupdate_state(_cfg(chat_id), {"messages": [AIMessage(texto)]}, as_node="agente")

    async def pendiente(chat_id: int) -> str | None:
        estado = await app.aget_state(_cfg(chat_id))
        return estado.interrupts[0].id if estado.interrupts and not _caducada(estado) else None

    return Agente(responder, anotar, pendiente)
