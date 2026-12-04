"""Offline, public fixtures for the existing unit suite, not model evaluation."""
import json
import sqlite3
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def small_lexicon(tmp_path_factory):
    path = tmp_path_factory.mktemp("dictionary") / "lexicon.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript((FIXTURES / "lexicon.sql").read_text("utf8"))
    return path


@pytest.fixture(autouse=True)
def legacy_unit_resources(request, monkeypatch, small_lexicon):
    # API/resources tests exercise actual configuration and missing resources.
    if request.node.get_closest_marker("integration") or request.path.name == "test_library.py":
        return
    import ptecoach.lexicon as lexicon
    import ptecoach.stress_marks as stress
    import ptecoach.phrasing as phrasing
    monkeypatch.setattr(lexicon, "lexicon_path", lambda: small_lexicon)
    monkeypatch.setattr(stress, "lexicon_path", lambda: small_lexicon)
    snapshots = json.loads((FIXTURES / "syntax.json").read_text("utf8"))

    def parse(text):
        from spacy.tokens import Doc
        from spacy.vocab import Vocab
        if text not in snapshots:
            raise ValueError("No syntax snapshot for constructed unit fixture")
        return Doc(Vocab()).from_json(snapshots[text])

    monkeypatch.setattr(phrasing, "parser", lambda: parse)
