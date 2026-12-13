"""Audio a texto con Parakeet (NVIDIA), en local: sin API, sin coste por audio.

parakeet-tdt-0.6b-v3 entiende 25 idiomas europeos, español incluido, y pone puntuación. Mismo modelo en los dos sitios:
- Mac con Apple Silicon: parakeet-mlx, en la GPU.
- Linux (y el resto): onnx-asr, en la CPU. Solo lee WAV, así que ffmpeg pasa antes el .ogg de Telegram a WAV.
Las dos usan ffmpeg para leer el audio.
"""

import asyncio
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

MODELO = "mlx-community/parakeet-tdt-0.6b-v3"
MODELO_ONNX = "nemo-parakeet-tdt-0.6b-v3"
# Un solo hilo para todo lo de MLX: el modelo solo se puede usar desde el hilo que lo cargó ("There is no
# Stream(cpu, 1) in current thread"). Además pone los audios en cola, uno cada vez.
_hilo = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parakeet")


async def _en_hilo(funcion):
    return await asyncio.get_running_loop().run_in_executor(_hilo, funcion)


@cache
def _modelo():
    """Función audio -> texto. Se carga una vez y queda en memoria mientras viva el proceso (la primera vez descarga el modelo)."""
    # imports aquí: los tests que no transcriben no cargan ningún modelo
    try:
        from parakeet_mlx import from_pretrained
    except ImportError:  # no es un Mac con Apple Silicon: pyproject instala onnx-asr en su lugar
        import onnx_asr

        modelo = onnx_asr.load_model(MODELO_ONNX)
        return lambda ruta: modelo.recognize(_a_wav(ruta))
    modelo = from_pretrained(MODELO)
    return lambda ruta: modelo.transcribe(ruta).text


def _a_wav(ruta: Path) -> str:
    """WAV de 16 kHz mono al lado del audio (el bot lo guarda en una carpeta temporal que se borra entera)."""
    wav = ruta.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ruta), "-ac", "1", "-ar", "16000", str(wav)], check=True)
    return str(wav)


async def cargar() -> None:
    """Carga el modelo ya al arrancar el bot, para que el primer audio no espere."""
    await _en_hilo(_modelo)


async def transcribir(ruta: Path) -> str:
    """Texto del audio, o "" si no se ha entendido nada."""
    # En otro hilo: transcribir tarda unos segundos y bloquearía el bot entero mientras tanto.
    return (await _en_hilo(lambda: _modelo()(ruta))).strip()
