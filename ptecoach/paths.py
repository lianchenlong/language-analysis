import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AnalysisConfig:
    """Per-call locations and inference policy; never changes os.environ."""
    data_dir: Path | str | None = None
    models_dir: Path | str | None = None
    device: str = "cpu"

    def __post_init__(self):
        if self.device not in ("cpu", "auto"):
            raise ValueError("device must be 'cpu' or 'auto'")


_config = ContextVar("ptecoach_config", default=None)


@contextmanager
def configuration(config=None):
    token = _config.set(config) if config is not None else None
    try:
        yield
    finally:
        if token is not None:
            _config.reset(token)


def locations():
    """Resolve locations without creating them (including doctor/status)."""
    config = _config.get()
    default = (Path.home() / "Library" / "Application Support" / "PTECoach"
               if sys.platform == "darwin" else
               Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PTECoach")
    home = Path((config.data_dir if config else None) or os.environ.get("PTECOACH_HOME") or default).expanduser().resolve()
    models = Path((config.models_dir if config else None) or os.environ.get("PTECOACH_MODELS") or home / "models").expanduser().resolve()
    return home, models


def data_dir() -> Path:
    path, _ = locations()
    path.mkdir(parents=True, exist_ok=True)
    return path


def models_dir() -> Path:
    _, path = locations()
    path.mkdir(parents=True, exist_ok=True)
    return path


def lexicon_path():
    # Old source/Windows installations keep their bundled dictionary.
    configured = locations()[0] / "resources" / "lexicon.sqlite3"
    if configured.is_file():
        return configured
    if _config.get() is None or _config.get().data_dir is None:
        bundled = Path(__file__).parent / "assets" / "lexicon.sqlite3"
        if bundled.is_file():
            return bundled
    return configured


def runs_dir() -> Path:
    path = data_dir() / "runs"
    path.mkdir(exist_ok=True)
    return path
