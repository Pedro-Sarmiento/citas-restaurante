# Casa Pit · restaurant bookings with agents

[![tests](https://github.com/Pedro-Sarmiento/citas-restaurante/actions/workflows/tests.yml/badge.svg)](https://github.com/Pedro-Sarmiento/citas-restaurante/actions/workflows/tests.yml)

A Telegram bot and a website for booking a table at a restaurant. Customers book by **talking** (text or voice)
to an agent; the owner changes opening hours the same way, and affected bookings are moved automatically.
The bot speaks Spanish.

![Demo video](docs/video/portada.jpg)

**[▶ Website demo (44 s)](docs/video/casa-pit-demo-web.mp4)**

```mermaid
flowchart LR
    customer([Customer]) --> tg[Telegram]
    customer --> web[Website]
    owner([Owner]) --> tg
    tg --> agents{{LangGraph agents<br/>+ Claude Haiku}}
    agents --> db[(Postgres)]
    web --> db
    pos[POS / till] --> db
    db -.->|mirror| cal[Google Calendar]
```

## What it does

- **Customers** book, change and cancel over Telegram (voice transcribed locally with Parakeet) or on the website,
  on the floor plan.
- **The owner** changes opening hours over Telegram and sees which bookings will move before confirming.
- **Till (POS)**: each receipt is linked to its booking automatically. That drives feedback requests, blocks
  customers after 3 no-shows and gives a 20% discount every 10 visits.
- **Google Calendar** mirrors bookings through Google's official MCP server.

## Design decisions

- **The database prevents double bookings**, not the LLM (`EXCLUDE USING gist`).
- **Nothing is written without a "yes"**: tools that write pause the graph with `interrupt()`.
- **Code decides who the owner is**: two agents with different tools.
- **Calendar is a mirror**: if Google is down, the booking still stands.

## Quality

- **Tests** against a real Postgres, in CI on every push.
- **Evals** with the real LLM.

## Running it

macOS (Apple Silicon) or Linux, with Docker, ffmpeg and [uv](https://docs.astral.sh/uv/). Voice uses the same
Parakeet model on both: on the Mac GPU with MLX, on the CPU with ONNX on Linux.

```bash
cp .env.example .env        # @BotFather token, Anthropic API key, owner code
docker compose up -d        # Postgres
uv run citas                # the bot
uv run citas-web            # the website at http://localhost:8000
```

Python 3.12 · LangGraph · Claude Haiku · Postgres · python-telegram-bot · Starlette · Parakeet (MLX / ONNX)
