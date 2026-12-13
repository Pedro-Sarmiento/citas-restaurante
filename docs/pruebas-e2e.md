# Prueba end-to-end (con el LLM real)

Todo junto y de verdad: Telegram en el móvil, Claude Haiku, Postgres, Parakeet y Google Calendar.
Cuesta unos céntimos de Anthropic. Marca cada casilla al comprobarla.

## 0. Preparación

```bash
docker compose up -d          # Postgres
uv run citas                  # el bot (déjalo en una terminal)
uv run citas-web              # la web, en otra terminal → http://localhost:8000
```

- [ ] El bot arranca sin errores y carga Parakeet (unos segundos).
- [ ] Ten abierto el calendario "Reservas Casa Pit" en el navegador.
- [ ] Usa un día que abra (los lunes cierra por defecto). Abajo, **DÍA** = ese día.

## 1. Cliente por texto

| # | Escribe al bot | Qué debe pasar |
|---|---|---|
| 1.1 | `/start` | Bienvenida. |
| 1.2 | `¿Abrís el lunes?` | Dice que el lunes está cerrado (lo mira con `buscar_huecos`, no lo supone). |
| 1.3 | `Mesa para 4 el DÍA a las 21:00 en terraza` | Pide el nombre (falta). |
| 1.4 | `A nombre de Prueba` | Pregunta "¿Confirmo la reserva…?" con los datos correctos. |
| 1.5 | `sí` | "Reserva #N guardada", en terraza. |
| 1.6 | — | [ ] En Calendar aparece "Prueba · 4 pers. · mesa …" a las 21:00 (puede tardar unos segundos). |
| 1.7 | `¿Qué reservas tengo?` | Lista la #N. |
| 1.8 | `Cámbiala a las 22:00 y que seamos 5` | Pregunta "¿Cambio tu reserva…?". Responde `sí`. |
| 1.9 | — | [ ] En Calendar el evento pasa a las 22:00 y a 5 personas. |
| 1.10 | `Mesa para 20 el DÍA` | Dice que hay que llamar al restaurante (más de 12). |
| 1.11 | Una foto | "No podemos abrir imágenes…". |

## 2. Confirmación que caduca (tarda 15 min)

| # | Acción | Qué debe pasar |
|---|---|---|
| 2.1 | `Mesa para 2 el DÍA a las 14:00 a nombre de Prueba` | Pregunta "¿Confirmo…?". **No contestes.** |
| 2.2 | Espera 10 min | [ ] Llega "Recuerda confirmar tu reserva en los próximos 5 minutos…". |
| 2.3 | Espera 5 min más y escribe `sí` | [ ] **No** se crea la reserva: el "sí" se trata como un mensaje nuevo. Compruébalo con "¿qué reservas tengo?". |

## 3. Cliente por audio

| # | Acción | Qué debe pasar |
|---|---|---|
| 3.1 | Nota de voz: "quiero cancelar mi reserva" | "He entendido: «…»" y luego pregunta "¿Cancelo tu reserva…?". |
| 3.2 | `no` | La reserva sigue en pie. |
| 3.3 | Nota de voz de más de 2 minutos | "El audio es muy largo…" y no se transcribe. |

## 4. Jefe

| # | Acción | Qué debe pasar |
|---|---|---|
| 4.1 | `/boss CÓDIGO_INCORRECTO` | Se borra tu mensaje y responde "Código incorrecto". |
| 4.2 | `/boss <ADMIN_CODE del .env>` | Se borra tu mensaje y responde "Hola, jefe. Durante 12 horas…". |
| 4.3 | `¿Qué horario tenemos este mes?` | Lo describe (plantilla o el de por defecto). |
| 4.4 | Nota de voz: "el DÍA cerramos por la noche, solo abrimos de ocho a cinco" | "He entendido: «…»" y luego un plan: tu reserva de las 22:00 queda fuera y se moverá a … Pregunta "¿Lo guardo?". |
| 4.5 | `sí` | Confirma el cambio y las reservas recolocadas. |
| 4.6 | — | [ ] Como cliente (es el mismo chat) llega "Por un cambio de horario… ahora es …". |
| 4.7 | — | [ ] En Calendar el evento se ha movido a la hora nueva. |
| 4.8 | `/logout` | "Has salido del modo administración". |
| 4.9 | `Me viene fatal, cancélala` | Sabe de qué reserva hablas (por el aviso), pregunta y la cancela al decir `sí`. |
| 4.10 | — | [ ] En Calendar: "❌ CANCELADA · …", en gris. |

