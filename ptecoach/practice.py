"""User-initiated microphone recording and same-phrase practice, entirely local."""
from .i18n import tr, message, language
import time
import uuid
import wave
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer, QUrl, QCoreApplication, QMicrophonePermission, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioSource, QAudioFormat, QMediaDevices, QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
                               QFileDialog, QMessageBox, QDialogButtonBox)

from .paths import data_dir
from .widgets import PagedText
from .report import esc


from .audio import pcm_to_int16


class PracticeDialog(QDialog):
    def __init__(self, assignment, parent=None):
        super().__init__(parent)
        self.assignment = assignment
        self.source = None
        self.audio_source = None
        self.device_stream = None
        self.chunks = []
        self.byte_count = 0
        self.started = 0
        self.capture_format = None
        self.stopping = False
        self.permission_pending = False
        self._closed = False
        self.record_limit = 120 if assignment["kind"] == "answer" else 60
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.setWindowTitle(tr('录制英语音频') if assignment["kind"] == "answer" else tr('片段精练 · 录下同一短语'))
        self.resize(720, 590)
        layout = QVBoxLayout(self)
        self.content = PagedText()
        kind_title = {"function_weight": tr('虚词轻带'), "stress_contrast": tr('音节主次'),
                      "fluency": tr('语流练习'), "answer": tr('本次录音')}[assignment["kind"]]
        title = (tr("所选短语") if assignment.get("word") == "所选短语"
                 and assignment.get("first") != assignment.get("last") else assignment["word"])
        self.content.setHtml(tr("<h2>{0} · {1}</h2><p><b>本次目标：</b>{2}</p><p style='font-size:16pt'>{3}</p>", esc(message(title)) if assignment['kind'] == "answer" else esc(title), kind_title, esc(message(assignment['goal'])), esc(assignment['text']))
                             + "".join(f"<p>{i+1}. {esc(message(step))}</p>" for i,step in enumerate(assignment["steps"]))
                             + tr('<p><small>保持同一设备和距离。先听完整性与自然度，再看数值变化；录音时限是工具上限。</small></p>'))
        layout.addWidget(self.content, 1)
        self.devices = QComboBox()
        self.inputs = QMediaDevices.audioInputs()
        for device in self.inputs:
            self.devices.addItem(device.description())
        layout.addWidget(self.devices)
        self.status = QLabel(tr('点击开始才会启用麦克风；最多 {0} 秒。也可导入录音文件。', self.record_limit))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.permission_help = QPushButton(tr("打开麦克风设置"))
        self.permission_help.clicked.connect(self.open_microphone_settings)
        self.permission_help.hide()
        layout.addWidget(self.permission_help)
        controls = QHBoxLayout()
        self.record_button = QPushButton(tr('开始录音'))
        self.stop_button = QPushButton(tr('停止'))
        self.listen_button = QPushButton(tr('试听录音'))
        self.import_button = QPushButton(tr('导入 WAV / MP3'))
        self.record_button.clicked.connect(self.start_capture)
        self.stop_button.clicked.connect(lambda: self.stop_capture())
        self.listen_button.clicked.connect(self.listen)
        self.import_button.clicked.connect(self.import_recording)
        self.stop_button.setEnabled(False)
        self.listen_button.setEnabled(False)
        self.record_button.setEnabled(True)  # Permission may be required before enumeration.
        for button in (self.record_button, self.stop_button, self.listen_button, self.import_button):
            controls.addWidget(button)
        layout.addLayout(controls)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText(tr('分析本次录音') if assignment["kind"] == "answer" else tr('分析复录并对比'))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.capture_tick)

    def start_capture(self):
        if self._closed or self.permission_pending or self.audio_source is not None:
            return
        if sys.platform == "darwin":
            from .macos_app import microphone_usage_declared
            if not microphone_usage_declared():
                self.status.setText(tr("当前启动方式没有麦克风用途声明。关闭窗口，在终端运行 uv run --extra desktop ptecoach mac-app --open，再从 PTECoach.app 录音。"))
                return
        app = QCoreApplication.instance()
        permission = QMicrophonePermission()
        state = app.checkPermission(permission)
        if state == Qt.PermissionStatus.Undetermined:
            self.permission_pending = True
            self.record_button.setEnabled(False)
            app.requestPermission(permission, self, self.permission_result)
            return
        if state == Qt.PermissionStatus.Denied:
            self.status.setText(tr('麦克风权限被拒绝；请在系统隐私设置中允许，或导入录音文件。'))
            self.permission_help.setVisible(sys.platform == "darwin")
            return
        # Re-enumerate after permission has been granted (macOS may hide devices).
        if not self.inputs:
            self.inputs = QMediaDevices.audioInputs()
            self.devices.clear()
            for item in self.inputs:
                self.devices.addItem(item.description())
        if self.audio_source is not None:
            return
        if not self.inputs:
            self.status.setText(tr('未找到可用麦克风；请连接设备或导入录音文件。'))
            return
        self.player.stop()
        self.source = None
        self.listen_button.setEnabled(False)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
        device = self.inputs[self.devices.currentIndex()]
        fmt = QAudioFormat()
        fmt.setSampleRate(16000)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.Int16)
        if not device.isFormatSupported(fmt):
            fmt = device.preferredFormat()
        if fmt.sampleFormat().name not in ("Int16", "Int32", "Float", "UInt8"):
            self.status.setText(tr('设备格式不支持，请选择其他麦克风或导入音频。'))
            return
        self.capture_format = fmt
        self.chunks, self.byte_count = [], 0
        self.audio_source = QAudioSource(device, fmt, self)
        self.audio_source.stateChanged.connect(self.capture_state_changed)
        self.device_stream = self.audio_source.start()
        if self.device_stream is None:
            self.audio_source.deleteLater()
            self.audio_source = None
            self.status.setText(tr('无法启用麦克风，请检查系统权限，或导入复录文件。'))
            return
        self.device_stream.readyRead.connect(self.read_audio)
        self.started = time.monotonic()
        self.record_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.import_button.setEnabled(False)
        self.devices.setEnabled(False)
        self.timer.start()
        self.status.setText(tr('正在录音…'))

    def capture_state_changed(self, state):
        if self.audio_source is not None and self.audio_source.error().value:
            self.status.setText(tr('录音设备不可用；请检查权限或重新选择设备。'))

    def permission_result(self, permission):
        self.permission_pending = False
        if self._closed:
            return
        self.record_button.setEnabled(True)
        if permission.status() == Qt.PermissionStatus.Granted:
            self.start_capture()
        else:
            self.status.setText(tr('麦克风权限被拒绝；请在系统隐私设置中允许，或导入录音文件。'))
            self.permission_help.setVisible(sys.platform == "darwin")

    def open_microphone_settings(self):
        if sys.platform == "darwin":
            QDesktopServices.openUrl(QUrl("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"))

    def read_audio(self):
        if self.device_stream is None:
            return
        chunk = bytes(self.device_stream.readAll())
        self.byte_count += len(chunk)
        self.chunks.append(chunk)
        if self.byte_count > 80 * 1024 * 1024:
            if not self.stopping:
                QTimer.singleShot(0, self.stop_capture)

    def capture_tick(self):
        elapsed = time.monotonic() - self.started
        self.status.setText(tr('正在录音 {0} / {1} 秒', f'{elapsed:.1f}', self.record_limit))
        if elapsed >= self.record_limit:
            self.stop_capture()

    def stop_capture(self, save=True):
        self.timer.stop()
        if self.audio_source is None:
            return
        self.stopping = True
        self.read_audio()
        self.audio_source.stop()
        self.audio_source.deleteLater()
        self.audio_source = self.device_stream = None
        self.stopping = False
        self.record_button.setEnabled(bool(self.inputs))
        self.stop_button.setEnabled(False)
        self.import_button.setEnabled(True)
        self.devices.setEnabled(True)
        fmt = self.capture_format
        raw = pcm_to_int16(b"".join(self.chunks), fmt.sampleFormat().name, fmt.channelCount())
        seconds = len(raw) / (2 * fmt.channelCount() * fmt.sampleRate())
        self.chunks = []
        if not save:
            return
        if seconds < .5:
            self.status.setText(tr('录音不足半秒或设备没有返回数据，请重试。'))
            return
        folder = data_dir() / "practice_recordings"
        folder.mkdir(exist_ok=True)
        path = folder / f"practice-{uuid.uuid4().hex}.wav"
        with wave.open(str(path), "wb") as stream:
            stream.setnchannels(fmt.channelCount())
            stream.setsampwidth(2)
            stream.setframerate(fmt.sampleRate())
            stream.writeframes(raw)
        self.source = str(path)
        self.status.setText(tr('已录 {0} 秒；先试听，再提交分析。', f'{seconds:.1f}'))
        self.listen_button.setEnabled(True)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)

    def import_recording(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('选择录音'), "", tr('录音 (*.wav *.mp3)'))
        if path:
            self.player.stop()
            self.source = path
            self.status.setText(tr('已选择 ') + Path(path).name + tr('；请试听确认内容。'))
            self.listen_button.setEnabled(True)
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)

    def listen(self):
        if self.source:
            self.player.setSource(QUrl.fromLocalFile(self.source))
            self.player.play()

    def done(self, result):
        self._closed = True
        self.stop_capture(save=False)
        self.player.stop()
        super().done(result)
