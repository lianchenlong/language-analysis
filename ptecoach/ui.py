"""Linked speech workstation: one clock and one selected word, without scrolling."""
from .i18n import tr, message, language
import bisect
import sys
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, QUrl, QRectF, QSignalBlocker, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
    QComboBox, QCheckBox, QLineEdit, QProgressBar, QPlainTextEdit, QDialog,
    QDialogButtonBox, QFileDialog, QMessageBox, QSizePolicy, QDoubleSpinBox, QMenu, QWidgetAction,
)
from .session import SessionWindow, button, label, initialize_fonts
from .lexicon import lookup
from .report import esc, report_html
from .widgets import PagedText, TranscriptText, text_pages

STYLE = """
QMainWindow,QDialog {background:#f1f6f7}
QWidget {color:#213b4a;font-family:'PingFang SC','Microsoft YaHei UI','Noto Sans CJK SC',sans-serif;font-size:12px}
QLabel#brand {font-size:21px;font-weight:700;color:#173c4d}
QLabel#muted {color:#6b8290;font-size:11px}
QLabel#value {font-size:21px;font-weight:700;color:#087d79}
QFrame#card {background:white;border:1px solid #dbe6e8;border-radius:9px}
QPushButton {background:white;border:1px solid #cddfe2;border-radius:6px;padding:5px 9px;min-height:20px}
QPushButton:hover {background:#e3f3f0;border-color:#73aaa4}
QPushButton:disabled {color:#9baeb5;background:#eff4f5}
QPushButton#primary {background:#087f79;color:white;font-weight:600;border:0}
QPushButton#primary:disabled {background:#dfe9e8;color:#859b98}
QLineEdit,QPlainTextEdit,QComboBox {background:white;border:1px solid #d4e2e5;border-radius:5px;padding:5px}
QComboBox {min-height:21px}
QProgressBar {border:0;background:#dfebe9;border-radius:3px;max-height:4px}
QProgressBar::chunk {background:#15978c}
QToolTip {background:#193f50;color:white;padding:6px;border:0}
"""


