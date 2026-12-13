"""Arranque: junta las piezas y lanza el bot. Ejecutar: uv run citas"""

import logging

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from citas import config
from citas.agentes.clientes import crear_agente_clientes
from citas.agentes.jefe import crear_agente_jefe
from citas.integraciones import transcripcion
from citas.telegram.bot import Servicios, crear_app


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
        await transcripcion.cargar()  # Parakeet queda en memoria todo el rato: los audios no esperan a cargarlo
        clientes = crear_agente_clientes(pool, memoria)

        async def avisar(chat_id: int, texto: str) -> None:
            """Mensaje del restaurante a un cliente (p. ej. reserva movida por cambio de horario)."""
            await app.bot.send_message(chat_id, texto)
            await clientes.anotar(chat_id, texto)  # para que su agente sepa de qué le hablan si responde

        jefe = crear_agente_jefe(pool, memoria, avisar)
        return Servicios(
            pool=pool,
            cliente=clientes.responder,
            jefe=jefe.responder,
            pendiente=clientes.pendiente,
            transcribir=transcripcion.transcribir,
            anotar=clientes.anotar,
        )

    app = crear_app(config.TELEGRAM_TOKEN, al_arrancar, pool.close)
    app.run_polling()  # pregunta a Telegram por mensajes nuevos; Ctrl+C para parar


if __name__ == "__main__":
    main()
