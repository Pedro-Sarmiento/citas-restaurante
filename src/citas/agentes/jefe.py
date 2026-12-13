"""Agente del jefe: el grafo común con las herramientas de administración."""

from pathlib import Path

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from citas.agentes.grafo import Agente, crear_agente
from citas.agentes.herramientas_jefe import Avisar, crear_herramientas_jefe

PROMPTS = Path(__file__).parent / "prompts"


def crear_agente_jefe(pool: AsyncConnectionPool, memoria: AsyncPostgresSaver, avisar: Avisar) -> Agente:
    """avisar(chat_id, texto) manda un mensaje a un cliente; lo pone main.py (los agentes no saben qué es Telegram)."""
    return crear_agente("jefe", crear_herramientas_jefe(pool, avisar), (PROMPTS / "jefe.md").read_text(), memoria)