class MainWindow(SessionWindow):

    def __init__(self):
        from .i18n import install_qt_language
        install_qt_language(QApplication.instance())
        self.selected_word = self.active_word = None
        self.view_start = 0.
        self.window_seconds = 1.
        self._syncing_range = False
        self._loading_result = False
        self.dictionary_entry = None
        self.graph_cursors, self.selections, self.graphs = [], [], []
        self._enhancement_attempts = set()
        self.selected_words = None
        self.segment_active = False
        self.segment_offset = 0.
        self.segment_end = 0.
        self.segment_player = None
        self.active_assignment = None
        self.inspection_issue = self.inspection_boundary = None
        self.reference_comparison = {}
        self.reference_playing = False
        self._reference_target = None
        self.spectrum_image = None
        self.reference_spectrum_image = None
        self.reference_cursors = []
        self.reference_segment_start = 0.
        self.plot_context = {}
        self._plot_key = None
        self._rendering_tracks = False
        self.word_guides = []
        self._ui_busy = False
        super().__init__()
        self.segment_player = QMediaPlayer(self)
        self.segment_output = QAudioOutput(self)
        self.segment_output.setVolume(.8)
        self.segment_player.setAudioOutput(self.segment_output)
        self.segment_player.positionChanged.connect(self.segment_position)
        self.segment_player.playbackStateChanged.connect(self.update_transport)
        self.player.playbackStateChanged.connect(self.update_transport)
        self.segment_player.mediaStatusChanged.connect(self.segment_status)
        self.segment_player.errorOccurred.connect(lambda e, t: self.status.setText(tr('选区播放失败：') + t) if t else None)
        self.setWindowTitle(tr('PTE 练声 · 英语语流分析'))
        self.setMinimumSize(1120, 740)
        self.resize(1440, 900)
        self.setAcceptDrops(True)
        self.playback_clock = QTimer(self)
        self.playback_clock.setInterval(35)
        self.playback_clock.timeout.connect(self.refresh_playback_clock)
        self.playback_clock.start()
        self.update_controls()

    def refresh_playback_clock(self):
        if self.segment_active and self.segment_player.playbackState() == QMediaPlayer.PlayingState:
            self.segment_position(self.segment_player.position())
        elif self.player.playbackState() == QMediaPlayer.PlayingState:
            self.position_changed(self.player.position())

    def build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(7)
        top = QHBoxLayout()
        top.addWidget(label(tr('PTE 练声'), "brand"))
        top.addWidget(label(tr('听录音 · 看差异 · 练一句'), "muted"), 1)
        self.new_source_button = button(tr('新录音'), self.toggle_input)
        top.addWidget(self.new_source_button)
        self.history_combo = QComboBox()
        self.history_combo.setPlaceholderText(tr('历史录音'))
        self.history_combo.setToolTip(tr('选择历史录音'))
        self.history_combo.setMinimumWidth(220)
        self.history_combo.setMaximumWidth(300)
        self.history_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.history_combo.setMinimumContentsLength(20)
        self.history_combo.currentIndexChanged.connect(self.open_record)
        top.addWidget(self.history_combo)
        self.history_prev = button("‹", lambda: self.move_history(-1))
        self.history_next = button("›", lambda: self.move_history(1))
        self.history_prev.setToolTip(tr('上一条录音'))
        self.history_next.setToolTip(tr('下一条录音'))
        top.addWidget(self.history_prev)
        top.addWidget(self.history_next)
        self.tools_button = button(tr('更多'))
        top.addWidget(self.tools_button)
        layout.addLayout(top)
        source_row = QHBoxLayout()
        self.import_button = button(tr('导入录音'), self.browse_audio)
        self.record_button = button(tr('直接录音'), self.record_answer)
        source_row.addWidget(self.import_button)
        source_row.addWidget(self.record_button)
        self.source = QLineEdit()
        self.source.setPlaceholderText(tr('拖入 WAV / MP3，或粘贴音频直链'))
        self.source.textChanged.connect(lambda: self.update_controls() if hasattr(self, "workspace") else None)
        self.source.returnPressed.connect(self.start_analysis)
        source_row.addWidget(self.source, 1)
        self.reference_button = button(tr('辅助文本 · 可选'), self.edit_reference)
        source_row.addWidget(self.reference_button)
        self.reference, self.edit_text = QPlainTextEdit(self), QPlainTextEdit(self)
        self.reference.hide()
        self.edit_text.hide()
        self.cpu = QCheckBox("CPU")
        self.cpu.hide()
        self.analyze_button = button(tr('开始分析'), self.start_analysis, True)
        source_row.addWidget(self.analyze_button)
        self.input_panel = QWidget()
        self.input_panel.setLayout(source_row)
        source_row.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.input_panel)
        self.update_reference_input()
        state = QHBoxLayout()
        self.status = label(tr('导入或直接录音开始。辅助文本可留空。'), "muted")
        self.status.setWordWrap(False)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        state.addWidget(self.status, 1)
        self.model_badge = label("", "muted")
        self.model_badge.setWordWrap(False)
        state.addWidget(self.model_badge)
        self.enhance_button = button(tr('补充节奏分析'), self.enhance_record)
        self.enhance_button.hide()
        state.addWidget(self.enhance_button)
        self.cancel_button = button(tr('取消任务'), self.cancel_job)
        self.cancel_button.hide()
        state.addWidget(self.cancel_button)
        layout.addLayout(state)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setValue(0)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.welcome = QFrame()
        self.welcome.setObjectName("card")
        welcome_layout = QVBoxLayout(self.welcome)
        welcome_layout.addStretch()
        welcome_title = label(tr('从一段英语录音开始'), "brand")
        welcome_title.setAlignment(Qt.AlignCenter)
        welcome_layout.addWidget(welcome_title)
        welcome_note = label(tr('导入或录音  →  点击正文标记看图  →  听自己、听示范、复录一句'))
        welcome_note.setAlignment(Qt.AlignCenter)
        welcome_layout.addWidget(welcome_note)
        welcome_detail = label(tr('音频在本机分析。首次使用可在「更多 → 维护与模型」准备模型。'), "muted")
        welcome_detail.setAlignment(Qt.AlignCenter)
        welcome_layout.addWidget(welcome_detail)
        welcome_layout.addStretch()
        layout.addWidget(self.welcome, 1)
        self.workspace = QWidget()
        layout.addWidget(self.workspace, 1)
        self.workspace.hide()
        work = QVBoxLayout(self.workspace)
        work.setContentsMargins(0, 0, 0, 0)
        work.setSpacing(3)
        row = QHBoxLayout()
        self.record_name = label(tr('录音证据'), "muted")
        self.record_name.setWordWrap(False)
        self.record_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.record_name, 1)
        self.reference_badge = label(tr('未添加示范'), "muted")
        self.reference_badge.setWordWrap(False)
        self.reference_badge.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.reference_badge, 1)
        self.view_mode = QComboBox()
        for title,key in ((tr('自己的语音'),"user"),(tr('示范语音'),"reference"),(tr('对比 · 逐词对齐'),"compare")):
            self.view_mode.addItem(title,key)
        self.view_mode.currentIndexChanged.connect(self.refresh_comparison_graphs)
        row.addWidget(self.view_mode)
        self.reference_button_menu = button(tr('添加示范'))
        reference_menu = QMenu(self.reference_button_menu)
        self.generate_reference_action = reference_menu.addAction(tr('生成神经示范…'), self.generate_speech_reference)
        self.import_reference_action = reference_menu.addAction(tr('导入同文本示范…'), self.import_speech_reference)
        self.reference_play_all_button = reference_menu.addAction(tr('试听示范整段'), lambda: self.play_reference_selection(whole=True))
        self.check_play_button = reference_menu.addAction(tr('试听辅助示范整段'),
                                                          lambda: self.play_reference_selection(whole=True, secondary=True))
        reference_menu.addSeparator()
        self.prepare_voice_action = reference_menu.addAction(tr('准备 / 校验神经语音模型'), self.prepare_neural_voice)
        self.remove_reference_action = reference_menu.addAction(tr('移除示范关联'), self.remove_speech_reference)
        self.reference_button_menu.setMenu(reference_menu)
        row.addWidget(self.reference_button_menu)
        self.zoom = QComboBox()
        for factor in (1, 2, 4, 8):
            self.zoom.addItem(tr('整段') if factor == 1 else tr('放大 {0}×', factor), factor)
        self.zoom.currentIndexChanged.connect(self.change_zoom)
        row.addWidget(self.zoom)
        self.focus_view_button = button(tr('聚焦选区'), self.toggle_focus_view)
        row.addWidget(self.focus_view_button)
        self.graph_options_button = button(tr('图表设置'))
        self.graph_options_menu = QMenu(self.graph_options_button)
        self.graph_options_button.setMenu(self.graph_options_menu)
        row.addWidget(self.graph_options_button)
        work.addLayout(row)
        self.comparison_note = label(tr('青色：你的录音 · 添加示范后在主图直接对比'), "muted")
        work.addWidget(self.comparison_note)
        pg.setConfigOptions(antialias=True)
        self.wave = self.create_graph(tr('波形'), tr('幅度'), (-1, 1))
        self.spectrum = self.create_graph(tr('你的频谱'), "Hz", (0, 8000))
        self.reference_spectrum = self.create_graph(tr('示范频谱'), "Hz", (0, 8000))
        self.pitch = self.create_graph(tr('音高'), "Hz", (60, 500))
        self.energy = self.create_graph(tr('能量'), "dBFS", (-70, 0))
        from .word_track import WordTrack
        self.word_track = WordTrack(self.wave)
        self.word_track.selected.connect(lambda i: self.transcript_clicked(f"word:{i}"))
        self.word_track.played.connect(lambda i: self.select_word(i, play=True))
        work.addWidget(self.word_track)
        spectrum_controls = QVBoxLayout()
        self.detail_toggle = QCheckBox(tr('显示频谱、音高和能量'))
        self.detail_toggle.setChecked(True)
        self.detail_toggle.toggled.connect(self.set_evidence_mode)
        spectrum_controls.addWidget(self.detail_toggle)
        spectrum_controls.addWidget(label(tr('频率范围'), "muted"))
        self.spectrum_band = QComboBox()
        self.spectrum_band.addItem(tr('全频 0–8 kHz'), 8000)
        self.spectrum_band.addItem(tr('细看 0–4 kHz'), 4000)
        self.spectrum_band.currentIndexChanged.connect(self.update_spectrum_view)
        spectrum_controls.addWidget(self.spectrum_band)
        self.spectrum_contrast = QComboBox()
        for text,value in ((tr('常规对比'),70),(tr('弱音细节'),80),(tr('突出强能量'),50)):
            self.spectrum_contrast.addItem(text,value)
        self.spectrum_contrast.currentIndexChanged.connect(self.update_spectrum_view)
        spectrum_controls.addWidget(self.spectrum_contrast)
        settings_widget = QWidget()
        settings_widget.setLayout(spectrum_controls)
        settings_action = QWidgetAction(self.graph_options_menu)
        settings_action.setDefaultWidget(settings_widget)
        self.graph_options_menu.addAction(settings_action)
        for graph, weight in ((self.wave,2),(self.spectrum,3),(self.reference_spectrum,3),(self.pitch,2),(self.energy,2)):
            work.addWidget(graph, weight)
        self.energy.setMinimumHeight(64)
        self.energy.getAxis("bottom").setHeight(22)
        self.energy.setLabel("bottom", "")
        for graph in (self.wave,self.spectrum,self.reference_spectrum,self.pitch):
            graph.hideAxis("bottom")
        self.reference_spectrum.hide()
        playback = QHBoxLayout()
        self.play_button = button(tr('播放'), self.toggle_play)
        playback.addWidget(self.play_button)
        self.play_all_button = button(tr('听整段'), self.play_all)
        playback.addWidget(self.play_all_button)
        self.selection_play_button = button(tr('A · 听自己'), self.play_selected)
        self.reference_play_button = button(tr('B · 听示范'), self.play_reference_selection)
        playback.addWidget(self.selection_play_button)
        playback.addWidget(self.reference_play_button)
        self.loop = QCheckBox(tr('循环'))
        playback.addWidget(self.loop)
        self.rate = QComboBox()
        for value in (.75,1.,1.1,1.25): self.rate.addItem(f"{value:g}×",value)
        self.rate.setCurrentIndex(1)
        self.rate.currentIndexChanged.connect(lambda: self.player.setPlaybackRate(self.rate.currentData()))
        self.rate.currentIndexChanged.connect(lambda: self.segment_player.setPlaybackRate(self.rate.currentData()) if self.segment_player else None)
        playback.addWidget(self.rate)
        self.clock = label("00:00 / 00:00", "muted")
        playback.addWidget(self.clock,1)
        self.playing_label = label("", "muted")
        playback.addWidget(self.playing_label)
        self.fragment_tools_button = button(tr('选区工具'))
        self.fragment_tools_menu = QMenu(self.fragment_tools_button)
        self.fragment_tools_button.setMenu(self.fragment_tools_menu)
        self.context_play_button = self.fragment_tools_menu.addAction(tr('回听前后文'),self.replay_context)
        self.adjust_button = self.fragment_tools_menu.addAction(tr('微调回听起止'),self.adjust_selection)
        self.lookup_button = self.fragment_tools_menu.addAction(tr('查词 / 读音参考'),self.lookup_selected)
        self.measurement_action = self.fragment_tools_menu.addAction(tr('查看选区依据与练法'),self.show_selection_evidence)
        self.tail_protection = QCheckBox(tr('尾音保护'))
        self.tail_protection.setChecked(True)
        self.tail_protection.hide()
        self.tail_action = self.fragment_tools_menu.addAction(tr('尾音保护'))
        self.tail_action.setCheckable(True)
        self.tail_action.setChecked(True)
        self.tail_action.setToolTip(tr('试听前 25ms、尾部最多 90ms，可能含邻词过渡；不修改词界测量。'))
        self.tail_action.toggled.connect(self.tail_protection.setChecked)
        self.tail_protection.toggled.connect(self.tail_action.setChecked)
        playback.addWidget(self.fragment_tools_button)
        self.practice_button = button(tr('录这一段'),self.start_practice,True)
        playback.addWidget(self.practice_button)
        self.comparison_button = button(tr('复录结果'),self.show_practice)
        playback.addWidget(self.comparison_button)
        work.addLayout(playback)
        row = QHBoxLayout()
        self.stress_hint = label(tr('词典重音：点一个单词查看\u3000★ 主重音 / ◇ 次重音'), "muted")
        self.stress_hint.setTextFormat(Qt.RichText)
        self.stress_hint.setWordWrap(False)
        self.stress_hint.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        row.addWidget(self.stress_hint,1)
        self.focus_check = QCheckBox(tr('有意强调，保留强读'))
        self.focus_check.toggled.connect(self.set_intentional_focus)
        row.addWidget(self.focus_check)
        self.stress_toggle = QCheckBox(tr('词典重音'))
        self.stress_toggle.setToolTip(tr('粗体字母标出词典重音；点词查看音节位置。'))
        self.stress_toggle.setChecked(True)
        self.stress_toggle.toggled.connect(lambda checked: self.transcript.toggle_stress(checked))
        row.addWidget(self.stress_toggle)
        self.annotation_toggle = QCheckBox(tr('问题标记'))
        self.annotation_toggle.setChecked(True)
        self.annotation_toggle.toggled.connect(lambda state: self.transcript.toggle_annotations(state))
        row.addWidget(self.annotation_toggle)
        self.text_tools_button = button(tr('文本工具'))
        text_menu = QMenu(self.text_tools_button)
        self.edit_transcript_action = text_menu.addAction(tr('修正识别文字'),self.edit_transcript)
        self.expand_text_action = text_menu.addAction(tr('放大阅读'),self.expand_transcript)
        self.edit_reference_action = text_menu.addAction(tr('修正当前辅助文本'),self.edit_current_reference)
        self.text_tools_button.setMenu(text_menu)
        row.addWidget(self.text_tools_button)
        work.addLayout(row)
        self.transcript = TranscriptText()
        self.transcript.show_stress=True
        self.transcript.anchorClicked.connect(self.transcript_clicked)
        self.transcript.wordsSelected.connect(self.select_word_range)
        self.transcript.wordDoubleClicked.connect(lambda i: self.select_word(i,play=True))
        work.addWidget(self.transcript,3)
        self.issue_summary = label(tr('点正文标记查看依据'), "muted")
        self.issue_summary.setWordWrap(False)
        self.issue_summary.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        work.addWidget(self.issue_summary)
        self.build_dictionary_dialog()
        self.build_tools_menu()
        self.render_findings()
        self.render_inspection()

    def show_habits(self):
        if self.result:
            from .learning import habits_html
            self.browser_dialog(tr('习惯回顾 · 待回听确认'), habits_html(self.result, self.store.recent()))

    def build_dictionary_dialog(self):
        self.dictionary_dialog = QDialog(self)
        self.dictionary_dialog.setWindowTitle(tr('词典 · 读音与重音参考'))
        self.dictionary_dialog.resize(690, 560)
        layout = QVBoxLayout(self.dictionary_dialog)
        row = QHBoxLayout()
        self.search_word = QLineEdit()
        self.search_word.setPlaceholderText(tr('输入英文单词'))
        self.search_word.returnPressed.connect(self.search_dictionary)
        row.addWidget(self.search_word,1)
        row.addWidget(button(tr('查词'),self.search_dictionary))
        layout.addLayout(row)
        self.dictionary_view = PagedText()
        self.dictionary_view.anchorClicked.connect(self.follow_link)
        self.dictionary_view.setHtml(tr('<p>词典提供音标、释义和词重音参考；读法变体需结合上下文。</p>'))
        layout.addWidget(self.dictionary_view,1)
        row = QHBoxLayout()
        self.save_word_button = button(tr('收藏当前词条'),self.save_word)
        self.save_word_button.setEnabled(False)
        row.addWidget(self.save_word_button)
        row.addWidget(button(tr('关闭'),self.dictionary_dialog.hide))
        layout.addLayout(row)

    def show_dictionary(self):
        self.dictionary_dialog.show()
        self.dictionary_dialog.raise_()
        self.search_word.setFocus()

    def build_tools_menu(self):
        menu = QMenu(self.tools_button)
        self.tools_button.setMenu(menu)
        self.language_menu = menu.addMenu(tr("界面语言"))
        from .i18n import LANGUAGES
        for code, name in LANGUAGES.items():
            action = self.language_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(code == language())
            action.triggered.connect(lambda checked=False, value=code: self.change_language(value))
        menu.addSeparator()
        self.record_actions = []
        for title, callback in ((tr('习惯回顾'), self.show_habits), (tr('完整声学报告'), self.show_report),
                                (tr('同文本时长对比'), self.compare_history),
                                (tr('导出 HTML…'), lambda: self.export("html")),
                                (tr('导出 JSON…'), lambda: self.export("json"))):
            self.record_actions.append(menu.addAction(title, callback))
        menu.addSeparator()
        menu.addAction(tr('离线词典'), self.show_dictionary)
        menu.addAction(tr('生词本'), self.show_vocabulary)
        menu.addAction(tr('方法与边界'), self.show_methods)
        maintenance = menu.addMenu(tr('维护与模型'))
        self.model_action = maintenance.addAction(tr('本地分析模型'), self.show_models)
        self.voice_model_action = maintenance.addAction(tr('神经语音模型'), self.prepare_neural_voice)
        for title, callback in ((tr('补充轻重分析'), self.refresh_light_heavy),
                                (tr('重新对齐当前录音'), self.realign_record)):
            self.record_actions.append(maintenance.addAction(title, callback))
        cpu_action = maintenance.addAction(tr('仅用 CPU'))
        cpu_action.setCheckable(True)
        cpu_action.toggled.connect(self.cpu.setChecked)
        self.cpu.toggled.connect(cpu_action.setChecked)
        menu.addSeparator()
        self.record_actions.append(menu.addAction(tr('删除当前录音…'), self.delete_history))

    def change_language(self, value):
        """Rebuild presentation while retaining the current record and user state."""
        from .i18n import save_language
        if value == language():
            return
        if self.is_busy():
            self.status.setText(tr("请等待当前任务完成后切换语言。"))
            return
        try:
            save_language(value)
        except OSError as error:
            self.status.setText(tr("语言设置保存失败：{0}", str(error)))
            return
        from .i18n import install_qt_language
        install_qt_language(QApplication.instance())
        self.stop_segment()
        self.player.pause()
        result = self.result
        drafts = self.analysis_draft()
        selected, width, start = self.selected_words, self.window_seconds, self.view_start
        mode, position = self.view_mode.currentIndex(), self.player.position()
        choices = {name: getattr(self, name).currentIndex()
                   for name in ("rate", "spectrum_band", "spectrum_contrast", "zoom")}
        dictionary_entry = self.dictionary_entry
        toggles = {name: getattr(self, name).isChecked() for name in
                   ("cpu", "stress_toggle", "annotation_toggle", "tail_protection", "detail_toggle", "loop")}
        input_visible = self.input_panel.isVisible()
        self.dictionary_dialog.close()
        self.dictionary_dialog.deleteLater()
        self.reference.deleteLater()
        self.edit_text.deleteLater()
        old = self.takeCentralWidget()
        old.deleteLater()
        self.graph_cursors, self.selections, self.graphs = [], [], []
        self.reference_cursors, self.word_guides = [], []
        self._plot_key = None
        self.build_ui()
        self.setWindowTitle(tr("PTE 练声 · 英语语流分析"))
        self.refresh_history()
        self.refresh_models()
        for name in ("rate", "spectrum_band", "spectrum_contrast"):
            getattr(self, name).setCurrentIndex(choices[name])
        if result:
            # Changing presentation never schedules a record migration.
            self._enhancement_attempts.add(result["id"])
            self.render_result(result)
            self.view_mode.setCurrentIndex(mode)
            self.window_seconds = width
            self.set_view(start)
            with QSignalBlocker(self.zoom):
                self.zoom.setCurrentIndex(choices["zoom"])
            if selected:
                self.select_word_range(*selected)
            self.player.setPosition(position)
        self.source.setText(drafts[0])
        self.reference.setPlainText(drafts[1])
        self.update_reference_input()
        if dictionary_entry:
            self.render_dictionary(dictionary_entry)
        for name, checked in toggles.items():
            getattr(self, name).setChecked(checked)
        self.input_panel.setVisible(input_visible)
        self.update_controls()

    def show_input(self):
        self.input_panel.setVisible(True)
        self.source.setFocus()
        self.update_controls()

    def toggle_input(self):
        if self.result and self.input_panel.isVisible():
            self.input_panel.hide()
            self.update_controls()
        else:
            self.show_input()

    def update_controls(self):
        """Cheap state update: never rebuild charts or dictionary during playback."""
        if not hasattr(self, "record_actions"):
            return
        busy = self._ui_busy
        self.language_menu.setEnabled(not busy)
        has_result = self.result is not None
        self.workspace.setVisible(has_result)
        self.welcome.setVisible(not has_result)
        if not has_result:
            self.input_panel.setVisible(True)
        self.new_source_button.setText(tr('收起输入') if has_result and self.input_panel.isVisible() else tr('新录音'))
        self.new_source_button.setEnabled(not busy)
        self.import_button.setEnabled(not busy)
        self.record_button.setEnabled(not busy)
        self.reference_button.setEnabled(not busy)
        self.analyze_button.setEnabled(not busy and bool(self.source.text().strip()))
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.progress.setVisible(busy)
        self.history_combo.setEnabled(not busy and self.history_combo.count() > 0)
        self.history_prev.setVisible(self.history_combo.count() > 1)
        self.history_next.setVisible(self.history_combo.count() > 1)
        self.history_prev.setEnabled(not busy and self.history_combo.currentIndex() > 0)
        self.history_next.setEnabled(not busy and self.history_combo.currentIndex()+1 < self.history_combo.count())
        for action in self.record_actions:
            action.setEnabled(has_result and not busy)
        for action in (self.model_action, self.voice_model_action, self.prepare_voice_action):
            action.setEnabled(not busy)
        for action in (self.edit_transcript_action, self.expand_text_action, self.edit_reference_action):
            action.setEnabled(has_result and not busy)
        selection = self.selected_words
        bounds = bool(selection and all(self.word_bounds(i) for i in selection))
        active = has_result and not busy
        self.selection_play_button.setEnabled(bool(active and bounds))
        self.context_play_button.setEnabled(bool(active and bounds))
        self.adjust_button.setEnabled(bool(active and bounds))
        self.lookup_button.setEnabled(bool(active and selection and selection[0] == selection[1]))
        self.focus_view_button.setEnabled(bool(has_result and bounds))
        self.focus_view_button.setText(tr('放大选区'))
        self.practice_button.setEnabled(bool(active and self.active_assignment))
        self.practice_button.setToolTip(tr('录下当前练习短语，与这次原音比较') if self.active_assignment else tr('先点击正文单词或拖选短语'))
        self.focus_check.setEnabled(not busy)
        self.measurement_action.setEnabled(bool(has_result and selection))
        reference = self.result.get("speech_reference") if has_result else None
        for i in (1,2):
            item=self.view_mode.model().item(i)
            item.setEnabled(bool(reference))
        self.view_mode.setEnabled(has_result)
        if reference:
            provenance = reference.get("provenance",{})
            check = self.reference_comparison.get("cross_check")
            extra = tr('\n可靠词对：{0}/{1}', len(self.reference_comparison.get("pairs", [])), len(self.result["words"]))
            if check:
                extra += tr('\n辅助示范：{0} · 可靠词对 {1}', check["voice"], check["reliable_pairs"])
            self.reference_badge.setText(message(provenance.get("label",tr('示范'))) + " · " + message(self.reference_comparison.get("status","")))
            self.reference_badge.setToolTip(reference["audio"]["name"] + "\n" + provenance.get("voice","")
                                           + extra
                                           + tr('\n切换示范模式可查看原始声学数据。'))
        else:
            self.reference_badge.setText(tr('未添加示范'))
            self.reference_badge.setToolTip(tr('导入同文本录音或生成离线神经示范'))
        from .reference_audio import mapped_range
        paired = bool(reference and selection and mapped_range(self.result, reference, self.reference_comparison, *selection))
        self.reference_play_button.setEnabled(bool(active and reference and (paired or selection is None)))
        self.reference_play_all_button.setEnabled(bool(reference and not busy))
        self.check_play_button.setVisible(bool(reference and reference.get("cross_check")))
        self.check_play_button.setEnabled(not busy)
        self.remove_reference_action.setEnabled(bool(reference and not busy))
        can_generate = bool(has_result and self.result.get("words") and not busy)
        self.generate_reference_action.setEnabled(can_generate)
        self.import_reference_action.setEnabled(can_generate)
        self.reference_button_menu.setEnabled(can_generate)
        self.reference_button_menu.setText(tr('示范设置') if reference else tr('添加示范'))
        if not reference:
            self.reference_play_button.setToolTip(tr('先添加同文本示范'))
        elif selection and not paired:
            self.reference_play_button.setToolTip(tr('选区缺少可靠对应；可在示范设置试听整段'))
        else:
            self.reference_play_button.setToolTip(tr('试听同一段示范，正文保持原音位置'))
        self.update_transport()

    def set_busy(self, busy):
        self._ui_busy = busy
        self.update_controls()

    def update_transport(self, *_):
        if not hasattr(self, "play_button"):
            return
        use_segment = bool(self.segment_player and (self.segment_active or self.reference_playing))
        media = self.segment_player if use_segment else self.player
        playing = media.playbackState() == QMediaPlayer.PlayingState
        self.play_button.setText(tr('暂停') if playing else tr('继续') if media.position() > 0 and media.mediaStatus() != QMediaPlayer.EndOfMedia else tr('播放'))
        self.play_button.setEnabled(bool(self.result))
        self.play_all_button.setEnabled(bool(self.result))
        self.playing_label.setText((tr('示范') if self.reference_playing else tr('你的片段') if self.segment_active else
                                   tr('示范待播放') if self.plot_context.get("mode")=="reference" else tr('你的整段'))
                                  if self.result else "")

    def set_evidence_mode(self, enabled):
        self.spectrum.setVisible(enabled and self.plot_context.get("mode")!="reference")
        for graph in (self.pitch,self.energy):graph.setVisible(enabled)
        self.reference_spectrum.setVisible(bool(enabled and self.plot_context.get("mode") in ("reference","compare")))
        self.wave.setMaximumHeight(16777215 if enabled else 135)
        self.wave.setMinimumHeight(48 if enabled else 90)
        self.wave.setLabel("bottom", tr('示范原始时间') if self.plot_context.get("mode")=="reference" else tr('你的录音时间'), units="s")
        self.wave.showAxis("bottom", not enabled)

    def update_reference_input(self):
        self.reference_button.setText(tr('辅助文本 · 已填') if self.reference.toPlainText().strip() else tr('辅助文本 · 可选'))
        self.reference_button.setToolTip(tr('只填写这段录音对应的英文；留空也可分析。用于核对识别与辅助分组，不评价回答内容。'))

    def record_answer(self):
        if self.is_busy():
            return
        from .practice import PracticeDialog
        assignment = {"kind": "answer", "word": tr('英语语流'), "goal": tr('记录自然说话状态，观察发音、停顿与重弱读'),
                      "text": self.reference.toPlainText(),
                      "steps": [tr('保持设备与距离稳定，用平时的节奏说一段英语。'),
                                tr('不刻意加速、喊响或压低全部虚词；保留自然换气。'),
                                tr('录后先试听，再分析并选一处精练。')]}
        self.stop_segment()
        self.player.pause()
        dialog = PracticeDialog(assignment, self)
        if dialog.exec() == QDialog.Accepted and dialog.source:
            self.source.setText(dialog.source)
            self.start_analysis()


    def create_graph(self, title, unit, limits):
        graph = pg.PlotWidget(background="w")
        graph.setMinimumHeight(48)
        graph.setLabel("left", title, units=unit)
        graph.getAxis("left").setWidth(62)
        graph.setMouseEnabled(x=True, y=False)
        graph.plotItem.vb.sigXRangeChanged.connect(lambda view, bounds, g=graph: self.sync_range(g, bounds))
        graph.setMenuEnabled(False)
        graph.hideButtons()
        graph.setYRange(*limits)
        graph.scene().sigMouseClicked.connect(lambda event, g=graph: self.graph_clicked(g, event))
        self.graphs.append(graph)
        return graph

    def browse_audio(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('导入录音'), "", tr('录音 (*.wav *.mp3)'))
        if path:
            self.select_source(path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.select_source(event.mimeData().urls()[0].toLocalFile())
            event.acceptProposedAction()

    def refresh_history(self):
        current = self.result["id"] if self.result else None
        with QSignalBlocker(self.history_combo):
            self.history_combo.clear()
            for identity, created, name in self.store.list():
                self.history_combo.addItem(f"{created[5:16].replace('T', ' ')}  {name[:28]}", identity)
            index = self.history_combo.findData(current)
            if index >= 0:
                self.history_combo.setCurrentIndex(index)
        self.history_prev.setEnabled(self.history_combo.currentIndex() > 0)
        self.history_next.setEnabled(self.history_combo.currentIndex() + 1 < self.history_combo.count())
        self.update_controls()

    def open_record(self, index):
        if index < 0 or self.is_busy():
            return
        record = self.store.get(self.history_combo.itemData(index))
        if record:
            self.player.stop()
            self.render_result(record)
        self.history_prev.setEnabled(index > 0)
        self.history_next.setEnabled(index + 1 < self.history_combo.count())

    def move_history(self, delta):
        if not self.is_busy():
            self.history_combo.setCurrentIndex(max(0, min(self.history_combo.count() - 1, self.history_combo.currentIndex() + delta)))

    def render_result(self, result):
        if (self._reference_target and self._reference_target[0]==result["id"]
                and self.result and self.result["id"]==result["id"]):
            self._reference_target=(result["id"],self.selected_words,self.window_seconds,self.view_start)
        self.stop_segment()
        self.result = result
        self.plot_context = {}
        from .reference_audio import compare_reference
        self.reference_comparison = compare_reference(result, result.get("speech_reference"))
        self.selected_word = self.active_word = None
        self.selected_words = None
        self.active_assignment = None
        self.inspection_issue = self.inspection_boundary = None
        self.view_start = 0
        self._loading_result = True
        self.player.stop()
        self.window_seconds = result["audio"]["duration"]
        with QSignalBlocker(self.zoom):
            self.zoom.setCurrentIndex(0)
        self.record_name.setText(result["audio"]["name"] + tr(' · {0} 秒', f'{result['audio']['duration']:.2f}'))
        self.record_name.setToolTip(result["audio"]["name"])
        self.status.setText(message(result["status"]))
        self.status.setToolTip(message(result["status"]))
        self.edit_text.setPlainText(result.get("transcript", ""))
        from .alignment import REVISION as ALIGNMENT_REVISION
        from .phrasing import REVISION as PHRASING_REVISION
        from .coaching import REVISION as COACHING_REVISION
        needs_enhancement = (not result.get("acoustics") or "word_timing" not in result
                             or result.get("alignment", {}).get("revision") != ALIGNMENT_REVISION
                             or (result.get("speech_reference") and
                                 result["speech_reference"].get("alignment",{}).get("revision") != ALIGNMENT_REVISION)
                             or result.get("phrasing", {}).get("revision") != PHRASING_REVISION
                             or result.get("coaching", {}).get("revision") != COACHING_REVISION)
        self.enhance_button.setVisible(needs_enhancement)
        self._plot_key=None
        self.refresh_transcript()
        self.render_findings()
        self.render_inspection()
        if result.get("practice"):
            self.comparison_button.setVisible(True)
        alignment = result.get("alignment", {})
        if alignment:
            self.status.setText(tr('{0} · 声学对齐 {1}/{2} 词', message(result['status']), alignment.get('aligned', 0), alignment.get('total', 0)))
        if result.get("words") and result.get("text_comparison", {}).get("matched") is False:
            self.status.setText(tr('音素分析已暂停 · 请在「文本工具」核对转写和辅助文本'))
            self.status.setToolTip(tr('先回听原音。识别有误时按实际读法修正识别文字；辅助文本有误时修正辅助文本。不要把实际漏读的词补进转写。'))
        self.clip = None
        self.player.setSource(QUrl.fromLocalFile(result["audio"]["playback_path"]))
        self._loading_result = False
        self.position_changed(0)
        if needs_enhancement:
            self.status.setText(tr('正在更新语流与示范分析，原音和原始识别保留。'))
            if (result["id"] not in self._enhancement_attempts
                    and Path(result["audio"]["playback_path"]).is_file()):
                identity = result["id"]
                self._enhancement_attempts.add(identity)
                QTimer.singleShot(250, lambda: self.auto_enhance(identity))
        if self._reference_target and self._reference_target[0] == result["id"]:
            _, selection, width, start = self._reference_target
            self._reference_target = None
            self.window_seconds=width
            self.set_view(start)
            if selection:
                self.select_word_range(*selection)
        if not self.source.text().strip() and not self.reference.toPlainText().strip():
            self.input_panel.hide()
        self.update_controls()

    def auto_enhance(self, identity):
        if self.result and self.result["id"] == identity and not self.is_busy():
            self.enhance_record()

    def refresh_comparison_graphs(self, *_):
        if not self.result or not hasattr(self,"view_mode"):
            return
        from .audio_compare import display_context
        ref=self.result.get("speech_reference")
        mode=self.view_mode.currentData()
        key=(self.result["id"],id(ref),mode)
        if key == self._plot_key:
            return
        if self.reference_playing:self.stop_segment()
        old_width,old_start=self.window_seconds,self.view_start
        self.plot_context=display_context(self.result,ref,self.reference_comparison,mode)
        self._plot_key=key
        self.render_tracks()
        self.window_seconds=old_width
        self.set_view(old_start)

    def graph_domain(self):
        return 0.,self.plot_context.get("end",self.result["audio"]["duration"] if self.result else 1.)

    def reference_display_time(self, seconds):
        from .audio_compare import mapped_time
        if self.plot_context.get("mode")=="reference":return seconds
        if self.plot_context.get("active"):
            return mapped_time(seconds,self.plot_context["segments"])
        return None

    def display_word_bounds(self,index):
        if self.plot_context.get("mode")!="reference":return self.word_bounds(index)
        reference=self.result.get("speech_reference",{})
        j=self.reference_comparison.get("mapping",{}).get(index)
        rows=reference.get("word_timing",[])
        if j is not None and j<len(rows) and rows[j].get("start") is not None and rows[j].get("end") is not None:
            return rows[j]["start"],rows[j]["end"]
        return None

    def focus_visible_word(self,index):
        bounds=self.display_word_bounds(index)
        if not bounds:return
        start,end=bounds
        if start<self.view_start or end>self.view_start+self.window_seconds:
            self.set_view((start+end)/2-self.window_seconds/2)

    def render_tracks(self):
        from .audio_compare import trace, spectral_slice, aligned_trace, aligned_spectrum
        self.graph_cursors,self.selections,self.reference_cursors=[],[],[]
        self.word_guides=[]
        self.spectrum_image=self.reference_spectrum_image=None
        self.curve_data={}
        self._rendering_tracks=True
        for graph in self.graphs:
            graph.clear()
        context=self.plot_context
        active=context.get("active",False)
        bounds=context.get("user",(0,self.result["audio"]["duration"]))
        sources=[]
        if context.get("mode")!="reference":sources.append(("user",self.result,bounds,0.,"#168b83"))
        if context.get("mode") in ("reference","compare"):
            sources.append(("reference",self.result["speech_reference"],context["reference"],0.,"#9b70bd"))
        for name,record,limits,offset,color in sources:
            for kind,graph in (("waveform",self.wave),("pitch",self.pitch),("energy",self.energy)):
                values=(aligned_trace(record,kind,context["segments"]) if active and name=="reference"
                        else trace(record,kind,limits,offset,relative=active))
                self.curve_data[(name,kind)]=values
                if values["x"]:
                    graph.plot(values["x"],values["y"],pen=pg.mkPen(color,width=1.3),connect="finite")
                    if kind=="waveform":
                        graph.plot(values["x"],values["lo"],pen=pg.mkPen(color,width=1),connect="finite")
            spec=(aligned_spectrum(record,context["segments"],context["end"]) if active and name=="reference"
                  else spectral_slice(record,limits))
            graph=self.spectrum if name=="user" else self.reference_spectrum
            if spec:
                image=pg.ImageItem(np.asarray(spec["data"],dtype=np.float32).T,axisOrder="row-major")
                image.setLookupTable(pg.colormap.get("viridis").getLookupTable())
                image.setLevels((-self.spectrum_contrast.currentData(),0))
                image.setRect(QRectF(spec["start"]+offset,0,spec["width"],8000))
                graph.addItem(image)
                if name=="user":self.spectrum_image=image
                else:self.reference_spectrum_image=image
        self.wave.setLabel("left",tr('波形'),"",**{"font-size":"9pt"})
        self.wave.setToolTip(tr('对比时各自峰值归一；不比较绝对音量。') if active else tr('原始采样幅度'))
        self.wave.setYRange(-1,1,padding=.03)
        self.pitch.setLabel("left",tr('音高'),"st" if active else "Hz",**{"font-size":"9pt"})
        self.energy.setLabel("left",tr('能量'),"dB" if active else "dBFS",**{"font-size":"9pt"})
        self.pitch.setToolTip(tr('st=相对各自中位F0的半音；缺口不插值。') if active else tr('F0 原始 Hz'))
        self.energy.setToolTip(tr('各自整段语音帧中位能量为0 dB；显示时间对齐不改变原测量。') if active else tr('原始 RMS dBFS'))
        for kind,graph,default in (("pitch",self.pitch,(-6,6) if active else (60,500)),
                                   ("energy",self.energy,(-40,10) if active else (-70,0))):
            if active:
                finite=[v for name,_,_,_,_ in sources for v in self.curve_data.get((name,kind),{}).get("y",[]) if np.isfinite(v)]
                graph.setYRange(min(finite)-1 if finite else default[0],max(finite)+1 if finite else default[1],padding=.03)
            else:
                graph.setYRange(*default)
        for graph in self.graphs:
            selected=pg.LinearRegionItem([0,0],movable=False,brush=pg.mkBrush(12,160,144,15),pen=pg.mkPen("#168b83"))
            graph.addItem(selected);self.selections.append(selected)
            cursor=pg.InfiniteLine(0,pen=pg.mkPen("#dd9b48",width=1.5))
            graph.addItem(cursor);self.graph_cursors.append(cursor)
            ref_cursor=pg.InfiniteLine(0,pen=pg.mkPen("#a17dc1",width=1.5,style=Qt.DashLine))
            ref_cursor.hide();graph.addItem(ref_cursor);self.reference_cursors.append(ref_cursor)
        self.cursor=self.graph_cursors[0]
        self.comparison_note.setText(context.get("note",tr('你的录音 · 原始声学单位')))
        if active:
            for segment in context["segments"]:
                if segment.get("approximate"):
                    band=pg.LinearRegionItem([segment["u0"],segment["u1"]],movable=False,
                                             brush=pg.mkBrush(167,120,208,28),pen=pg.mkPen(None))
                    band.setAcceptedMouseButtons(Qt.NoButton)
                    self.reference_spectrum.addItem(band)
        self.comparison_note.setToolTip(tr('淡紫带内词界为近似映射；声音数据完整保留。\n查看真实时长，请切换自己的语音或示范语音。'))
        self.set_evidence_mode(self.detail_toggle.isChecked())
        self.update_spectrum_view()
        if self.selected_words:
            a,b=(self.display_word_bounds(i) for i in self.selected_words)
            if a and b:
                for region in self.selections:region.setRegion((a[0],b[1]))
        for cursor in self.graph_cursors:
            cursor.setPos(self.player.position()/1000)
            cursor.setVisible(context.get("mode")!="reference")
        self._rendering_tracks=False

    def update_spectrum_view(self):
        if not hasattr(self,"spectrum_band"):
            return
        for graph in (self.spectrum,self.reference_spectrum):
            graph.setYRange(0,self.spectrum_band.currentData(),padding=0)
        for image in (self.spectrum_image,self.reference_spectrum_image):
            if image is not None:image.setLevels((-self.spectrum_contrast.currentData(),0))
        if self.result and not self._loading_result and not self._rendering_tracks:
            self.update_word_track()

    def update_word_track(self):
        if not hasattr(self,"word_track") or not self.result:return
        for graph,item in self.word_guides:graph.removeItem(item)
        self.word_guides=[]
        rows=self.result.get("word_timing",[])
        context=self.plot_context
        mode=context.get("mode","user")
        reference=self.result.get("speech_reference",{})
        ref_rows=reference.get("word_timing",[])
        if mode=="reference":
            lane=[]
            for i,j in self.reference_comparison.get("mapping",{}).items():
                if j<len(ref_rows):lane.append({**ref_rows[j],"index":i})
        else:lane=rows
        self.word_track.set_data(lane,self.transcript.annotations if hasattr(self,"transcript") else {})
        self.word_track.start,self.word_track.end=self.view_start,self.view_start+self.window_seconds
        self.word_track.focus=self.selected_word
        self.word_track.update()
        def draw(rows,graph,color,extra=()):
            visible=[r for r in rows if r.get("start") is not None and r.get("end") is not None
                     and self.view_start<=r["start"]<self.view_start+self.window_seconds]
            if len(visible)>30:return
            for row in visible:
                for target in (graph,*extra):
                    guide=pg.InfiniteLine(row["start"],pen=pg.mkPen(color,width=.6,style=Qt.DotLine))
                    guide.setZValue(2);target.addItem(guide);self.word_guides.append((target,guide))
                if len(visible)<=16:
                    text=pg.TextItem(row["text"],color="w",anchor=(.5,0),fill=(15,32,40,175))
                    text.setPos((row["start"]+row["end"])/2,self.spectrum_band.currentData()*.97)
                    text.setZValue(10);graph.addItem(text);self.word_guides.append((graph,text))
        if mode!="reference":draw(rows,self.spectrum,(132,157,160,140),(self.pitch,self.energy))
        if mode=="reference":draw(ref_rows,self.reference_spectrum,(162,119,188,160),(self.pitch,self.energy))
        elif mode=="compare":
            aligned=[{**ref_rows[p["reference_index"]],"start":p["u0"],"end":p["u1"]}
                     for p in context["segments"] if p["kind"]=="word" and p["reference_index"]<len(ref_rows)]
            draw(aligned,self.reference_spectrum,(162,119,188,160))

    def set_view(self, start):
        if self.result:
            low,high=self.graph_domain()
            self.window_seconds=min(max(.15,self.window_seconds),max(.15,high-low))
            self.view_start = max(low, min(start, max(low, high - self.window_seconds)))
            self._syncing_range = True
            try:
                for graph in self.graphs:
                    graph.setXRange(self.view_start, self.view_start + self.window_seconds, padding=0)
            finally:
                self._syncing_range = False
            self.update_word_track()

    def sync_range(self, origin, bounds):
        if self._syncing_range or self._loading_result or self._rendering_tracks or not self.result:
            return
        low,high=self.graph_domain()
        width = min(max(.15,high-low), max(.15, bounds[1] - bounds[0]))
        start = min(max(low, bounds[0]), max(low, high - width))
        self.window_seconds = width
        self.view_start = start
        self._syncing_range = True
        try:
            for graph in self.graphs:
                graph.setXRange(start, start + width, padding=0)
        finally:
            self._syncing_range = False
        self.update_word_track()
        # Playback never recenters or changes this user-controlled zoom.


    def change_zoom(self):
        if not self.result:
            return
        low,high=self.graph_domain()
        self.window_seconds = (high-low) / float(self.zoom.currentData())
        if self.result:
            self.set_view(self.player.position() / 1000 - self.window_seconds / 3)

    def zoom_to_selection(self):
        if self.result and self.selected_words:
            first,last=(self.display_word_bounds(i) for i in self.selected_words)
            if first and last:
                self.window_seconds=min(self.graph_domain()[1],max(1.5,last[1]-first[0]+.6))
                self.set_view(first[0]-.3)

    def toggle_focus_view(self):
        self.zoom_to_selection()

    def row_for(self, index):
        rows = self.result.get("word_timing", []) if self.result else []
        return rows[index] if index < len(rows) else None

    def word_bounds(self, index):
        if not self.result or not 0 <= index < len(self.result["words"]):
            return None
        row = self.row_for(index)
        word = row if row and row.get("start") is not None else self.result["words"][index]
        if word.get("start") is None or word.get("end") is None:
            return None
        return word["start"], word["end"]



    def select_word(self, index, play=False, follow=False, seek=True):
        if not self.result or not 0 <= index < len(self.result["words"]):
            return
        self.selected_word = index
        self.selected_words = (index, index)
        self.transcript.selected_range = (index, index)
        word, row = self.result["words"][index], self.row_for(index)
        bounds = self.word_bounds(index)
        self.inspection_issue = self.inspection_boundary = None
        from .coaching import lesson
        self.active_assignment = lesson(self.result, index) if row else None
        self.render_inspection()
        display_bounds=self.display_word_bounds(index)
        if display_bounds:
            for selection in self.selections:selection.setRegion(display_bounds)
        if bounds:
            if seek:
                self.stop_segment()
                self.clip = None
                self.player.setPosition(round(bounds[0] * 1000))
                self.position_changed(round(bounds[0] * 1000))
        self.transcript.set_highlight(self.active_word, self.selected_word)
        self.word_track.focus=index
        self.word_track.update()
        self.focus_visible_word(index)
        if play and bounds:
            self.play_word_audio(index)

    def transcript_clicked(self, href):
        if href.startswith("word:"):
            self.select_word(int(href.split(":")[1]))
        elif href.startswith("boundary:"):
            self.show_boundary(int(href.split(":")[1]))
        elif href.startswith("reference-diff:"):
            self.follow_link(href)
        elif href.startswith("inspect:"):
            self.follow_link(href)
        elif href.startswith("stress:"):
            self.select_word(int(href.split(":")[1]))

    def lookup_selected(self):
        if self.result and self.selected_word is not None:
            self.render_dictionary(lookup(self.result["words"][self.selected_word]["text"]))
            self.show_dictionary()

    def expand_transcript(self):
        if self.result:
            self.browser_dialog(tr('完整转写'), "<p style='font-size:16pt;line-height:1.5'>" + " ".join(
                f'<a href="word:{i}">{esc(w["text"])}</a>' for i,w in enumerate(self.result["words"])) + "</p>")

    def render_dictionary(self, entry):
        self.dictionary_entry = entry
        self.search_word.setText(entry["query"])
        self.save_word_button.setEnabled(bool(entry["found"] or entry["ipa_us"]))
        query, word = entry["query"], entry["word"]
        if not entry["found"] and not entry["ipa_us"]:
            alternatives = " ".join(f'<a href="dict:{esc(s)}">{esc(s)}</a>' for s in entry["suggestions"])
            self.dictionary_view.setHtml(tr('<h2>{0}</h2><p>本地词库未收录，不生成猜测释义。</p><p>{1}</p><small>{2}</small>', esc(query), alternatives, esc(message(entry['source']))))
            return
        definition = esc(entry.get("definition", "")).replace("\n", "<br>")
        translation = esc(entry.get("translation", "")).replace("\n", "<br>")
        lemma = tr('<p>按词形定位到：<b>{0}</b></p>', esc(word)) if query != word else ""
        self.dictionary_view.setHtml(
            tr('<h2>{0}</h2>{1}<p><b>词典音标</b> /{2}/<br><small>ECDICT，主要采用英式音标。</small></p><p><b>美式参考</b> /{3}/<br><small>CMUdict 音素转写，可有多个变体。</small></p><p><b>音节重音</b> {4}<br><small>1 主重音 · 2 次重音 · 0 非重读；依次对应音节。</small></p><h3>中文释义</h3><p>{5}</p><h3>英文释义</h3><p>{6}</p><h3>词形</h3><p>{7}</p><p><small>p 过去式 · d 过去分词 · i 现在分词 · 3 第三人称 · s 复数 · r/t 比较/最高级 · 0 原形</small></p><p><small>{8}。变体不等于该句唯一正确读法。</small></p>', esc(query), lemma, esc(entry.get('phonetic') or tr('未收录')), esc(' / '.join(entry['ipa_us']) or tr('未收录')), esc(' / '.join(entry['stress_patterns']) or tr('未收录')), translation or tr('未收录'), definition or tr('未收录'), esc(entry.get('forms') or tr('未收录')), esc(message(entry['source']))))

    def search_dictionary(self):
        text = self.search_word.text().strip()
        if text:
            self.render_dictionary(lookup(text))
            self.show_dictionary()

    def save_word(self):
        if self.dictionary_entry:
            self.store.save_vocabulary(self.dictionary_entry["query"], self.result.get("transcript", "") if self.result else "")
            self.status.setText(tr('已收藏 {0}；在「更多 → 生词本」复习。', self.dictionary_entry['query']))

    def render_inspection(self):
        from .stress_marks import stress_html
        index = self.selected_word if (self.selected_words == (self.selected_word,self.selected_word)
                                      or self.inspection_issue and "word_index" in self.inspection_issue) else None
        self.stress_hint.setText(stress_html(self.result or {}, index))
        if index is not None and self.result:
            from .stress_marks import word_stress
            ref=word_stress(self.result,index)
            self.stress_hint.setToolTip(tr('词典重音：') + ref["summary"])
        else:
            if self.selected_words and self.result:
                first,last=self.selected_words
                self.stress_hint.setText(tr('已选 {0} 词 · 单击一个词可查看主／次重音', last - first + 1))
            self.stress_hint.setToolTip(tr('★ 主重音、◇ 次重音、· 非重读；有多个读法时全部列出。'))
        meaningful = bool(index is not None and self.result and not self.inspection_boundary and (
            any(p["word_index"]==index for p in self.result.get("coaching",{}).get("function_words",[]))
            or any(p["word_index"]==index and any("-" in q for q in p.get("patterns",[]))
                   for p in self.result.get("coaching",{}).get("words",[]))))
        self.focus_check.setVisible(meaningful)
        with QSignalBlocker(self.focus_check):
            self.focus_check.setChecked(bool(self.result and index in self.result.get("intentional_focus",[])))
        self.comparison_button.setVisible(bool(self.result and self.result.get("practice")))
        if self.inspection_issue:
            from .feedback import issue_cue
            cue=issue_cue(self.inspection_issue,self.result)
            self.issue_summary.setText(cue["tooltip"].replace("\n"," · "))
            self.issue_summary.setToolTip(tr('打开「选区依据与练法」查看测量细节。'))
        else:
            self.render_findings()
        self.refresh_comparison_graphs()
        self.update_controls()

    def show_selection_evidence(self):
        if not self.result or not self.selected_words:
            return
        from .coaching_view import inspection_html
        index = self.selected_word if self.selected_words[0] == self.selected_words[1] else (
            self.inspection_issue.get("word_index") if self.inspection_issue else None)
        self.browser_dialog(tr('选区依据与练法'), inspection_html(self.result,self.active_assignment,index,
            self.inspection_issue,self.inspection_boundary,detailed=True),
            review_index=index if not self.inspection_boundary else None)

    def listening_controls(self, layout, index):
        from .store import review_key
        record = self.result
        if self.is_busy() or not review_key(record, index):
            return
        choices = QComboBox()
        for value, name in [(None, tr('未标注 / 撤销')), ('heard', tr('听到了差异')),
                            ('not_heard', tr('未听出差异')), ('unsure', tr('无法判断'))]:
            choices.addItem(name, value)
        choices.setCurrentIndex(max(0, choices.findData(self.store.listening_answer(record, index))))
        note = label(tr('只记录这个词的回听感受，不是发音判定。仅存本机，不随报告导出。'), "muted")
        def save():
            saved = self.store.set_listening_answer(record, index, choices.currentData())
            note.setText(tr('已更新本机回听记录。') if saved else tr('录音或证据已更改，请重新选择。'))
        row = QHBoxLayout()
        row.addWidget(label(tr('回听这个词时，是否听到了模型所示的差异？')))
        row.addWidget(choices)
        row.addWidget(button(tr('听后确认'), save))
        layout.addLayout(row)
        layout.addWidget(note)

    def set_intentional_focus(self, enabled):
        if not self.result or self.selected_word is None or self.is_busy():
            return
        focus = set(self.result.get("intentional_focus", []))
        if enabled:
            focus.add(self.selected_word)
        else:
            focus.discard(self.selected_word)
        self.result["intentional_focus"] = sorted(focus)
        from .coaching import add_coaching
        self.result = add_coaching(self.result)
        self.store.save(self.result)
        from .coaching import lesson
        self.inspection_issue = None
        self.active_assignment = lesson(self.result, self.selected_word)
        self.refresh_transcript()
        self.transcript.set_highlight(self.active_word, self.selected_word)
        self.render_findings()
        self.render_inspection()

    def start_practice(self):
        if self.is_busy() or not self.result or not self.active_assignment:
            self.status.setText(tr('先选一个有可靠时间的词或短语，再录同一短语。'))
            return
        self.run_practice(self.active_assignment)

    def run_practice(self, assignment):
        if self.is_busy():
            return
        from .practice import PracticeDialog
        self.stop_segment()
        self.player.pause()
        dialog = PracticeDialog(assignment, self)
        if dialog.exec() == QDialog.Accepted and dialog.source:
            self.start_job({"action": "practice", "source": dialog.source,
                            "assignment": assignment, "cpu": self.cpu.isChecked()})

    def show_practice(self):
        if not self.result or not self.result.get("practice"):
            self.status.setText(tr('选择一个词并点击「录这一段」，分析后可查看前后对比。'))
            return
        from .coaching_view import practice_html
        self.stop_segment()
        self.player.pause()
        self.browser_dialog(tr('复录结果'), practice_html(self.result))

    def refresh_light_heavy(self):
        if self.result and not self.is_busy():
            self.start_job({"action": "enhance", "id": self.result["id"], "cpu": self.cpu.isChecked(), "refresh_coaching": True})

    def render_findings(self):
        if self.result:
            from .learning import eligible_issues
            count=len(eligible_issues(self.result))
            self.issue_summary.setText(tr('{0} 处待回听 · 红=长停/断组 · 橙=弱读 · 紫=词重音 · ↔示范差异', count))
            notes=[]
            if self.result.get("text_comparison",{}).get("matched") is False:
                notes.append(tr('辅助文本与转写不匹配；先核对文字'))
            if self.result.get("quality",{}).get("clipping_ratio",0)>.001:
                notes.append(tr('录音存在削波，请降低输入增益重录'))
            self.issue_summary.setToolTip("；".join(notes) or tr('点彩色标签定位，双击单词回听。'))
            if notes:
                self.issue_summary.setText("⚠ "+"；".join(notes))
        else:
            self.issue_summary.setText(tr('红=长停/断组 · 橙=弱读 · 紫=词重音'))

    def position_changed(self, position):
        if self._loading_result or self.segment_active:
            return
        self.display_position(position)

    def display_position(self, position):
        seconds = position / 1000
        for cursor in self.graph_cursors:
            cursor.setVisible(self.plot_context.get("mode")!="reference")
            cursor.setPos(seconds)
        total = self.result["audio"]["duration"] if self.result else 0
        if self.plot_context.get("mode")=="reference" and not self.segment_active and self.result:
            ref=self.result.get("speech_reference",{})
            bounds=self.display_word_bounds(self.selected_word) if self.selected_word is not None else None
            self.clock.setText(tr('示范 {0} / {1}s', f'{(bounds[0] if bounds else 0):05.2f}', f'{ref.get('audio', {}).get('duration', 0):05.2f}'))
        else:
            self.clock.setText(tr('原音 {0} / {1}s', f'{seconds:05.2f}', f'{total:05.2f}'))
        index = self.word_at(seconds)
        if index != self.active_word:
            self.active_word = index
            self.transcript.set_highlight(index, self.selected_word)
            self.word_track.active=index
            self.word_track.update()
        self.update_readout(seconds)

    def update_readout(self, seconds):
        if not self.result:
            return
        tracks = self.result.get("acoustics", {})
        def nearest(values, key):
            if not values:
                return None
            i = bisect.bisect_left([v["t"] for v in values], seconds)
            candidates = values[max(0, i - 1):min(len(values), i + 1)]
            p = min(candidates, key=lambda v: abs(v["t"] - seconds))
            return p.get(key) if abs(p["t"] - seconds) <= .04 else None
        hz, db = nearest(tracks.get("pitch", []), "hz"), nearest(tracks.get("energy", []), "dbfs")
        text = f"{hz:.0f} Hz" if hz is not None else "F0 —"
        amplitude_hi = nearest(tracks.get("waveform", []), "hi")
        amplitude_lo = nearest(tracks.get("waveform", []), "lo")
        amplitude = max(abs(amplitude_lo), abs(amplitude_hi)) if amplitude_hi is not None and amplitude_lo is not None else None
        self.clock.setToolTip(text + (f" · {db:.1f} dBFS" if db is not None else tr(' · 能量 —'))
                             + (tr(' · 幅度 {0}', f'{amplitude:.2f}') if amplitude is not None else ""))

    def word_at(self, seconds):
        if self.result:
            for index in range(len(self.result["words"])):
                bounds = self.word_bounds(index)
                if bounds and bounds[0] <= seconds < bounds[1]:
                    return index
        return None

    def graph_clicked(self, graph, event):
        if not self.result or event.button() != Qt.LeftButton:
            return
        if not graph.plotItem.vb.sceneBoundingRect().contains(event.scenePos()):
            return
        point = graph.plotItem.vb.mapSceneToView(event.scenePos())
        if graph is self.reference_spectrum or self.plot_context.get("mode")=="reference":
            from .audio_compare import mapped_time
            time=point.x() if self.plot_context.get("mode")=="reference" else mapped_time(point.x(),self.plot_context.get("segments",[]),inverse=True)
            if time is None:return
            rows=self.result["speech_reference"].get("word_timing",[])
            reference_index=next((i for i,r in enumerate(rows) if r.get("start") is not None and r.get("end") is not None
                                  and r["start"]<=time<r["end"]),None)
            user_index=next((i for i,j in self.reference_comparison.get("mapping",{}).items() if j==reference_index),None)
            if user_index is not None:
                self.select_word(user_index)
            else:
                self.status.setText(tr('这个示范位置没有可靠对应词，可试听示范核查。'))
            return
        if point.x()>self.result["audio"]["duration"]:
            self.status.setText(tr('此位置已超出你的录音，仅示范仍有声音。'))
            return
        seconds = max(0, min(point.x(), self.result["audio"]["duration"]))
        index = self.word_at(seconds)
        if index is not None:
            self.select_word(index, seek=False)
        self.stop_segment()
        self.clip = None
        self.player.setPosition(round(seconds * 1000))
        self.position_changed(round(seconds * 1000))
        if graph is self.spectrum:
            spec = self.result.get("acoustics", {}).get("spectrogram", {})
            if spec.get("db"):
                t = min(range(len(spec["times"])), key=lambda i: abs(spec["times"][i] - seconds))
                f = min(range(len(spec["frequencies"])), key=lambda i: abs(spec["frequencies"][i] - point.y()))
                self.status.setText(tr('频谱取点：{0} 秒 · {1} Hz · {2} dB（相对本段谱峰值）；这不是基频或发音分数。', f'{seconds:.2f}', f'{spec['frequencies'][f]:.0f}', f'{spec['db'][t][f]:.1f}'))

    def wave_clicked(self, event):
        self.graph_clicked(self.wave, event)

    def follow_link(self, url):
        raw = url.toString() if isinstance(url, QUrl) else str(url)
        if raw.startswith("record:"):
            if not self.is_busy():
                record = self.store.get(raw.split(":", 1)[1])
                if record:
                    self.render_result(record)
                    self.refresh_history()
                else:
                    self.status.setText(tr('这条记录已不存在。'))
        elif raw.startswith(("review:", "inspect:", "drill:")):
            if not self.result or self.is_busy():
                return
            issue_index = int(raw.split(":")[1])
            if not 0 <= issue_index < len(self.result.get("issues", [])):
                return
            self.inspect_issue(issue_index, play=raw.startswith("review:"))
            if raw.startswith("drill:") and self.active_assignment:
                self.start_practice()
        elif raw == "listen:all":
            self.play_all()
        elif raw.startswith("coach:"):
            self.select_word(int(raw.split(":")[1]))
        elif raw.startswith("practice-audio:"):
            self.compare_practice_audio()
        elif raw.startswith("word:"):
            self.select_word(int(raw.split(":")[1]), play=True)
        elif raw.startswith("dict:"):
            self.render_dictionary(lookup(raw.split(":", 1)[1]))
            self.show_dictionary()
        elif raw.startswith("boundary:"):
            self.show_boundary(int(raw.split(":")[1]))
        elif raw.startswith("reference-diff:"):
            index = int(raw.split(":")[1])
            self.select_word(index)
            notes = self.reference_comparison.get("annotations", {}).get(str(index), [])
            if notes:
                self.inspection_issue = {"category": notes[0]["type"], "word_index": index,
                                         "title": tr('与示范的声音差异'), "detail": notes[0]["label"],
                                         "exercise": tr('先 A/B 回听，再判断是否为强调、句末延长或自然换气。'),
                                         "confidence": tr('工程筛选线索，非发音判错')}
                reference_issue = self.inspection_issue
                bounds = self.word_bounds(index)
                if bounds:
                    from .learning import focus_assignment
                    reference_issue.update(start=bounds[0], end=bounds[1])
                    self.active_assignment = focus_assignment(self.result, reference_issue)
                if notes[0]["type"] == "reference_pause":
                    self.inspection_boundary = next((b for b in self.result.get("phrasing", {}).get("boundaries", [])
                                                      if b["after_word"] == index), None)
                    if self.inspection_boundary:
                        from .learning import range_assignment
                        b = self.inspection_boundary
                        self.select_word_range(b["after_word"], b["before_word"])
                        self.inspection_boundary = b
                        self.active_assignment = range_assignment(self.result, b["after_word"], b["before_word"])
                        self.inspection_issue = reference_issue
                self.render_inspection()
        elif raw.startswith("seek:"):
            start, end = map(float, raw.split(":")[1:3])
            index = self.word_at((start + end) / 2)
            if index is not None:
                self.select_word(index)
            self.set_view(start - 1)
            self.play_clip(start, end)
        elif raw.startswith(("https:", "http:")):
            QDesktopServices.openUrl(QUrl(raw))

    def inspect_issue(self, issue_index, play=False):
        from .learning import focus_assignment
        issue = self.result["issues"][issue_index]
        try:
            assignment = focus_assignment(self.result, issue)
            self.select_word_range(assignment["first"], assignment["last"])
            self.selected_word = assignment["target_index"]
        except ValueError:
            assignment = None
            self.selected_word = None
            self.selected_words = None
        self.inspection_issue = issue
        self.inspection_boundary = None
        if issue.get("boundary_id") is not None:
            self.inspection_boundary = next((b for b in self.result.get("phrasing", {}).get("boundaries", [])
                                             if b["id"] == issue["boundary_id"]), None)
        self.active_assignment = assignment
        self.render_inspection()
        if play:
            self.play_clip(issue["start"], issue["end"])

    def compare_practice_audio(self):
        if not self.result or not self.result.get("practice"):
            return
        p = self.result["practice"]
        parent = self.store.get(p["parent_id"])
        if parent is None:
            self.status.setText(tr('原练习记录已删除，只能回听当前复录。'))
            return
        assignment = p["assignment"]
        first, last = assignment["first"], assignment["last"]
        rows = parent.get("word_timing", [])
        if last >= len(rows) or rows[first]["start"] is None or rows[last]["end"] is None:
            self.status.setText(tr('原练习片段没有可靠时间范围，无法自动截取 A/B。'))
            return
        from .clips import extract_clip
        from .coaching_view import practice_html
        try:
            original, _, _ = extract_clip(parent["audio"]["playback_path"], rows[first]["start"], rows[last]["end"])
        except (OSError, ValueError) as error:
            self.status.setText(tr('原录音不可用：{0}', error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('原录音 / 复录 · 同一短语回听'))
        dialog.resize(650, 480)
        layout = QVBoxLayout(dialog)
        panel = PagedText()
        panel.setHtml(practice_html(self.result).replace(tr('<a href="practice-audio:compare">原录音 / 复录 A-B 回听</a>'), ""))
        layout.addWidget(panel, 1)
        player = QMediaPlayer(dialog)
        audio = QAudioOutput(dialog)
        player.setAudioOutput(audio)
        self.stop_segment()
        self.player.pause()
        def play(path):
            player.setSource(QUrl.fromLocalFile(str(path)))
            player.play()
        row = QHBoxLayout()
        row.addWidget(button(tr('A · 原录音'), lambda: play(original)))
        row.addWidget(button(tr('B · 本次复录'), lambda: play(self.result["audio"]["playback_path"])))
        row.addWidget(button(tr('停止'), player.stop))
        layout.addLayout(row)
        layout.addWidget(button(tr('关闭'), dialog.accept))
        dialog.exec()
        player.stop()

    def replay_word(self):
        if self.selected_word is not None:
            self.play_word_audio(self.selected_word)

    def play_word_audio(self,index):
        if self.result:
            from .clips import listening_bounds
            try:
                self.play_clip(*listening_bounds(self.result,index,index,self.tail_protection.isChecked()))
            except ValueError as error:
                self.status.setText(message(str(error)))

    def replay_context(self):
        if self.selected_words:
            first, last = (self.word_bounds(i) for i in self.selected_words)
            if first and last:
                self.play_clip(max(0, first[0] - 1.5), min(self.result["audio"]["duration"], last[1] + 1.5))

    def select_word_range(self, first, last):
        if not self.result or not 0 <= first <= last < len(self.result.get("words", [])):
            return
        self.selected_words = (first, last)
        self.selected_word = first
        self.transcript.selected_range = (first, last)
        a, b = self.display_word_bounds(first), self.display_word_bounds(last)
        if a and b:
            for selection in self.selections:
                selection.setRegion((a[0], b[1]))
            owner=tr('示范原始') if self.plot_context.get("mode")=="reference" else tr('原音')
            self.status.setText(tr('已选 {0} 个词 · {1} {2}–{3}s；A / B 分别回听。', last - first + 1, owner, f'{a[0]:.3f}', f'{b[1]:.3f}'))
        else:
            self.status.setText(tr('选区端点没有可靠时间戳，请先重新对齐或选择有时间的词。'))
        self.transcript.set_highlight(self.active_word, self.selected_word, follow=False)
        self.word_track.focus=first
        self.word_track.update()
        from .learning import range_assignment
        self.inspection_issue = self.inspection_boundary = None
        try:
            if first == last:
                from .coaching import lesson
                self.active_assignment = lesson(self.result, first) if self.row_for(first) else None
            else:
                self.active_assignment = range_assignment(self.result, first, last)
        except ValueError:
            self.active_assignment = None
        self.render_inspection()

    def play_selected(self):
        if self.selected_words is None:
            self.status.setText(tr('先拖选正文，或点击一个词。双击单词可直接回听。'))
            return
        first, last = self.selected_words
        a, b = self.word_bounds(first), self.word_bounds(last)
        if a and b:
            from .clips import listening_bounds
            try:
                self.play_clip(*listening_bounds(self.result,first,last,self.tail_protection.isChecked()))
            except ValueError as error:
                self.status.setText(message(str(error)))
        else:
            self.status.setText(tr('所选文字没有可靠时间戳，无法准确切取。'))

    def stop_segment(self):
        if self.segment_player is not None:
            self.segment_player.stop()
        self.segment_active = False
        self.reference_playing = False
        for cursor in self.reference_cursors:
            cursor.hide()
        self.update_transport()

    def play_clip(self, start, end):
        if not self.result or self.segment_player is None:
            return
        from .clips import extract_clip
        self.player.pause()
        self.stop_segment()
        try:
            path, start, end = extract_clip(self.result["audio"]["playback_path"], start, end)
        except (OSError, ValueError, EOFError) as error:
            self.status.setText(tr('无法截取选区：{0}', error))
            return
        self.segment_offset, self.segment_end = start, end
        self.clip = (start, end)
        self.segment_active = True
        self.segment_player.setSource(QUrl.fromLocalFile(str(path)))
        self.segment_player.setPlaybackRate(self.rate.currentData())
        self.segment_player.play()
        self.display_position(round(start * 1000))
        self.status.setText(tr('播放原音片段 {0}–{1}s · 试听边缘不修改测量词界。', f'{start:.3f}', f'{end:.3f}'))

    def segment_position(self, position):
        if self.segment_active:
            self.display_position(round(self.segment_offset * 1000) + position)
        elif self.reference_playing and self.reference_segment_start is not None:
            seconds=self.reference_segment_start+position/1000
            time=self.reference_display_time(seconds)
            if self.result:
                total=self.result.get("speech_reference",{}).get("audio",{}).get("duration",0)
                self.clock.setText(tr('示范 {0} / {1}s', f'{seconds:05.2f}', f'{total:05.2f}'))
            for cursor in self.reference_cursors:
                cursor.setVisible(time is not None)
                if time is not None:cursor.setPos(time)
        elif self.reference_playing and self.result:
            total = self.result.get("speech_reference", {}).get("cross_check", {}).get("audio", {}).get("duration", 0)
            self.clock.setText(tr('辅助示范 {0} / {1}s', f'{position/1000:05.2f}', f'{total:05.2f}'))

    def segment_status(self, status):
        if status == QMediaPlayer.EndOfMedia and self.reference_playing and self.loop.isChecked():
            self.segment_player.setPosition(0)
            self.segment_player.play()
        if status == QMediaPlayer.EndOfMedia and self.segment_active:
            if self.loop.isChecked():
                self.segment_player.setPosition(0)
                self.segment_player.play()
            else:
                self.display_position(round(self.segment_end * 1000))

    def toggle_play(self):
        if self.segment_active or self.reference_playing:
            if self.segment_player.playbackState() == QMediaPlayer.PlayingState:
                self.segment_player.pause()
            else:
                if self.segment_player.mediaStatus() == QMediaPlayer.EndOfMedia:
                    self.segment_player.setPosition(0)
                self.segment_player.play()
        elif self.plot_context.get("mode")=="reference":
            self.play_reference_selection(whole=True)
        else:
            super().toggle_play()

    def play_all(self):
        self.stop_segment()
        if self.plot_context.get("mode")=="reference":
            self.play_reference_selection(whole=True)
        else:
            super().play_all()

    def start_analysis(self):
        self.stop_segment()
        super().start_analysis()

    def start_job(self, request):
        if not self.is_busy():
            self.stop_segment()
            self.player.pause()
            self._reference_target = ((request["id"], self.selected_words,self.window_seconds,self.view_start)
                                      if request["action"] in ("speech_reference","enhance") else None)
        super().start_job(request)

    def adjust_selection(self):
        if not self.result or self.selected_words is None:
            self.status.setText(tr('先选择正文中的词或词组。'))
            return
        a, b = (self.word_bounds(i) for i in self.selected_words)
        if not a or not b:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('微调回听选区'))
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(tr('先按原音微调起止。只影响本次回听，不改写模型时间或训练结论。'), "muted"))
        start, end = QDoubleSpinBox(), QDoubleSpinBox()
        for box in (start, end):
            box.setRange(0, self.result["audio"]["duration"])
            box.setDecimals(3)
            box.setSingleStep(.02)
            box.setSuffix(tr(' 秒'))
        start.setValue(a[0])
        end.setValue(b[1])
        layout.addWidget(label(tr('开始')))
        layout.addWidget(start)
        layout.addWidget(label(tr('结束')))
        layout.addWidget(end)
        def preview():
            if end.value() <= start.value():
                return
            for selection in self.selections:
                selection.setRegion((start.value(), end.value()))
            self.play_clip(start.value(), end.value())
        layout.addWidget(button(tr('试听选区'), preview, True))
        layout.addWidget(button(tr('关闭'), dialog.accept))
        dialog.exec()

    def show_boundary(self, boundary_id):
        boundaries = self.result.get("phrasing", {}).get("boundaries", []) if self.result else []
        if not 0 <= boundary_id < len(boundaries):
            return
        b = boundaries[boundary_id]
        related = next((i for i, issue in enumerate(self.result["issues"]) if issue.get("boundary_id") == boundary_id), None)
        if related is not None:
            self.inspect_issue(related)
        else:
            self.select_word_range(b["after_word"], b["before_word"])
            self.inspection_boundary = b
            if self.active_assignment:
                self.active_assignment.update(goal=tr('确认停顿是否符合语义与换气需要'),
                    steps=[tr('回听停顿两侧，判断是否需要换气或表达语义边界。'),
                           tr('如果停在紧密词组内部，先慢读连成一个意群；合理的句间停顿可保留。'),
                           tr('复录同一短语做 A/B 回听，不为减少停顿而吞掉词尾。')])
            self.render_inspection()
    
    def closeEvent(self, event):
        self.stop_segment()
        self.dictionary_dialog.close()
        super().closeEvent(event)

    def refresh_transcript(self):
        from .reference_audio import display_annotations
        if self.result:
            from .stress_marks import stress_map
            annotations=display_annotations(self.result, self.reference_comparison)
            self.transcript.set_words(self.result.get("words", []), annotations, stress_map(self.result))
            self.update_word_track()

    def import_speech_reference(self):
        if self.is_busy() or not self.result or not self.result.get("words"):
            self.status.setText(tr('先分析你的录音，再添加同文本示范。'))
            return
        path, _ = QFileDialog.getOpenFileName(self, tr('选择同文本示范（来源由你确认，不自动认定标准）'), "", tr('音频 (*.wav *.mp3)'))
        if path:
            self.stop_segment()
            self.player.pause()
            self.start_job({"action": "speech_reference", "id": self.result["id"], "source": path,
                            "cpu": self.cpu.isChecked()})

    def generate_speech_reference(self):
        if self.is_busy() or not self.result or not self.result.get("words"):
            self.status.setText(tr('请先分析录音并核对转写。'))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('生成合成示范'))
        dialog.resize(680, 400)
        layout = QVBoxLayout(dialog)
        from .neural_voice import VOICE_GROUPS, ready
        layout.addWidget(label(tr('离线神经示范使用整句语境与标点生成；请先核对转写。合成语音仍需听评，不是唯一标准。')))
        group, voice_selector = QComboBox(), QComboBox()
        for key, name in zip(VOICE_GROUPS, (tr('美式 · 女声'), tr('美式 · 男声'), tr('英式 · 女声'), tr('英式 · 男声'))):
            group.addItem(name, key)
        def fill_voices():
            prefix = group.currentData()
            voice_selector.clear()
            for name in VOICE_GROUPS[prefix].split():
                voice_selector.addItem(name.title(), prefix + "_" + name)
        group.currentIndexChanged.connect(fill_voices)
        fill_voices()
        selectors = QHBoxLayout()
        selectors.addWidget(group)
        selectors.addWidget(voice_selector)
        layout.addLayout(selectors)
        cross_check = QCheckBox(tr('另生成另一口音辅助核对（耗时更长）'))
        layout.addWidget(cross_check)
        layout.addWidget(label(tr('开启后仅标记两条示范都支持的时长与停顿差异。图表和分段试听仍使用主示范。'), "muted"))
        voice_ready = ready()
        if not voice_ready:
            layout.addWidget(label(tr('首次生成需准备约 354 MB 本地模型；准备完成后再生成。'), "muted"))
            layout.addWidget(button(tr('准备模型…'), lambda: dialog.done(2)))
        text = PagedText()
        text.setHtml("<p>" + esc(" ".join(w["text"] for w in self.result["words"])) + "</p>")
        layout.addWidget(text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr('生成并对齐'))
        buttons.button(QDialogButtonBox.Ok).setEnabled(voice_ready)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        outcome = dialog.exec()
        if outcome == 2:
            self.prepare_neural_voice()
            return
        if outcome == QDialog.Accepted:
            selection=voice_selector.currentData()
            if not ready():
                self.status.setText(tr('请先准备神经语音模型。'))
                return
            self.stop_segment()
            self.player.pause()
            self.start_job({"action": "speech_reference", "id": self.result["id"], "synthetic": True,
                            "voice_engine":"neural",
                            "voice":selection,
                            "cross_check":cross_check.isChecked(),
                            "cpu": self.cpu.isChecked()})

    def prepare_neural_voice(self):
        if not self.is_busy():
            self.start_job({"action":"prepare_voice"})

    def remove_speech_reference(self):
        if self.result and not self.is_busy() and self.result.get("speech_reference"):
            selection = self.selected_words
            self.result.pop("speech_reference")
            self.store.save(self.result)
            self.render_result(self.result)
            if selection:
                self.select_word_range(*selection)
            self.status.setText(tr('示范关联已移除，原录音保持不变。'))

    def play_reference_selection(self, whole=False, secondary=False):
        reference = self.result.get("speech_reference") if self.result else None
        if secondary and reference:
            reference = reference.get("cross_check")
            whole = True
        if not reference:
            return
        if self.selected_words is None:
            whole=True
        from .reference_audio import mapped_range
        bounds = (0, reference["audio"]["duration"]) if whole else (
            mapped_range(self.result, reference, self.reference_comparison, *self.selected_words) if self.selected_words else None)
        if not bounds:
            self.status.setText(tr('选区没有完整可靠的同文本对齐，无法精确回听示范。'))
            return
        if not whole and self.tail_protection.isChecked():
            from .clips import listening_bounds
            mapping=self.reference_comparison["mapping"]
            bounds=listening_bounds(reference,mapping[self.selected_words[0]],mapping[self.selected_words[1]],True)
        from .clips import extract_clip
        try:
            path, start, end = extract_clip(reference["audio"]["playback_path"], *bounds)
        except (OSError, ValueError) as error:
            self.status.setText(tr('示范音频不可用：') + str(error))
            return
        self.player.pause()
        self.stop_segment()
        # Reference has its own time axis; never move the user's word cursor.
        self.segment_player.setSource(QUrl.fromLocalFile(str(path)))
        self.segment_player.setPlaybackRate(self.rate.currentData())
        self.reference_segment_start=None if secondary else start
        self.reference_playing = True
        self.segment_player.play()
        self.status.setText(tr('正在试听示范 {0}–{1}s；正文保持你的录音位置。', f'{start:.2f}', f'{end:.2f}'))

    def enhance_record(self):
        if self.result and not self.is_busy():
            self.stop_segment()
            self.start_job({"action": "enhance", "id": self.result["id"], "cpu": self.cpu.isChecked()})

    def realign_record(self):
        if self.result and not self.is_busy():
            self.stop_segment()
            self.start_job({"action": "enhance", "id": self.result["id"], "cpu": self.cpu.isChecked(), "realign": True})

    def edit_reference(self):
        self.edit_text_dialog(tr('下一次录音的辅助文本（可选）'), self.reference,
                              tr('填写这段录音对应的英文，辅助核对识别与分组；不是回答内容评审。留空也可分析音频。'))
        self.update_reference_input()

    def edit_current_reference(self):
        if not self.result or self.is_busy():
            return
        editor = QPlainTextEdit(self)
        editor.hide()
        editor.setPlainText(self.result.get("reference", ""))
        if self.edit_text_dialog(tr('修正当前录音的辅助文本'), editor,
                                 tr('保存后重算文字相关指标；保留原始识别，撤回旧音素与复录比较证据。')):
            self.start_job({"action": "revise", "id": self.result["id"],
                            "transcript": self.result["transcript"], "reference": editor.toPlainText()})
        editor.deleteLater()

    def edit_transcript(self):
        if self.result and not self.is_busy():
            if self.edit_text_dialog(tr('修正转写'), self.edit_text, tr('保留原始识别；改动词不虚构时间戳，旧音素证据撤回。')):
                self.save_revision()

    def edit_text_dialog(self, title, target, note):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(760, 470)
        dialog.setMinimumSize(760, 470)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(note, "muted"))
        text = target.toPlainText()
        pages = text_pages(text, 240, 7)
        current = [0]
        editor = QPlainTextEdit()
        editor.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor.setPlainText(pages[0])
        layout.addWidget(editor, 1)
        row = QHBoxLayout()
        counter = label("1 / " + str(len(pages)))
        def turn(delta):
            pages[current[0]] = editor.toPlainText()
            destination = current[0] + delta
            if destination == len(pages):
                pages.append("")
            current[0] = max(0, min(len(pages) - 1, destination))
            editor.setPlainText(pages[current[0]])
            counter.setText(f"{current[0] + 1} / {len(pages)}")
        row.addWidget(button(tr('上一页'), lambda: turn(-1)))
        row.addWidget(counter, 1)
        row.addWidget(button(tr('下一页 / 新页'), lambda: turn(1)))
        layout.addLayout(row)
        warning = label(tr('长文分为可编辑页，保存时完整连接。'), "muted")
        layout.addWidget(warning)
        def split_overflow():
            content = editor.toPlainText()
            split = text_pages(content, 240, 7)
            if len(split) > 1:
                pages[current[0]] = split[0]
                pages[current[0] + 1:current[0] + 1] = split[1:]
                with QSignalBlocker(editor):
                    editor.setPlainText(split[0])
                counter.setText(f"{current[0] + 1} / {len(pages)}")
                warning.setText(tr('较长内容已移至下一页，可继续翻页编辑。'))
        editor.textChanged.connect(split_overflow)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.Accepted:
            pages[current[0]] = editor.toPlainText()
            target.setPlainText("".join(pages))
            return True
        return False

    def browser_dialog(self, title, html, *, review_index=None):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(950, 680)
        layout = QVBoxLayout(dialog)
        browser = PagedText()
        def follow(href):
            if href.startswith("record:"):
                dialog.accept()
            self.follow_link(href)
        browser.anchorClicked.connect(follow)
        layout.addWidget(browser)
        browser.setHtml(html)
        if review_index is not None:
            self.listening_controls(layout, review_index)
        layout.addWidget(button(tr('关闭'), dialog.accept))
        dialog.exec()

    def show_report(self):
        if self.result:
            self.browser_dialog(tr('完整诊断 · 分页阅读'), report_html(self.result, interactive=True))

    def compare_history(self):
        if not self.result:
            return
        peers = self.store.peers(self.result)
        if not peers:
            self.status.setText(tr('需要至少两次填写相同原文的练习；原文可在分析前填写。'))
            return
        from .prosody import compare_word_timing
        previous = peers[0]
        html = tr('<h2>与上次同原文练习比较</h2><p>上次：{0}</p>', esc(previous['created']))
        html += tr('<p>更短不自动代表更好。保持清晰、重音与自然连读后再解释时长变化；边界误差也可能导致差异。</p>')
        rows = compare_word_timing(self.result, previous)
        if not rows:
            html += tr('<p>记录缺少逐词节奏数据；先为两条记录完成「补充节奏分析」。</p>')
        else:
            html += tr('<table><tr><th>词</th><th>本次 ms</th><th>上次 ms</th><th>变化 ms</th><th>质量</th></tr>')
            for row in rows:
                html += f'<tr><td><a href="word:{row["index"]}">{esc(row["word"])}</a></td>' + "".join(
                    f"<td>{esc(row[k])}</td>" for k in ("current_ms", "previous_ms", "change_ms", "quality")) + "</tr>"
            html += "</table>"
        self.browser_dialog(tr('逐词练习对比'), html)

    def show_vocabulary(self):
        words = self.store.vocabulary()
        html = tr('<h2>生词本</h2><p>点击词条可查词；例句为收藏时的录音上下文。</p>')
        for word, context, created in words:
            html += f'<h3><a href="dict:{esc(word)}">{esc(word)}</a></h3><p>{esc(context)}</p><small>{esc(created)}</small>'
        self.browser_dialog(tr('生词本'), html + (tr('<p>选词后点击「收藏词」开始积累。</p>') if not words else ""))

    def show_methods(self):
        from .methods import methods_html
        self.browser_dialog(tr('分析方法与适用边界'), methods_html())

    def delete_history(self):
        if not self.result or self.is_busy():
            return
        if QMessageBox.question(self, tr('删除练习'), tr('删除当前记录和程序音频副本？原始文件保留。')) != QMessageBox.Yes:
            return
        self.stop_segment()
        self.player.stop()
        self.player.setSource(QUrl())
        self.store.delete(self.result["id"])
        self.result = None
        self.refresh_history()
        if self.store.list():
            self.open_record(0)
        else:
            for graph in self.graphs:
                graph.clear()
            self.graph_cursors, self.selections = [], []
            self.cursor = None
            self.selected_word = self.active_word = None
            self.transcript.set_words([],{}, {})
            self.active_assignment = None
            self.inspection_issue = self.inspection_boundary = None
            self.dictionary_view.setHtml(tr('<p>输入英文即可查询。</p>'))
            self.dictionary_entry = None
            self.save_word_button.setEnabled(False)
            self.record_name.setText(tr('录音证据'))
            self.selected_words = None
            self.plot_context={}
            self._plot_key=None
            self.reference_comparison={}
            self.render_findings()
            self.render_inspection()
            self.word_track.set_data([],{})
            self.update_controls()
        self.status.setText(tr('记录已删除，原始文件保留。'))


def run(language_override=None):
    from .i18n import load_language
    load_language(language_override)
    app = QApplication(sys.argv)
    app.setApplicationName("PTECoach")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    initialize_fonts(app)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
