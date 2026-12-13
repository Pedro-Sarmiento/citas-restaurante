"""Arranque: junta las piezas y lanza el bot. Ejecutar: uv run citas"""

import logging

from citas import config
from citas.telegram.bot import crear_app


async def _eco(chat_id: int, texto: str) -> str:
    # ponytail: provisional, hasta conectar el agente de clientes en el siguiente paso.
    return f"Recibido: {texto}"


def main() -> None:
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # si no, registra cada consulta a Telegram

    if not config.TELEGRAM_TOKEN:
        raise SystemExit("Falta TELEGRAM_API_TOKEN en el .env (te lo da @BotFather)")

    app = crear_app(config.TELEGRAM_TOKEN, _eco)
    app.run_polling()  # pregunta a Telegram por mensajes nuevos; Ctrl+C para parar


if __name__ == "__main__":
    main()
