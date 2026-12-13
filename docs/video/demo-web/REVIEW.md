# REVIEW · demo de la web

## Decisiones creativas
- Storyline A, "Una mesa para el viernes" (STORYLINES.md). B (toma continua sobre el plano) y C (montaje al ritmo) no se hicieron.
- El paso de la cocina a la web es un corte por coincidencia: "Casa Pit" se monta en la posición y tamaño medidos del
  título de la web (x 606–1304, y 344–476) y la toma arranca justo en ese fotograma.
- La toma va a 1,15x. El cursor está dibujado encima y sincronizado con los clics del guion (desfase de 4,18 s, medido).
  La fecha la puso el guion y no un selector, así que el cursor sobre el campo "Día" es una ayuda visual.
- Los platos se ven a 1,3x como mucho, porque los vídeos son de 640x360.

## Qué se midió y qué solo se miró
- `check`: 0 errores. Avisos que se dejan a propósito:
  - `line_unread` en la SQL y en la tabla de psql: basta leer la fila resaltada.
  - `line_unread` en "Casa Pit": cuenta cada letra como una palabra.
  - "Tomate con pistacho" está 0,93 s en pantalla, por el ritmo del montaje.
  - `nested_media_start_basis_ambiguous`: los tiempos locales a la escena son los que se quieren.
  - `subcomposition_blanks_before_host`: las escenas van en cadena.
- Audio medido, no escuchado: −22 LUFS integrados, pico real −5,6 dBTP, sin clipping. Solo hay SFX locales
  (clics, tecleo y dos barridos), no hay música.
- El corte por coincidencia se comprobó píxel a píxel en t=6,3 y t=6,5.

## El plano más flojo
- La terminal de Postgres en el móvil (360 px): la SQL no se lee. Con más tiempo, un zoom sobre la fila 322 después de resaltarla.
- Calendar se ve como un panel con los datos reales de la API y no como la toma del navegador (no había sesión de
  Google). Cómo cambiarlo: ../COMO-EDITAR.md.
