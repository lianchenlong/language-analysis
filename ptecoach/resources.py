"""Explicit resource provisioning; status never downloads or creates directories."""
import importlib.util
import importlib.metadata
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

from .models import MODELS, digest, download_file, model_status, prepare_models
from .paths import locations, lexicon_path

SYNTAX_URL = "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
SYNTAX_SHA = "1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85"


def syntax_path():
    return locations()[1] / "syntax" / "en_core_web_sm" / "en_core_web_sm-3.8.0"


def syntax_ready(full=False):
    path = syntax_path()
    if (path / "config.cfg").is_file() and (path / "tokenizer").is_file():
        try:
            manifest = json.loads((path.parents[1] / "verified.json").read_text("utf8"))
            if manifest["wheel_sha256"] != SYNTAX_SHA:
                return False
            if full:
                return bool(manifest.get("files")) and all(
                    (path / name).is_file() and digest(path / name) == sha
                    for name, sha in manifest["files"].items())
            return True
        except (OSError, ValueError, KeyError):
            return False
    try:
        return importlib.metadata.version("en_core_web_sm") == "3.8.0"
    except importlib.metadata.PackageNotFoundError:
        return False


def lexicon_ready(full=False):
    path = lexicon_path()
    if not path.is_file():
        return False
    try:
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            if full and db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return False
            return all(db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
            ).fetchone() for name in ("entries", "variants", "pronunciations"))
    except sqlite3.Error:
        return False


def resource_status(with_voice=False, full=False):
    _, root = locations()
    result = {key: {"ready": model_status(key, full, root=root),
                    "path": str(root / key), "revision": spec["revision"]}
              for key, spec in MODELS.items()}
    result["syntax"] = {"ready": syntax_ready(full), "path": str(syntax_path()), "revision": "3.8.0"}
    result["lexicon"] = {"ready": lexicon_ready(full), "path": str(lexicon_path()),
                         "revision": "ecdict-cmudict-pinned-v1"}
    if with_voice:
        from .neural_voice import ready
        result["neural_voice"] = {"ready": ready(full, root=root), "path": str(root / "neural_voice"),
                                  "revision": "kokoro-82m-v1.0-onnx"}
    return result


def prepare_resources(with_voice=False, source=None, progress=lambda *args: None):
    source = Path(source).expanduser().resolve() if source else None
    if source:
        required = [source / key / name for key, spec in MODELS.items() for name in spec["files"]]
        required += [source / "syntax" / "en_core_web_sm-3.8.0-py3-none-any.whl",
                     source / "lexicon" / "ecdict.csv", source / "lexicon" / "cmudict.dict",
                     source / "lexicon" / "ECDICT-LICENSE.txt", source / "lexicon" / "CMUDICT-LICENSE.txt"]
        if with_voice:
            from .neural_voice import FILES
            required += [source / "neural_voice" / name for name in FILES]
        missing = [str(p.relative_to(source)) for p in required if not p.is_file()]
        if missing:
            raise ValueError("Offline pack missing: " + ", ".join(missing))
    prepare_models(progress, source)
    home, root = locations()
    cache = root / "syntax"
    wheel = cache / "en_core_web_sm-3.8.0-py3-none-any.whl"
    if not (syntax_path() / "config.cfg").is_file() or not syntax_ready(full=True) or source:
        cache.mkdir(parents=True, exist_ok=True)
        if source:
            candidate = source / "syntax" / wheel.name
            if digest(candidate) != SYNTAX_SHA:
                raise ValueError("Syntax wheel checksum mismatch")
            if candidate != wheel:
                shutil.copy2(candidate, wheel)
        elif not wheel.is_file() or digest(wheel) != SYNTAX_SHA:
            download_file(SYNTAX_URL, wheel, progress, "English syntax", SYNTAX_SHA)
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.infolist():
                if not (cache / member.filename).resolve().is_relative_to(cache.resolve()):
                    raise ValueError("Invalid syntax archive path")
            archive.extractall(cache)
        records = {p.relative_to(syntax_path()).as_posix(): digest(p)
                   for p in syntax_path().rglob("*") if p.is_file()}
        (cache / "verified.json").write_text(json.dumps(
            {"wheel_sha256": SYNTAX_SHA, "files": records}, indent=2), "utf8")
    if not (home / "resources" / "lexicon.sqlite3").is_file() or not lexicon_ready(full=True) or source:
        from .lexicon_builder import build
        build(home / "resources" / "lexicon.sqlite3", root / "lexicon",
              source=source / "lexicon" if source else None, progress=progress)
    if with_voice:
        from .neural_voice import prepare
        prepare(progress, source=source / "neural_voice" if source else None)
    from .lexicon import _lookup
    from .stress_marks import _spelling_stress
    from .phrasing import _parser
    _lookup.cache_clear()
    _spelling_stress.cache_clear()
    _parser.cache_clear()
    return resource_status(with_voice, full=True)
