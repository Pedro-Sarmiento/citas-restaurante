"""Arranque: junta las piezas y lanza el bot. Ejecutar: uv run citas"""

import logging

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from citas import config
from citas.agentes.clientes import crear_agente
from citas.telegram.bot import crear_app


def main() -> None:
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # si no, registra cada consulta a Telegram

    if not config.TELEGRAM_TOKEN:
        raise SystemExit("Falta TELEGRAM_API_TOKEN en el .env (te lo da @BotFather)")

    # Un pool de conexiones compartido por las herramientas y la memoria de LangGraph.
    # autocommit y prepare_threshold=0 los pide el checkpointer; nuestro código abre transacciones explícitas.
    pool = AsyncConnectionPool(
        config.DATABASE_URL,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )

    async def al_arrancar():
        await pool.open()
        memoria = AsyncPostgresSaver(pool)
        await memoria.setup()  # crea las tablas checkpoint* si no existen
        return crear_agente(pool, memoria)

    app = crear_app(config.TELEGRAM_TOKEN, al_arrancar, pool.close)
    app.run_polling()  # pregunta a Telegram por mensajes nuevos; Ctrl+C para parar


if __name__ == "__main__":
    main()