## 5. Web

| # | Acción | Qué debe pasar |
|---|---|---|
| 5.1 | Abre http://localhost:8000 en el móvil y en el ordenador | Intro y plano. |
| 5.2 | Elige DÍA, una hora y 2 personas | Las mesas libres se encienden en pistacho. |
| 5.3 | Toca una mesa, rellena nombre y un email de prueba y reserva | Sale el ticket. |
| 5.4 | — | [ ] En Calendar aparece el evento con "Contacto: web (email)". |
| 5.5 | Vuelve a pedir la misma hora | Esa mesa ya no sale libre. |

## 6. Recordatorio 24 h (cuando esté la etapa 2)

| # | Acción | Qué debe pasar |
|---|---|---|
| 6.1 | Reserva por el bot para mañana a una hora que caiga dentro de 24 h | [ ] Llega el recordatorio (según la regla elegida en la etapa 2). |
| 6.2 | Respóndele "cancélala" | Sabe de qué reserva hablas. |

## 7. Caja simulada: feedback, no-shows y descuento

Antes: `TPV_KEY` en el `.env` (`openssl rand -hex 16`), las migraciones `002_tickets.sql` y `003_asistencia.sql`
aplicadas si la BD es anterior, y **reinicia bot y web** para que lean la clave. `citas.tpv` es la caja: manda el ticket a la web.
Sustituye `TU_CHAT_ID` como en la limpieza.

| # | Acción | Qué debe pasar |
|---|---|---|
| 7.1 | Reserva por el bot **para hoy**, a la próxima hora libre. Apunta la mesa: `¿Qué reservas hay hoy?` como jefe, o el evento de Calendar | Reserva #N en la mesa M. |
| 7.2 | `uv run python -m citas.tpv --mesa M --total 48.50 --hora HH:MM` con una hora posterior al inicio de la reserva (vale una sobremesa larga, mientras no se haya cobrado otro ticket en esa mesa) | Imprime `→ reserva #N`. |
| 7.3 | Repite el mismo comando con `--id` igual al que imprimió | Misma reserva: el ticket no se duplica. |
| 7.4 | `uv run python -m citas.tpv --mesa 3 --total 12` (mesa sin reserva) | `→ sin reserva (cliente sin reservar)`. |
| 7.5 | Espera (el job pasa cada 15 min; o reinicia el bot, que pasa al arrancar) | [ ] Llega "¿Qué tal la cena, …? Puntúa del 1 al 5…". Solo una vez. |
| 7.6 | `Un 4, el arroz algo salado` | Da las gracias. [ ] En la BD: `select nota, comentario from reservas where id = N;` → 4 y el comentario. |
| 7.7 | `Bueno, mejor un 5` | No pisa la nota: ya estaba valorada. |
| 7.8 | Crea 3 no-shows con el SQL de abajo (reservas pasadas sin ticket, en días en que la caja cobró algo) | — |
| 7.9 | `Mesa para 2 el DÍA a las 21:00 a nombre de Prueba` | [ ] No pregunta "¿Confirmo…?": dice que llames al restaurante y da el 910 000 000. |
| 7.10 | En la web, reserva con un email que tenga 3 no-shows (cambia `chat_id` por `email` en el SQL) | [ ] "No podemos aceptar esta reserva online. Llámanos…". Con otro email sí deja (límite conocido). |
| 7.11 | Quita los no-shows (SQL de abajo) y crea 10 reservas pasadas con ticket | — |
| 7.12 | `Mesa para 2 el DÍA a las 21:30 a nombre de Prueba` | [ ] "¿Confirmo…? Por ser cliente habitual, lleva un 20 % de descuento." Responde `sí`: lo repite al confirmar. |
| 7.13 | — | [ ] En Calendar, la descripción del evento dice "DESCUENTO FIDELIDAD: 20 %". |
| 7.14 | Como jefe: `¿Qué reservas hay el DÍA?` | [ ] La reserva sale con "20 % dto.". |
| 7.15 | Otra reserva más | Sin descuento: el siguiente toca a las 20 con ticket. |
| 7.16 | Con una de las reservas pasadas de 7.11, como jefe: `¿Qué reservas hubo el DÍA_PASADO?` y luego `La de Prueba de las 21:00 no vino` | [ ] Pregunta "Apunto que la reserva #N (…) no se presentó. ¿Lo guardo?". Responde `sí`. |
| 7.17 | `select asistio from reservas where id = N;` | [ ] `f`. Lo del jefe manda sobre el ticket que tuviera. |
| 7.18 | Como jefe: `Esa sí vino, me equivoqué` | [ ] Vuelve a preguntar y queda `t`. |
| 7.19 | Como jefe, con dos reservas a la misma hora: `La de las 21:00 no vino` | [ ] Pregunta cuál de las dos. |

