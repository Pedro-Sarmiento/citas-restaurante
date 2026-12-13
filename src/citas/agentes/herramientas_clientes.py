"""Las herramientas que el agente de clientes puede usar. Es lo único que el LLM puede hacer en el sistema.

Cada herramienta devuelve texto para el LLM, también cuando algo falla: así puede explicárselo al cliente.
El chat_id llega por la config de LangGraph, no como argumento: el LLM no puede elegir de quién son las reservas.
"""

from datetime import date, datetime

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.types import interrupt
from psycopg_pool import AsyncConnectionPool

from citas.agentes.comun import DIAS, cuando, es_si
from citas.datos import reservas, tickets
from citas.datos.horario import horario
from citas.datos.reservas import MesaOcupada
from citas.integraciones import calendario
from citas.dominio.asistencia import MAX_NO_SHOWS, bloqueado, descuento
from citas.dominio.horario import PASO, TZ, inicios
from citas.dominio.mesas import Zona, huecos, mesas_para

SI_AL_RESERVAR = frozenset({"reserva", "reservala", "reservamela"})
SI_AL_CANCELAR = frozenset({"cancela", "cancelala", "cancelamela", "anula", "anulala", "borrala"})
SI_AL_MODIFICAR = frozenset({"cambiala", "cambia", "cambiamela", "modificala", "muevela"})


def resumir(horas: list[datetime]) -> str:
    """[20:00, 20:15, 20:30, 22:00] -> "de 20:00 a 20:30, a las 22:00". Más corto para el LLM y el cliente."""
    tramos: list[list[datetime]] = []
    for t in horas:
        if tramos and t - tramos[-1][1] == PASO:
            tramos[-1][1] = t
        else:
            tramos.append([t, t])
    return ", ".join(f"a las {a:%H:%M}" if a == b else f"de {a:%H:%M} a {b:%H:%M}" for a, b in tramos)


