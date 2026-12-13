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

## 7. Limpieza

Sustituye `TU_CHAT_ID` (en un chat privado es tu id de usuario: sale en el log como "Login de jefe: usuario …"), `EMAIL_DE_PRUEBA` y `DÍA` (AAAA-MM-DD):

```bash
docker compose exec -T db psql -U citas citas <<'SQL'
delete from reservas where chat_id = TU_CHAT_ID or email = 'EMAIL_DE_PRUEBA';
delete from cambios where fecha = 'DÍA';  -- el cierre de la prueba 4.4
delete from checkpoint_writes where thread_id like '%-TU_CHAT_ID';
delete from checkpoint_blobs  where thread_id like '%-TU_CHAT_ID';
delete from checkpoints       where thread_id like '%-TU_CHAT_ID';
delete from admins;
SQL
```

- [ ] Borra a mano en Calendar los eventos de prueba.
- [ ] **Cambia `ADMIN_CODE`** en el `.env` (el actual se compartió en un chat): `openssl rand -hex 8`.
