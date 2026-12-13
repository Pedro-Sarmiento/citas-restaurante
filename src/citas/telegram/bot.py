"""Canal Telegram: recibe mensajes, decide si son del jefe o de un cliente y devuelve la respuesta.

No sabe nada de reservas ni de cómo piensan los agentes: main.py le da los dos `responder` ya montados.
Quién es jefe (/boss) lo decide este fichero con la BD (tabla admins), nunca el LLM.
"""

import hmac
import logging
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from psycopg_pool import AsyncConnectionPool
from telegram import Update
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from citas import config
from citas.agentes.comun import cuando
from citas.agentes.grafo import CADUCIDAD_CONFIRMACION
from citas.datos import admins, reservas
from citas.dominio.mesas import Reserva

log = logging.getLogger(__name__)

Responder = Callable[[int, str], Awaitable[str]]  # (chat_id, texto) -> texto de respuesta


@dataclass(frozen=True)
class Servicios:
    """Lo que el bot necesita, ya montado por main.py al arrancar."""

    pool: AsyncConnectionPool
    cliente: Responder  # agente de clientes
    jefe: Responder  # agente de administración
    pendiente: Callable[[int], Awaitable[str | None]]  # confirmación del cliente que espera respuesta
    transcribir: Callable[[Path], Awaitable[str]]  # audio -> texto ("" si no se entiende)
    anotar: Callable[[int, str], Awaitable[None]]  # apunta un mensaje del bot en la conversación del cliente


BIENVENIDA = "¡Hola! Soy el asistente de reservas del restaurante. Puedo informarte, reservar o cancelar. ¿Qué necesitas?"
_MAX_FALLOS = 5
_VENTANA_FALLOS = 3600  # segundos
_MAX_AUDIO = 120  # segundos; un audio más largo ocuparía Parakeet y haría esperar a los demás
RECORDATORIO = timedelta(minutes=10)  # sin respuesta a "¿Confirmo...?", se le recuerda una vez
CADA_RECORDATORIO_RESERVAS = timedelta(minutes=15)  # cada cuánto se buscan reservas que recordar
CADA_FEEDBACK = timedelta(minutes=15)  # cada cuánto se buscan reservas con ticket a las que pedir feedback


async def _start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(BIENVENIDA)


