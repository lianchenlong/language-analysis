"""Pinned, explicitly provisioned offline Kokoro neural reference speech."""
import json
import os
import uuid
import wave
from .paths import models_dir, data_dir
from .models import digest, download_file
from pathlib import Path
import shutil

REVISION = "kokoro-82m-v1.0-onnx"
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.onnx": ("7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", 325532387),
    "voices-v1.0.bin": ("bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398),
}
VOICES = {"af_heart": ("美式 · Heart", "en-us"), "af_bella": ("美式 · Bella", "en-us"),
          "bf_emma": ("英式 · Emma", "en-gb")}


def ready(full=False, root=None):
    root = (Path(root) if root is not None else models_dir()) / "neural_voice"
    try:
        manifest = json.loads((root / "verified.json").read_text("utf8"))
        return manifest.get("revision") == REVISION and all(
            (root / name).stat().st_size == size and (not full or digest(root / name) == sha)
            for name, (sha, size) in FILES.items())
    except (OSError, ValueError):
        return False


def prepare(progress=lambda *args: None, source=None):
    root = models_dir() / "neural_voice"
    root.mkdir(exist_ok=True)
    for name, (sha, size) in FILES.items():
        target = root / name
        if source:
            candidate = Path(source) / name
            if not candidate.is_file() or digest(candidate) != sha:
                raise ValueError(f"Neural voice checksum mismatch: {name}")
            if candidate.resolve() != target.resolve():
                shutil.copy2(candidate, target)
        if not target.is_file() or target.stat().st_size != size or digest(target) != sha:
            download_file(BASE + name, target, progress, "神经示范 / " + name, sha)
        if target.stat().st_size != size:
            raise ValueError("神经语音文件不完整，请重新准备。")
    (root / "verified.json").write_text(json.dumps({"revision":REVISION, "sha256":{
        name:sha for name,(sha,_) in FILES.items()}}, indent=2), "utf8")


def synthesize(text, voice="af_heart", progress=lambda *args: None):
    if not ready(full=True):
        raise ValueError("请先点击「准备神经语音模型」，之后可完全离线生成。")
    if voice not in VOICES or not text.strip() or len(text) > 12000:
        raise ValueError("请选择可用声音，并使用 1–12000 字符的英文文本。")
    import numpy as np
    import onnxruntime as ort
    import espeakng_loader
    from kokoro_onnx import Kokoro
    from kokoro_onnx.config import EspeakConfig
    from .inference import setup_espeak
    dictionary_path = setup_espeak()
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(8, os.cpu_count() or 4)
    options.inter_op_num_threads = 1
    root = models_dir() / "neural_voice"
    session = ort.InferenceSession(str(root / "kokoro-v1.0.onnx"), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    engine = Kokoro.from_session(session, str(root / "voices-v1.0.bin"),
        espeak_config=EspeakConfig(lib_path=espeakng_loader.get_library_path(),
                                  data_path=dictionary_path))
    progress("生成神经语音示范", VOICES[voice][0] + " · 本地 CPU", None)
    samples, rate = engine.create(text, voice=voice, speed=1.0, lang=VOICES[voice][1])
    if len(samples) == 0 or not np.isfinite(samples).all():
        raise ValueError("神经语音未生成有效音频。")
    folder = data_dir() / "reference_recordings"
    folder.mkdir(exist_ok=True)
    path = folder / f"neural-{uuid.uuid4().hex}.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes((np.clip(samples, -1, 32767/32768) * 32768).astype("<i2").tobytes())
    return path, {"voice":voice, "engine":"Kokoro ONNX 0.6.1", "model_revision":REVISION,
                  "culture":VOICES[voice][1], "speed":1.0, "sample_rate":rate}
