"""Las herramientas del agente del jefe: ver y cambiar el horario, y ver las reservas.

Igual que las de clientes: devuelven texto para el LLM y todo lo que escribe pide confirmación con interrupt().
Antes de confirmar se avisa de las reservas ya hechas que quedarían fuera del horario nuevo. No se cancelan solas:
lo decide el jefe.
"""

from datetime import date, datetime, time, timedelta

from langchain_core.tools import BaseTool, tool
from langgraph.types import interrupt
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from citas.agentes.comun import DIAS, MESES, cuando, es_si
from citas.datos import horario as horario_bd
from citas.datos import reservas
from citas.datos.reservas import Reserva
from citas.dominio.horario import DEFECTO, TZ, Cambio, Dia, Turno, cabe, horario_del_dia

SI_AL_GUARDAR = frozenset({"guarda", "guardalo", "aplica", "aplicalo", "cambialo", "cambia", "hazlo"})


class DiaNuevo(BaseModel):
    """Cómo queda un día de la semana en la plantilla del mes."""

    dia_semana: int = Field(ge=0, le=6, description="0 = lunes, 1 = martes ... 6 = domingo")
    turnos: list[tuple[str, str]] = Field(
        description='Turnos de apertura en HH:MM, p. ej. [["13:00", "16:00"], ["20:00", "00:00"]]. [] = cerrado.'
    )
    duracion_min: int | None = Field(
        default=None, ge=15, le=300, description="Minutos que dura cada reserva. Vacío = la que ya tenía."
    )


# --- Texto para el jefe -------------------------------------------------------------------------------------------


def _turnos_texto(turnos: tuple[Turno, ...]) -> str:
    return " y ".join(f"{a:%H:%M}–{c:%H:%M}" for a, c in turnos)


def describir_dia(dia: Dia) -> str:
    if not dia.turnos:
        return "cerrado"
    return f"{_turnos_texto(dia.turnos)}, reservas de {int(dia.duracion.total_seconds() // 60)} min"


def describir_cambio(cambio: Cambio) -> str:
    if cambio.turnos == ():
        return "cerrado"
    partes = ["horario de siempre" if cambio.turnos is None else _turnos_texto(cambio.turnos)]
    if cambio.duracion:
        partes.append(f"reservas de {int(cambio.duracion.total_seconds() // 60)} min")
    return ", ".join(partes)


def _aviso(afectadas: list[Reserva]) -> str:
    if not afectadas:
        return ""
    lineas = "\n".join(f"  · #{r.id} {r.nombre}, {r.comensales} pers., {cuando(r.inicio)}" for r in afectadas)
    return (
        f"\nOjo: {len(afectadas)} reserva(s) ya hecha(s) quedarían fuera del horario nuevo:\n{lineas}\n"
        "No se cancelan solas; habría que avisar a esos clientes."
    )


# --- Entrada del LLM -> tipos del dominio -------------------------------------------------------------------------


def _mes(texto: str) -> date:
    """"2027-02" -> date(2027, 2, 1). Lanza ValueError si no es válido."""
    return date.fromisoformat(texto[:7] + "-01")


