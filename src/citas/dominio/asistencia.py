"""Lo que se deduce de los tickets de la caja: quién vino, quién no se presentó y a quién toca descuento.

Lógica pura: datos/ cuenta las reservas de un cliente y esto decide. Nunca lo decide el LLM.
"""

from dataclasses import dataclass
from datetime import timedelta

# La cuenta se cierra después de la hora de fin de la reserva: un ticket hasta MARGEN_TICKET después del fin
# todavía es de esa reserva. Y una reserva sin ticket no cuenta como no presentada hasta pasado ese margen.
MARGEN_TICKET = timedelta(hours=1)
MAX_NO_SHOWS = 3  # con tantas reservas sin presentarse, ya no se puede reservar por bot ni por web
RESERVAS_PARA_DESCUENTO = 10  # cada 10 reservas con ticket...
DESCUENTO = 20  # ...la siguiente lleva este % de descuento


@dataclass(frozen=True)
class Historial:
    """Las reservas pasadas de un cliente, ya contadas (datos.tickets.historial)."""

    con_ticket: int  # reservas a las que vino: la caja les asoció un ticket
    descontadas: int  # reservas que ya llevaron descuento (pasadas o futuras)
    no_shows: int  # reservas terminadas sin ticket, en días en que la caja funcionaba


def bloqueado(h: Historial) -> bool:
    # ponytail: los no-shows no caducan; si el jefe perdona a alguien, hoy es un delete/update a mano en la BD.
    return h.no_shows >= MAX_NO_SHOWS


def descuento(h: Historial) -> int:
    """% de descuento para la próxima reserva. Uno por cada RESERVAS_PARA_DESCUENTO con ticket, ni más ni menos.

    Con 10 con ticket y ninguna descontada, la 11 lleva descuento. Hecha esa, no hay otro hasta llegar a 20.
    """
    # ponytail: se decide al leer el historial, antes de guardar; dos reservas del mismo cliente a la vez podrían
    # llevarse las dos el descuento. Con un cliente que reserva de una en una no pasa; si importara, un lock por cliente.
    return DESCUENTO if h.con_ticket // RESERVAS_PARA_DESCUENTO > h.descontadas else 0
