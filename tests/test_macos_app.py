import plistlib
import subprocess
from pathlib import Path

import pytest


def test_native_host_contains_usage_declaration_and_no_shell_exec(tmp_path, monkeypatch):
    import ptecoach.macos_app as host
    library = tmp_path / "libpython.dylib"
    library.write_bytes(b"placeholder")
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setattr(host, "python_library", lambda: library)
    monkeypatch.setattr(host.sysconfig, "get_path", lambda name: str(tmp_path / "site-packages"))
    calls = []
    monkeypatch.setattr(host.subprocess, "run", lambda args, **kw: calls.append(args))
    target = host.create_app(tmp_path / "PTECoach.app", home=tmp_path / "home", models=tmp_path / "models")
    info = plistlib.loads((target / "Contents/Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == host.BUNDLE_ID
    assert info["NSMicrophoneUsageDescription"]
    native = (target / "Contents/Resources/launcher.m").read_text("utf8")
    assert "dlopen" in native and "Py_Initialize" in native and "exec " not in native
    bootstrap = (target / "Contents/Resources/bootstrap.py").read_text("utf8")
    compile(bootstrap, "bootstrap.py", "exec")
    assert "--home" in bootstrap and "--models" in bootstrap
    assert calls[0][:2] == ["xcrun", "clang"]
    assert calls[1][0] == "codesign"


def test_native_host_does_not_overwrite_another_application(tmp_path, monkeypatch):
    import ptecoach.macos_app as host
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setattr(host, "python_library", lambda: tmp_path / "libpython")
    contents = tmp_path / "Other.app/Contents"
    contents.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "another.app"}))
    with pytest.raises(ValueError, match="different application"):
        host.create_app(contents.parent)


def test_missing_compiler_error_is_actionable(tmp_path, monkeypatch):
    import ptecoach.macos_app as host
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setattr(host, "python_library", lambda: tmp_path / "libpython")
    monkeypatch.setattr(host.sysconfig, "get_path", lambda name: str(tmp_path))
    def fail(*args, **kwargs):
        raise FileNotFoundError("xcrun")
    monkeypatch.setattr(host.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="xcode-select --install"):
        host.create_app(tmp_path / "PTECoach.app")