def crear_herramientas(pool: AsyncConnectionPool) -> list[BaseTool]:
    """Crea las herramientas con acceso a la BD. pool llega desde main.py (no hay variables globales)."""

    @tool
    async def buscar_huecos(fecha: str, comensales: int, zona: Zona | None = None) -> str:
        """Horas a las que se puede reservar un día. Dice también si ese día está cerrado.

        fecha: AAAA-MM-DD. zona: "interior" o "terraza"; vacío si al cliente le da igual.
        """
        try:
            dia_fecha = date.fromisoformat(fecha)
        except ValueError:
            return "Fecha no válida: usa el formato AAAA-MM-DD."
        async with pool.connection() as conn:
            dia = await horario(conn, dia_fecha)
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, dia_fecha)

        if not dia.turnos:
            return f"El {DIAS[dia_fecha.weekday()]} {dia_fecha:%d/%m} el restaurante está cerrado."
        maximo = max(o.plazas for o in opciones)
        if comensales > maximo:
            return f"Por el bot solo se reserva hasta {maximo} personas. Para más, que llamen al restaurante."
        horas = huecos(dia_fecha, comensales, dia, opciones, ocupadas, datetime.now(TZ), zona)
        if not horas:
            return "No queda sitio ese día para ese número de personas" + (f" en {zona}." if zona else ".")
        minutos = int(dia.duracion.total_seconds() // 60)
        return f"Horas libres (cada {PASO.seconds // 60} min): {resumir(horas)}. Cada reserva dura {minutos} min."

    @tool
    async def mis_reservas(config: RunnableConfig) -> str:
        """Las reservas pendientes de este cliente, con su número (#)."""
        async with pool.connection() as conn:
            lista = await reservas.de_cliente(conn, config["configurable"]["chat_id"])
        if not lista:
            return "Este cliente no tiene reservas pendientes."
        return "\n".join(
            f"#{r.id}: {cuando(r.inicio)}, {r.comensales} personas, {r.zona}, a nombre de {r.nombre}"
            + (f" (notas: {r.notas})" if r.notas else "")
            for r in lista
        )

    @tool
    async def reservar(
        fecha_hora: str,
        comensales: int,
        nombre: str,
        config: RunnableConfig,
        zona: Zona | None = None,
        notas: str = "",
    ) -> str:
        """Reserva mesa. Pide confirmación al cliente antes de guardar.

        fecha_hora: AAAA-MM-DDTHH:MM en hora de Madrid. zona: "interior" o "terraza"; vacío si le da igual.
        notas: alergias, trona, celebración...
        """
        try:
            inicio = datetime.fromisoformat(fecha_hora).replace(tzinfo=TZ)
        except ValueError:
            return "Fecha y hora no válidas: usa el formato AAAA-MM-DDTHH:MM."

        chat_id = config["configurable"]["chat_id"]
        # Ojo: al confirmar, LangGraph vuelve a ejecutar esta función desde el principio. Todo lo que va antes
        # de interrupt() se repite, así que solo lee de la BD; lo que escribe va después.
        async with pool.connection() as conn:
            pasado = await tickets.historial(conn, chat_id=chat_id)
            dia = await horario(conn, inicio.date())
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, inicio.date())
        if bloqueado(pasado):
            return (
                f"No se puede reservar por aquí: este cliente no se ha presentado a {MAX_NO_SHOWS} o más reservas. "
                "Dile, con amabilidad, que llame al restaurante."
            )
        if inicio not in inicios(inicio.date(), dia, datetime.now(TZ)):
            return f"No se puede reservar {cuando(inicio)}: fuera de horario o ya pasado. Usa buscar_huecos."
        opcion = mesas_para(inicio, comensales, dia.duracion, opciones, ocupadas, zona)
        if opcion is None:
            return f"No hay mesa para {comensales} {cuando(inicio)}" + (f" en {zona}." if zona else ".")
        dto = descuento(pasado)  # lo decide el código: el LLM solo lo cuenta

        respuesta = interrupt(
            f"¿Confirmo la reserva para {comensales} {cuando(inicio)} a nombre de {nombre}"
            + (f", en {zona}" if zona else "")
            + (f" ({notas})" if notas else "")
            + "?"
            + (f" Por ser cliente habitual, lleva un {dto} % de descuento." if dto else "")
            + " Responde sí o no."
        )
        if not es_si(respuesta, SI_AL_RESERVAR):
            return f"El cliente no ha confirmado. Ha respondido: «{respuesta}». No se ha guardado nada."

        try:
            async with pool.connection() as conn:
                reserva_id = await reservas.crear(
                    conn, chat_id, nombre, comensales, opcion, inicio, dia.duracion, notas, descuento=dto
                )
        except MesaOcupada:
            return "Justo se acaba de ocupar esa mesa. Ofrece otra hora con buscar_huecos."
        calendario.en_segundo_plano(calendario.reflejar(pool.connection, reserva_id))
        return (
            f"Reserva #{reserva_id} guardada: {comensales} personas {cuando(inicio)}, {opcion.zona}."
            + (f" Lleva un {dto} % de descuento por fidelidad: díselo." if dto else "")
        )

    @tool
    async def cancelar_reserva(reserva_id: int, config: RunnableConfig) -> str:
        """Cancela una reserva del cliente por su número (#). Pide confirmación antes de borrar."""
        chat_id = config["configurable"]["chat_id"]
        async with pool.connection() as conn:
            suya = [r for r in await reservas.de_cliente(conn, chat_id) if r.id == reserva_id]
        if not suya:
            return f"No hay ninguna reserva #{reserva_id} pendiente de este cliente. Usa mis_reservas."
        r = suya[0]

        respuesta = interrupt(f"¿Cancelo tu reserva para {r.comensales} {cuando(r.inicio)}? Responde sí o no.")
        if not es_si(respuesta, SI_AL_CANCELAR):
            return f"El cliente no ha confirmado. Ha respondido: «{respuesta}». La reserva sigue en pie."

        async with pool.connection() as conn:
            cancelada, event_id = await reservas.cancelar(conn, reserva_id, chat_id)
        if cancelada:
            calendario.en_segundo_plano(calendario.reflejar_cancelada(event_id))
        return f"Reserva #{reserva_id} cancelada." if cancelada else "No se ha podido cancelar: ya no existe."

    @tool
    async def modificar_reserva(
        reserva_id: int,
        config: RunnableConfig,
        fecha_hora: str | None = None,
        comensales: int | None = None,
        zona: Zona | None = None,
    ) -> str:
        """Cambia día/hora, personas o zona de una reserva del cliente (#). Lo que no se pase se queda igual.
        Pide confirmación antes de guardar.

        fecha_hora: AAAA-MM-DDTHH:MM en hora de Madrid. zona: "interior" o "terraza".
        """
        chat_id = config["configurable"]["chat_id"]
        try:
            nuevo_inicio = datetime.fromisoformat(fecha_hora).replace(tzinfo=TZ) if fecha_hora else None
        except ValueError:
            return "Fecha y hora no válidas: usa el formato AAAA-MM-DDTHH:MM."

        # Solo lecturas antes de interrupt(), como en reservar.
        async with pool.connection() as conn:
            suya = [r for r in await reservas.de_cliente(conn, chat_id) if r.id == reserva_id]
            if not suya:
                return f"No hay ninguna reserva #{reserva_id} pendiente de este cliente. Usa mis_reservas."
            r = suya[0]
            inicio, personas = nuevo_inicio or r.inicio, comensales or r.comensales
            dia = await horario(conn, inicio.date())
            opciones = await reservas.opciones(conn)
            ocupadas = await reservas.ocupadas_del_dia(conn, inicio.date())
        # Las mesas de la propia reserva no cuentan como ocupadas: puede quedarse en ellas.
        for m in r.mesas:
            ocupadas[m] = [p for p in ocupadas.get(m, []) if p != (r.inicio, r.fin)]

        if inicio not in inicios(inicio.date(), dia, datetime.now(TZ)):
            return f"No se puede {cuando(inicio)}: fuera de horario o ya pasado. Usa buscar_huecos."
        # Si no pide zona, se intenta mantener la que tenía y si no, cualquiera.
        opcion = mesas_para(inicio, personas, dia.duracion, opciones, ocupadas, zona or r.zona)
        if opcion is None and zona is None:
            opcion = mesas_para(inicio, personas, dia.duracion, opciones, ocupadas)
        if opcion is None:
            return f"No hay mesa para {personas} {cuando(inicio)}" + (f" en {zona}." if zona else ".")

        respuesta = interrupt(
            f"¿Cambio tu reserva #{r.id} ({r.comensales} {cuando(r.inicio)}) a {personas} {cuando(inicio)}"
            + (f", en {opcion.zona}" if opcion.zona != r.zona or zona else "")
            + "? Responde sí o no."
        )
        if not es_si(respuesta, SI_AL_MODIFICAR):
            return f"El cliente no ha confirmado. Ha respondido: «{respuesta}». La reserva sigue como estaba."

        try:
            async with pool.connection() as conn:
                await reservas.mover(conn, r.id, opcion, inicio, dia.duracion, personas)
        except MesaOcupada:
            return "Justo se acaba de ocupar esa mesa. Ofrece otra hora con buscar_huecos."
        calendario.en_segundo_plano(calendario.reflejar(pool.connection, r.id))
        return f"Reserva #{r.id} cambiada: {personas} personas {cuando(inicio)}, {opcion.zona}."

    @tool
    async def valorar(nota: int, config: RunnableConfig, comentario: str = "") -> str:
        """Guarda la valoración del cliente después de que el restaurante le preguntara qué tal la cena.

        nota: del 1 al 5. comentario: lo que haya contado, con sus palabras; vacío si no dice nada.
        """
        if not 1 <= nota <= 5:
            return "La nota tiene que ser del 1 al 5. Pregúntale de nuevo."
        async with pool.connection() as conn:
            reserva_id = await reservas.valorar(conn, config["configurable"]["chat_id"], nota, comentario.strip()[:500])
        if reserva_id is None:
            return "No hay ninguna cena pendiente de valorar (o ya la valoró). No hace falta guardar nada."
        return f"Valoración guardada ({nota}/5) en la reserva #{reserva_id}. Dale las gracias."

    return [buscar_huecos, mis_reservas, reservar, cancelar_reserva, modificar_reserva, valorar]
