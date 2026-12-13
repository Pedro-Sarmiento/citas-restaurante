// El plano de Casa Pit es el formulario: día, hora y personas encienden las mesas libres, y al tocar una
// se abre la comanda. Las reglas (qué mesa vale para cuántos) las decide la API; aquí solo se dibuja.

// Geometría del salón, sacada de docs/plano-casa-pit.jpeg. Las sillas: cuántas por lado (a=arriba, b=abajo,
// i=izquierda, d=derecha). Es dibujo, no regla: las plazas de verdad vienen de la tabla mesas.
const MESAS = {
  1: { x: 428, y: 705, w: 88, h: 88, s: { i: 1, a: 1 } },
  2: { x: 516, y: 705, w: 88, h: 88, s: { d: 1, a: 1 } },
  3: { x: 1218, y: 705, w: 88, h: 88, s: { i: 1, a: 1 } },
  4: { x: 1306, y: 705, w: 88, h: 88, s: { d: 1, a: 1 } },
  5: { x: 430, y: 457, w: 130, h: 100, s: { a: 2, b: 2 } },
  6: { x: 562, y: 457, w: 130, h: 100, s: { a: 2, b: 2 } },
  7: { x: 930, y: 389, w: 100, h: 100, s: { a: 1, b: 1, i: 1, d: 1 } },
  8: { x: 930, y: 610, w: 100, h: 100, s: { a: 1, b: 1, i: 1, d: 1 } },
  9: { x: 1170, y: 397, w: 186, h: 102, s: { a: 3, b: 3 } },
  10: { x: 1358, y: 397, w: 184, h: 102, s: { a: 3, b: 3 } },
  11: { x: 1220, y: 133, w: 205, h: 100, s: { a: 3, b: 3, i: 1, d: 1 } },
  12: { x: 170, y: 910, w: 90, h: 88, s: { i: 1, d: 1 } },
  13: { x: 432, y: 910, w: 90, h: 88, s: { i: 1, d: 1 } },
  14: { x: 1030, y: 863, w: 106, h: 124, s: { i: 2, d: 2 } },
  15: { x: 1304, y: 863, w: 106, h: 124, s: { i: 2, d: 2 } },
};
const ZONA = (id) => (id >= 12 ? "terraza" : "interior");
const W = 1575, H = 1065;
const PUERTA = { x: 790, y: 815 };
const CENA = 19; // ponytail: a partir de las 19:00 es turno de cena y el plano se pone de noche

const DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
  "octubre", "noviembre", "diciembre"];

const $ = (sel) => document.querySelector(sel);
const NS = "http://www.w3.org/2000/svg";
const reducido = matchMedia("(prefers-reduced-motion: reduce)");

const estado = { fecha: "", personas: 2, max: 12, zona: null, inicio: null, opciones: [], eleccion: null };

// ---------- dibujo ----------

function el(tag, attrs = {}, padre) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (padre) padre.append(n);
  return n;
}

function sillas(m) {
  // Rectángulos redondeados pegados a cada lado de la mesa, repartidos a lo largo del lado.
  const out = [], g = 10, f = 34, p = 26; // separación, fondo y ancho de la silla
  const reparto = (n, largo) => Array.from({ length: n }, (_, k) => (largo * (k + 1)) / (n + 1));
  for (const c of reparto(m.s.a || 0, m.w)) out.push({ x: m.x + c - p / 2, y: m.y - g - f, w: p, h: f });
  for (const c of reparto(m.s.b || 0, m.w)) out.push({ x: m.x + c - p / 2, y: m.y + m.h + g, w: p, h: f });
  for (const c of reparto(m.s.i || 0, m.h)) out.push({ x: m.x - g - f, y: m.y + c - p / 2, w: f, h: p });
  for (const c of reparto(m.s.d || 0, m.h)) out.push({ x: m.x + m.w + g, y: m.y + c - p / 2, w: f, h: p });
  return out;
}

