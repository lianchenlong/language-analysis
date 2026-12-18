"""Pinned, explicitly provisioned offline Kokoro neural reference speech."""
import json
import os
import re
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
VOICE_GROUPS = {
    "af": "heart bella alloy aoede jessica kore nicole nova river sarah sky",
    "am": "adam echo eric fenrir liam michael onyx puck santa",
    "bf": "emma alice isabella lily",
    "bm": "daniel fable george lewis",
}
VOICES = {f"{group}_{name}": (("美式" if group[0] == "a" else "英式") + " · " + name.title(),
                             "en-us" if group[0] == "a" else "en-gb")
          for group, names in VOICE_GROUPS.items() for name in names.split()}


def chunks(words):
    """Keep short passages intact; prefer natural breaks before the CTC limit."""
    first = 0
    while first < len(words):
        end, size = first, 0
        while end < len(words) and end - first < 32:
            size += len(words[end]) + 1
            if size > 200 and end > first:
                break
            end += 1
        if end < len(words):
            def rank(k):
                tail = words[k-1].rstrip("\"'”’)")
                if re.search(r"(?i)^(?:mr|mrs|dr|ms|prof|st|[a-z])\.$", tail):
                    return -1, k
                return (2 if tail.endswith((".", "?", "!")) else
                        1 if tail.endswith((",", ";", ":")) else 0), k
            end = max(range(first + max(1, (end-first)//2), end+1), key=rank)
        yield first, end
        first = end


def render(engine, words, voice):
    import numpy as np
    parts, segments, offset = [], [], 0
    previous_rate = None
    for first, stop in chunks(words):
        samples, rate = engine.create(" ".join(words[first:stop]), voice=voice,
                                      speed=1.0, lang=VOICES[voice][1])
        if (not len(samples) or not np.isfinite(samples).all() or
                not np.any(samples) or rate <= 0 or (previous_rate is not None and rate != previous_rate)):
            raise ValueError("神经语音未生成有效音频。")
        previous_rate = rate
        if first:
            # create() trims each batch. Restore only the missing portion of
            # Kokoro's punctuation pause, never another full pause on top.
            tail = words[first-1].rstrip("\"'”’)")
            pause = .25 if tail.endswith((".", "?", "!")) else .10 if tail.endswith((",", ";", ":")) else 0
            def quiet_edge(values):
                edge = np.abs(values[:round(rate * .25)])
                active = np.flatnonzero(edge > .003)
                return int(active[0]) if len(active) else len(edge)
            gap = max(0, round(rate * pause) - quiet_edge(parts[-1][::-1]) - quiet_edge(samples))
            parts.append(np.zeros(gap, dtype=samples.dtype))
            offset += gap
        segments.append(dict(first=first, stop=stop, start=offset/rate, end=(offset+len(samples))/rate))
        parts.append(samples)
        offset += len(samples)
    return np.concatenate(parts), rate, segments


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


def load_engine():
    if not ready(full=True):
        raise ValueError("请先点击「准备神经语音模型」，之后可完全离线生成。")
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
    return Kokoro.from_session(session, str(root / "voices-v1.0.bin"),
        espeak_config=EspeakConfig(lib_path=espeakng_loader.get_library_path(),
                                  data_path=dictionary_path))


def synthesize(text, voice="af_heart", progress=lambda *args: None, *, words=None, engine=None):
    if engine is None:
        engine = load_engine()
    if voice not in VOICES or not text.strip() or len(text) > 12000:
        raise ValueError("请选择可用声音，并使用 1–12000 字符的英文文本。")
    import numpy as np
    progress("生成神经语音示范", VOICES[voice][0] + " · 本地 CPU", None)
    samples, rate, segments = render(engine, words or text.split(), voice)
    folder = data_dir() / "reference_recordings"
    folder.mkdir(exist_ok=True)
    path = folder / f"neural-{uuid.uuid4().hex}.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes((np.clip(samples, -1, 32767/32768) * 32768).astype("<i2").tobytes())
    return path, {"voice":voice, "engine":"Kokoro ONNX 0.6.1", "model_revision":REVISION,
                  "culture":VOICES[voice][1], "speed":1.0, "sample_rate":rate, "segments":segments}
