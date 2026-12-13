"""Audio a texto con Parakeet (NVIDIA), en local: sin API, sin coste por audio.

parakeet-tdt-0.6b-v3 entiende 25 idiomas europeos, español incluido, y pone puntuación.
parakeet-mlx lo ejecuta en la GPU de los Mac con Apple Silicon y usa ffmpeg para leer el audio (el .ogg de Telegram).
"""

import asyncio
from functools import cache
from pathlib import Path

MODELO = "mlx-community/parakeet-tdt-0.6b-v3"
_lock = asyncio.Lock()  # un audio cada vez: el modelo no se comparte entre hilos


@cache
def _modelo():
    # Se carga la primera vez que llega un audio (la primera descarga baja ~1,2 GB de Hugging Face).
    from parakeet_mlx import from_pretrained  # import aquí: arrancar el bot sin audios no carga MLX

    return from_pretrained(MODELO)


async def transcribir(ruta: Path) -> str:
    """Texto del audio, o "" si no se ha entendido nada."""
    async with _lock:
        # to_thread: transcribir tarda unos segundos y bloquearía el bot entero mientras tanto.
        resultado = await asyncio.to_thread(lambda: _modelo().transcribe(ruta))
    return resultado.text.strip()
