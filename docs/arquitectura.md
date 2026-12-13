# Arquitectura

Bot de reservas de un restaurante por Telegram. Los clientes reservan, cambian y cancelan hablando con un agente; el jefe
configura el horario hablando con otro. Los dos pueden escribir o mandar notas de voz.

## Capas

```
src/citas/
├── config.py        lee el .env; el resto importa de aquí
├── main.py          arranque: junta las piezas (`uv run citas`)
├── tpv.py           caja simulada para la demo: manda un ticket a la web (`uv run python -m citas.tpv`)
├── dominio/         reglas del restaurante, Python puro
├── datos/           SQL a mano, la única capa que habla con Postgres
├── agentes/         LangGraph: grafo común (grafo.py), un agente por rol (clientes, jefe), sus herramientas y prompts
├── integraciones/   transcripción de audio (Parakeet); Google Calendar por el MCP oficial de Google
├── telegram/        el canal: recibe mensajes, /boss del jefe, envía cada mensaje a su agente
└── web/             la web de reservas: API pequeña (Starlette) y la página estática (`uv run citas-web`)
```

Fuera de `src/`, `evals/` tiene conversaciones de prueba para los agentes con el LLM de verdad (ver Ejecutar).

Una carpeta se crea cuando llega su primer código, no antes.

## Regla de dependencias

Las importaciones solo apuntan hacia dentro:

```
telegram  →  agentes  →  datos  →  dominio
                ↘ integraciones
web  ──────────────────→  datos  →  dominio
tpv  ──(HTTP)──→  web
```

