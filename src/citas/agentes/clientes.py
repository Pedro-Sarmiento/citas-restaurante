"""Agente de clientes: el grafo común con sus herramientas y su prompt."""

from pathlib import Path

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg_pool import AsyncConnectionPool

from citas.agentes.grafo import Agente, crear_agente
from citas.agentes.herramientas_clientes import crear_herramientas

PROMPTS = Path(__file__).parent / "prompts"


def crear_agente_clientes(pool: AsyncConnectionPool, memoria: AsyncPostgresSaver) -> Agente:
    return crear_agente(
        "cliente",
        crear_herramientas(pool),
        (PROMPTS / "clientes.md").read_text(),
        memoria,
        {"restaurante": (PROMPTS / "restaurante.md").read_text()},
    )
