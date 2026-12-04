import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from ptecoach import AnalysisConfig
from ptecoach.paths import configuration, locations


def test_plain_import_has_no_heavy_imports_or_files(tmp_path):
    home = tmp_path / "absent"
    code = (
        "import sys, pathlib, ptecoach; "
        "assert not {'numpy','torch','PySide6','spacy'} & sys.modules.keys(); "
        f"assert not pathlib.Path({str(home)!r}).exists()"
    )
    environment = dict(os.environ, PTECOACH_HOME=str(home))
    subprocess.run([sys.executable, "-c", code], env=environment, check=True)


def test_locations_have_explicit_precedence_and_restore(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path / "env"))
    original = locations()
    with configuration(AnalysisConfig(tmp_path / "first", tmp_path / "shared")):
        assert locations() == (tmp_path / "first", tmp_path / "shared")
        with configuration(AnalysisConfig(tmp_path / "second")):
            assert locations()[0] == tmp_path / "second"
        assert locations()[0] == tmp_path / "first"
    assert locations() == original
    assert not (tmp_path / "first").exists()
    with pytest.raises(ValueError):
        AnalysisConfig(device="mps")


def test_status_and_failed_preflight_are_read_only(tmp_path, monkeypatch):
    import socket
    from ptecoach import resource_status, analyze
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("network attempted"))
    config = AnalysisConfig(tmp_path / "absent", tmp_path / "models")
    state = resource_status(config=config, with_voice=True)
    assert not state["whisper"]["ready"]
    with pytest.raises(RuntimeError, match="resources prepare"):
        analyze("missing.wav", config=config)
    assert not (tmp_path / "absent").exists()
    assert not (tmp_path / "models").exists()


def test_lexicon_cache_is_scoped_to_path(tmp_path):
    import sqlite3
    from ptecoach.lexicon import lookup
    first, second = tmp_path / "first", tmp_path / "second"
    sql = (Path(__file__).parent / "fixtures/lexicon.sql").read_text("utf8")
    for root, translation in ((first, "first"), (second, "second")):
        path = root / "resources"
        path.mkdir(parents=True)
        with sqlite3.connect(path / "lexicon.sqlite3") as db:
            db.executescript(sql)
            db.execute("UPDATE entries SET translation=? WHERE word='cat'", (translation,))
    for root, expected in ((first, "first"), (second, "second"), (first, "first")):
        with configuration(AnalysisConfig(root)):
            assert lookup("cat")["translation"] == expected


def test_public_api_does_not_save_history(tmp_path, monkeypatch):
    import ptecoach.analysis as analysis
    import ptecoach.resources as resources
    from ptecoach import analyze
    calls = []
    monkeypatch.setattr(resources, "resource_status", lambda: {"all": {"ready": True}})
    def implementation(source, reference, progress, force_cpu):
        calls.append((source, reference, force_cpu, locations()[0]))
        return {"schema_version": 4, "status": "partial", "measure": None}
    monkeypatch.setattr(analysis, "analyze", implementation)
    config = AnalysisConfig(tmp_path / "data")
    assert analyze(Path("audio.wav"), config=config)["measure"] is None
    assert calls == [("audio.wav", "", True, tmp_path / "data")]
    assert not (tmp_path / "data/history.sqlite3").exists()


def test_offline_pack_missing_files_never_downloads(tmp_path, monkeypatch):
    import ptecoach.resources as resources
    from ptecoach import prepare_resources
    monkeypatch.setattr(resources, "download_file", lambda *a: pytest.fail("network attempted"))
    with pytest.raises(ValueError, match="Offline pack missing"):
        prepare_resources(config=AnalysisConfig(tmp_path / "data"), source=tmp_path / "pack")
    assert not (tmp_path / "data").exists()


def test_cli_progress_not_in_json_and_missing_resource_nonzero(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "ptecoach", "resources", "status", "--home", str(tmp_path / "data")],
        capture_output=True, text=True, encoding="utf8",
    )
    assert result.returncode == 2
    assert json.loads(result.stdout)["whisper"]["ready"] is False
    assert not (tmp_path / "data").exists()


def test_dictionary_invalid_source_preserves_existing_index(tmp_path):
    from ptecoach.lexicon_builder import build
    target = tmp_path / "lexicon.sqlite3"
    target.write_bytes(b"previous-index")
    source = tmp_path / "sources"
    source.mkdir()
    (source / "ecdict.csv").write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checksum mismatch"):
        build(target, tmp_path / "cache", source=source)
    assert target.read_bytes() == b"previous-index"
