import copy
import json
import socket
import statistics
from pathlib import Path

import numpy as np
import pytest

from ptecoach.lexicon import lookup
from ptecoach.prosody import acoustic_tracks, enrich, build_word_timing, compare_word_timing
from ptecoach.store import Store
from ptecoach.report import report_html


def recording(words=None):
    text = words or ["cat"] * 12
    spoken, t = [], .3
    for i, word in enumerate(text):
        duration = .8 if i == 5 else .2
        spoken.append({"text": word, "start": t, "end": t + duration, "probability": .98})
        t += duration + .08
    return {"schema_version": 1, "id": "test", "created": "2026-12-01", "audio": {"name": "test.wav", "duration": t + .3},
            "words": spoken, "original_words": copy.deepcopy(spoken), "transcript": " ".join(text),
            "original_transcript": " ".join(text), "reference": "", "text_comparison": {"matched": None},
            "regions": [{"start": .3, "end": t}], "metrics": {"speech_seconds": t - .3},
            "issues": [], "phonemes": [], "limitations": [], "settings": {}, "versions": {}}


def test_known_frequency_and_intensity_are_measurements():
    sr = 16000
    samples = (.1 * np.sin(2 * np.pi * 200 * np.arange(sr * 2) / sr)).astype(np.float32)
    tracks = acoustic_tracks(samples)
    f0 = [p["hz"] for p in tracks["pitch"] if p["hz"]]
    assert abs(statistics.median(f0) - 200) < 2
    energy = statistics.median(p["dbfs"] for p in tracks["energy"])
    assert abs(energy - 20 * np.log10(.1 / np.sqrt(2))) < .2
    spectrum = tracks["spectrogram"]
    peak_bin = np.argmax(np.mean(np.array(spectrum["db"]), axis=0))
    assert abs(spectrum["frequencies"][peak_bin] - 200) <= 40


def test_silence_has_no_invented_pitch_and_finite_export():
    tracks = acoustic_tracks(np.zeros(32000, np.float32))
    assert all(p["hz"] is None for p in tracks["pitch"])
    json.dumps(tracks, allow_nan=False)


def test_relative_slow_word_and_boundary_exclusion():
    r = recording()
    rows, baseline = build_word_timing(r)
    assert baseline == pytest.approx(200)
    assert rows[5]["candidate"]
    assert rows[5]["duration_ms"] == 800
    assert rows[5]["ratio"] == 4
    r["words"][5]["text"] = "cat."
    rows, _ = build_word_timing(r)
    assert rows[5]["boundary"] and not rows[5]["candidate"]


def test_multisyllable_words_not_ranked_by_total_duration():
    r = recording()
    r["words"][5]["text"] = "developing"  # 4 syllables / 800 ms = 200 ms
    rows, _ = build_word_timing(r)
    assert rows[5]["syllables"] == [4]
    assert rows[5]["ms_per_syllable"] == 200
    assert not rows[5]["candidate"]


def test_unknown_ambiguous_unaligned_words_not_faked():
    r = recording()
    r["words"][3]["text"] = "notawordzzzz"
    r["words"][4]["text"] = "family"
    r["words"][5].update(start=None, end=None)
    enhanced = enrich(r)
    assert enhanced["word_timing"][3]["ms_per_syllable"] is None
    assert enhanced["word_timing"][4]["ms_per_syllable"] is None
    assert enhanced["word_timing"][5]["duration_ms"] is None
    assert enhanced["prosody"]["syllables_per_second"] is None


def test_conflicting_timestamps_not_slow_candidate():
    r = recording()
    w = r["words"][5]
    r["phonemes"] = [{"word": "cat", "start": w["start"] + .4, "end": w["end"]}]
    rows, _ = build_word_timing(r)
    assert rows[5]["quality"] == "uncertain" and not rows[5]["candidate"]


def test_enrichment_preserves_v1_payload_and_revisions():
    before = recording()
    after = enrich(before)
    for key in ("id", "created", "audio", "words", "original_words", "transcript", "reference", "metrics"):
        assert before[key] == after[key]
    assert before["schema_version"] == 1
    assert after["schema_version"] == 4
    assert after["word_timing"][0]["dictionary"]["translation"]
    assert "逐词节奏" in report_html(after)


def test_lexicon_and_favorites_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path))
    def no_network(*args, **kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    entry = lookup("developing")
    assert entry["found"] and entry["translation"]
    assert entry["syllable_counts"] == [4]
    assert "ˈ" in " ".join(entry["ipa_us"])
    assert lookup("family's")["word"] == "family"
    assert lookup("abczzunknown")["found"] is False
    store = Store()
    store.save_vocabulary("Developing", "a developing country")
    store.save_vocabulary("developing", "developing hearing")
    assert store.vocabulary()[0][:2] == ("developing", "developing hearing")
    assert len(store.vocabulary()) == 1


def test_small_recording_has_no_relative_baseline():
    r = recording(["cat"] * 4)
    rows, baseline = build_word_timing(r)
    assert baseline is None
    assert not any(row["candidate"] for row in rows)


def test_cross_checked_word_clock_does_not_overlap_neighbors():
    r = recording()
    w = r["words"][4]
    r["phonemes"] = [{"word": w["text"], "start": w["start"], "end": w["end"] + .15}]
    rows, _ = build_word_timing(r)
    assert rows[4]["end"] <= rows[5]["start"]


def test_comparison_preserves_repeated_word_occurrences():
    before = enrich(recording())
    after = copy.deepcopy(before)
    after["word_timing"][5]["duration_ms"] = 600
    compared = compare_word_timing(after, before)
    assert compared[5]["index"] == compared[5]["previous_index"] == 5
    assert compared[5]["change_ms"] == -200
    assert compared[4]["change_ms"] == 0


def test_editor_pages_preserve_all_pasted_content():
    from ptecoach.text import text_pages
    for text in ["中文" * 1000, "\n".join(str(i) for i in range(1000)), "hello\n" * 200, ""]:
        pages = text_pages(text)
        assert "".join(pages) == text
        assert all(len(p) <= 400 and p.count("\n") <= 9 for p in pages)


def test_voiced_peak_and_movement_require_support_in_word():
    result=recording()
    result['acoustics']={'pitch':[dict(t=.31,hz=100),dict(t=.40,hz=240),dict(t=.49,hz=200),dict(t=.65,hz=110)]}
    rows,_=build_word_timing(result)
    assert rows[0]['f0_peak_fraction']==.5 and rows[0]['f0_movement_st']==12.
    assert 'f0_peak_fraction' not in rows[1] and 'f0_movement_st' not in rows[1]
