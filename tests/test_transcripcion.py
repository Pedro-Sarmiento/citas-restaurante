"""Parakeet de verdad (local, gratis). Se salta si el modelo no está descargado."""

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from citas.integraciones import transcripcion

_CACHE = Path.home() / ".cache/huggingface/hub/models--mlx-community--parakeet-tdt-0.6b-v3"


@pytest.mark.skipif(not _CACHE.exists() or not shutil.which("say"), reason="sin modelo descargado o sin macOS")
def test_varios_audios_tras_cargar(tmp_path):
    aiff, ogg = tmp_path / "a.aiff", tmp_path / "audio"  # sin extensión, como lo guarda el bot
    subprocess.run(["say", "-o", aiff, "Mesa para cuatro el sábado"], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", aiff, "-c:a", "libopus", "-f", "ogg", ogg], check=True)

    async def prueba():
        await transcripcion.cargar()
        # Varios seguidos: con hilos distintos MLX fallaba a partir del segundo.
        return [await transcripcion.transcribir(ogg) for _ in range(3)]

    textos = asyncio.run(prueba())
    assert all("mesa para cuatro" in t.lower() for t in textos), textos
