"""Local, evidence-first English speech practice."""

__version__ = "0.13.0"

__all__ = [
    "AnalysisConfig", "analyze", "resource_status", "prepare_resources",
    "export_report", "__version__",
]


def __getattr__(name):
    # Keep a plain package import independent of NumPy, Torch, Qt and disk state.
    if name == "AnalysisConfig":
        from .paths import AnalysisConfig
        return AnalysisConfig
    if name in __all__:
        from . import api
        return getattr(api, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
