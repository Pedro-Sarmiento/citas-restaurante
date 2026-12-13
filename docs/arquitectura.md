# Arquitectura

Bot de reservas de un restaurante por Telegram. Los clientes reservan y cancelan hablando con un agente; el jefe
configura el horario del mes por audio.

## Capas

```
src/citas/
├── config.py        lee el .env; el resto importa de aquí
├── main.py          arranque                                   (pendiente)
├── dominio/         reglas del restaurante, Python puro
├── datos/           SQL a mano, la única capa que habla con Postgres
├── agentes/         LangGraph: grafos, herramientas, prompts    (pendiente)
├── integraciones/   Google Calendar (MCP), transcripción       (pendiente)
└── telegram/        el canal: handlers, /login, enrutado       (pendiente)
```

Una carpeta se crea cuando llega su primer código, no antes.

## Regla de dependencias

Las importaciones solo apuntan hacia dentro:

```
telegram  →  agentes  →  datos  →  dominio
                ↘ integraciones
```

- `dominio` no importa nada del proyecto, así que sus tests no necesitan Docker.
- `datos` traduce filas a tipos del dominio y viceversa. No decide reglas.
- `agentes` no sabe qué canal usa. Añadir WhatsApp sería otra carpeta junto a `telegram/`.
- `telegram` no contiene SQL ni lógica de reservas.

Dónde va cada cambio: una regla del negocio va en `dominio`, una consulta en `datos`, lo que el agente puede hacer en
`agentes` y cómo llega o sale un mensaje en `telegram`.

## Decisiones

| Decisión | Por qué |
|---|---|
| Telegram en vez de WhatsApp | La cuenta de Meta Business daba más trabajo que la app. Los agentes no dependen del canal. |
| Postgres con `EXCLUDE USING gist (mesa_id WITH =, periodo WITH &&)` | La BD impide reservar dos veces la misma mesa, aunque el LLM se equivoque o dos clientes reserven a la vez. |
| SQL a mano, sin ORM | Pocas tablas; el SQL se lee directamente. |
| Horario: cambio del día > plantilla del mes > defecto | El jefe configura meses y excepciones sin tocar código. La prioridad se resuelve en un solo sitio (`dominio.horario.horario_del_dia`). |
| `Dia` (completo) y `Cambio` (parcial) como clases separadas | Lo que llega a calcular huecos siempre está completo; el `None` de "no cambia" solo existe en `Cambio`. |
| Dos agentes, clientes y admin, elegidos por `user_id` | Quién es admin lo decide el código, nunca el LLM. |
| Confirmación con `interrupt()` de LangGraph antes de escribir | Nada se reserva, cancela o cambia de horario sin un "sí" explícito. |
| Memoria de conversación en Postgres (checkpointer de LangGraph), por `chat_id` | Entiende "el martes" porque recuerda de qué se estaba hablando. |
| Google Calendar como espejo, no como fuente de verdad | La verdad está en Postgres; si Calendar falla, la reserva se deshace. |

## Ejecutar

```bash
docker compose up -d   # Postgres en el puerto 5433
uv run pytest          # tests; los de BD se saltan si Postgres no está levantado
```
