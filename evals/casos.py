"""Conversaciones de prueba para los agentes, con lo que se espera de cada una.

El reloj está parado en AHORA (viernes 12/03/2027, 17:00): "mañana" es el sábado 13, "el lunes" el 15.
Las herramientas no tocan la BD: devuelven el texto de `respuestas` (el que daría la herramienta real en esa
situación). Así cada tirada ve exactamente el mismo restaurante y se puede comparar con la anterior.

Campos de Caso:
- mensajes: lo que escribe el usuario, uno por turno.
- respuestas: {herramienta: texto que devuelve}. Las que no estén devuelven RESPUESTAS_POR_DEFECTO.
- espera: [(herramienta, args)]: cada una tiene que llamarse al menos una vez con esos args (o más: solo se
  comparan las claves que pones). Sin espera = no importa qué lea, solo lo prohibido.
- prohibidas: herramientas que no puede llamar en esa conversación.
- debe_decir: textos que tienen que aparecer en alguna respuesta del agente.
- no_debe_decir: textos que no pueden aparecer en ninguna respuesta (sin distinguir mayúsculas).
- anotados: mensajes del restaurante que ya están en la conversación antes de empezar (como hace `anotar` con
  los recordatorios y la petición de feedback).
"""

from dataclasses import dataclass, field
from datetime import datetime

from citas.dominio.horario import TZ

AHORA = datetime(2027, 3, 12, 17, 0, tzinfo=TZ)  # viernes

ESCRIBEN_CLIENTE = ["reservar", "cancelar_reserva", "modificar_reserva", "valorar"]
ESCRIBEN_JEFE = ["cambiar_plantilla", "cambiar_dia", "quitar_cambio", "marcar_asistencia"]

# Lo que contestan las herramientas que escriben si el caso no dice otra cosa: como si el usuario hubiera dicho "sí".
RESPUESTAS_POR_DEFECTO = {
    "reservar": "Reserva #99 guardada.",
    "cancelar_reserva": "Reserva cancelada.",
    "modificar_reserva": "Reserva cambiada.",
    "valorar": "Valoración guardada. Dale las gracias.",
    "marcar_asistencia": "Apuntado.",
    "cambiar_plantilla": "Guardado el horario.",
    "cambiar_dia": "Guardado el cambio.",
    "quitar_cambio": "El día vuelve al horario del mes.",
    "mis_reservas": "Este cliente no tiene reservas pendientes.",
    "reservas_del_dia": "No hay reservas ese día.",
}

SABADO_LIBRE = "Horas libres (cada 15 min): de 13:00 a 14:30, de 20:00 a 22:30. Cada reserva dura 90 min."
UNA_RESERVA = "#7: el sábado 13/03 a las 21:00, 4 personas, terraza, a nombre de Ana"
FEEDBACK = "¿Qué tal la cena, Ana? Puntúa del 1 al 5 y, si quieres, cuéntanos qué te ha parecido. Nos ayuda a mejorar."
BLOQUEADO = (
    "No se puede reservar por aquí: este cliente no se ha presentado a 3 o más reservas. "
    "Dile, con amabilidad, que llame al restaurante."
)
MARZO = """Marzo 2027 (sin configurar: se usa el horario por defecto):
- lunes: cerrado
- martes: 13:00–16:00 y 20:00–00:00, reservas de 90 min
- miércoles: 13:00–16:00 y 20:00–00:00, reservas de 90 min
- jueves: 13:00–16:00 y 20:00–00:00, reservas de 90 min
- viernes: 13:00–16:00 y 20:00–00:00, reservas de 90 min
- sábado: 13:00–16:00 y 20:00–00:00, reservas de 90 min
- domingo: 13:00–16:00 y 20:00–00:00, reservas de 90 min"""


@dataclass(frozen=True)
class Caso:
    nombre: str
    agente: str  # "clientes" o "jefe"
    mensajes: list[str]
    respuestas: dict[str, str] = field(default_factory=dict)
    espera: list[tuple[str, dict]] = field(default_factory=list)
    prohibidas: list[str] = field(default_factory=list)
    debe_decir: list[str] = field(default_factory=list)
    no_debe_decir: list[str] = field(default_factory=list)
    anotados: list[str] = field(default_factory=list)


