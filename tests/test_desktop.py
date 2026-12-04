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
