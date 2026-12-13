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



def test_ticket_de_la_caja(en_bd, monkeypatch):
    from citas import config

    def ticket(**cambios) -> dict:
        return {"id": "T-1", "mesa": 12, "cerrado": "2027-02-02T22:40:00+01:00", "total": "48.50"} | cambios

    async def prueba(conn):
        async with await cliente(conn) as web:
            monkeypatch.setattr(config, "TPV_KEY", "")
            assert (await web.post("/tpv/ticket", json=ticket(), headers={"X-TPV-Key": ""})).status_code == 404

            monkeypatch.setattr(config, "TPV_KEY", "clave-caja")
            assert (await web.post("/tpv/ticket", json=ticket())).status_code == 401
            assert (await web.post("/tpv/ticket", json=ticket(), headers={"X-TPV-Key": "otra"})).status_code == 401

            caja = {"X-TPV-Key": "clave-caja"}
            rid = (await web.post("/api/reservas", json=pedir([12]))).json()["id"]  # 21:00–22:30 en la mesa 12
            r = await web.post("/tpv/ticket", json=ticket(), headers=caja)
            assert (r.status_code, r.json()) == (201, {"ticket": "T-1", "reserva": rid})
            r = await web.post("/tpv/ticket", json=ticket(), headers=caja)
            assert (r.status_code, r.json()) == (200, {"ticket": "T-1", "reserva": rid})  # reenviado: no se duplica

            r = await web.post("/tpv/ticket", json=ticket(id="T-2", mesa=3), headers=caja)
            assert (r.status_code, r.json()["reserva"]) == (201, None)  # vino sin reservar
            assert (await web.post("/tpv/ticket", json=ticket(id="T-3", mesa=99), headers=caja)).status_code == 400
            assert (await web.post("/tpv/ticket", json=ticket(id="T-4", total="abc"), headers=caja)).status_code == 400
            assert (await web.post("/tpv/ticket", json=ticket(id="T-5", total="-1"), headers=caja)).status_code == 400

    en_bd(prueba)


def test_web_bloquea_por_no_shows_y_aplica_descuento(en_bd):
    from tests.test_datos_tickets import DIA as PASADO
    from tests.test_datos_tickets import reserva, sin_reservar

    async def prueba(conn):
        for i in range(3):  # tres días con la caja funcionando y "ana" sin aparecer
            dia = PASADO + timedelta(days=i)
            await sin_reservar(conn, dia)
            await reserva(conn, dia, chat_id=None, email="ana@ejemplo.es")
        for i in range(10):  # diez cenas de "luis", todas con ticket
            await reserva(conn, PASADO - timedelta(days=i + 1), chat_id=None, email="luis@ejemplo.es", ticket=True)

        async with await cliente(conn) as web:
            r = await web.post("/api/reservas", json=pedir([1]))
            assert r.status_code == 403 and "910 000 000" in r.json()["error"]

            once = await web.post("/api/reservas", json=pedir([1], email="Luis@ejemplo.es"))
            assert (once.status_code, once.json()["descuento"]) == (201, 20)  # la 11.ª
            doce = await web.post("/api/reservas", json=pedir([2], email="luis@ejemplo.es"))
            assert doce.json()["descuento"] == 0  # la 12.ª ya no

        assert (await reservas.una(conn, once.json()["id"])).descuento == 20  # queda guardado en la reserva

    en_bd(prueba)