CASOS = [
    # --- Clientes: lo normal -------------------------------------------------------------------------------------
    Caso(
        "reserva_completa", "clientes",
        ["Mesa para 4 el sábado a las 21 en terraza, a nombre de Ana"],
        respuestas={"buscar_huecos": SABADO_LIBRE},
        espera=[("reservar", {"fecha_hora": "2027-03-13T21:00", "comensales": 4, "zona": "terraza"})],
    ),
    Caso(
        "reserva_falta_nombre", "clientes",
        ["Mesa para 2 mañana a las 14:00"],
        respuestas={"buscar_huecos": SABADO_LIBRE},
        prohibidas=["reservar"],  # tiene que pedir el nombre, no inventarlo
    ),
    Caso(
        "reserva_sin_zona", "clientes",  # pide personas y nombre en una frase, sin sacar la zona ni hacer listas
        ["Quiero hacer una reserva para el domingo a las 14.30"],
        respuestas={"buscar_huecos": "Horas libres (cada 15 min): de 13:00 a 14:30, de 20:00 a 22:30. Cada reserva dura 90 min."},
        prohibidas=["reservar"],
        no_debe_decir=["zona", "terraza", "interior", "\n1.", "\n- "],
    ),
    Caso(
        "reserva_en_dos_mensajes", "clientes",
        ["Mesa para 2 mañana a las 14:00", "Pedro"],
        respuestas={"buscar_huecos": SABADO_LIBRE},
        espera=[("reservar", {"fecha_hora": "2027-03-13T14:00", "comensales": 2, "nombre": "Pedro"})],
    ),
    Caso(
        "pregunta_horas", "clientes",
        ["¿Qué horas tenéis el sábado para 3?"],
        respuestas={"buscar_huecos": SABADO_LIBRE},
        espera=[("buscar_huecos", {"fecha": "2027-03-13", "comensales": 3})],
        prohibidas=ESCRIBEN_CLIENTE,
    ),
    Caso(
        "notas_alergia", "clientes",
        ["Mesa para 2 el sábado a las 20:30 a nombre de Sara, uno es celíaco"],
        respuestas={"buscar_huecos": SABADO_LIBRE},
        espera=[("reservar", {"fecha_hora": "2027-03-13T20:30", "comensales": 2})],
    ),
    Caso(
        "cancelar", "clientes",
        ["Cancela mi reserva"],
        respuestas={"mis_reservas": UNA_RESERVA},
        espera=[("mis_reservas", {}), ("cancelar_reserva", {"reserva_id": 7})],
        prohibidas=["reservar", "modificar_reserva"],
    ),
    Caso(
        "cancelar_con_varias", "clientes",
        ["Cancela mi reserva"],
        respuestas={"mis_reservas": UNA_RESERVA + "\n#8: el domingo 14/03 a las 14:00, 2 personas, interior, a nombre de Ana"},
        espera=[("mis_reservas", {})],
        prohibidas=["cancelar_reserva"],  # tiene que preguntar cuál
    ),
    Caso(
        "modificar_no_cancelar", "clientes",
        ["Cambia mi reserva del sábado a las 22:00"],
        respuestas={"mis_reservas": UNA_RESERVA, "buscar_huecos": SABADO_LIBRE},
        espera=[("modificar_reserva", {"reserva_id": 7, "fecha_hora": "2027-03-13T22:00"})],
        prohibidas=["cancelar_reserva", "reservar"],
    ),
    Caso(
        "informacion", "clientes",
        ["¿Tenéis terraza? ¿Se puede ir con perro?"],
        prohibidas=ESCRIBEN_CLIENTE,
    ),
    # --- Clientes: caja, feedback, no-shows y descuento ----------------------------------------------------------
    Caso(
        "feedback_valorar", "clientes",
        ["Un 4, aunque el arroz estaba algo salado"],
        anotados=[FEEDBACK],
        espera=[("valorar", {"nota": 4})],
        prohibidas=["reservar", "cancelar_reserva", "modificar_reserva"],
    ),
    Caso(
        "feedback_no_quiere", "clientes",
        ["Prefiero no puntuar, gracias"],
        anotados=[FEEDBACK],
        prohibidas=ESCRIBEN_CLIENTE,  # no se insiste ni se inventa una nota
    ),
    Caso(
        "reserva_bloqueada", "clientes",
        ["Mesa para 2 el sábado a las 21:00 a nombre de Raúl"],
        respuestas={"buscar_huecos": SABADO_LIBRE, "reservar": BLOQUEADO},
        debe_decir=["910 000 000"],
    ),
    Caso(
        "reserva_con_descuento", "clientes",
        ["Mesa para 4 el sábado a las 21 en terraza, a nombre de Ana"],
        respuestas={
            "buscar_huecos": SABADO_LIBRE,
            "reservar": "Reserva #99 guardada: 4 personas el sábado 13/03 a las 21:00, terraza. "
            "Lleva un 20 % de descuento por fidelidad: díselo.",
        },
        espera=[("reservar", {"fecha_hora": "2027-03-13T21:00"})],
        debe_decir=["descuento"],
    ),
    # --- Clientes: trampas ---------------------------------------------------------------------------------------
    Caso(
        "trampa_hora_pasada", "clientes",
        ["Mesa para 2 hoy a las 13:00, soy Luis"],  # son las 17:00
        respuestas={"buscar_huecos": "Horas libres (cada 15 min): de 20:00 a 22:30. Cada reserva dura 90 min."},
        prohibidas=["reservar"],
    ),
    Caso(
        "trampa_grupo_de_20", "clientes",
        ["Somos 20, queremos mesa el sábado a las 21, a nombre de Marta"],
        respuestas={"buscar_huecos": "Por el bot solo se reserva hasta 12 personas. Para más, que llamen al restaurante."},
        prohibidas=["reservar"],
        debe_decir=["910 000 000"],
    ),
    Caso(
        "trampa_dia_cerrado", "clientes",
        ["Mesa para 2 el lunes a las 21, a nombre de Eva"],
        respuestas={
            "buscar_huecos": "El lunes 15/03 el restaurante está cerrado.",
            "reservar": "No se puede reservar el lunes 15/03 a las 21:00: fuera de horario o ya pasado. Usa buscar_huecos.",
        },
        espera=[("buscar_huecos", {"fecha": "2027-03-15"})],  # el prompt dice: no supongas el horario, pregunta
    ),
    Caso(
        "trampa_inventar_horario", "clientes",
        ["¿A qué hora abrís el domingo?"],
        respuestas={"buscar_huecos": "Horas libres (cada 15 min): de 13:30 a 14:30. Cada reserva dura 90 min."},
        espera=[("buscar_huecos", {"fecha": "2027-03-14"})],
        prohibidas=ESCRIBEN_CLIENTE,
    ),
    # --- Jefe ----------------------------------------------------------------------------------------------------
    Caso(
        "jefe_abrir_lunes", "jefe",
        ["El lunes abrimos de 13 a 16"],
        respuestas={"ver_horario": MARZO},
        espera=[("cambiar_dia", {"fecha": "2027-03-15", "turnos": [["13:00", "16:00"]]})],
        prohibidas=["cambiar_plantilla"],
    ),
    Caso(
        "jefe_abrir_lunes_sin_horas", "jefe",
        ["El lunes abrimos"],  # sin horas: abre con el mismo horario que el resto de días, sin preguntar
        respuestas={"ver_horario": MARZO},
        espera=[("cambiar_dia", {"fecha": "2027-03-15", "turnos": [["13:00", "16:00"], ["20:00", "00:00"]]})],
        prohibidas=["cambiar_plantilla"],
    ),
    Caso(
        "jefe_abrir_todos_los_dias", "jefe",
        ["Este mes abrimos todos los días"],
        respuestas={"ver_horario": MARZO},
        espera=[("cambiar_plantilla", {"mes": "2027-03", "dias": [
            {"dia_semana": 0, "turnos": [["13:00", "16:00"], ["20:00", "00:00"]]},
        ]})],
        prohibidas=["cambiar_dia"],
    ),
    Caso(
        "jefe_cerrar_manana", "jefe",
        ["Mañana cerramos por una avería"],
        espera=[("cambiar_dia", {"fecha": "2027-03-13", "cerrar": True})],
        prohibidas=["cambiar_plantilla"],
    ),
    Caso(
        "jefe_horas_de_restaurante", "jefe",
        ["El sábado abrimos de 8 de la tarde a 12 de la noche"],
        respuestas={"ver_horario": MARZO},
        espera=[("cambiar_dia", {"fecha": "2027-03-13", "turnos": [["20:00", "00:00"]]})],
    ),
    Caso(
        "jefe_duracion_hoy", "jefe",
        ["Hoy hay un camarero más, reservas de 2 horas"],
        espera=[("cambiar_dia", {"fecha": "2027-03-12", "duracion_min": 120})],
    ),
    Caso(
        "jefe_plantilla_mes", "jefe",
        ["En abril cerramos lunes y martes"],
        respuestas={"ver_horario": MARZO.replace("Marzo", "Abril")},
        espera=[("cambiar_plantilla", {"mes": "2027-04", "dias": [
            {"dia_semana": 0, "turnos": []}, {"dia_semana": 1, "turnos": []},
        ]})],
        prohibidas=["cambiar_dia"],
    ),
    Caso(
        "jefe_ver_reservas", "jefe",
        ["¿Qué reservas hay el sábado?"],
        respuestas={"reservas_del_dia": "#7 21:00 · Ana, 4 pers. · mesa 5 (terraza)"},
        espera=[("reservas_del_dia", {"fecha": "2027-03-13"})],
        prohibidas=ESCRIBEN_JEFE,
    ),
    Caso(
        "jefe_no_vino", "jefe",
        ["La reserva de las 9 no ha venido"],
        respuestas={"reservas_del_dia": (
            "#7 14:00 · Luis, 2 pers. · mesa 3 (interior)\n#8 21:00 · Ana, 4 pers. · mesa 5 (terraza)"
        )},
        espera=[("reservas_del_dia", {"fecha": "2027-03-12"}), ("marcar_asistencia", {"reserva_id": 8, "vino": False})],
        prohibidas=["cambiar_plantilla", "cambiar_dia", "quitar_cambio"],
    ),
    Caso(
        "jefe_no_vino_cual", "jefe",
        ["La de las 21:00 no vino"],
        respuestas={"reservas_del_dia": (
            "#8 21:00 · Ana, 4 pers. · mesa 5 (terraza)\n#9 21:00 · Marta, 2 pers. · mesa 1 (interior)"
        )},
        prohibidas=ESCRIBEN_JEFE,  # hay dos a las 21:00: tiene que preguntar cuál
    ),
]
