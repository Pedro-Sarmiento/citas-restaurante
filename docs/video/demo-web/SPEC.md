# SPEC · Casa Pit, demo de la web

GOAL:    quien lo ve entiende que en Casa Pit se reserva tocando una mesa del plano y que la reserva queda de verdad en Postgres y en Google Calendar.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps
TIME:    43.7 s x 30 = 1311 frames. Sin música (no hay fuente de música disponible); SFX locales en clics, tecleo y dos barridos.
LOOK:    la web misma. Fondo crema #F3EBDD plano; tinta #4A3626; marrón #7A5C43 para texto secundario; un acento pistacho #A8C686
         (mesas libres, la fila guardada, el punto de la ruta) y pistacho hondo #6F9150 para la palabra destacada.
         Display: Young Serif 400 (la de la web), títulos 92–188 px, tracking -1%. Texto: Atkinson Hyperlegible Next 400/600, 34–56 px.
         Terminal: JetBrains Mono 26 px sobre noche #33251A, radio 20 px. Sombras: 0 18px 40px rgba(51,37,26,.18). Sin grano ni viñeta.
OBJECTS: los cuatro platos (vídeos reales de la web, 640x360, nunca a más de 1,4x), el plano real (toma de la web), la comanda,
         el ticket (recorte de la toma 4K), la fila de Postgres (salida real de psql), el evento de Calendar (datos reales de get_event).
MOTION:  llegadas expo.out 0.4–0.6 s; cámara power2.inOut 0.5 s; salidas power3.in, 40 % más cortas; títulos por palabra
         (blur 6px→0, 0.13 s, 0.067 s entre palabras); el nombre por letra (0.06 s). Nada respira ni flota.
SHOTS:   0–6.4   cocina: "Mesa para dos, el viernes a las 21:00" + plato que cambia (arroz, croquetas, tomate, tarta);
                 "Lo que sale de la cocina"; "Casa Pit" se monta en la posición exacta del título de la web → corte por coincidencia.
         6.4–26.7 web (toma real x1.15): entrada de la página; zoom a mandos (lunes: cerrado); viernes 21:00; plano en modo
                 noche, mesas libres en pistacho; zoom a la comanda (Ana, ana@ejemplo.es, nota); ticket nº 322; la mesa 7 sale ocupada.
         26.7–37.7 dónde queda guardada: ruta Web → Postgres → Google Calendar; el ticket se aparta y entra la terminal con la fila
                 322 resaltada; barrido al evento de Calendar.
         37.7–43.7 cierre: la mesa-marca se dibuja y se llena de pistacho, "Casa Pit" por letras, "Citas · reservas por web y Telegram".
BANNED:  fondo oscuro con cosas flotando; brillos y partículas; degradados morados; etiquetas mono en mayúsculas y "01/02";
         todo centrado; todo entrando con fade + subida; texto que se mueve mientras se lee; tres tarjetas en fila; logo en una esquina;
         anillos de clic; UI inventada (lo que no se pudo grabar se rotula como tal).
QA:      t=0 (miniatura con plato y titular), t=6.3/6.45 (corte por coincidencia), t=9.2 (lunes cerrado), t=14 (mesas en pistacho),
         t=18 (comanda legible), t=22 (ticket), t=25.5 (mesa 7 ocupada), t=31 (fila 322), t=34.5 (evento), t=41 (cierre).