function dibujar(vertical) {
  // En el móvil el salón se gira 90°: así las mesas son más grandes que un dedo.
  const svg = el("svg", {
    viewBox: vertical ? `0 0 ${H} ${W}` : `0 0 ${W} ${H}`,
    role: "group", "aria-label": "Plano del restaurante. Mesas 1 a 11 en el interior, 12 a 15 en la terraza.",
  });
  const giro = el("g", vertical ? { transform: `translate(${H} 0) rotate(90)` } : {}, svg);

  const defs = el("defs", {}, svg);
  const rayas = el("pattern", { id: "rayas", width: 14, height: 14, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
  el("line", { x1: 0, y1: 0, x2: 0, y2: 14, class: "raya" }, rayas);

  // Zonas: se tocan para filtrar. Van debajo de las mesas.
  for (const [zona, r] of [["interior", { x: 11, y: 12, width: 1554, height: 803 }], ["terraza", { x: 11, y: 815, width: 1554, height: 240 }]]) {
    const z = el("rect", { ...r, class: `zona zona-${zona}`, "data-zona": zona, role: "button", tabindex: 0,
      "aria-pressed": "false", "aria-label": `Solo ${zona}` }, giro);
    z.addEventListener("click", () => elegirZona(zona));
    teclado(z, () => elegirZona(zona));
  }

  const e = el("g", { class: "estructura", "aria-hidden": "true" }, giro);
  el("path", { d: "M11 815 V12 H1565 V815 M11 815 H742 M835 815 H1565", class: "muro" }, e);
  el("path", { d: "M742 815 A93 93 0 0 1 835 815 M742 815 V722", class: "puerta" }, e); // la puerta, abierta hacia dentro
  el("path", { d: "M11 815 V1055 H660 M916 1055 H1565 V815", class: "muro fino" }, e);
  el("path", { d: "M24 830 V1040 H645 M931 1040 H1550 V830", class: "jardinera" }, e);
  el("rect", { x: 33, y: 35, width: 325, height: 53, class: "mueble" }, e);
  el("rect", { x: 36, y: 215, width: 50, height: 485, class: "mueble" }, e);
  el("rect", { x: 175, y: 215, width: 58, height: 485, class: "mueble" }, e);
  for (let k = 0; k < 8; k++) el("circle", { cx: 265, cy: 255 + k * 57, r: 16, class: "taburete" }, e);
  el("rect", { x: 358, y: 35, width: 498, height: 245, class: "cocina" }, e);
  el("rect", { x: 497, y: 268, width: 216, height: 35, class: "mueble" }, e);
  el("rect", { x: 868, y: 35, width: 224, height: 245, class: "aseos" }, e);
  for (const [cx, cy] of [[1142, 77], [1500, 77], [70, 760], [1505, 760]]) el("circle", { cx, cy, r: 24, class: "planta" }, e);
  for (const [t, x, y] of [["Cocina", 607, 165], ["Aseos", 980, 165], ["Barra", 134, 180], ["Terraza", 790, 945]]) {
    const n = el("text", { x, y, class: "rotulo" }, e);
    n.textContent = t;
    if (vertical) n.setAttribute("transform", `rotate(-90 ${x} ${y})`);
  }

  const capa = el("g", { class: "mesas" }, giro);
  for (const [id, m] of Object.entries(MESAS)) {
    const plazas = sillas(m).length;
    const g = el("g", { class: "mesa", "data-id": id, role: "button", tabindex: -1, "aria-disabled": "true",
      "aria-label": `Mesa ${id}, ${ZONA(id)}` }, capa);
    // Retraso del encendido: según la distancia a la puerta, como si alguien fuera encendiendo velas.
    const d = Math.hypot(m.x + m.w / 2 - PUERTA.x, m.y + m.h / 2 - PUERTA.y);
    g.style.setProperty("--retraso", `${Math.round(d * 0.35)}ms`);
    g.style.transformOrigin = `${m.x + m.w / 2}px ${m.y + m.h / 2}px`;
    sillas(m).forEach((s, k) => el("rect", { ...s, width: s.w, height: s.h, rx: 9, class: "silla", "data-k": k }, g));
    el("rect", { x: m.x, y: m.y, width: m.w, height: m.h, rx: 4, class: "tablero" }, g);
    const t = el("text", { x: m.x + m.w / 2, y: m.y + m.h / 2, class: "numero" }, g);
    t.textContent = id;
    if (vertical) t.setAttribute("transform", `rotate(-90 ${m.x + m.w / 2} ${m.y + m.h / 2})`);
    g.dataset.plazas = plazas;
    g.addEventListener("click", () => tocarMesa(+id));
    teclado(g, () => tocarMesa(+id));
  }
  return svg;
}

function teclado(n, accion) {
  n.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); accion(); }
  });
}

const movil = matchMedia("(max-width: 720px)");
function montarPlano() {
  $("#plano").replaceChildren(dibujar(movil.matches));
  pintar();
}

// ---------- estado → plano ----------

function opcionDe(id) {
  return estado.opciones.find((o) => o.mesas.includes(id)); // vienen ordenadas: la mejor primero
}

