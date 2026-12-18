"""Permission decisions without opening a real microphone."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def assignment():
    return {"kind": "answer", "word": "example", "goal": "test",
            "text": "A public example.", "steps": []}


def test_permission_denial_does_not_start_capture(monkeypatch):
    import ptecoach.practice as practice
    app = QApplication.instance() or QApplication([])
    class Permissions:
        def checkPermission(self, permission):
            return Qt.PermissionStatus.Denied
    class Core:
        @staticmethod
        def instance():
            return Permissions()
    monkeypatch.setattr(practice, "QCoreApplication", Core)
    dialog = practice.PracticeDialog(assignment())
    dialog.start_capture()
    assert dialog.audio_source is None
    assert "权限被拒绝" in dialog.status.text()
    dialog.close()


def test_permission_request_uses_context_and_never_records_before_grant(monkeypatch):
    import ptecoach.practice as practice
    app = QApplication.instance() or QApplication([])
    calls = []
    class Permissions:
        def checkPermission(self, permission):
            return Qt.PermissionStatus.Undetermined
        def requestPermission(self, permission, context, callback):
            calls.append((context, callback))
    class Core:
        @staticmethod
        def instance():
            return Permissions()
    monkeypatch.setattr(practice, "QCoreApplication", Core)
    dialog = practice.PracticeDialog(assignment())
    dialog.start_capture()
    assert calls[0][0] is dialog
    assert dialog.audio_source is None
    dialog.close()


def test_mac_missing_usage_declaration_is_not_reported_as_user_denial(monkeypatch):
    import ptecoach.practice as practice
    import ptecoach.macos_app as host
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(practice.sys, "platform", "darwin")
    monkeypatch.setattr(host, "microphone_usage_declared", lambda: False)
    dialog = practice.PracticeDialog(assignment())
    dialog.start_capture()
    assert "mac-app --open" in dialog.status.text()
    assert "被拒绝" not in dialog.status.text()
    assert dialog.audio_source is None
    dialog.close()


def test_permission_request_deduplicates_and_ignores_late_callback(monkeypatch):
    import ptecoach.practice as practice
    app = QApplication.instance() or QApplication([])
    calls = []
    class Permissions:
        def checkPermission(self, permission):
            return Qt.PermissionStatus.Undetermined
        def requestPermission(self, permission, context, callback):
            calls.append(callback)
    class Core:
        @staticmethod
        def instance():
            return Permissions()
    monkeypatch.setattr(practice, "QCoreApplication", Core)
    dialog = practice.PracticeDialog(assignment())
    dialog.start_capture()
    dialog.start_capture()
    assert len(calls) == 1
    dialog.reject()
    class Granted:
        def status(self):
            return Qt.PermissionStatus.Granted
    calls[0](Granted())
    assert dialog.audio_source is None


def test_language_switch_preserves_record_selection_zoom_and_draft(monkeypatch, tmp_path):
    import copy
    import json
    from pathlib import Path
    from ptecoach.i18n import using_language
    from ptecoach.ui import MainWindow
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path / "LanguageAcceptance"))
    with using_language("zh-CN"):
        window = MainWindow()
        window.auto_enhance = lambda _: None
        window.show()
        result = json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))
        before = copy.deepcopy(result)
        window.render_result(result)
        window.window_seconds = 5.
        window.set_view(0)
        window.select_word(3)
        window.source.setText("中文草稿.wav")
        window.reference.setPlainText("用户原文")
        window.rate.setCurrentIndex(0)
        window.spectrum_band.setCurrentIndex(1)
        app.processEvents()
        window.change_language("en")
        app.processEvents()
        assert window.tools_button.text() == "More"
        assert window.record_button.text() == "Record audio"
        assert window.source.text() == "中文草稿.wav"
        assert window.reference.toPlainText() == "用户原文"
        assert window.selected_words == (3, 3)
        assert window.window_seconds == 5.
        assert window.rate.currentIndex() == 0
        assert window.spectrum_band.currentIndex() == 1
        assert window.result == before
        window.change_language("zh-CN")
        app.processEvents()
        assert window.tools_button.text() == "更多"
        assert window.result == before
        window.close()


def test_grouped_reference_voices_and_optional_accent_check(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QComboBox,QCheckBox,QDialog
    from ptecoach import neural_voice
    from ptecoach.ui import MainWindow
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv('PTECOACH_HOME',str(tmp_path))
    monkeypatch.setattr(neural_voice,'ready',lambda:True)
    window=MainWindow()
    window.auto_enhance=lambda _:None
    result=json.loads((Path(__file__).parent/'fixtures/analysis.json').read_text('utf8'))
    window.render_result(result)
    jobs=[]
    monkeypatch.setattr(window,'start_job',jobs.append)
    def dialog(d):
        group, voices=d.findChildren(QComboBox)
        assert voices.currentData()=='af_heart'
        assert not d.findChild(QCheckBox).isChecked()
        group.setCurrentIndex(3)
        assert voices.currentData()=='bm_daniel'
        d.findChild(QCheckBox).setChecked(True)
        return QDialog.Accepted
    monkeypatch.setattr(QDialog,'exec',dialog)
    window.generate_speech_reference()
    assert jobs[0]['cross_check'] and jobs[0]['voice']=='bm_daniel'
    window.close()


def test_text_mismatch_shows_recovery_action_without_changing_original(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    from ptecoach.i18n import using_language
    from ptecoach.ui import MainWindow
    from ptecoach.evidence_view import phone_html
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv('PTECOACH_HOME', str(tmp_path))
    result = json.loads((Path(__file__).parent / 'fixtures/analysis.json').read_text('utf8'))
    result['text_comparison'] = {'matched': False, 'differences': []}
    original = result['original_transcript']
    for language, words in [('zh-CN', '文本工具'), ('en', 'Text tools')]:
        with using_language(language):
            window = MainWindow()
            window.auto_enhance = lambda _: None
            window.render_result(result)
            assert words in window.status.text() and words in phone_html(result)
            assert result['original_transcript'] == original
            window.close()


def test_listening_feedback_saved_locally_from_selection(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    from PySide6.QtWidgets import QComboBox, QDialog, QPushButton
    from ptecoach.i18n import using_language
    from ptecoach.ui import MainWindow
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv('PTECOACH_HOME', str(tmp_path))
    result = json.loads((Path(__file__).parent / 'fixtures/analysis.json').read_text('utf8'))
    result['recording_fingerprint'] = 'user-a'
    result['phonemes'] = [dict(word_index=3, word=result['words'][3]['text'], start=0, end=1,
        observed='s', expected=['θ'], reference_accent='en-us', phone_spans=[], supported_distance=1.,
        feature_distance=1., decoded=['s'], candidate=False,
        edits=[dict(operation='substitution', position=0, expected='θ', observed='s')])]
    with using_language('en'):
        window = MainWindow()
        window.auto_enhance = lambda _: None
        window.store.save(result)
        window.render_result(result)
        window.select_word(3)
        actions = []
        def dialog(d):
            choices = next(c for c in d.findChildren(QComboBox) if c.findData('heard') >= 0)
            actions.append(choices.currentData())
            choices.setCurrentIndex(choices.findData('heard'))
            next(b for b in d.findChildren(QPushButton) if b.text() == 'Save listening feedback').click()
            return QDialog.Accepted
        monkeypatch.setattr(QDialog, 'exec', dialog)
        window.show_selection_evidence()
        window.show_selection_evidence()
        assert actions == [None, 'heard']
        assert window.store.get(result['id']) == result
        window.close()
