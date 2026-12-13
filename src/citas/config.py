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
