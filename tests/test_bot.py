"""Notas de voz en el bot, con objetos falsos: sin Telegram, sin Postgres y sin cargar Parakeet."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

from citas.telegram import bot


def _montar(monkeypatch, sesion, duracion=5):
    enviados, recibidos, transcritos = [], {"jefe": [], "cliente": []}, []

    async def sesion_falsa(conn, user_id):
        return sesion

    monkeypatch.setattr(bot.admins, "sesion", sesion_falsa)

    def agente(rol):
        async def responder(chat_id, texto):
            recibidos[rol].append(texto)
            return f"respuesta del {rol}"

        return responder

    async def transcribir(ruta):
        transcritos.append(ruta)
        return "cierra el lunes"

    async def nada(*args, **kwargs):
        return None

    @asynccontextmanager
    async def conexion():
        yield None

    async def responder_texto(texto):
        enviados.append(texto)

    async def get_file():
        return SimpleNamespace(download_to_drive=nada)

    servicios = bot.Servicios(
        pool=SimpleNamespace(connection=conexion),
        cliente=agente("cliente"),
        jefe=agente("jefe"),
        pendiente=nada,  # sin confirmación pendiente: no se programa recordatorio
        transcribir=transcribir,
        anotar=nada,
    )
    voz = SimpleNamespace(get_file=get_file, duration=duracion)
    update = SimpleNamespace(
        effective_chat=SimpleNamespace(id=1),
        effective_user=SimpleNamespace(id=2),
        message=SimpleNamespace(text=None, voice=voz, audio=None, reply_text=responder_texto),
    )
    context = SimpleNamespace(bot_data={"servicios": servicios}, bot=SimpleNamespace(send_chat_action=nada))
    asyncio.run(bot._audio(update, context))
    return enviados, recibidos, transcritos


def test_audio_del_jefe_va_a_su_agente(monkeypatch):
    enviados, recibidos, _ = _montar(monkeypatch, "activa")
    assert enviados == ["He entendido: «cierra el lunes»", "respuesta del jefe"]
    assert recibidos == {"jefe": ["cierra el lunes"], "cliente": []}


def test_audio_del_cliente_va_a_su_agente(monkeypatch):
    enviados, recibidos, _ = _montar(monkeypatch, None)
    assert enviados == ["He entendido: «cierra el lunes»", "respuesta del cliente"]
    assert recibidos == {"jefe": [], "cliente": ["cierra el lunes"]}


def test_audio_largo_no_se_transcribe(monkeypatch):
    enviados, _, transcritos = _montar(monkeypatch, None, duracion=bot._MAX_AUDIO + 1)
    assert transcritos == []
    assert enviados[0].startswith("El audio es muy largo")


def test_recordatorio_de_reservas(monkeypatch):
    """Se envía, se marca y se anota. Si Telegram falla, esa reserva no se marca: se reintenta en la siguiente pasada."""
    from datetime import datetime

    from telegram.error import NetworkError

    from citas.dominio.horario import TZ
    from citas.dominio.mesas import Reserva

    inicio = datetime(2030, 2, 5, 21, 0, tzinfo=TZ)
    ana = Reserva(1, 111, "Ana", 2, inicio, inicio, (1,), "interior", "")
    luis = Reserva(2, 222, "Luis", 4, inicio, inicio, (2,), "interior", "")
    enviados, marcadas, anotados = [], [], []

    async def por_recordar(conn):
        return [ana, luis]

    async def marcar_recordada(conn, r):
        marcadas.append(r.id)

    monkeypatch.setattr(bot.reservas, "por_recordar", por_recordar)
    monkeypatch.setattr(bot.reservas, "marcar_recordada", marcar_recordada)

    async def send_message(chat_id, texto):
        if chat_id == 222:
            raise NetworkError("sin conexión")
        enviados.append((chat_id, texto))

    async def anotar(chat_id, texto):
        anotados.append((chat_id, texto))

    @asynccontextmanager
    async def conexion():
        yield None

    servicios = SimpleNamespace(pool=SimpleNamespace(connection=conexion), anotar=anotar)
    context = SimpleNamespace(bot_data={"servicios": servicios}, bot=SimpleNamespace(send_message=send_message))
    asyncio.run(bot._recordar_reservas(context))

    texto = "Hola, Ana. Te recordamos tu reserva para 2 personas el martes 05/02 a las 21:00. " \
        "Si quieres cambiarla o cancelarla, respóndeme a este mensaje."
    assert enviados == [(111, texto)]
    assert marcadas == [1]  # Luis no: Telegram ha fallado
    assert anotados == [(111, texto)]


def test_pedir_feedback(monkeypatch):
    """Como el recordatorio: se envía, se marca y se anota. Si Telegram falla, no se marca y se reintenta."""
    from datetime import datetime

    from telegram.error import NetworkError

    from citas.dominio.horario import TZ
    from citas.dominio.mesas import Reserva

    inicio = datetime(2030, 2, 5, 21, 0, tzinfo=TZ)
    ana = Reserva(1, 111, "Ana", 2, inicio, inicio, (1,), "interior", "")
    luis = Reserva(2, 222, "Luis", 4, inicio, inicio, (2,), "interior", "")
    enviados, marcadas, anotados = [], [], []

    async def por_valorar(conn):
        return [ana, luis]

    async def marcar_feedback_pedido(conn, reserva_id):
        marcadas.append(reserva_id)

    monkeypatch.setattr(bot.reservas, "por_valorar", por_valorar)
    monkeypatch.setattr(bot.reservas, "marcar_feedback_pedido", marcar_feedback_pedido)

    async def send_message(chat_id, texto):
        if chat_id == 222:
            raise NetworkError("sin conexión")
        enviados.append((chat_id, texto))

    async def anotar(chat_id, texto):
        anotados.append((chat_id, texto))

    @asynccontextmanager
    async def conexion():
        yield None

    servicios = SimpleNamespace(pool=SimpleNamespace(connection=conexion), anotar=anotar)
    context = SimpleNamespace(bot_data={"servicios": servicios}, bot=SimpleNamespace(send_message=send_message))
    asyncio.run(bot._pedir_feedback(context))

    [(chat_id, texto)] = enviados
    assert chat_id == 111 and texto.startswith("¿Qué tal la cena, Ana? Puntúa del 1 al 5")
    assert marcadas == [1]  # Luis no: Telegram ha fallado
    assert anotados == [(111, texto)]  # para que el agente entienda "un 4"
