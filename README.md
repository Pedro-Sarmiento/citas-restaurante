# Casa Pit · reservas con agentes

Bot de Telegram y web para reservar mesa en un restaurante. Los clientes reservan **hablando** (texto o voz) con un
agente; el jefe cambia el horario igual, y las reservas afectadas se recolocan solas.

![Vídeo de la demo](docs/video/portada.jpg)

**[▶ Demo de la web (44 s)](docs/video/casa-pit-demo-web.mp4)**

```mermaid
flowchart LR
    cliente([Cliente]) --> tg[Telegram]
    cliente --> web[Web]
    jefe([Jefe]) --> tg
    tg --> agentes{{Agentes LangGraph<br/>+ Claude Haiku}}
    agentes --> db[(Postgres)]
    web --> db
    caja[Caja / TPV] --> db
    db -.->|espejo| cal[Google Calendar]
```

## Qué hace

- **Clientes** reservan, cambian y cancelan por Telegram (voz transcrita en local con Parakeet) o en la web, sobre
el plano del salón.
- **El jefe** cambia el horario por Telegram y ve qué reservas se mueven antes de confirmar.
- **Caja**: el ticket se asocia solo a su reserva. Con eso se pide valoración, se bloquea a quien falta 3 veces y
se regala un 20 % cada 10 visitas.
- **Google Calendar** refleja las reservas por el MCP oficial.

## Decisiones

- **La base de datos impide la doble reserva**, no el LLM (`EXCLUDE USING gist`).
- **Nada se escribe sin un "sí"**: las herramientas que escriben paran el grafo con `interrupt()`.
- **Quién es jefe lo decide el código**: dos agentes con herramientas distintas.
- **Calendar es un espejo**: si Google cae, la reserva sigue en pie.

## Calidad

- **Tests** contra Postgres real.
- **Evals** con el LLM de verdad.

## Ejecutarlo

macOS con Apple Silicon, Docker y [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env        # token de @BotFather, API key de Anthropic, código del jefe
docker compose up -d        # Postgres
uv run citas                # el bot
uv run citas-web            # la web en http://localhost:8000
```

Python 3.12 · LangGraph · Claude Haiku · Postgres · python-telegram-bot · Starlette · Parakeet (MLX)
