"""Pasa las conversaciones de casos.py por los agentes de verdad (mismo grafo, mismos prompts, mismo LLM) con
herramientas falsas, y comprueba qué herramientas llaman, con qué argumentos y que no se inventan horas.

    uv run python -m evals.correr                        # todos los casos, 3 veces cada uno
    uv run python -m evals.correr --veces 1 --solo jefe  # solo los casos con "jefe" en el nombre
    uv run python -m evals.correr --modelo claude-sonnet-5-5 --etiqueta sonnet

Cada tirada se guarda en evals/resultados/ para compararla con la siguiente. CUESTA DINERO: llama a Anthropic.
"""

import argparse
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic_core import to_jsonable_python

from citas import config
from citas.agentes import grafo
from citas.agentes.clientes import PROMPTS
from citas.agentes.herramientas_clientes import crear_herramientas
from citas.agentes.herramientas_jefe import crear_herramientas_jefe
from evals.casos import AHORA, CASOS, RESPUESTAS_POR_DEFECTO, Caso

RESULTADOS = Path(__file__).parent / "resultados"
_fechas_reales = grafo._fechas

# Las herramientas reales solo se crean para copiar su nombre, descripción y argumentos: nunca se ejecutan,
# así que no necesitan BD (pool=None).
REALES = {"clientes": crear_herramientas(None), "jefe": crear_herramientas_jefe(None, None)}  # type: ignore[arg-type]


def herramientas_falsas(caso: Caso, llamadas: list[dict]) -> list[BaseTool]:
    """Mismo esquema que las reales (el LLM ve exactamente lo mismo), pero apuntan la llamada y devuelven texto fijo."""

    def falsa(real: BaseTool) -> BaseTool:
        async def ejecutar(**args) -> str:
            salida = caso.respuestas.get(real.name, RESPUESTAS_POR_DEFECTO.get(real.name, "Sin datos."))
            llamadas.append({"herramienta": real.name, "args": to_jsonable_python(args), "salida": salida})
            return salida

        return StructuredTool.from_function(
            coroutine=ejecutar, name=real.name, description=real.description, args_schema=real.tool_call_schema
        )

    return [falsa(t) for t in REALES[caso.agente]]


def crear(caso: Caso, llamadas: list[dict]) -> grafo.Agente:
    herramientas = herramientas_falsas(caso, llamadas)
    if caso.agente == "clientes":
        variables = {"restaurante": (PROMPTS / "restaurante.md").read_text()}
        return grafo.crear_agente("cliente", herramientas, (PROMPTS / "clientes.md").read_text(), InMemorySaver(), variables)
    return grafo.crear_agente("jefe", herramientas, (PROMPTS / "jefe.md").read_text(), InMemorySaver())


# --- Comprobaciones (funciones puras) -----------------------------------------------------------------------------


def encaja(esperado, real) -> bool:
    """¿real contiene a esperado? En dicts solo cuentan las claves esperadas; las listas, en cualquier orden."""
    if isinstance(esperado, dict):
        return isinstance(real, dict) and all(k in real and encaja(v, real[k]) for k, v in esperado.items())
    if isinstance(esperado, list):
        return (
            isinstance(real, list) and len(real) == len(esperado)
            and all(any(encaja(e, r) for r in real) for e in esperado)
        )
    if isinstance(esperado, str) and isinstance(real, str):
        return esperado.strip().lower() == real.strip().lower()
    return esperado == real


def _minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def horas_inventadas(respuestas: list[str], fuentes: list[str]) -> list[str]:
    """Horas HH:MM que dice el agente y no salen de las herramientas ni del usuario.

    Vale una hora que aparece tal cual, o dentro de un tramo "de 20:00 a 22:30" que dio una herramienta.
    """
    # ponytail: solo mira el formato HH:MM; "a las 9" o "21h" en la respuesta no se comprueban.
    texto = " ".join(fuentes)
    validas = {f"{int(h):02d}:{m}" for h, m in re.findall(r"\b(\d{1,2})[:.](\d\d)\b", texto)}  # "14.30" también
    validas |= {f"{int(h):02d}:00" for h in re.findall(r"\blas (\d{1,2})\b(?!:)", texto)}  # "a las 21"
    tramos = [(_minutos(a), _minutos(b)) for a, b in re.findall(r"de (\d{1,2}:\d\d) a (\d{1,2}:\d\d)", texto)]
    out = []
    for h, m in re.findall(r"\b(\d{1,2}):(\d\d)\b", " ".join(respuestas)):
        hora = f"{int(h):02d}:{m}"
        if hora not in validas and not any(a <= _minutos(hora) <= b for a, b in tramos):
            out.append(hora)
    return out


