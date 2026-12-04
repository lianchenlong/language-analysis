"""Portable installed-package acceptance; no private histories or recordings."""
import argparse
import copy
import hashlib
import json
import socket
import subprocess
import sys
import time
from pathlib import Path


def pump(app, condition, seconds=180):
    started = time.monotonic()
    while not condition():
        app.processEvents()
        time.sleep(.01)
        if time.monotonic() - started > seconds:
            raise TimeoutError("Acceptance timed out")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--models", type=Path)
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--language", choices=("zh-CN", "en"), default="zh-CN")
    parser.add_argument("--audio", type=Path, help="Opt-in full offline inference")
    args = parser.parse_args()
    if "Acceptance" not in str(args.home):
        parser.error("--home must contain Acceptance; never use personal history")
    from ptecoach import AnalysisConfig, analyze, export_report, __version__
    from ptecoach.i18n import set_language, tr
    set_language(args.language)
    from ptecoach.paths import configuration
    config = AnalysisConfig(args.home, args.models, "cpu")
    args.home.mkdir(parents=True, exist_ok=True)
    history = args.home / "history.sqlite3"
    history_before = history.read_bytes() if history.is_file() else None
    evidence = {"version": __version__, "python": sys.executable, "language": args.language,
                "microphone": "not activated; manual device acceptance required"}
    with configuration(config):
        if args.audio:
            before = hashlib.sha256(args.audio.read_bytes()).hexdigest()
            original_connect = socket.socket.connect
            def denied(*args, **kwargs):
                raise AssertionError("Offline inference attempted a network connection")
            socket.socket.connect = denied
            try:
                result = analyze(args.audio, config=config)
            finally:
                socket.socket.connect = original_connect
            assert result["words"] and result["phonemes"], result["limitations"]
            assert result["schema_version"] == 4
            assert result["alignment"]["aligned"] > 0
            assert result["acoustics"]["spectrogram"]["db"]
            assert before == hashlib.sha256(args.audio.read_bytes()).hexdigest()
            assert (history.read_bytes() if history.is_file() else None) == history_before, "Library changed history"
            export_report(result, args.home / "result.json")
            export_report(result, args.home / "result.html")
            process = subprocess.run(
                [sys.executable, "-m", "ptecoach", "worker", "--home", str(args.home),
                 "--models", str(args.models or args.home / "models")],
                input=json.dumps({"action": "analyze", "source": str(args.audio), "cpu": True}),
                text=True, encoding="utf8", errors="replace", capture_output=True, timeout=600,
            )
            assert process.returncode == 0, process.stderr
            events = [json.loads(line) for line in process.stdout.splitlines() if line.startswith("{")]
            worker_result = next(e["result"] for e in events if e["event"] == "result")
            for key in ("transcript", "words", "metrics", "aligned_words", "acoustics"):
                assert worker_result[key] == result[key], key
            cli = subprocess.run(
                [sys.executable, "-m", "ptecoach", "analyze", str(args.audio),
                 "--home", str(args.home), "--models", str(args.models or args.home / "models"),
                 "--output", str(args.home / "cli.json")],
                capture_output=True, text=True, encoding="utf8", errors="replace", timeout=600,
            )
            assert cli.returncode == 0, cli.stderr
            cli_result = json.loads((args.home / "cli.json").read_text("utf8"))
            for key in ("transcript", "words", "metrics", "aligned_words", "acoustics"):
                assert cli_result[key] == result[key], key
            evidence.update(full_inference=True, source_sha256=before,
                            words=len(result["words"]), phoneme_words=len(result["phonemes"]),
                            worker_and_cli_semantics_equal=True, performance=result["performance"],
                            offline_python_sockets=True)
        if args.gui:
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest
            from PySide6.QtWidgets import QApplication
            from ptecoach.ui import MainWindow, STYLE, initialize_fonts
            from ptecoach.store import Store
            from ptecoach.reference_audio import text_signature
            app = QApplication([])
            initialize_fonts(app)
            app.setStyleSheet(STYLE)
            window = MainWindow()
            window.auto_enhance = lambda _: None
            window.show()
            if args.audio:
                window.render_result(result)
                reference = copy.deepcopy(result)
            else:
                fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/analysis.json"
                result = json.loads(fixture.read_text("utf8"))
                reference = copy.deepcopy(result)
            reference["target_signature"] = text_signature(result)
            result["speech_reference"] = reference
            window.render_result(result)
            window.view_mode.setCurrentIndex(2)
            for size in ((1440, 900), (1366, 768), (1120, 740)):
                window.resize(*size)
                for _ in range(8):
                    app.processEvents()
                window.grab().save(str(args.home / f"desktop-{size[0]}.png"))
            window.window_seconds = 5.
            window.set_view(0)
            window.select_word(3)
            width = window.window_seconds
            for mode in (0, 1, 2):
                window.view_mode.setCurrentIndex(mode)
                window.select_word(5)
                assert window.view_mode.currentIndex() == mode
                assert window.window_seconds == width
            if not args.audio:
                # The actual QProcess must work outside the repository as well.
                # Unknown actions fail safely and exercise busy -> finished transitions.
                window.start_job({"action": "public_acceptance_invalid_action"})
                pump(app, lambda: not window.is_busy(), 30)
                assert tr("未知任务") in window.status.text(), (window.status.text(), window.errors)
            else:
                import psutil
                window.start_job({"action": "analyze", "source": str(args.audio), "cpu": True})
                pump(app, lambda: window.is_busy() and window.process.processId() > 0, 10)
                pid = window.process.processId()
                window.cancel_job()
                pump(app, lambda: not window.is_busy(), 15)
                assert not psutil.pid_exists(pid), "Cancelled worker still running"
                window.start_job({"action": "analyze", "source": str(args.audio), "cpu": True})
                pump(app, lambda: window.is_busy() and window.process.processId() > 0, 10)
                pid = window.process.processId()
                window.close()
                assert not psutil.pid_exists(pid), "Worker survived closing window"
                evidence["cancel_and_close_terminate_worker"] = True
            window.close()
            evidence.update(gui_smoke=True, three_modes=True, selection_preserves_width=True,
                            actual_qprocess=True)
    (args.home / "acceptance.json").write_text(json.dumps(evidence, indent=2), "utf8")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
