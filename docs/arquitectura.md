# Arquitectura

Bot de reservas de un restaurante por Telegram. Los clientes reservan, cambian y cancelan hablando con un agente; el jefe
configura el horario hablando con otro (por texto; audio pendiente).

## Capas

```
src/citas/
├── config.py        lee el .env; el resto importa de aquí
├── main.py          arranque: junta las piezas (`uv run citas`)
├── dominio/         reglas del restaurante, Python puro
├── datos/           SQL a mano, la única capa que habla con Postgres
├── agentes/         LangGraph: grafo común (grafo.py), un agente por rol (clientes, jefe), sus herramientas y prompts
├── integraciones/   Google Calendar (MCP), transcripción       (pendiente)
└── telegram/        el canal: recibe mensajes, /boss del jefe, envía cada mensaje a su agente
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
| `EXCLUDE USING gist (mesa_id WITH =, periodo WITH &&)` en `reserva_mesas` | La BD impide reservar dos veces la misma mesa, aunque el LLM se equivoque o dos clientes reserven a la vez. Va en la tabla intermedia para que también cubra las mesas juntas. |
| Mesas juntas solo en combinaciones predefinidas (`combinaciones`) | Juntar mesas cualesquiera no es realista: pueden estar en puntas opuestas del salón. Las plazas de una combinación van aparte porque no siempre son la suma. |
| Asignación: menos plazas vacías, y a igualdad menos mesas | No se juntan mesas si una sola basta. No optimiza la noche entera (límite conocido, anotado en `dominio/mesas.py`). |
| Zona (interior/terraza) en cada mesa | El cliente puede pedir una zona; si no la pide, vale cualquiera. |
| SQL a mano, sin ORM | Pocas tablas; el SQL se lee directamente. |
| Horario: cambio del día > plantilla del mes > defecto | El jefe configura meses y excepciones sin tocar código. La prioridad se resuelve en un solo sitio (`dominio.horario.horario_del_dia`). |
| `Dia` (completo) y `Cambio` (parcial) como clases separadas | Lo que llega a calcular huecos siempre está completo; el `None` de "no cambia" solo existe en `Cambio`. |
| Dos agentes, clientes y admin, elegidos por `user_id` | Quién es admin lo decide el código, nunca el LLM. |
| Un solo grafo (`agentes/grafo.py`) para los dos agentes | Solo cambian las herramientas y el prompt. Cada uno tiene su hilo: `cliente-{chat_id}` y `jefe-{chat_id}`. |
| Si un cambio de horario deja reservas fuera, se recolocan solas en el hueco más cercano | Primero el mismo día, a la hora más próxima; si no, los días siguientes, hasta 7. Sin sitio, se cancela. El jefe ve el plan antes de confirmar, todo va en una transacción y se avisa a cada cliente después del commit (`dominio/recolocar.py`). |
| El aviso al cliente se apunta en su conversación (`anotar`) | Si responde "me viene mal", su agente sabe de qué reserva habla y usa `modificar_reserva`. |
| Confirmación con `interrupt()` de LangGraph antes de escribir | Nada se reserva, cancela o cambia de horario sin un "sí" explícito. |
| Memoria de conversación en Postgres (checkpointer de LangGraph), por `chat_id` | Entiende "el martes" porque recuerda de qué se estaba hablando. |
| Google Calendar como espejo, no como fuente de verdad | La verdad está en Postgres; si Calendar falla, la reserva se deshace. |

## Ejecutar

```bash
docker compose up -d   # Postgres en el puerto 5433
uv run pytest          # tests; los de BD se saltan si Postgres no está levantado
```

## Ideas para más adelante

- **Preferencias del cliente**: calcularlas del historial de reservas (zona, nombre, nº de personas habituales) y
  dárselas al agente al empezar la conversación ("¿terraza como las últimas veces?"). Calculadas, no guardadas: no
  se desactualizan. Los datos de salud (alergias) se preguntan, no se dan por hechos.
- **Terraza cerrada por lluvia**: un tipo más de `Cambio` del jefe.
- **Historial largo**: hoy la sesión caduca a las 24 h; si hiciera falta, recortar a los últimos N mensajes.
