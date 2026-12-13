"""Lo que comparten los agentes de clientes y del jefe: confirmaciones y fechas en texto."""

import re
import unicodedata
from datetime import datetime

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

_SI = {
    "si", "sip", "sep", "yes", "vale", "va", "ok", "okey", "okay", "dale", "venga", "claro", "hecho",
    "confirmo", "confirmado", "confirmar", "confirma", "adelante", "perfecto", "perfect", "correcto", "exacto",
    "genial", "estupendo", "fenomenal", "guay", "bien", "afirmativo", "porfa", "porfavor", "sisi",
}
_FRASES_SI = {"de acuerdo", "por supuesto", "eso es", "me parece bien", "me vale", "esta bien", "todo bien", "por favor"}
_EMOJIS_SI = ("👍", "✅", "👌", "🙌", "👏")


def _normalizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes ni signos, y sin letras repetidas: "¡Síííí!" -> ["si"], "vaaale" -> ["vale"]."""
    sin_tildes = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    palabras = re.sub(r"[^a-z ]", " ", sin_tildes).split()
    return [re.sub(r"(.)\1+", r"\1", p) for p in palabras]


_SI_NORMALIZADO = {_normalizar(p)[0] for p in _SI}
_FRASES_NORMALIZADAS = {" ".join(_normalizar(f)) for f in _FRASES_SI}


def es_si(respuesta: str, tambien: frozenset[str] = frozenset()) -> bool:
    """¿Es un sí claro? "sí", "vale, perfecto", "de acuerdo", "👍" -> True.

    "sí, pero a las 22" -> False: es demasiado larga para estar seguros, así que vuelve al LLM como "no confirmado".
    tambien: palabras que cuentan como sí solo en esta pregunta (p. ej. "cancela" al cancelar).
    """
    palabras = _normalizar(respuesta)
    # ponytail: heurística por palabras; respuestas largas o con matices las decide el LLM.
    if len(palabras) > 4:
        return False
    if respuesta.strip().startswith(_EMOJIS_SI):  # "👍", "✅ gracias"
        return True
    if not palabras:  # otros emojis o signos sueltos
        return False
    return palabras[0] in _SI_NORMALIZADO | tambien or any(" ".join(palabras).startswith(f) for f in _FRASES_NORMALIZADAS)


def cuando(t: datetime) -> str:
    return f"el {DIAS[t.weekday()]} {t:%d/%m} a las {t:%H:%M}"
