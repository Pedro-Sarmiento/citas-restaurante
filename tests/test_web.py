"""Tests de la API de la web contra Postgres (se saltan si no está levantado)."""

from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta

import httpx

from citas.datos import reservas
from citas.datos.horario import guardar_cambio
from citas.dominio.horario import TZ, Cambio
from citas.web.app import crear_app

DIA = date(2027, 2, 2)
INICIO = "2027-02-02T21:00:00+01:00"


async def cliente(conn) -> httpx.AsyncClient:
    @asynccontextmanager
    async def conexion():
        yield conn

    # Horario fijo ese día, pase lo que pase con la plantilla del mes.
    await guardar_cambio(conn, DIA, Cambio(((time(20), time(0)),), timedelta(minutes=90)))
    transporte = httpx.ASGITransport(app=crear_app(conexion))
    return httpx.AsyncClient(transport=transporte, base_url="http://test")


def pedir(mesas, **cambios) -> dict:
    return {"inicio": INICIO, "personas": 2, "mesas": mesas, "nombre": "Ana", "email": "ana@ejemplo.es"} | cambios


def test_horas_y_mesas_libres(en_bd):
    async def prueba(conn):
        async with await cliente(conn) as web:
            dia = (await web.get("/api/dia", params={"fecha": DIA, "personas": 2})).json()
            assert dia["cerrado"] is False
            assert dia["horas"][0]["hora"] == "20:00" and dia["horas"][-1]["hora"] == "22:30"
            assert {"hora": "21:00", "inicio": INICIO} in dia["horas"]

            opciones = (await web.get("/api/mesas", params={"inicio": INICIO, "personas": 2})).json()["opciones"]
            assert opciones[0]["mesas"] == [1]  # la que elegiría el bot
            assert all(o["plazas"] <= 4 for o in opciones)  # una pareja no ve la mesa de 8

            terraza = (await web.get("/api/mesas", params={"inicio": INICIO, "personas": 2, "zona": "terraza"})).json()
            assert {o["zona"] for o in terraza["opciones"]} == {"terraza"}

    en_bd(prueba)


def test_reservar_por_email_y_la_mesa_deja_de_estar_libre(en_bd):
    async def prueba(conn):
        async with await cliente(conn) as web:
            r = await web.post("/api/reservas", json=pedir([12]))
            assert r.status_code == 201, r.text
            assert r.json()["zona"] == "terraza"

            otra = await web.post("/api/reservas", json=pedir([12], email="luis@ejemplo.es"))
            assert otra.status_code == 409

            opciones = (await web.get("/api/mesas", params={"inicio": INICIO, "personas": 2})).json()["opciones"]
            assert [12] not in [o["mesas"] for o in opciones]

        desde = datetime.combine(DIA, time(), TZ)
        guardada = [x for x in await reservas.entre(conn, desde, desde + timedelta(days=1)) if x.id == r.json()["id"]][0]
        assert (guardada.chat_id, guardada.email, guardada.mesas) == (None, "ana@ejemplo.es", (12,))

    en_bd(prueba)


def test_lo_que_no_vale_se_rechaza(en_bd):
    async def prueba(conn):
        async with await cliente(conn) as web:
            assert (await web.post("/api/reservas", json=pedir([1], email="no-es-un-email"))).status_code == 400
            assert (await web.post("/api/reservas", json=pedir([1], nombre="  "))).status_code == 400
            assert (await web.post("/api/reservas", json=pedir([11]))).status_code == 409  # mesa de 8 para dos
            assert (await web.post("/api/reservas", json=pedir([1], inicio="2027-02-02T17:00"))).status_code == 400
            assert (await web.get("/api/dia", params={"fecha": "ayer", "personas": 2})).status_code == 400

    en_bd(prueba)

