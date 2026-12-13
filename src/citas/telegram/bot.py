"""Canal Telegram: recibe mensajes, se los pasa a quien responde y devuelve la respuesta.

No sabe nada de reservas ni de agentes. main.py le da una función que, al arrancar, devuelve
`responder(chat_id, texto) -> respuesta` (el agente); este fichero solo la llama.
"""

import logging
from collections.abc import Awaitable, Callable

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

log = logging.getLogger(__name__)

Responder = Callable[[int, str], Awaitable[str]]  # (chat_id, texto del cliente) -> texto de respuesta

BIENVENIDA = "¡Hola! Soy el asistente de reservas del restaurante. Puedo informarte, reservar o cancelar. ¿Qué necesitas?"


async def _start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(BIENVENIDA)


async def _audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # ponytail: provisional hasta añadir la transcripción con Whisper; entonces el audio se pasará a texto
    # y seguirá el mismo camino que _texto.
    await update.effective_message.reply_text("Todavía no puedo escuchar audios. Por favor, escríbeme lo que necesitas.")


async def _no_texto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Lo siento, no podemos abrir imágenes ni archivos. Por favor, escríbeme lo que necesitas."
    )


async def _texto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    responder: Responder = context.bot_data["responder"]

    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)  # "escribiendo..." mientras piensa
    try:
        respuesta = await responder(chat_id, update.message.text)
    except Exception:
        log.exception("Error respondiendo al chat %s", chat_id)
        respuesta = "Perdona, he tenido un problema. ¿Me lo repites?"
    await update.message.reply_text(respuesta)


def crear_app(
    token: str,
    al_arrancar: Callable[[], Awaitable[Responder]],
    al_parar: Callable[[], Awaitable[None]],
) -> Application:
    """al_arrancar se ejecuta ya dentro del bucle async, antes del primer mensaje: ahí se abre la BD y se monta
    el agente. al_parar se ejecuta al cerrar (Ctrl+C)."""

    async def post_init(app: Application) -> None:
        app.bot_data["responder"] = await al_arrancar()

    async def post_shutdown(app: Application) -> None:
        await al_parar()

    app = Application.builder().token(token).post_init(post_init).post_shutdown(post_shutdown).build()
    app.add_handler(CommandHandler("start", _start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _texto))  # texto normal, no /comandos
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, _audio))  # notas de voz y archivos de audio
    # Lo demás: fotos, stickers, documentos, vídeos... Va el último porque gana el primer handler que encaja:
    # si estuviera antes, se quedaría también los audios.
    app.add_handler(MessageHandler(~filters.TEXT, _no_texto))
    return app
