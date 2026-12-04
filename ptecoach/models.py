"""Explicit, resumable model provisioning; inference never downloads implicitly."""
import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

import requests

from .paths import models_dir

MODELS = {
    "aligner": {
        "name": "Wav2Vec2 · 逐词强制对齐",
        "repo": "facebook/wav2vec2-base-960h",
        "revision": "22aad52d435eb6dbaf354bdad9b0da84ce7d6156",
        "files": ["config.json", "model.safetensors", "preprocessor_config.json",
                  "special_tokens_map.json", "tokenizer_config.json", "vocab.json"],
        "sha256": {"model.safetensors": "8aa76ab2243c81747a1f832954586bc566090c83a0ac167df6f31f0fa917d74a"},
    },
    "whisper": {
        "name": "Whisper large-v3 · 英语转写",
        "repo": "Systran/faster-whisper-large-v3",
        "revision": "edaa852ec7e145841d8ffdb056a99866b5f0a478",
        "files": ["config.json", "model.bin", "preprocessor_config.json", "tokenizer.json", "vocabulary.json"],
        "sha256": {"model.bin": "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"},
    },
    "phoneme": {
        "name": "Wav2Vec2 · 音素证据",
        "repo": "facebook/wav2vec2-lv-60-espeak-cv-ft",
        "revision": "ae45363bf3413b374fecd9dc8bc1df0e24c3b7f4",
        "files": ["config.json", "pytorch_model.bin", "preprocessor_config.json", "special_tokens_map.json", "tokenizer_config.json", "vocab.json"],
        "sha256": {"pytorch_model.bin": "3173bde9e9ce490fa0f989e413c42f25bc1820c020adc1e6b9b87025b3cfcc5e"},
    },
    "vad": {
        "name": "Silero VAD · 语音区间",
        "url": "https://raw.githubusercontent.com/snakers4/silero-vad/be95df9152c0d7618fa1edfeb296fc3dae32376f/src/silero_vad/data/silero_vad.onnx",
        "revision": "be95df9152c0d7618fa1edfeb296fc3dae32376f",
        "files": ["silero_vad.onnx"],
        "sha256": {"silero_vad.onnx": "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"},
    },
}

# Configuration/tokenizer data is pinned as well as the model weights.
_HASHES = json.loads((Path(__file__).parent / "assets" / "model-hashes.json").read_text("utf8"))
for _key, _spec in MODELS.items():
    _spec["sha256"].update(_HASHES[_key])


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def model_status(key, full=False, root=None):
    root = (Path(root) if root is not None else models_dir()) / key
    manifest = root / "verified.json"
    try:
        data = json.loads(manifest.read_text("utf-8"))
        if data["revision"] != MODELS[key]["revision"]:
            return False
        for name in MODELS[key]["files"]:
            path = root / name
            if not path.is_file() or path.stat().st_size != data["files"][name]["size"]:
                return False
            if full:
                actual = digest(path)
                if actual != data["files"][name]["sha256"] or actual != MODELS[key]["sha256"][name]:
                    return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def download_file(url, destination, progress, label, expected_hash=None):
    destination = Path(destination)
    temp = destination.with_suffix(destination.suffix + ".part")
    # Older versions may have rejected a complete, decoded gzip response.
    # Recover it locally instead of issuing an invalid range request.
    if temp.is_file() and expected_hash and digest(temp) == expected_hash:
        os.replace(temp, destination)
        return
    offset = temp.stat().st_size if temp.exists() else 0
    for attempt in range(2):
        # Range offsets refer to file bytes, not a gzip transport representation.
        headers = {"Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        with requests.get(url, stream=True, timeout=(20, 60), headers=headers) as response:
            if response.status_code == 416 and offset and attempt == 0:
                offset = 0
                continue
            response.raise_for_status()
            encoded = response.headers.get("Content-Encoding", "identity").lower() not in ("", "identity")
            append = response.status_code == 206 and offset > 0
            if response.status_code == 206:
                content_range = re.fullmatch(
                    r"bytes (\d+)-(\d+)/(\d+|\*)", response.headers.get("Content-Range", ""))
                if (encoded or content_range is None
                        or int(content_range[1]) != offset or int(content_range[2]) < offset):
                    if attempt == 0:
                        offset = 0
                        continue
                    raise ValueError(f"{label} 续传响应无效，请重试。")
            if not append:
                offset = 0
            # iter_content decodes Content-Encoding, while Content-Length counts
            # compressed transport bytes. Compare lengths only for identity data.
            length = response.headers.get("Content-Length", "")
            total = offset + int(length) if length.isdigit() and not encoded else 0
            if response.status_code == 206 and content_range[3] != "*":
                total = int(content_range[3])
            received = offset
            last = 0
            with temp.open("ab" if append else "wb") as output:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    output.write(chunk)
                    received += len(chunk)
                    if time.monotonic() - last > 0.4:
                        detail = f"{received / 1e6:.1f} / {total / 1e6:.1f} MB" if total else f"{received / 1e6:.1f} MB"
                        progress(label, detail, min(1, received / total) if total else None)
                        last = time.monotonic()
            valid_hash = expected_hash is not None and digest(temp) == expected_hash
            if total and received != total and not valid_hash:
                raise ValueError(f"{label} 下载不完整，可重试继续下载。")
        if expected_hash and not valid_hash:
            temp.unlink()
            raise ValueError(f"{label} 校验失败，请重试。")
        os.replace(temp, destination)
        return


def prepare_models(progress, source=None, keys=None):
    for key, spec in MODELS.items():
        if keys is not None and key not in keys:
            continue
        if model_status(key, full=True):
            progress("模型已就绪", spec["name"], 1)
            continue
        root = models_dir() / key
        root.mkdir(parents=True, exist_ok=True)
        try:
            old_manifest = json.loads((root / "verified.json").read_text("utf-8"))
        except (OSError, ValueError):
            old_manifest = {}
        records = {}
        for name in spec["files"]:
            target = root / name
            expected = spec["sha256"].get(name) or old_manifest.get("files", {}).get(name, {}).get("sha256")
            if source:
                candidate = Path(source) / key / name
                if not candidate.is_file():
                    candidate = Path(source) / name
                if not candidate.is_file():
                    raise ValueError(f"模型包缺少 {key}/{name}")
                if candidate.resolve() != target.resolve():
                    shutil.copy2(candidate, target)
            elif not target.exists() or (expected and digest(target) != expected):
                url = spec.get("url") or f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{name}"
                progress("准备模型", f"{spec['name']} / {name}", None)
                download_file(url, target, progress, f"{key}/{name}", expected)
            sha = digest(target)
            if expected and sha != expected:
                raise ValueError(f"{key}/{name} 与固定版本校验值不一致")
            if name.endswith(".json"):
                json.loads(target.read_text("utf-8"))
            records[name] = {"size": target.stat().st_size, "sha256": sha}
        (root / "verified.json").write_text(json.dumps({"revision": spec["revision"], "files": records}, indent=2), "utf-8")
    progress("模型准备完成", "后续本地分析不需要网络。", 1)