- `dominio` no importa nada del proyecto, así que sus tests no necesitan Docker.
- `datos` traduce filas a tipos del dominio y viceversa. No decide reglas.
- `agentes` no sabe qué canal usa. Añadir WhatsApp sería otra carpeta junto a `telegram/`.
- `telegram` no contiene SQL ni lógica de reservas.
- `telegram` no importa `integraciones`: `main.py` le pasa la transcripción en `Servicios`, igual que los agentes.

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
| Recordatorio unas 24 h antes, con el `job_queue` de python-telegram-bot | Cada 15 minutos se buscan las reservas de Telegram que empiezan en menos de 24 h sin `recordada` (`datos.reservas.por_recordar`). Se envía el mensaje, se marca y se apunta en la conversación (`anotar`) para que el agente entienda la respuesta. Si Telegram falla, no se marca y se reintenta en la siguiente pasada. Al marcar se comprueba que la hora no haya cambiado mientras tanto. Las reservas web no se recuerdan, porque aún no se envía correo. |
| Una reserva hecha o movida con menos de 24 h de antelación nace ya recordada | El cliente acaba de recibir la hora: en una reserva nueva, al confirmarla; en una movida, porque la pidió él o porque le llegó el aviso del jefe. Un recordatorio a los pocos minutos sería ruido. Una reserva movida a más de 24 h vuelve a quedar por recordar. La regla vive en `crear` y `mover` (`recordada = inicio <= now() + RECORDAR_ANTES`), y el plazo en `dominio.mesas.RECORDAR_ANTES`. |
| Confirmación con `interrupt()` de LangGraph antes de escribir | Nada se reserva, cancela o cambia de horario sin un "sí" explícito. |
| Memoria de conversación en Postgres (checkpointer de LangGraph), por `chat_id` | Entiende "el martes" porque recuerda de qué se estaba hablando. |
| Notas de voz transcritas en local con Parakeet (`parakeet-tdt-0.6b-v3` con `parakeet-mlx`), para jefe y clientes | Sin API ni coste por audio, y entiende español con puntuación. El bot responde primero "He entendido: «…»" y luego pasa el texto a su agente por el mismo camino que un mensaje escrito; si la transcripción falla, se ve antes de que el agente actúe. Máximo 2 minutos por audio: se transcribe uno cada vez y un audio largo haría esperar a los demás. Parakeet Ultra no carga en MLX: queda para cuando haya GPU NVIDIA. |
| Evals con herramientas falsas y el reloj parado (`evals/`) | Prueban lo que decide el LLM (qué herramienta, con qué argumentos, sin inventar horas), no la BD, que ya tiene sus tests. Las herramientas falsas copian el esquema de las reales y devuelven texto fijo, así cada tirada ve el mismo restaurante y se puede comparar un prompt o un modelo con otro. Cada caso se repite varias veces porque el LLM no siempre responde igual. Se comprueba con reglas, sin un LLM juez: más barato y sin dudas sobre quién juzga al juez. |
| Google Calendar como espejo, no como fuente de verdad | La verdad está en Postgres. Se refleja después de guardar y en segundo plano: el cliente no espera a Google. Si Google falla, 2 reintentos (1 s y 3 s) y luego queda en el log; la reserva sigue en pie. |
| MCP oficial de Google (`calendarmcp.googleapis.com`) llamado desde código, no por el LLM | Reflejar una reserva no necesita decidir nada. Un solo punto habla con Google: `integraciones/calendario._llamar`. OAuth propio con refresh token (`google-token.json`). |
| Las cancelaciones se marcan ("❌ CANCELADA", gris, hueco libre), no se borran | `delete_event` pide la aprobación de una persona en mitad de la llamada y un bot no puede darla. Además queda el historial. |
| Web: el plano es la reserva | Eliges día, hora y personas; las mesas libres se encienden y al tocar una se abre la comanda. La web no usa el LLM: va directa a `datos` y `dominio` por una API de cuatro rutas (`web/app.py`). |
| Cliente web identificado por email | `reservas.chat_id` pasa a opcional y hay columna `email`; la BD exige uno de los dos (`de_alguien`). Sin cuentas ni login: para cambiar o cancelar, hoy hay que llamar. A las reservas web no se les avisa si el jefe las recoloca, porque aún no se envía correo. |
| En la web el cliente elige mesa, pero sin desperdiciar | `dominio.mesas.elegibles`: las libres que caben, como mucho del tamaño libre siguiente al justo (una pareja ve mesas de 2 o de 4, nunca la de 8). La primera es la que elegiría `mesas_para`, así que web y bot no se contradicen. El servidor vuelve a comprobarlo al reservar y la BD sigue impidiendo la doble reserva. |
| La asistencia sale de la caja (TPV): `POST /tpv/ticket` en la web | Al cerrar una cuenta, la caja manda id de ticket, mesa, hora y total con la cabecera `X-TPV-Key` (`TPV_KEY`; vacía = ruta desactivada, responde 404). Se lleva el ticket una reserva de esa mesa que es del mismo día de servicio y ya había empezado, que aún no tiene ticket (ni el jefe dijo que no vino) y tras cuyo fin no se ha cobrado otro ticket en esa mesa; si encajan varias, la que termina más cerca de la hora del ticket. Así una sobremesa larga sigue siendo de su reserva y el segundo ticket de una cuenta separada no cae en un no-show anterior. Idempotente por id (`on conflict do nothing`): la caja puede reenviar. Un ticket sin reserva también se guarda: es alguien que vino sin reservar, y además prueba que la caja funcionaba ese día. Límite: quien se sienta sin reservar en la mesa de un no-show se la marca como asistida (lo corrige el jefe); lo exacto sería que la caja mandara el número de reserva. No hay caja real: `citas.tpv` la simula. |
| No-show = día de servicio acabado sin ticket, solo si la caja funcionaba | Se espera al final del día (corte a las 06:00, como `ocupadas_del_dia`) para no dar por no presentada una sobremesa que aún no ha pagado. Sin más condiciones, todas las reservas de antes de instalar la caja serían no-shows: cuenta solo si la reserva empezó después del primer ticket de la historia y si ese día hubo algún ticket (un día sin ninguno, la caja estaba apagada). Con `MAX_NO_SHOWS` (3), `reservar` se niega y pide llamar, en el bot (por `chat_id`) y en la web (por email, 403). Límites: en la web basta otro email para esquivarlo, y los no-shows no caducan. |
| El jefe puede decir si una reserva vino (`marcar_asistencia`), y manda sobre la caja | «La de las 9 no vino»: el agente la busca con `reservas_del_dia`, pide confirmación y guarda `reservas.asistio`. `null` = se deduce de los tickets; `false` cuenta como no-show aunque ese día no hubiera caja; `true` cuenta como visita (sirve para perdonar un no-show o corregir un ticket mal asociado). Solo reservas que ya empezaron. |
| Feedback por un job del bot, igual que los recordatorios | La caja habla con la web y el feedback sale por el bot: son procesos distintos, así que se comunican por la BD. Cada 15 min, `datos.reservas.por_valorar` da las reservas de Telegram con ticket de las últimas 24 h y sin `feedback_pedido`; se envía "¿Qué tal la cena?…", se marca y se apunta en la conversación (`anotar`) para que el agente entienda "un 4". Se pide una vez y no se insiste. La herramienta `valorar` no recibe número de reserva: guarda en la última del chat a la que se preguntó y aún no tiene nota, y nunca pisa una nota ya puesta. |
| Descuento por fidelidad decidido por código (`dominio.asistencia.descuento`) | Cada `RESERVAS_PARA_DESCUENTO` (10) reservas a las que vino, la siguiente lleva `DESCUENTO` (20 %): toca si `vino // 10 > descontadas`, así dos reservas futuras no se llevan dos descuentos. Se guarda en `reservas.descuento` al crearla y se ve en la confirmación del bot, en la respuesta de la web, en la descripción del evento de Calendar (para el camarero) y en `reservas_del_dia` del jefe. El LLM solo lo cuenta; el prompt le prohíbe prometer descuentos. |
| Plano en SVG dibujado a mano, sin Blender ni vídeo | La geometría sale de `docs/plano-casa-pit.jpeg` y vive en `plano.js` (es dibujo, no regla). En el móvil se gira 90° para que las mesas sean más grandes que un dedo. Las mesas son botones con su etiqueta y se usan con teclado. Las animaciones (entrada con zoom, mesas que se encienden desde la puerta, comanda, ticket) son CSS y se apagan con `prefers-reduced-motion`. Desde las 19:00 el plano pasa a modo noche. |