function pintar() {
  const plano = $("#plano");
  const hora = estado.inicio ? +estado.inicio.slice(11, 13) : null; // hora de Madrid, tal cual la da la API
  plano.dataset.noche = hora !== null && (hora >= CENA || hora < 5) ? "si" : "no";
  plano.dataset.estado = estado.inicio ? "horas" : "espera";

  for (const z of plano.querySelectorAll(".zona")) {
    const activa = estado.zona === z.dataset.zona;
    z.setAttribute("aria-pressed", activa);
    z.classList.toggle("apagada", estado.zona !== null && !activa);
    z.setAttribute("aria-label", activa ? `Quitar filtro: ${z.dataset.zona}` : `Solo ${z.dataset.zona}`);
  }

  const elegidas = estado.eleccion?.mesas ?? [];
  for (const g of plano.querySelectorAll(".mesa")) {
    const id = +g.dataset.id;
    const o = estado.inicio && opcionDe(id);
    g.classList.toggle("libre", !!o);
    g.classList.toggle("elegida", elegidas.includes(id));
    g.setAttribute("tabindex", o ? 0 : -1);
    g.setAttribute("aria-disabled", o ? "false" : "true");
    const junta = o && o.mesas.length > 1 ? `, junto a la ${o.mesas.filter((m) => m !== id).join(" y ")}` : "";
    g.setAttribute("aria-label", `Mesa ${id}, ${ZONA(id)}` + (o ? `, libre para ${estado.personas}${junta}` : estado.inicio ? ", no disponible" : ""));

    // Sillas: en las mesas libres se ve cómo se sentaría el grupo; las que sobran se apartan.
    let quedan = estado.personas;
    if (o) for (const m of o.mesas) { if (m === id) break; quedan -= +plano.querySelector(`.mesa[data-id="${m}"]`).dataset.plazas; }
    for (const s of g.querySelectorAll(".silla")) {
      const k = +s.dataset.k;
      s.classList.toggle("ocupada", !!o && k < quedan);
      s.classList.toggle("sobra", !!o && k >= quedan);
      s.style.setProperty("--k", k);
    }
  }
}

// ---------- datos ----------

async function api(ruta, opciones) {
  const r = await fetch(ruta, opciones);
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(datos.error || "No se ha podido conectar. Inténtalo de nuevo."), { status: r.status });
  return datos;
}

const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== null && v !== "")).toString();

function aviso(texto) { $("#aviso").textContent = texto; }

async function cargarDia() {
  const { fecha, personas, zona } = estado;
  if (!fecha) return;
  let dia;
  try {
    dia = await api(`/api/dia?${qs({ fecha, personas, zona })}`);
  } catch (e) { return aviso(e.message); }
  if (fecha !== estado.fecha || personas !== estado.personas || zona !== estado.zona) return; // llegó tarde

  const caja = $("#horas");
  caja.replaceChildren(...dia.horas.map((h, k) => {
    const l = document.createElement("label");
    l.className = "chip";
    l.style.setProperty("--k", Math.min(k, 12));
    l.innerHTML = `<input type="radio" name="hora" value="${h.inicio}"><span>${h.hora}</span>`;
    return l;
  }));
  if (!dia.horas.some((h) => h.inicio === estado.inicio)) estado.inicio = null;
  const marcada = caja.querySelector(`input[value="${CSS.escape(estado.inicio ?? "")}"]`);
  if (marcada) marcada.checked = true;

  if (dia.cerrado) aviso("Ese día cerramos. Prueba con otro.");
  else if (!dia.horas.length) aviso(`No queda sitio para ${estado.personas} ese día${zona ? ` en ${zona}` : ""}. Prueba otro día${zona ? " u otra zona" : ""}.`);
  else if (!estado.inicio) aviso("Elige una hora para ver qué mesas quedan libres.");
  await cargarMesas();
}

async function cargarMesas() {
  estado.eleccion = null;
  if (!estado.inicio) { estado.opciones = []; return pintar(); }
  const { inicio, personas, zona } = estado;
  try {
    const r = await api(`/api/mesas?${qs({ inicio, personas, zona })}`);
    if (inicio !== estado.inicio || personas !== estado.personas || zona !== estado.zona) return;
    estado.opciones = r.opciones;
  } catch (e) { estado.opciones = []; aviso(e.message); }
  pintar();
  const libres = new Set(estado.opciones.flatMap((o) => o.mesas)).size;
  if (libres) aviso(`${libres === 1 ? "Queda 1 mesa libre" : `Quedan ${libres} mesas libres`} a las ${horaDe(inicio)}. Toca una para reservarla.`);
  else aviso("A esa hora ya no queda mesa. Prueba otra hora.");
}

// ---------- acciones ----------

function elegirZona(zona) {
  estado.zona = estado.zona === zona ? null : zona;
  pintar();
  cargarDia();
}

function tocarMesa(id) {
  const o = estado.inicio && opcionDe(id);
  if (!o) return;
  estado.eleccion = o;
  pintar();
  abrirComanda(o);
}

const horaDe = (iso) => iso.slice(11, 16);
function fechaLarga(iso) {
  const [a, m, d] = iso.slice(0, 10).split("-").map(Number);
  const f = new Date(a, m - 1, d);
  return `${DIAS[f.getDay()]} ${d} de ${MESES[m - 1]}`;
}
const nombreMesas = (o) => (o.mesas.length > 1 ? `Mesas ${o.mesas.join(" y ")}` : `Mesa ${o.mesas[0]}`);

