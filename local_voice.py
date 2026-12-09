"""Local Russian male speech. Piper runs as a separate process."""

import hashlib
import json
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

    destination = Path(output_path).resolve()
    with _voice_lock, tempfile.TemporaryDirectory() as work:
        model = _voice_model()
        input_path = Path(work) / "text.txt"
        wav_path = Path(work) / "speech.wav"
        input_path.write_text(text, encoding="utf-8")
        subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), str(model), str(input_path), str(wav_path)],
            check=True, timeout=28, capture_output=True,
            env=dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1"),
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


def _render_wav(model_path: str, input_path: str, output_path: str):
    import onnxruntime
    from piper import PiperVoice, SynthesisConfig
    from piper.config import PiperConfig

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = onnxruntime.InferenceSession(
        model_path, sess_options=options, providers=["CPUExecutionProvider"],
    )
    config = PiperConfig.from_dict(json.loads(Path(model_path + ".json").read_text(encoding="utf-8")))
    voice = PiperVoice(session=session, config=config)
    with wave.open(output_path, "wb") as target:
        voice.synthesize_wav(Path(input_path).read_text(encoding="utf-8"), target,
                             syn_config=SynthesisConfig(length_scale=1.08))


if __name__ == "__main__":
    _render_wav(*sys.argv[1:])
