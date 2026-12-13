# Casa Pit · reservas con agentes

Bot de Telegram y web para reservar mesa en un restaurante. Los clientes reservan, cambian y cancelan **hablando**
(texto o notas de voz) con un agente; el jefe cambia el horario de la misma forma, y si un cambio deja reservas
fuera, el sistema las recoloca solo y avisa a cada cliente.

**[▶ Demo de la web en vídeo (44 s)](docs/video/casa-pit-demo-web.mp4)**

## Qué hace

- **Cliente por Telegram**: "mesa para 4 el sábado a las 21 en terraza" → busca huecos de verdad, pide lo que falta
  y confirma antes de escribir nada. Cambiar o cancelar, igual.
- **Notas de voz** transcritas en local con Parakeet (sin API, sin coste por audio).
- **Jefe por Telegram** (`/boss`): "en febrero cerramos los lunes", "hoy reservas de 2 horas". Ve el plan
  (qué reservas se mueven y adónde) antes de confirmar.
- **Recordatorios**: si el cliente no confirma en 10 min se le recuerda; a los 15 caduca. Y un aviso 24 h antes de
  cada reserva.
- **Web** con el plano del salón: eliges día, hora y personas, se encienden las mesas libres y al tocar una se
  abre la comanda.
- **Caja (TPV)**: al cerrar la cuenta, el ticket se asocia solo a la reserva. Con eso, el bot pide una valoración,
  bloquea a quien no se presenta 3 veces y regala un 20 % cada 10 visitas.
- **Google Calendar** como espejo de las reservas, por el MCP oficial de Google.

## Stack

Python 3.12 · LangGraph · Claude Haiku · Postgres (SQL a mano) · python-telegram-bot · Starlette ·
Parakeet (MLX) · Google Calendar MCP

## Decisiones que importan

- **La base de datos impide la doble reserva**, no el LLM: `EXCLUDE USING gist (mesa_id WITH =, periodo WITH &&)`.
  Aunque el agente se equivoque o dos clientes reserven a la vez.
- **Nada se escribe sin un "sí"**: las herramientas que reservan, cancelan o cambian el horario paran el grafo con
  `interrupt()` de LangGraph y esperan la confirmación.
- **Quién es jefe lo decide el código**, nunca el LLM: dos agentes con herramientas distintas, elegidos por usuario.
- **Calendar es un espejo, no la fuente de verdad**: se refleja en segundo plano después del commit, con
  reintentos. Si Google cae, la reserva sigue en pie.
- **Capas con dependencias hacia dentro** (`telegram → agentes → datos → dominio`): el dominio es Python puro y
  añadir WhatsApp sería una carpeta más.

Todas las decisiones, con su porqué: [docs/arquitectura.md](docs/arquitectura.md).

## Calidad

- **77 tests** (`uv run pytest`): dominio, SQL contra Postgres real, grafo con un LLM falso, bot, web, Calendar.
- **Evals de los agentes** con el LLM de verdad, herramientas falsas y el reloj parado: 27 conversaciones × 3
  tiradas comprobadas con reglas (qué herramienta llama, con qué argumentos, que no invente horas).
  Último resultado con Haiku: **81/81**, unos 7 céntimos la tirada. Los fallos de una tirada anterior llevaron a
  dos cambios de prompt, verificados con la siguiente.
- **Guía end-to-end** manual: [docs/pruebas-e2e.md](docs/pruebas-e2e.md).

## Ejecutarlo

Necesita macOS con Apple Silicon (Parakeet corre en MLX), Docker y [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env        # token de @BotFather, API key de Anthropic, código del jefe
docker compose up -d        # Postgres en el puerto 5433
uv run citas                # el bot
uv run citas-web            # la web en http://localhost:8000
```

Google Calendar es opcional: sin `CALENDAR_ID` todo funciona igual. Para activarlo, crea un cliente OAuth de
escritorio en Google Cloud, pon su ruta en `GOOGLE_OAUTH_CREDENTIALS` y autoriza una vez con
`uv run python -m citas.integraciones.calendario`.

Evals (llaman a Anthropic):

```bash
uv run python -m evals.correr
```

## Estructura

```
src/citas/
├── dominio/        reglas del restaurante (mesas, horario, recolocación), sin dependencias
├── datos/          SQL a mano
├── agentes/        grafo LangGraph, agentes de clientes y jefe, herramientas y prompts
├── integraciones/  Parakeet y Google Calendar
├── telegram/       el canal
└── web/            API Starlette y página estática con el plano en SVG
evals/              conversaciones de prueba para los agentes
sql/                esquema y migraciones
```