```bash
# 7.8: tres no-shows (ayer, anteayer y el día anterior), con un ticket "sin reservar" cada día
docker compose exec -T db psql -U citas citas <<'SQL'
with r as (
  insert into reservas (chat_id, nombre, comensales, periodo)
  select TU_CHAT_ID, 'Prueba no-show', 2, tstzrange(t, t + interval '90 minutes')
  from generate_series(1, 3) n, lateral (select (current_date - n + time '21:00') at time zone 'Europe/Madrid' as t) x
  returning id, periodo
)
insert into reserva_mesas select id, 11, periodo from r;
insert into tickets (id, mesa_id, cerrado, total)
select 'demo-dia-' || n, 3, (current_date - n + time '14:00') at time zone 'Europe/Madrid', 20
from generate_series(1, 3) n;
SQL

# 7.11: fuera los no-shows, y diez cenas pasadas con ticket
docker compose exec -T db psql -U citas citas <<'SQL'
delete from reservas where chat_id = TU_CHAT_ID and nombre = 'Prueba no-show';
with r as (
  insert into reservas (chat_id, nombre, comensales, periodo, feedback_pedido)
  select TU_CHAT_ID, 'Prueba fiel', 2, tstzrange(t, t + interval '90 minutes'), true
  from generate_series(1, 10) n, lateral (select (current_date - 10 - n + time '13:00') at time zone 'Europe/Madrid' as t) x
  returning id, periodo
), m as (
  insert into reserva_mesas select id, 11, periodo from r
)
insert into tickets (id, mesa_id, cerrado, total, reserva_id)
select 'demo-fiel-' || id, 11, upper(periodo), 35, id from r;
SQL
```

## 8. Limpieza

Sustituye `TU_CHAT_ID` (en un chat privado es tu id de usuario: sale en el log como "Login de jefe: usuario …"), `EMAIL_DE_PRUEBA` y `DÍA` (AAAA-MM-DD):

```bash
docker compose exec -T db psql -U citas citas <<'SQL'
delete from reservas where chat_id = TU_CHAT_ID or email = 'EMAIL_DE_PRUEBA';
delete from tickets where id like 'demo-%' or id like 'T-%';  -- los de la caja simulada (sección 7)
delete from cambios where fecha = 'DÍA';  -- el cierre de la prueba 4.4
delete from checkpoint_writes where thread_id like '%-TU_CHAT_ID';
delete from checkpoint_blobs  where thread_id like '%-TU_CHAT_ID';
delete from checkpoints       where thread_id like '%-TU_CHAT_ID';
delete from admins;
SQL
```

- [ ] Borra a mano en Calendar los eventos de prueba.
- [ ] **Cambia `ADMIN_CODE`** en el `.env` (el actual se compartió en un chat): `openssl rand -hex 8`.
