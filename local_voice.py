"""Local Russian male speech. Piper runs as a separate process."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path

VOICE_NAME = "ru_RU-dmitri-medium"
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/ru/ru_RU/dmitri/medium/"
VOICE_FILES = {
    f"{VOICE_NAME}.onnx": "9ed9941bac7373f2ec1be36627e0e71a349a59ca5522d4363fd50701db05193a",
    f"{VOICE_NAME}.onnx.json": "c3741c9c1558fc38e902fd80d39155c32a7d019d7d17e3a43eac66b7bd3fbe09",
}
_voice_lock = threading.Lock()


def _voice_model() -> Path:
    directory = Path(os.environ.get("GYERT_VOICE_DIR", ".voice-cache"))
    directory.mkdir(parents=True, exist_ok=True)
    for filename, digest in VOICE_FILES.items():
        target = directory / filename
        if target.is_file():
            continue
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                with urllib.request.urlopen(VOICE_URL + filename, timeout=15) as response:
                    shutil.copyfileobj(response, handle, length=256 * 1024)
                handle.close()
                with temporary.open("rb") as downloaded:
                    if hashlib.file_digest(downloaded, "sha256").hexdigest() != digest:
                        raise RuntimeError("Downloaded voice checksum mismatch")
                temporary.replace(target)
            finally:
                handle.close()
                temporary.unlink(missing_ok=True)
    return directory.joinpath(f"{VOICE_NAME}.onnx").resolve()


def warm_local_voice():
    with _voice_lock:
        _voice_model()


def synthesize_local(text: str, output_path: str):
    import lameenc

    piper = shutil.which("piper", path=str(Path(sys.executable).parent)) or shutil.which("piper")
    if piper is None:
        raise RuntimeError("Piper is unavailable")
    destination = Path(output_path).resolve()
    with _voice_lock, tempfile.TemporaryDirectory() as work:
        model = _voice_model()
        input_path = Path(work) / "text.txt"
        wav_path = Path(work) / "speech.wav"
        input_path.write_text(text, encoding="utf-8")
        subprocess.run(
            [piper, "-m", str(model), "-i", str(input_path), "-f", str(wav_path), "--length-scale", "1.08"],
            check=True, timeout=18, capture_output=True,
        )
        with wave.open(str(wav_path), "rb") as audio:
            encoder = lameenc.Encoder()
            encoder.set_bit_rate(64)
            encoder.set_in_sample_rate(audio.getframerate())
            encoder.set_channels(audio.getnchannels())
            encoder.set_quality(3)
            mp3 = encoder.encode(audio.readframes(audio.getnframes())) + encoder.flush()
        if len(mp3) < 1000:
            raise RuntimeError("Piper returned no audio")
        destination.write_bytes(mp3)
