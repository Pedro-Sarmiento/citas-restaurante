"""Tests de citas.datos.horario contra el Postgres de docker compose (fixture en_bd en conftest.py)."""

from datetime import date, time, timedelta

from psycopg.types.json import Jsonb

from citas.datos.horario import horario

MARTES, MIERCOLES = date(2027, 2, 2), date(2027, 2, 3)


def test_horario_desde_bd(en_bd):
    async def prueba(conn):
        assert (await horario(conn, MARTES)).turnos[1] == (time(20), time(0))  # sin datos: defecto

        comida = Jsonb([["13:00", "16:00"]])
        for d in (1, 3, 4, 5, 6):  # febrero: cerrado lunes y miércoles
            await conn.execute("insert into plantillas values ('2027-02-01', %s, %s, 90)", (d, comida))
        assert (await horario(conn, MIERCOLES)).turnos == ()
        assert (await horario(conn, MARTES)).turnos == ((time(13), time(16)),)

        await conn.execute("insert into cambios (fecha, duracion_min) values (%s, 120)", (MARTES,))
        dia = await horario(conn, MARTES)
        assert dia.duracion == timedelta(hours=2) and dia.turnos == ((time(13), time(16)),)

    en_bd(prueba)


def test_guardar_y_borrar(en_bd):
    from citas.datos.horario import borrar_cambio, cambios, guardar_cambio, guardar_plantilla, plantilla
    from citas.dominio.horario import Cambio, Dia

    async def prueba(conn):
        febrero = date(2027, 2, 1)
        comida = Dia(((time(13), time(16)),), timedelta(minutes=90))
        cerrado = Dia((), timedelta(minutes=90))
        semana = {d: comida for d in range(7)} | {0: cerrado}
        await guardar_plantilla(conn, febrero, semana)
        assert await plantilla(conn, febrero) == semana
        await guardar_plantilla(conn, febrero, {d: cerrado for d in range(7)})  # sustituye, no duplica
        assert (await plantilla(conn, febrero))[3] == cerrado

        dos_horas = Cambio(duracion=timedelta(hours=2))
        await guardar_cambio(conn, MARTES, dos_horas, "un camarero más")
        await guardar_cambio(conn, MARTES, Cambio(turnos=()), "avería")  # sustituye al anterior
        assert await cambios(conn, febrero, date(2027, 2, 28)) == {MARTES: (Cambio(turnos=()), "avería")}
        assert await borrar_cambio(conn, MARTES) and not await borrar_cambio(conn, MARTES)

    en_bd(prueba)
