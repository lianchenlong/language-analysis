"""Presentation-only translations. Never translate transcripts or stored results."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
import locale
import os
from pathlib import Path
import re

_language = ContextVar("ptecoach_language", default="zh-CN")
LANGUAGES = {"zh-CN": "简体中文", "en": "English"}


def language():
    return _language.get()


def set_language(value):
    if value not in LANGUAGES:
        raise ValueError("Unsupported interface language")
    _language.set(value)


@contextmanager
def using_language(value):
    token = _language.set(value)
    try:
        yield
    finally:
        _language.reset(token)


@lru_cache
def catalog():
    return json.loads((Path(__file__).parent / "assets" / "en.json").read_text("utf8"))


@lru_cache
def chinese_catalog():
    return json.loads((Path(__file__).parent / "assets" / "zh-CN.json").read_text("utf8"))


def tr(source, *values):
    """Translate an explicit application literal before interpolating user values."""
    target = (catalog() if language() == "en" else chinese_catalog()).get(source, source)
    return target.format(*values) if values else target


@lru_cache
def _patterns():
    rows = []
    for source, target in catalog().items():
        if re.search(r"\{\d+\}", source):
            parts = re.split(r"(\{\d+\})", source)
            pattern = "".join("(.+?)" if re.fullmatch(r"\{\d+\}", p) else re.escape(p) for p in parts)
            indices = [int(p[1:-1]) for p in parts if re.fullmatch(r"\{\d+\}", p)]
            rows.append((re.compile("^" + pattern + "$", re.DOTALL), target, indices))
    return rows


@lru_cache
def _sentence_prefixes():
    return sorted((key for key in catalog() if key.endswith(("。", "\n")) and "{" not in key),
                  key=len, reverse=True)


def message(value):
    """Translate known application-generated metadata, never arbitrary user fields."""
    if language() != "en" or not isinstance(value, str):
        return value
    if value in catalog():
        return catalog()[value]
    for pattern, target, indices in _patterns():
        match = pattern.fullmatch(value)
        if match:
            args = [""] * (max(indices) + 1)
            for index, text in zip(indices, match.groups()):
                args[index] = text
            return target.format(*args)
    for source in _sentence_prefixes():
        if value.startswith(source):
            return catalog()[source] + " " + message(value[len(source):])
    # Engine metadata can concatenate independent messages (not user text).
    parts = re.split(r"(?<=[。；])|(?<=\n)", value)
    if len(parts) > 1:
        return "".join(message(p) if p != value else p for p in parts if p)
    stripped = value.strip()
    if stripped in catalog():
        return catalog()[stripped]
    # Error types are prefixes from worker.py, with their localized message.
    if ": " in value:
        prefix, rest = value.split(": ", 1)
        if prefix.endswith(("Error", "Exception")):
            return prefix + ": " + message(rest)
    return value


def preference_path():
    from .paths import locations
    return locations()[0] / "preferences.json"


def load_language(override=None):
    value = override or os.environ.get("PTECOACH_LANGUAGE")
    if not value:
        try:
            settings = json.loads(preference_path().read_text("utf8"))
            value = settings.get("language") if isinstance(settings, dict) else None
        except (OSError, ValueError):
            pass
    if value not in LANGUAGES:
        value = "zh-CN" if (locale.getlocale()[0] or "").lower().startswith("zh") else "en"
    set_language(value)
    return value


def save_language(value):
    if value not in LANGUAGES:
        raise ValueError("Unsupported interface language")
    path = preference_path()
    try:
        settings = json.loads(path.read_text("utf8"))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        settings = {}
    settings["language"] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), "utf8")
    os.replace(temporary, path)
    set_language(value)


def install_qt_language(app):
    """Use Qt's own catalog for standard buttons and built-in dialogs."""
    from PySide6.QtCore import QLibraryInfo, QTranslator
    previous = getattr(app, "_ptecoach_translator", None)
    if previous is not None:
        app.removeTranslator(previous)
    translator = QTranslator(app)
    if language() == "zh-CN":
        directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load("qtbase_zh_CN", directory):
            app.installTranslator(translator)
    app._ptecoach_translator = translator
    if previous is not None:
        previous.deleteLater()
