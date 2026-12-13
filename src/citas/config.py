"""Configuración leída del .env, en un solo sitio. El resto del código importa de aquí, nunca de os.environ.

Cada variable se añade cuando algún código la usa por primera vez.
"""

import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://citas:citas@localhost:5433/citas")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_API_TOKEN", "")
MODELO = os.getenv("MODEL", "claude-haiku-5-5")
ADMIN_CODE = os.getenv("ADMIN_CODE", "")  # vacío = /boss desactivado
TELEGRAM_BOT_USER = os.getenv("TELEGRAM_BOT_USER", "CasaPitBot")  # para el botón "Reservar por Telegram" de la web
WEB_PORT = int(os.getenv("WEB_PORT", "8000"))
GOOGLE_OAUTH_CREDENTIALS = os.getenv("GOOGLE_OAUTH_CREDENTIALS", "gcp-oauth.keys.json")  # cliente OAuth (escritorio)
GOOGLE_TOKEN = os.getenv("GOOGLE_TOKEN", "google-token.json")  # lo crea `autorizar`; secreto, fuera de git
CALENDAR_ID = os.getenv("CALENDAR_ID", "")  # vacío = sin Calendar
TPV_KEY = os.getenv("TPV_KEY", "")  # clave que manda la caja en X-TPV-Key; vacío = POST /tpv/ticket desactivado
