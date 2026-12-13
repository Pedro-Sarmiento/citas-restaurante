"""Qué mesa, o qué mesas juntas, se asigna a una reserva.

Lógica pura, como horario.py: quien la usa le pasa las opciones de mesa y lo que ya está ocupado.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from citas.dominio.horario import Dia, inicios

Zona = Literal["interior", "terraza"]
Periodo = tuple[datetime, datetime]  # [inicio, fin), igual que el tstzrange de Postgres


# Cuánto antes se recuerda una reserva al cliente. Si la reserva se hace (o se mueve) con menos antelación, cuenta
# como recordada desde el principio: el cliente acaba de confirmarla y un recordatorio sería ruido.
RECORDAR_ANTES = timedelta(hours=24)


@dataclass(frozen=True)
class Reserva:
    """Una reserva ya hecha, tal como la usa el resto del programa."""

    id: int
    chat_id: int | None  # de quién es, si reservó por Telegram: para avisarle si hay que moverla
    nombre: str
    comensales: int
    inicio: datetime  # en hora de Madrid
    fin: datetime
    mesas: tuple[int, ...]
    zona: Zona
    notas: str
    email: str | None = None  # si reservó por la web
    event_id: str | None = None  # su evento en Google Calendar, si ya se ha creado
    descuento: int = 0  # % por fidelidad (dominio.asistencia); lo aplica el camarero al cobrar


@dataclass(frozen=True)
class Opcion:
    """Una mesa suelta o una combinación de mesas que se pueden juntar."""

    mesas: tuple[int, ...]
    plazas: int
    zona: Zona


def mesas_para(
    inicio: datetime,
    comensales: int,
    duracion: timedelta,
    opciones: list[Opcion],
    ocupadas: dict[int, list[Periodo]],
    zona: Zona | None = None,
) -> Opcion | None:
    """La opción libre que mejor encaja, o None si no hay ninguna.

    Orden de preferencia:
      1. la que deja menos plazas vacías (para 4, una mesa de 4 antes que una de 6);
      2. a igualdad, la de menos mesas (no juntar mesas si una sola basta).
    ocupadas: {mesa_id: [periodos ya reservados]}. zona: None = al cliente le da igual.
    """
    fin = inicio + duracion

    def libre(mesa_id: int) -> bool:
        return all(fin <= ini or inicio >= f for ini, f in ocupadas.get(mesa_id, []))

    # ponytail: elige lo mejor para esta reserva, sin mirar el resto de la noche. Juntar dos mesas de 2 para
    # 4 personas puede dejar sin sitio a dos parejas que lleguen después; optimizar eso requiere prever la demanda.
    for o in sorted(opciones, key=lambda o: (o.plazas, len(o.mesas), o.mesas)):
        if o.plazas >= comensales and (zona is None or o.zona == zona) and all(libre(m) for m in o.mesas):
            return o
    return None


def elegibles(
    inicio: datetime,
    comensales: int,
    duracion: timedelta,
    opciones: list[Opcion],
    ocupadas: dict[int, list[Periodo]],
    zona: Zona | None = None,
) -> list[Opcion]:
    """Las opciones libres que el cliente puede elegir él mismo (en el plano de la web), en el orden de mesas_para.

    Caben y no desperdician: como mucho del tamaño libre siguiente al justo. Para 2 personas, mesas de 2 o de 4,
    nunca la de 8. La primera es siempre la que elegiría mesas_para, así que web y bot no se contradicen.
    """
    fin = inicio + duracion
    libres = sorted(
        (
            o
            for o in opciones
            if o.plazas >= comensales
            and (zona is None or o.zona == zona)
            and all(fin <= ini or inicio >= f for m in o.mesas for ini, f in ocupadas.get(m, []))
        ),
        key=lambda o: (o.plazas, len(o.mesas), o.mesas),
    )
    tamanos = sorted({o.plazas for o in libres})
    return [o for o in libres if o.plazas <= tamanos[min(1, len(tamanos) - 1)]] if libres else []


def huecos(
    fecha: date,
    comensales: int,
    dia: Dia,
    opciones: list[Opcion],
    ocupadas: dict[int, list[Periodo]],
    ahora: datetime,
    zona: Zona | None = None,
) -> list[datetime]:
    """Horas de ese día en las que hay sitio para ese número de comensales."""
    return [
        t
        for t in inicios(fecha, dia, ahora)
        if mesas_para(t, comensales, dia.duracion, opciones, ocupadas, zona) is not None
    ]