function rellenar(dl, filas) {
  dl.replaceChildren(...filas.flatMap(([k, v]) => {
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = k; dd.textContent = v;
    return [dt, dd];
  }));
}

let ultimoFoco = null;
function abrirComanda(o) {
  ultimoFoco = document.activeElement;
  const d = $("#comanda");
  $("#comanda-titulo").textContent = nombreMesas(o);
  rellenar($("#resumen"), [
    ["Día", fechaLarga(estado.inicio)],
    ["Hora", horaDe(estado.inicio)],
    ["Personas", String(estado.personas)],
    ["Zona", o.zona === "terraza" ? "Terraza" : "Interior"],
  ]);
  $("#error").textContent = "";
  $("#form-reserva").hidden = false;
  $("#ticket").hidden = true;
  $("#enviar").textContent = `Reservar ${nombreMesas(o).toLowerCase()}`;
  d.showModal();
  $("#nombre").focus();
}

function cerrarComanda() {
  $("#comanda").close();
}

async function enviar(ev) {
  ev.preventDefault();
  const f = ev.target;
  const nombre = f.nombre.value.trim(), email = f.email.value.trim();
  if (!nombre) { $("#error").textContent = "Escribe a nombre de quién va la reserva."; return f.nombre.focus(); }
  if (!f.email.checkValidity() || !email) { $("#error").textContent = "Escribe un email válido, por ejemplo ana@correo.es."; return f.email.focus(); }

  const boton = $("#enviar");
  boton.disabled = true;
  try {
    const r = await api("/api/reservas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ inicio: estado.inicio, personas: estado.personas, mesas: estado.eleccion.mesas,
        nombre, email, notas: f.notas.value }),
    });
    mostrarTicket(r);
    f.reset();
  } catch (e) {
    $("#error").textContent = e.message;
    if (e.status === 409) cargarMesas(); // la mesa se ha ocupado: el plano se pone al día
  } finally {
    boton.disabled = false;
  }
}

function mostrarTicket(r) {
  $("#form-reserva").hidden = true;
  const t = $("#ticket");
  $("#ticket-num").textContent = `Reserva nº ${r.id}`;
  rellenar($("#ticket-datos"), [
    ["A nombre de", r.nombre],
    ["Día", fechaLarga(r.inicio)],
    ["Hora", horaDe(r.inicio)],
    ["Personas", String(r.personas)],
    [r.mesas.length > 1 ? "Mesas" : "Mesa", `${r.mesas.join(" y ")}, ${r.zona}`],
  ]);
  t.hidden = false;
  t.focus();
  cargarDia(); // la mesa ya no está libre
}

// ---------- arranque ----------

function hoyISO() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function personas(n) {
  estado.personas = Math.max(1, Math.min(estado.max, n));
  $("#personas").value = estado.personas;
  $("#menos").disabled = estado.personas <= 1;
  $("#mas").disabled = estado.personas >= estado.max;
  if (n > estado.max) aviso(`Por la web reservamos hasta ${estado.max}. Para grupos más grandes, escríbenos por Telegram.`);
  cargarDia();
}

function iniciar() {
  montarPlano();
  movil.addEventListener("change", montarPlano);

  const fecha = $("#fecha");
  estado.fecha = fecha.value = fecha.min = hoyISO();
  fecha.addEventListener("change", () => { estado.fecha = fecha.value; cargarDia(); });
  $("#menos").addEventListener("click", () => personas(estado.personas - 1));
  $("#mas").addEventListener("click", () => personas(estado.personas + 1));
  $("#horas").addEventListener("change", (ev) => { estado.inicio = ev.target.value; cargarMesas(); });
  $("#mandos").addEventListener("submit", (ev) => ev.preventDefault());

  $("#form-reserva").addEventListener("submit", enviar);
  $("#cerrar").addEventListener("click", cerrarComanda);
  $("#hecho").addEventListener("click", cerrarComanda);
  const d = $("#comanda");
  d.addEventListener("click", (ev) => { if (ev.target === d) cerrarComanda(); }); // tocar fuera cierra
  d.addEventListener("close", () => {
    estado.eleccion = null;
    pintar();
    if (ultimoFoco?.isConnected) ultimoFoco.focus();
  });

  api("/api/info").then((i) => {
    $("#telegram").href = i.telegram;
    estado.max = i.max_personas;
  }).catch(() => {});
  personas(2);
}

iniciar();

// Los vídeos de los platos se quedan quietos (en su primer fotograma) si se pide menos movimiento.
if (reducido.matches) document.querySelectorAll(".platos video").forEach((v) => { v.removeAttribute("autoplay"); v.pause(); });
