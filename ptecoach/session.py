"""Shared analysis process, playback, persistence, and model-management controller."""
from .i18n import tr, message, language
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QDialog, QFileDialog, QLabel, QMainWindow, QPushButton, QVBoxLayout

from .models import MODELS, model_status
from .paths import data_dir, models_dir, locations
from .report import export_report
from .store import Store

def button(text, callback=None, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("primary")
    if callback:
        widget.clicked.connect(callback)
    return widget

def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(True)
    return widget

class SessionWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr('PTE 练声 · Local Speech Lab'))
        self.resize(1440, 960)
        self.setMinimumSize(1100, 740)
        self.store = Store()
        self.result = None
        self.process = None
        self.buffer = b""
        self.errors = ""
        self.completed = False
        self.cancelled = False
        self.active_action = None
        self.clip = None
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.8)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.positionChanged.connect(self.position_changed)
        self.player.errorOccurred.connect(lambda error, text: self.status.setText(tr('播放失败：{0}', text)) if text else None)
        self.player.mediaStatusChanged.connect(self.media_status_changed)
        self.build_ui()
        self.refresh_history()
        self.refresh_models()
        latest = self.store.list()
        if latest:
            previous = self.store.get(latest[0][0])
            if previous:
                self.render_result(previous)

    def refresh_models(self):
        from .resources import resource_status
        states = resource_status()
        ready = sum(value["ready"] for value in states.values())
        self.model_badge.setText(tr('本地资源 {0}/{1} 已就绪', ready, len(states)))
        self.model_badge.setVisible(ready < len(states))

    def select_source(self, path):
        self.show_input()
        self.source.setText(path)
        self.status.setText(tr('录音已选择；可补充辅助文本，或直接点击「开始分析」。'))

    def is_busy(self):
        return self.process is not None and self.process.state() != QProcess.NotRunning

    def start_analysis(self):
        if self.is_busy():
            return
        source = self.source.text().strip()
        if not source:
            self.status.setText(tr('请先选择录音或粘贴地址。'))
            return
        from .resources import resource_status
        if not all(value["ready"] for value in resource_status().values()):
            self.status.setText(tr('请先准备模型、句法与词典资源，再开始完整分析。'))
            self.show_models()
            return
        self.player.stop()
        self.start_job({"action": "analyze", "source": source,
                        "reference": self.reference.toPlainText(), "cpu": self.cpu.isChecked()})

    def start_job(self, request):
        if self.is_busy():
            return
        if request["action"] == "analyze":
            self._analysis_draft = self.analysis_draft()
        self.buffer, self.errors = b"", ""
        self.completed, self.cancelled = False, False
        self.active_action = request["action"]
        self.process = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        for key, value in {"PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                           "HF_HUB_DISABLE_TELEMETRY": "1"}.items():
            environment.insert(key, value)
        home, model_root = locations()
        environment.insert("PTECOACH_HOME", str(home))
        environment.insert("PTECOACH_MODELS", str(model_root))
        self.process.setProcessEnvironment(environment)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.read_errors)
        self.process.finished.connect(self.job_finished)
        self.process.errorOccurred.connect(self.process_error)
        if getattr(sys, "frozen", False):
            executable, arguments = sys.executable, ["--worker"]
        else:
            interpreter = Path(sys.executable)
            if interpreter.name.lower() == "pythonw.exe":
                interpreter = interpreter.with_name("python.exe")
            executable, arguments = str(interpreter), ["-m", "ptecoach", "worker"]
        self.process.setProgram(executable)
        self.process.setArguments(arguments)
        self.process.started.connect(lambda: (self.process.write((json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")),
                                             self.process.closeWriteChannel()))
        self.set_busy(True)
        self.progress.setRange(0, 0)
        self.status.setText(tr('任务启动中…'))
        self.process.start()

    def read_errors(self):
        self.errors = (self.errors + bytes(self.process.readAllStandardError()).decode("utf-8", "replace"))[-12000:]

    def read_output(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            try:
                event = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                continue
            kind = event.get("event")
            if kind == "progress":
                self.status.setText(f"{message(event['stage'])} · {message(event['detail'])}")
                fraction = event.get("fraction")
                self.progress.setRange(0, 100 if fraction is not None else 0)
                if fraction is not None:
                    self.progress.setValue(int(fraction * 100))
            elif kind == "result":
                self.completed = True
                self.render_result(event["result"])
                self.refresh_history()
                if self.active_action == "analyze":
                    self.finish_analysis_draft()
            elif kind == "ready":
                self.completed = True
                self.status.setText(tr('神经声音已就绪，可添加示范。') if self.active_action == "prepare_voice" else tr('模型已准备完成，可以导入音频。'))
                self.refresh_models()
            elif kind == "error":
                self.status.setText(tr('任务失败：') + message(event["message"]))
                self.completed = True

    def analysis_draft(self):
        return (self.source.text(), self.reference.toPlainText())

    def finish_analysis_draft(self):
        # Preserve a new recording draft edited while the worker was running.
        if self.analysis_draft() == getattr(self, "_analysis_draft", None):
            self.source.clear()
            self.reference.clear()
            self.update_reference_input()
            if self.result:
                self.input_panel.hide()

    def job_finished(self, code, exit_status):
        self.read_output()
        self.read_errors()
        self.progress.setRange(0, 100)
        self.progress.setValue(100 if code == 0 and not self.cancelled else 0)
        self.set_busy(False)
        self.refresh_models()
        if self.cancelled:
            self.status.setText(tr('任务已取消。') + (tr('下载保留可续传文件。') if self.active_action in ("prepare","prepare_voice") else tr('现有录音保持不变。')))
        elif not self.completed:
            self.status.setText(tr('分析进程异常退出（{0}），可重试或启用「仅用 CPU」。', code))
        if self.errors:
            (data_dir() / "last-worker.log").write_text(self.errors, "utf-8")

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.status.setText(tr('无法启动分析程序，请检查安装目录是否完整。'))
            self.set_busy(False)
            self.progress.setRange(0, 100)

    def cancel_job(self):
        if self.is_busy():
            self.cancelled = True
            # Windows venv python.exe is a redirector; killing it alone leaves
            # the real analysis process (and GPU allocation) running.
            import psutil
            try:
                pid = self.process.processId()
                children = psutil.Process(pid).children(recursive=True) if pid else []
                for child in reversed(children):
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass
            self.process.kill()
            self.status.setText(tr('正在取消…'))

    def play_clip(self, start, end):
        if not self.result:
            return
        self.clip = (max(0, start - 0.12), min(self.result["audio"]["duration"], max(start + 0.1, end) + 0.15))
        self.player.setPosition(int(self.clip[0] * 1000))
        self.player.play()

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        elif self.result:
            if self.clip and self.player.position() >= int(self.clip[1] * 1000) - 80:
                self.player.setPosition(int(self.clip[0] * 1000))
            self.player.play()

    def play_all(self):
        self.clip = None
        if self.result:
            self.player.setPosition(0)
            self.player.play()

    def media_status_changed(self, state):
        if state == QMediaPlayer.EndOfMedia and self.loop.isChecked() and self.result:
            self.player.setPosition(int((self.clip[0] if self.clip else 0) * 1000))
            self.player.play()

    def save_revision(self):
        if not self.result or self.is_busy():
            return
        self.start_job({"action": "revise", "id": self.result["id"], "transcript": self.edit_text.toPlainText(),
                        "reference": self.result.get("reference", "")})

    def export(self, extension):
        if not self.result:
            self.status.setText(tr('先完成一次分析，再导出报告。'))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr('导出报告'), tr('PTE练声报告.{0}', extension), tr('报告 (*.{0})', extension))
        if path:
            export_report(self.result, path)
            self.status.setText(tr('已导出：{0}', path))

    def show_models(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('本地模型管理'))
        dialog.resize(580, 360)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(tr('一次准备，之后离线分析'), "title"))
        layout.addWidget(label(tr('首次需数 GB。只从固定发布方准备模型、句法和词典，不发送录音。支持重试；离线包格式见开发文档。'), "muted"))
        for key, spec in MODELS.items():
            layout.addWidget(label(f"{tr('已就绪') if model_status(key) else tr('待准备')}    {message(spec['name'])}"))
        from .resources import resource_status
        for key in ("syntax", "lexicon"):
            state = resource_status()[key]
            layout.addWidget(label(f"{tr('已就绪') if state['ready'] else tr('待准备')}    {tr('英语句法') if key == 'syntax' else tr('离线词典')}"))
        layout.addWidget(label(tr('位置：{0}', models_dir()), "muted"))
        download = button(tr('下载 / 校验模型'), primary=True)
        def prepare():
            dialog.accept()
            self.start_job({"action": "prepare"})
        download.clicked.connect(prepare)
        download.setEnabled(not self.is_busy())
        layout.addWidget(download)
        def import_folder():
            path = QFileDialog.getExistingDirectory(dialog, tr('选择模型包目录'))
            if path:
                dialog.accept()
                self.start_job({"action": "prepare", "source": path})
        imported = button(tr('导入本地模型包'), import_folder)
        imported.setEnabled(not self.is_busy())
        layout.addWidget(imported)
        layout.addWidget(button(tr('关闭'), dialog.reject))
        dialog.exec()

    def closeEvent(self, event):
        if self.is_busy():
            self.cancel_job()
            self.process.waitForFinished(3000)
        self.player.stop()
        event.accept()

def initialize_fonts(app):
    # The offscreen Windows QPA backend does not enumerate system fonts.
    # Explicit registration also makes high-DPI/preview glyph coverage predictable.
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
        if (fonts / name).exists():
            QFontDatabase.addApplicationFont(str(fonts / name))
    families = set(QFontDatabase.families())
    chosen = next((name for name in ("PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC")
                   if name in families), app.font().family())
    app.setFont(QFont(chosen, 10))