## Ejecutar

```bash
docker compose up -d   # Postgres en el puerto 5433
uv run pytest          # tests; los de BD se saltan si Postgres no está levantado
uv run citas-web       # la web en http://localhost:8000 (WEB_PORT para cambiarlo)
```

Una BD creada antes necesita las migraciones que le falten, en orden (`schema.sql` solo corre con el volumen vacío):

```bash
docker compose exec -T db psql -U citas citas < sql/migraciones/001_reservas_web.sql   # reservas por email
docker compose exec -T db psql -U citas citas < sql/migraciones/002_tickets.sql        # caja, feedback, descuento
docker compose exec -T db psql -U citas citas < sql/migraciones/003_asistencia.sql     # el jefe marca si vino
```

Caja simulada (con la web en marcha y `TPV_KEY` en el `.env`; el script usa la misma clave):

```bash
uv run python -m citas.tpv --mesa 5 --total 48.50               # cierra un ticket ahora
uv run python -m citas.tpv --mesa 5 --total 48.50 --hora 23:10  # a otra hora (y --fecha AAAA-MM-DD)
```

Evals (llaman a Anthropic, cuestan dinero; no necesitan Postgres):

```bash
uv run python -m evals.correr                          # todos los casos, 3 veces cada uno
uv run python -m evals.correr --veces 1 --solo jefe    # un subconjunto
uv run python -m evals.correr --modelo claude-sonnet-5-5 --etiqueta sonnet
```

Imprime aciertos por caso y tokens gastados, y guarda la tirada en `evals/resultados/` para compararla con la
siguiente. Los casos están en `evals/casos.py`; añadir uno es añadir un `Caso(...)`.

## Ideas para más adelante

- **Preferencias del cliente**: calcularlas del historial de reservas (zona, nombre, nº de personas habituales) y
  dárselas al agente al empezar la conversación ("¿terraza como las últimas veces?"). Calculadas, no guardadas: no
  se desactualizan. Los datos de salud (alergias) se preguntan, no se dan por hechos.
- **Terraza cerrada por lluvia**: un tipo más de `Cambio` del jefe.
- **Historial largo**: hoy la sesión caduca a las 24 h; si hiciera falta, recortar a los últimos N mensajes.
