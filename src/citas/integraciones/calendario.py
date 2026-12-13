"""Las reservas, reflejadas en Google Calendar mediante el MCP oficial de Google (calendarmcp.googleapis.com).

Calendar es un espejo: la verdad está en Postgres.

Autorización (OAuth), una sola vez:  uv run python -m citas.integraciones.calendario
Abre el navegador; al aceptar se guarda un refresh token en GOOGLE_TOKEN. Con él, el bot pide un access token
nuevo cada vez que caduca (duran 1 hora) sin volver a preguntar.
"""

from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from citas import config

PERMISOS = [
    "https://www.googleapis.com/auth/calendar.events",  # crear, cambiar y borrar eventos
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",  # ver la lista de calendarios
]


def autorizar() -> None:
    """Pregunta en el navegador y guarda el refresh token."""
    from google_auth_oauthlib.flow import InstalledAppFlow  # solo hace falta aquí, no en el bot

    flujo = InstalledAppFlow.from_client_secrets_file(config.GOOGLE_OAUTH_CREDENTIALS, PERMISOS)
    # offline + consent: sin esto Google no da refresh token y habría que autorizar cada hora.
    credenciales = flujo.run_local_server(port=0, access_type="offline", prompt="consent")
    _guardar(credenciales)
    print(f"Autorizado. Token guardado en {config.GOOGLE_TOKEN}")


def token() -> str:
    """Un access token válido; si ha caducado, pide otro con el refresh token (llamada HTTP, bloquea)."""
    credenciales = Credentials.from_authorized_user_file(config.GOOGLE_TOKEN, PERMISOS)
    if not credenciales.valid:
        credenciales.refresh(Request())
        _guardar(credenciales)
    return credenciales.token


def _guardar(credenciales: Credentials) -> None:
    ruta = Path(config.GOOGLE_TOKEN)
    ruta.write_text(credenciales.to_json())
    ruta.chmod(0o600)  # solo tu usuario puede leerlo


if __name__ == "__main__":
    autorizar()
