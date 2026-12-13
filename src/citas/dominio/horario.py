"""Horario del restaurante.

Lógica pura: no sabe nada de la BD ni de Telegram, así que se testea sola (tests/test_horario.py).
Qué días se abre, en qué turnos y a qué horas puede empezar una reserva. Las mesas van en mesas.py.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Madrid")
PASO = timedelta(minutes=15)  # cada cuánto puede empezar una reserva.

Turno = tuple[time, time]  # (abre, cierra); si cierra <= abre, cierra al día siguiente (p. ej. 20:00-00:00)


@dataclass(frozen=True)
class Dia:
    """Cómo funciona el restaurante un día concreto."""

    turnos: tuple[Turno, ...]  # vacío = cerrado
    duracion: timedelta  # lo que dura cada reserva


@dataclass(frozen=True)
class Cambio:
    """Lo que el jefe cambia para una fecha concreta. None = se queda como estaba."""

    turnos: tuple[Turno, ...] | None = None  # () = cerrar ese día
    duracion: timedelta | None = None


_DUR_RESERVA = timedelta(minutes=90)
_ABIERTO = Dia(turnos=((time(8), time(17)), (time(20), time(0))), duracion=_DUR_RESERVA)
_CERRADO = Dia(turnos=(), duracion=_DUR_RESERVA)

# Horario por defecto, si el jefe no ha configurado el mes. Claves: 0 = lunes ... 6 = domingo.
DEFECTO: dict[int, Dia] = {0: _CERRADO} | {d: _ABIERTO for d in range(1, 7)}


def horario_del_dia(fecha: date, plantilla: dict[int, Dia] | None, cambio: Cambio | None) -> Dia:
    """Cambio de esa fecha > plantilla del mes > horario por defecto."""
    base = (plantilla if plantilla is not None else DEFECTO).get(fecha.weekday(), _CERRADO)
    if cambio is None:
        return base
    return Dia(
        turnos=base.turnos if cambio.turnos is None else cambio.turnos,
        duracion=cambio.duracion or base.duracion,
    )


def _tramos(fecha: date, dia: Dia) -> list[tuple[datetime, datetime]]:
    """Los turnos de ese día como fechas completas. Si cierra <= abre, cierra al día siguiente."""
    out = []
    for abre, cierra in dia.turnos:
        t0, t1 = datetime.combine(fecha, abre, TZ), datetime.combine(fecha, cierra, TZ)
        out.append((t0, t1 + timedelta(days=1) if t1 <= t0 else t1))
    return out


def inicios(fecha: date, dia: Dia, ahora: datetime) -> list[datetime]:
    """Horas a las que se puede empezar una reserva ese día, sin mirar mesas."""
    out = []
    for t, fin in _tramos(fecha, dia):
        while t + dia.duracion <= fin:  # la reserva tiene que acabar antes del cierre
            if t > ahora:
                out.append(t)
            t += PASO
    return out


def cabe(fecha: date, dia: Dia, inicio: datetime, fin: datetime) -> bool:
    """¿Una reserva [inicio, fin) de esa fecha cae entera dentro de algún turno?

    Sirve para avisar al jefe: si cambia el horario, qué reservas ya hechas quedarían fuera.
    """
    return any(t0 <= inicio and fin <= t1 for t0, t1 in _tramos(fecha, dia))