async def _login(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/boss CÓDIGO. Borra el mensaje para que el código no se quede en el chat."""
    chat_id, user_id = update.effective_chat.id, update.effective_user.id
    codigo = " ".join(context.args or [])
    try:
        await update.effective_message.delete()
    except TelegramError:
        log.warning("No se pudo borrar el mensaje de /boss del chat %s", chat_id)

    async def decir(texto: str) -> None:  # send_message y no reply: el mensaje original ya no existe
        await context.bot.send_message(chat_id, texto)

    if not config.ADMIN_CODE:
        return await decir("El acceso de administración no está activado.")

    # Límite de intentos para que no se pueda probar códigos a lo bruto.
    # ponytail: en memoria, se reinicia si se reinicia el bot; a la BD si hiciera falta que persista.
    fallos = context.bot_data.setdefault("fallos_login", {}).setdefault(user_id, [])
    ahora = time.monotonic()
    fallos[:] = [t for t in fallos if ahora - t < _VENTANA_FALLOS]
    if len(fallos) >= _MAX_FALLOS:
        return await decir("Demasiados intentos. Prueba dentro de una hora.")

    # compare_digest tarda lo mismo acierte o falle: no da pistas de cuántos caracteres coinciden.
    if not hmac.compare_digest(codigo.encode(), config.ADMIN_CODE.encode()):
        fallos.append(ahora)
        log.warning("Login fallido del usuario %s", user_id)
        return await decir("Código incorrecto.")

    servicios: Servicios = context.bot_data["servicios"]
    async with servicios.pool.connection() as conn:
        await admins.alta(conn, user_id)
    fallos.clear()
    log.info("Login de jefe: usuario %s", user_id)
    horas = int(admins.SESION_JEFE.total_seconds() // 3600)
    await decir(f"Hola, jefe. Durante {horas} horas tus mensajes van al modo administración. /logout para salir antes.")


async def _logout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    servicios: Servicios = context.bot_data["servicios"]
    async with servicios.pool.connection() as conn:
        await admins.baja(conn, update.effective_user.id)
    await update.message.reply_text("Has salido del modo administración.")


async def _no_texto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Lo siento, no podemos abrir imágenes ni archivos. Por favor, escríbeme lo que necesitas."
    )


async def _recordar(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Salta RECORDATORIO después de un "¿Confirmo...?". Solo avisa si esa misma pregunta sigue sin contestar."""
    job, servicios = context.job, context.bot_data["servicios"]
    if await servicios.pendiente(job.chat_id) != job.data:
        return
    minutos = int((CADUCIDAD_CONFIRMACION - RECORDATORIO).total_seconds() // 60)
    await context.bot.send_message(
        job.chat_id, f"Recuerda confirmar tu reserva en los próximos {minutos} minutos. Si no, tendrás que hacerla de nuevo."
    )


def mensaje_recordatorio(r: Reserva) -> str:
    return (
        f"Hola, {r.nombre}. Te recordamos tu reserva para {r.comensales} personas {cuando(r.inicio)}. "
        "Si quieres cambiarla o cancelarla, respóndeme a este mensaje."
    )


async def _recordar_reservas(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Cada CADA_RECORDATORIO_RESERVAS: avisa de las reservas que empiezan en menos de 24 h y aún no se han recordado."""
    servicios: Servicios = context.bot_data["servicios"]
    async with servicios.pool.connection() as conn:
        pendientes = await reservas.por_recordar(conn)
    for r in pendientes:
        texto = mensaje_recordatorio(r)
        try:
            await context.bot.send_message(r.chat_id, texto)
        except TelegramError:
            # Sin marcar: se reintenta en la siguiente pasada. Si el cliente ha bloqueado el bot, se reintentará
            # cada pasada hasta que empiece la reserva (ponytail: aceptable con pocos clientes).
            log.warning("No se pudo recordar la reserva %s al chat %s", r.id, r.chat_id)
            continue
        async with servicios.pool.connection() as conn:
            await reservas.marcar_recordada(conn, r)
        try:
            # Después de marcar: si esto falla, mejor que el agente no lo sepa que mandar el mensaje dos veces.
            await servicios.anotar(r.chat_id, texto)
        except Exception:
            log.exception("No se pudo apuntar el recordatorio en la conversación del chat %s", r.chat_id)


def mensaje_feedback(r: Reserva) -> str:
    return (
        f"¿Qué tal la cena, {r.nombre}? Puntúa del 1 al 5 y, si quieres, cuéntanos qué te ha parecido. "
        "Nos ayuda a mejorar."
    )


async def _pedir_feedback(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Cada CADA_FEEDBACK: pide feedback a las reservas de Telegram cuyo ticket ha llegado de la caja.

    La caja habla con la web, que es otro proceso: el aviso pasa por la BD (datos.reservas.por_valorar), igual que
    los recordatorios. Se pide una sola vez: se marca aunque el cliente no conteste, y no se insiste.
    """
    servicios: Servicios = context.bot_data["servicios"]
    async with servicios.pool.connection() as conn:
        pendientes = await reservas.por_valorar(conn)
    for r in pendientes:
        texto = mensaje_feedback(r)
        try:
            await context.bot.send_message(r.chat_id, texto)
        except TelegramError:
            log.warning("No se pudo pedir feedback de la reserva %s al chat %s", r.id, r.chat_id)
            continue  # sin marcar: se reintenta en la siguiente pasada (hasta que el ticket tenga un día)
        async with servicios.pool.connection() as conn:
            await reservas.marcar_feedback_pedido(conn, r.id)
        try:
            # Para que el agente entienda "un 4, el arroz estaba frío" como respuesta a esto.
            await servicios.anotar(r.chat_id, texto)
        except Exception:
            log.exception("No se pudo apuntar la petición de feedback en la conversación del chat %s", r.chat_id)


async def _texto(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _atender(update, context)


async def _audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Notas de voz y audios. Mismo camino que _texto, pero antes se pasa el audio a texto."""
    await _atender(update, context, es_audio=True)


async def _a_texto(update: Update, servicios: Servicios) -> str:
    """Descarga el audio a una carpeta temporal (se borra al salir del with) y lo transcribe."""
    archivo = await (update.message.voice or update.message.audio).get_file()
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "audio"  # sin extensión: ffmpeg mira el contenido, no el nombre
        await archivo.download_to_drive(ruta)
        return await servicios.transcribir(ruta)


async def _atender(update: Update, context: ContextTypes.DEFAULT_TYPE, es_audio: bool = False) -> None:
    chat_id = update.effective_chat.id
    servicios: Servicios = context.bot_data["servicios"]

    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)  # "escribiendo..." mientras piensa
    try:
        user_id = update.effective_user.id
        async with servicios.pool.connection() as conn:
            sesion = await admins.sesion(conn, user_id)
            if sesion == "caducada":
                await admins.baja(conn, user_id)
        if sesion == "caducada":
            # Se avisa en vez de pasarle a modo cliente sin más: si no, el jefe creería que sigue configurando.
            return await update.message.reply_text(
                "Tu sesión de jefe ha caducado. Vuelve a hacer /boss si quieres seguir configurando."
            )
        es_jefe = sesion == "activa"
        texto = update.message.text
        if es_audio:
            if (update.message.voice or update.message.audio).duration > _MAX_AUDIO:
                return await update.message.reply_text(
                    f"El audio es muy largo. Mándame uno de menos de {_MAX_AUDIO // 60} minutos o escríbemelo."
                )
            texto = await _a_texto(update, servicios)
            if not texto:
                return await update.message.reply_text("No he entendido el audio. ¿Me lo repites?")
            # Primero lo que ha entendido: si la transcripción falla, se ve antes de que el agente actúe.
            await update.message.reply_text(f"He entendido: «{texto}»")
        respuesta = await (servicios.jefe if es_jefe else servicios.cliente)(chat_id, texto)
        if not es_jefe and (pregunta := await servicios.pendiente(chat_id)):
            # ponytail: el temporizador vive en memoria; si el bot se reinicia no hay recordatorio, pero la
            # confirmación caduca igual (lo comprueba el agente al llegar el siguiente mensaje).
            context.job_queue.run_once(_recordar, RECORDATORIO, chat_id=chat_id, data=pregunta)
    except Exception:
        log.exception("Error respondiendo al chat %s", chat_id)
        respuesta = "Perdona, he tenido un problema. ¿Me lo repites?"
    await update.message.reply_text(respuesta)


def crear_app(
    token: str,
    al_arrancar: Callable[[], Awaitable[Servicios]],
    al_parar: Callable[[], Awaitable[None]],
) -> Application:
    """al_arrancar se ejecuta ya dentro del bucle async, antes del primer mensaje: ahí se abre la BD y se montan
    los agentes. al_parar se ejecuta al cerrar (Ctrl+C)."""

    async def post_init(app: Application) -> None:
        app.bot_data["servicios"] = await al_arrancar()

    async def post_shutdown(app: Application) -> None:
        await al_parar()

    app = Application.builder().token(token).post_init(post_init).post_shutdown(post_shutdown).build()
    # ponytail: la primera pasada es al arrancar; un recordatorio que tocaba con el bot apagado sale entonces.
    app.job_queue.run_repeating(_recordar_reservas, interval=CADA_RECORDATORIO_RESERVAS, first=0)
    app.job_queue.run_repeating(_pedir_feedback, interval=CADA_FEEDBACK, first=0)
    app.add_handler(CommandHandler("start", _start))
    app.add_handler(CommandHandler("boss", _login))
    app.add_handler(CommandHandler("logout", _logout))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _texto))  # texto normal, no /comandos
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, _audio))  # notas de voz y archivos de audio
    # Lo demás: fotos, stickers, documentos, vídeos... Va el último porque gana el primer handler que encaja:
    # si estuviera antes, se quedaría también los audios.
    app.add_handler(MessageHandler(~filters.TEXT, _no_texto))
    return app
