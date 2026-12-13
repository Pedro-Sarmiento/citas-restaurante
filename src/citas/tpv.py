"""Caja (TPV) simulada para la demo: cierra un ticket y se lo manda a la web, como haría la caja de verdad.

    uv run python -m citas.tpv --mesa 5 --total 48.50 [--hora HH:MM] [--fecha AAAA-MM-DD] [--id T-123]

Sin --hora, ahora mismo. Sin --id, uno nuevo cada vez (repetir el mismo id prueba la idempotencia).
La web tiene que estar en marcha (uv run citas-web) con TPV_KEY en el .env; este script usa la misma clave.
"""

import argparse
import json
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, time

from citas import config
from citas.dominio.horario import TZ


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mesa", type=int, required=True)
    p.add_argument("--total", required=True, help="importe en euros, p. ej. 48.50")
    p.add_argument("--hora", type=time.fromisoformat, help="HH:MM de cierre; por defecto, ahora")
    p.add_argument("--fecha", type=date.fromisoformat, help="AAAA-MM-DD; por defecto, hoy")
    p.add_argument("--id", default=None, help="id del ticket; por defecto, uno nuevo")
    p.add_argument("--url", default=f"http://localhost:{config.WEB_PORT}")
    a = p.parse_args()

    ahora = datetime.now(TZ)
    cerrado = datetime.combine(a.fecha or ahora.date(), a.hora or ahora.time().replace(microsecond=0), TZ)
    ticket = {"id": a.id or f"T-{uuid.uuid4().hex[:8]}", "mesa": a.mesa, "cerrado": cerrado.isoformat(), "total": a.total}
    peticion = urllib.request.Request(
        f"{a.url}/tpv/ticket",
        data=json.dumps(ticket).encode(),
        headers={"Content-Type": "application/json", "X-TPV-Key": config.TPV_KEY},
        method="POST",
    )
    try:
        with urllib.request.urlopen(peticion) as r:
            respuesta = json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"La web ha respondido {e.code}: {e.read().decode()}") from None
    except urllib.error.URLError as e:
        raise SystemExit(f"No se puede llegar a {a.url} ({e.reason}). ¿Está en marcha uv run citas-web?") from None
    reserva = f"reserva #{respuesta['reserva']}" if respuesta["reserva"] else "sin reserva (cliente sin reservar)"
    print(f"Ticket {respuesta['ticket']}: mesa {a.mesa}, {a.total} €, {cerrado:%d/%m %H:%M} → {reserva}")


if __name__ == "__main__":
    main()
