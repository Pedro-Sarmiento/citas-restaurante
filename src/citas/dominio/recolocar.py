"""Dónde mover las reservas que se quedan fuera cuando el jefe cambia el horario.

Lógica pura, como el resto del dominio: recibe el horario nuevo de cada día y lo que está ocupado.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from citas.dominio.horario import Dia, inicios
from citas.dominio.mesas import Opcion, Periodo, Reserva, mesas_para

DIAS_MAXIMOS = 7  # si no hay sitio en la semana siguiente, la reserva se cancela


@dataclass(frozen=True)
class Movimiento:
    """Qué pasa con una reserva afectada. inicio None = no hay sitio: se cancela."""

    reserva: Reserva
    inicio: datetime | None = None
    duracion: timedelta | None = None
    opcion: Opcion | None = None


def hueco_mas_cercano(
    reserva: Reserva,
    dias: dict[date, Dia],
    opciones: list[Opcion],
    ocupadas: dict[int, list[Periodo]],
    ahora: datetime,
) -> Movimiento:
    """El hueco libre más cercano a la hora original de la reserva.

    Orden: primero ese mismo día, a la hora más cercana (antes o después); si no hay, los días siguientes a la hora
    más parecida, hasta DIAS_MAXIMOS. A la misma hora se prefiere la zona que tenía; si no, cualquiera.
    """
    for delta in range(DIAS_MAXIMOS + 1):
        fecha = reserva.inicio.date() + timedelta(days=delta)
        dia = dias.get(fecha)
        if dia is None:
            continue
        objetivo = datetime.combine(fecha, reserva.inicio.timetz())  # la misma hora del reloj, ese día
        for t in sorted(inicios(fecha, dia, ahora), key=lambda t: abs(t - objetivo)):
            for zona in (reserva.zona, None):
                opcion = mesas_para(t, reserva.comensales, dia.duracion, opciones, ocupadas, zona)
                if opcion:
                    return Movimiento(reserva, t, dia.duracion, opcion)
    return Movimiento(reserva)


def recolocar(
    afectadas: list[Reserva],
    dias: dict[date, Dia],
    opciones: list[Opcion],
    ocupadas: dict[int, list[Periodo]],
    ahora: datetime,
) -> list[Movimiento]:
    """Decide qué hacer con cada reserva afectada, una detrás de otra.

    Las afectadas dejan libres sus mesas actuales (se van a mover) y cada una que se recoloca ocupa su sitio nuevo,
    para que dos reservas no acaben en la misma mesa. Primero las más antiguas (id menor): quien reservó antes elige
    antes.
    """
    libres = {m: list(ps) for m, ps in ocupadas.items()}  # copia: no se toca lo que nos pasan
    for r in afectadas:
        for m in r.mesas:
            if (r.inicio, r.fin) in libres.get(m, []):
                libres[m].remove((r.inicio, r.fin))

    movimientos = []
    for r in sorted(afectadas, key=lambda r: r.id):
        mov = hueco_mas_cercano(r, dias, opciones, libres, ahora)
        if mov.opcion:
            for m in mov.opcion.mesas:
                libres.setdefault(m, []).append((mov.inicio, mov.inicio + mov.duracion))
        movimientos.append(mov)
    return movimientos
