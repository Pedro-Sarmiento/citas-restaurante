"""Quién vino, quién no se presentó y a quién toca descuento. Sale de los tickets de la caja, y el jefe manda.

Lógica pura: datos/ cuenta las reservas de un cliente y esto decide. Nunca lo decide el LLM.
"""

from dataclasses import dataclass

MAX_NO_SHOWS = 3  # con tantas reservas sin presentarse, ya no se puede reservar por bot ni por web
RESERVAS_PARA_DESCUENTO = 10  # cada 10 reservas a las que vino...
DESCUENTO = 20  # ...la siguiente lleva este % de descuento


@dataclass(frozen=True)
class Historial:
    """Las reservas pasadas de un cliente, ya contadas (datos.tickets.historial)."""

    vino: int  # reservas a las que vino: tienen ticket de la caja, o el jefe dijo que vino
    descontadas: int  # reservas que ya llevaron descuento (pasadas o futuras)
    no_shows: int  # el jefe dijo que no vino, o día de servicio acabado sin ticket con la caja funcionando


def bloqueado(h: Historial) -> bool:
    # ponytail: los no-shows no caducan; para perdonar uno, el jefe lo marca como «sí vino» (marcar_asistencia).
    return h.no_shows >= MAX_NO_SHOWS


def descuento(h: Historial) -> int:
    """% de descuento para la próxima reserva. Uno por cada RESERVAS_PARA_DESCUENTO a las que vino, ni más ni menos.

    Con 10 a las que vino y ninguna descontada, la 11 lleva descuento. Hecha esa, no hay otro hasta llegar a 20.
    """
    # ponytail: se decide al leer el historial, antes de guardar; dos reservas del mismo cliente a la vez podrían
    # llevarse las dos el descuento. Con un cliente que reserva de una en una no pasa; si importara, un lock por cliente.
    return DESCUENTO if h.vino // RESERVAS_PARA_DESCUENTO > h.descontadas else 0