def _ultimo_dia(mes: date) -> date:
    return (mes.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _turnos(pares: list[tuple[str, str]]) -> tuple[Turno, ...]:
    """[("13:00", "16:00")] -> ((time(13), time(16)),). Lanza ValueError si una hora no es válida."""
    out = tuple((time.fromisoformat(a), time.fromisoformat(c)) for a, c in pares)
    if any(a == c for a, c in out):
        raise ValueError("un turno no puede abrir y cerrar a la misma hora")
    return out


def _inicio_del_dia(mes: date) -> datetime:
    return datetime.combine(mes, time(0), TZ)


async def _afectadas(
    conn: AsyncConnection,
    desde: date,
    hasta: date,
    plantilla: dict[int, Dia] | None,
    cambios: dict[date, Cambio],
) -> list[Reserva]:
    """Reservas futuras entre desde y hasta (incluidos) que no cabrían con esa plantilla y esos cambios."""
    inicio = max(datetime.combine(desde, time(0), TZ), datetime.now(TZ))
    fin = datetime.combine(hasta + timedelta(days=1), time(0), TZ)
    return [
        r
        for r in await reservas.entre(conn, inicio, fin)
        if not cabe(r.inicio.date(), horario_del_dia(r.inicio.date(), plantilla, cambios.get(r.inicio.date())), r.inicio, r.fin)
    ]


def _confirmar(pregunta: str) -> str | None:
    """Pausa el grafo para que el jefe confirme. Devuelve None si confirma o el texto de su respuesta si no."""
    respuesta = interrupt(pregunta + "\n¿Lo guardo? Responde sí o no.")
    return None if es_si(respuesta, SI_AL_GUARDAR) else respuesta


def crear_herramientas_jefe(pool: AsyncConnectionPool) -> list[BaseTool]:
    """Crea las herramientas del jefe con acceso a la BD (pool llega desde main.py)."""

    @tool
    async def ver_horario(mes: str) -> str:
        """Horario de un mes: plantilla semanal y cambios de días concretos. mes: AAAA-MM."""
        try:
            m = _mes(mes)
        except ValueError:
            return "Mes no válido: usa el formato AAAA-MM."
        async with pool.connection() as conn:
            plantilla = await horario_bd.plantilla(conn, m)
            cambios = await horario_bd.cambios(conn, m, _ultimo_dia(m))
        origen = "plantilla propia" if plantilla else "sin configurar: se usa el horario por defecto"
        lineas = [f"{MESES[m.month - 1].capitalize()} {m.year} ({origen}):"]
        lineas += [f"- {DIAS[d]}: {describir_dia(dia)}" for d, dia in sorted((plantilla or DEFECTO).items())]
        if cambios:
            lineas.append("Cambios de días concretos:")
            lineas += [
                f"- {DIAS[f.weekday()]} {f:%d/%m}: {describir_cambio(c)}" + (f" ({motivo})" if motivo else "")
                for f, (c, motivo) in cambios.items()
            ]
        return "\n".join(lineas)

    @tool
    async def cambiar_plantilla(mes: str, dias: list[DiaNuevo]) -> str:
        """Cambia el horario semanal de un mes entero. Pide confirmación al jefe antes de guardar.

        mes: AAAA-MM. dias: solo los días de la semana que cambian; el resto se queda como estaba (o como el
        horario por defecto si el mes no estaba configurado).
        """
        try:
            m = _mes(mes)
            nuevos = {d.dia_semana: d for d in dias}
            turnos = {d: _turnos(nuevos[d].turnos) for d in nuevos}
        except ValueError as e:
            return f"Datos no válidos ({e}). Meses en AAAA-MM y horas en HH:MM."
        if _ultimo_dia(m) < datetime.now(TZ).date():
            return "Ese mes ya ha pasado."

        async with pool.connection() as conn:
            base = await horario_bd.plantilla(conn, m) or DEFECTO
            nueva = dict(base)
            for d, dn in nuevos.items():
                duracion = timedelta(minutes=dn.duracion_min) if dn.duracion_min else base[d].duracion
                nueva[d] = Dia(turnos[d], duracion)
            cambios = {f: c for f, (c, _) in (await horario_bd.cambios(conn, m, _ultimo_dia(m))).items()}
            afectadas = await _afectadas(conn, m, _ultimo_dia(m), nueva, cambios)

        resumen = "\n".join(
            f"- {DIAS[d]}: {describir_dia(base[d])} → {describir_dia(nueva[d])}"
            for d in sorted(nuevos) if nueva[d] != base[d]
        )
        if not resumen:
            return "No cambia nada respecto a lo que ya hay."
        no = _confirmar(f"Horario de {MESES[m.month - 1]} {m.year}:\n{resumen}{_aviso(afectadas)}")
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha guardado nada."

        async with pool.connection() as conn:
            await horario_bd.guardar_plantilla(conn, m, nueva)
        return f"Guardado el horario de {MESES[m.month - 1]} {m.year}."

    @tool
    async def cambiar_dia(
        fecha: str,
        cerrar: bool = False,
        turnos: list[tuple[str, str]] | None = None,
        duracion_min: int | None = None,
        motivo: str = "",
    ) -> str:
        """Cambia el horario de un día concreto sin tocar el resto del mes. Pide confirmación antes de guardar.

        fecha: AAAA-MM-DD. cerrar: true para cerrar ese día. turnos: turnos nuevos en HH:MM, p. ej.
        [["20:00", "00:00"]]; vacío = los de siempre. duracion_min: minutos de cada reserva ese día; vacío = la de
        siempre. motivo: por qué (avería, evento, un camarero más...).
        """
        try:
            f = date.fromisoformat(fecha)
            nuevos_turnos = None if turnos is None else _turnos(turnos)
        except ValueError as e:
            return f"Datos no válidos ({e}). Fechas en AAAA-MM-DD y horas en HH:MM."
        if f < datetime.now(TZ).date():
            return "Ese día ya ha pasado."
        if not cerrar and nuevos_turnos is None and duracion_min is None:
            return "No has indicado qué cambia ese día (cerrar, turnos o duración)."
        cambio = Cambio(
            turnos=() if cerrar else nuevos_turnos,
            duracion=timedelta(minutes=duracion_min) if duracion_min else None,
        )

        async with pool.connection() as conn:
            plantilla = await horario_bd.plantilla(conn, f.replace(day=1))
            antes = await horario_bd.horario(conn, f)
            afectadas = await _afectadas(conn, f, f, plantilla, {f: cambio})
        despues = horario_del_dia(f, plantilla, cambio)

        no = _confirmar(
            f"{DIAS[f.weekday()].capitalize()} {f:%d/%m}: {describir_dia(antes)} → {describir_dia(despues)}"
            + (f" ({motivo})" if motivo else "")
            + _aviso(afectadas)
        )
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha guardado nada."

        async with pool.connection() as conn:
            await horario_bd.guardar_cambio(conn, f, cambio, motivo)
        return f"Guardado el cambio del {DIAS[f.weekday()]} {f:%d/%m}."

    @tool
    async def quitar_cambio(fecha: str) -> str:
        """Quita el cambio de un día concreto: ese día vuelve al horario del mes. Pide confirmación. fecha: AAAA-MM-DD."""
        try:
            f = date.fromisoformat(fecha)
        except ValueError:
            return "Fecha no válida: usa el formato AAAA-MM-DD."
        async with pool.connection() as conn:
            if f not in await horario_bd.cambios(conn, f, f):
                return f"El {DIAS[f.weekday()]} {f:%d/%m} no tiene ningún cambio."
            plantilla = await horario_bd.plantilla(conn, f.replace(day=1))
            antes = await horario_bd.horario(conn, f)
            afectadas = await _afectadas(conn, f, f, plantilla, {})
        despues = horario_del_dia(f, plantilla, None)

        no = _confirmar(
            f"{DIAS[f.weekday()].capitalize()} {f:%d/%m} vuelve al horario del mes: "
            f"{describir_dia(antes)} → {describir_dia(despues)}" + _aviso(afectadas)
        )
        if no is not None:
            return f"El jefe no ha confirmado. Ha respondido: «{no}». No se ha cambiado nada."

        async with pool.connection() as conn:
            await horario_bd.borrar_cambio(conn, f)
        return f"El {DIAS[f.weekday()]} {f:%d/%m} vuelve al horario del mes."

    @tool
    async def reservas_del_dia(fecha: str) -> str:
        """Todas las reservas de un día, de todos los clientes. fecha: AAAA-MM-DD."""
        try:
            f = date.fromisoformat(fecha)
        except ValueError:
            return "Fecha no válida: usa el formato AAAA-MM-DD."
        async with pool.connection() as conn:
            lista = await reservas.entre(conn, _inicio_del_dia(f), _inicio_del_dia(f + timedelta(days=1)))
        if not lista:
            return f"No hay reservas el {DIAS[f.weekday()]} {f:%d/%m}."
        return "\n".join(
            f"#{r.id} {r.inicio:%H:%M} · {r.nombre}, {r.comensales} pers. · mesa {'+'.join(map(str, r.mesas))} "
            f"({r.zona})" + (f" · {r.notas}" if r.notas else "")
            for r in lista
        )

    return [ver_horario, cambiar_plantilla, cambiar_dia, quitar_cambio, reservas_del_dia]
