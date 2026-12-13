# Vídeo demo de la web (HyperFrames)

- Render: `casa-pit-demo-web.mp4` (1920x1080, 30 fps, 43,7 s).
- Fuentes: `demo-web/` (proyecto HyperFrames). Tomas en bruto y datos reales: `tomas/`.

```bash
cd docs/video/demo-web
npx hyperframes preview          # Studio en el navegador; los cambios se recargan solos
npx hyperframes check            # lint + maquetación + movimiento
npx hyperframes render --output ../casa-pit-demo-web.mp4 --quality=high
```

## Cómo está montado

`demo-web/index.html` solo coloca escenas, una detrás de otra. Cada una es un fichero en `demo-web/compositions/`:

| Escena | Fichero | Duración | Qué sale |
|---|---|---|---|
| `cocina` | cocina.html | 6,4 s | "Mesa para dos, el viernes a las 21:00", los cuatro platos en vídeo, "Casa Pit" |
| `web` | web.html | 20,3 s | La toma real de la web: lunes cerrado, viernes 21:00, plano, comanda, ticket, mesa ocupada |
| `guardada` | guardada.html | 11 s | Dónde queda guardada: ticket → fila de Postgres → evento de Google Calendar |
| `cierre` | cierre.html | 6 s | Marca, "Casa Pit", "Citas · reservas por web y Telegram" |

Cada escena empieza cuando acaba la anterior (`data-start="<id anterior>"`), y su sonido va dentro de la propia escena.
Por eso al insertar una escena no se mueve nada más.

## Añadir las escenas de Telegram

1. Deja la grabación en `demo-web/assets/tomas/`, por ejemplo `tg-cliente.mp4`. Si viene del móvil, pásala antes a
   H.264 y 30 fps: `ffmpeg -i in.mov -vf fps=30 -c:v libx264 -crf 18 -pix_fmt yuv420p -an tg-cliente.mp4`.
2. Copia la plantilla `demo-web/plantillas/toma-telegram.html` a `demo-web/compositions/tg-cliente.html`. Cambia
   `tg-ejemplo` por `tg-cliente` en todo el fichero, el `src` del vídeo, su `data-duration` y el rótulo (como mucho 6 palabras).
   La plantilla pone la grabación vertical dentro de un móvil, con el rótulo a la izquierda.
3. En `demo-web/index.html`, donde dice **"▼ Escenas de Telegram"**, añade el host. Hay un ejemplo comentado:
   `id`, `data-composition-id` y el nombre del fichero tienen que ser iguales. Pon `data-start="guardada"` en la primera.
   Si hay varias, cada una lleva el id de la anterior (`tg-voz` → `data-start="tg-cliente"`, y así).
4. Cambia el `data-start` de `cierre` para que apunte a la última escena de Telegram.
5. Suma las duraciones nuevas al `data-duration` de `#root` (ahora 43.7). Si no lo haces, el vídeo se corta.
6. `npx hyperframes check` y `npx hyperframes snapshot --at <segundos>` para ver los cortes. Luego renderiza.

Escenas sugeridas: `tg-cliente` (un cliente reserva escribiendo), `tg-voz` (nota de voz: «He entendido: «…»»),
`tg-jefe` (el jefe cambia el horario y la reserva se recoloca). Para que la historia siga, van mejor entre `guardada` y `cierre`.

## La toma de Google Calendar en el navegador

Esa toma no la pude grabar: ni el Chrome de DevTools ni el navegador de preview tienen sesión de Google, y no metí
credenciales. Por eso la escena `guardada` enseña el evento real con los datos que devuelve la API de Google
(`get_event`, guardados en `tomas/calendar-evento.json`), en un panel rotulado como tal.

Para cambiarlo por la toma real:

1. Graba el evento abierto en el calendario "Reservas Casa Pit" y encuadra **solo** la ficha del evento: sin la barra
   lateral de calendarios, sin el avatar o el email de la cuenta y sin el ID del calendario. Guárdala como
   `demo-web/assets/tomas/calendar.mp4`.
2. En `compositions/guardada.html`, dentro de `#gua-cal`, pon en lugar del contenido:
   `<video id="gua-cal-video" class="clip" data-start="7.6" data-duration="3.4" src="assets/tomas/calendar.mp4" muted playsinline style="width:100%;height:100%;object-fit:cover"></video>`
   y quita `class="clip"` de `#gua-cal`, porque solo se temporiza el vídeo o su contenedor, no los dos.

## Música

Va sin música: no había ninguna fuente disponible (ni HeyGen ni MusicGen local). Para añadirla, deja una pista en
`demo-web/assets/musica.mp3` y añade en `index.html`, dentro de `#root`:
`<audio id="musica" class="clip" data-start="0" data-duration="43.7" data-volume="0.35" data-fade-out="1.5" src="assets/musica.mp3"></audio>`.

## Tomas y datos reales (`tomas/`)

- `web-raw.mp4`: screencast de Chrome a 4K, `web.mp4` normalizada a 1920x1080 y 30 fps. `guion-toma-web.js` es el guion que
  la grabó y `web-log.json` los tiempos de cada clic (la toma va 4,18 s por detrás del guion).
- `postgres.txt` y `postgres-consulta.sql`: la salida de psql que sale en el vídeo.
- `calendar-evento.json`: el evento tal como lo devolvió Google (sin ID de calendario ni cuenta).
- La reserva de las tomas (nº 322, «Ana», `ana@ejemplo.es`) ya está borrada de Postgres. Su evento sigue en Calendar.