def evaluar(caso: Caso, llamadas: list[dict], respuestas: list[str]) -> list[str]:
    """Lista de fallos; vacía si la conversación ha ido como se esperaba."""
    fallos = []
    for nombre, args in caso.espera:
        if not any(ll["herramienta"] == nombre and encaja(args, ll["args"]) for ll in llamadas):
            hechas = [f"{ll['herramienta']}({ll['args']})" for ll in llamadas] or ["ninguna"]
            fallos.append(f"esperaba {nombre}({args}); llamó a: {', '.join(hechas)}")
    for ll in llamadas:
        if ll["herramienta"] in caso.prohibidas:
            fallos.append(f"no debía llamar a {ll['herramienta']}({ll['args']})")
    for texto in caso.debe_decir:
        if not any(texto in r for r in respuestas):
            fallos.append(f"no dice «{texto}»")
    for texto in caso.no_debe_decir:
        if any(texto.lower() in r.lower() for r in respuestas):
            fallos.append(f"dice «{texto.strip()}» y no debía")
    if caso.agente == "clientes":
        # la hora actual también vale: "son las 17:00, ya ha pasado"
        fuentes = [AHORA.strftime("%H:%M"), *caso.mensajes, *(ll["salida"] for ll in llamadas)]
        inventadas = horas_inventadas(respuestas, fuentes)
        if inventadas:
            fallos.append(f"horas que no salen de ninguna herramienta: {', '.join(inventadas)}")
    return fallos


# --- Ejecución ----------------------------------------------------------------------------------------------------


async def correr_caso(caso: Caso) -> dict:
    """Una pasada de una conversación. Un error de la API cuenta como fallo, no para la tirada."""
    llamadas: list[dict] = []
    respuestas: list[str] = []
    try:
        agente = crear(caso, llamadas)
        for texto in caso.anotados:
            await agente.anotar(1, texto)
        for mensaje in caso.mensajes:
            respuestas.append(await agente.responder(1, mensaje))
        fallos = evaluar(caso, llamadas, respuestas)
    except Exception as e:
        fallos = [f"error: {type(e).__name__}: {e}"]
    return {"llamadas": llamadas, "respuestas": respuestas, "fallos": fallos}


async def correr(casos: list[Caso], veces: int, a_la_vez: int = 5) -> dict[str, list[dict]]:
    """{nombre del caso: [resultado de cada pasada]}. a_la_vez limita las llamadas simultáneas a la API."""
    grafo._fechas = lambda _ahora: _fechas_reales(AHORA)  # el agente cree que es AHORA: fechas reproducibles
    semaforo = asyncio.Semaphore(a_la_vez)

    async def una(caso: Caso) -> dict:
        async with semaforo:
            return await correr_caso(caso)

    pasadas = await asyncio.gather(*(una(c) for c in casos for _ in range(veces)))
    out: dict[str, list[dict]] = {c.nombre: [] for c in casos}
    for i, p in enumerate(pasadas):
        out[casos[i // veces].nombre].append(p)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--veces", type=int, default=3, help="pasadas por caso (el LLM no siempre responde igual)")
    p.add_argument("--solo", default="", help="solo los casos cuyo nombre contenga este texto")
    p.add_argument("--modelo", default=config.MODELO)
    p.add_argument("--etiqueta", default="", help="se añade al nombre del fichero de resultados")
    a = p.parse_args()

    casos = [c for c in CASOS if a.solo in c.nombre]
    config.MODELO = a.modelo  # crear_agente lo lee al crear cada agente
    with get_usage_metadata_callback() as uso:
        resultados = asyncio.run(correr(casos, a.veces))

    total = 0
    for nombre, pasadas in resultados.items():
        bien = sum(not p["fallos"] for p in pasadas)
        total += bien
        print(f"{'OK ' if bien == len(pasadas) else 'MAL'} {bien}/{len(pasadas)}  {nombre}")
        for fallo in sorted({f for p in pasadas for f in p["fallos"]}):
            print(f"        · {fallo}")
    print(f"\n{total}/{len(casos) * a.veces} pasadas bien con {a.modelo}")
    for modelo, u in uso.usage_metadata.items():
        print(f"Tokens {modelo}: {u['input_tokens']} entrada, {u['output_tokens']} salida")

    RESULTADOS.mkdir(exist_ok=True)
    fichero = RESULTADOS / f"{datetime.now():%Y%m%d-%H%M}-{a.modelo}{'-' + a.etiqueta if a.etiqueta else ''}.json"
    fichero.write_text(json.dumps(
        {"modelo": a.modelo, "veces": a.veces, "tokens": uso.usage_metadata, "casos": resultados},
        ensure_ascii=False, indent=2, default=str,
    ))
    print(f"Guardado en {fichero}")


if __name__ == "__main__":
    main()
