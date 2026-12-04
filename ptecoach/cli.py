"""Installed command line and private JSON-lines worker entry."""
import argparse
import importlib.util
import json
import platform
import sys
from pathlib import Path

from . import __version__
from .paths import AnalysisConfig, configuration, locations


def progress(stage, detail="", fraction=None):
    suffix = "" if fraction is None else f" [{fraction:.0%}]"
    print(f"{stage}: {detail}{suffix}", file=sys.stderr, flush=True)


def parser():
    result = argparse.ArgumentParser(prog="ptecoach")
    result.add_argument("--version", action="version", version=__version__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", type=Path)
    common.add_argument("--models", type=Path)
    common.add_argument("--device", choices=("cpu", "auto"), default="cpu")
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", parents=[common])
    gui = commands.add_parser("gui", parents=[common])
    gui.add_argument("--language", choices=("zh-CN", "en"))
    mac = commands.add_parser("mac-app", parents=[common])
    mac.add_argument("--open", action="store_true", dest="open_app")
    commands.add_parser("worker", parents=[common], help=argparse.SUPPRESS)
    resources = commands.add_parser("resources")
    sub = resources.add_subparsers(dest="operation", required=True)
    for name in ("status", "prepare"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--with-voice", action="store_true")
        if name == "prepare":
            p.add_argument("--from", dest="source", type=Path)
        else:
            p.add_argument("--full", action="store_true")
    analysis = commands.add_parser("analyze", parents=[common])
    analysis.add_argument("audio")
    analysis.add_argument("--reference", default="")
    analysis.add_argument("--output", required=True, type=Path)
    return result


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv is None and "--worker" in sys.argv:
        from .worker import main as worker
        worker()
        return 0
    args = parser().parse_args(argv)
    config = AnalysisConfig(args.home, args.models, args.device)
    try:
        with configuration(config):
            if args.command == "doctor":
                home, models = locations()
                supported = (sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64")
                             or sys.platform == "darwin" and platform.machine().lower() == "arm64")
                supported = supported and sys.version_info[:2] == (3, 12)
                if sys.platform == "darwin":
                    supported = supported and int(platform.mac_ver()[0].split(".")[0] or 0) >= 14
                print(json.dumps({"version": __version__, "python": platform.python_version(),
                                  "platform": sys.platform, "architecture": platform.machine(),
                                  "supported_target": supported, "home": str(home), "models": str(models),
                                  "desktop_installed": importlib.util.find_spec("PySide6") is not None,
                                  "mac_real_device_acceptance": "pending"}, indent=2))
                return 0 if supported else 2
            if args.command == "worker":
                from .worker import main as worker
                worker()
            elif args.command == "gui":
                if importlib.util.find_spec("PySide6") is None:
                    raise RuntimeError('Desktop dependencies missing. Install: pip install -e ".[desktop]"')
                from .ui import run
                run(language_override=args.language)
            elif args.command == "mac-app":
                from .macos_app import create_app
                home, model_root = locations()
                path = create_app(home=home, models=model_root)
                print(path)
                if args.open_app:
                    import subprocess
                    subprocess.run(["open", str(path)], check=True)
            elif args.command == "resources":
                from .api import resource_status, prepare_resources
                if args.operation == "prepare":
                    prepare_resources(config=config, with_voice=args.with_voice,
                                      source=args.source, progress=progress)
                state = resource_status(config=config, with_voice=args.with_voice,
                                        full=getattr(args, "full", False))
                print(json.dumps(state, ensure_ascii=False, indent=2))
                return 0 if all(item["ready"] for item in state.values()) else 2
            elif args.command == "analyze":
                from .api import analyze, export_report
                result = analyze(args.audio, args.reference, config=config, progress=progress)
                args.output.parent.mkdir(parents=True, exist_ok=True)
                export_report(result, args.output)
                # Partial/unavailable evidence is visible in the result, never a full pass.
                complete = (result.get("status") == "分析完成"
                            and result.get("schema_version") == 4
                            and result.get("acoustics", {}).get("spectrogram", {}).get("db")
                            and result.get("alignment", {}).get("aligned", 0) > 0
                            and result.get("phonemes")
                            and result.get("coaching"))
                return 0 if complete else 2
    except (Exception, KeyboardInterrupt) as error:
        print(f"ptecoach: {error}", file=sys.stderr)
        return 130 if isinstance(error, KeyboardInterrupt) else 1
    return 0
