"""Audio a texto con Parakeet (NVIDIA), en local: sin API, sin coste por audio.

parakeet-tdt-0.6b-v3 entiende 25 idiomas europeos, español incluido, y pone puntuación.
parakeet-mlx lo ejecuta en la GPU de los Mac con Apple Silicon y usa ffmpeg para leer el audio (el .ogg de Telegram).
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

MODELO = "mlx-community/parakeet-tdt-0.6b-v3"
# Un solo hilo para todo lo de MLX: el modelo solo se puede usar desde el hilo que lo cargó ("There is no
# Stream(cpu, 1) in current thread"). Además pone los audios en cola, uno cada vez.
_hilo = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parakeet")


async def _en_hilo(funcion):
    return await asyncio.get_running_loop().run_in_executor(_hilo, funcion)


@cache
def _modelo():
    # Se carga una vez y queda en memoria mientras viva el proceso (la primera descarga baja ~1,2 GB).
    from parakeet_mlx import from_pretrained  # import aquí: los tests que no transcriben no cargan MLX

    return from_pretrained(MODELO)


async def cargar() -> None:
    """Carga el modelo ya al arrancar el bot, para que el primer audio no espere."""
    await _en_hilo(_modelo)


async def transcribir(ruta: Path) -> str:
    """Texto del audio, o "" si no se ha entendido nada."""
    # En otro hilo: transcribir tarda unos segundos y bloquearía el bot entero mientras tanto.
    resultado = await _en_hilo(lambda: _modelo().transcribe(ruta))
    return resultado.text.strip()
