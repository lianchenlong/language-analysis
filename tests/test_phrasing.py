import json
import wave

import numpy as np
import pytest

from ptecoach.alignment import spoken_form, frame_geometry, alignment_groups
from ptecoach.phrasing import analyze_phrasing, syntax_evidence, quiet_intervals
from ptecoach.clips import extract_clip
from ptecoach.prosody import enrich


def fixture(text, gap_after, gap, reference=None, uncertain=False):
    words = text.split()
    rows, original, t = [], [], .3
    for i, word in enumerate(words):
        rows.append({"index": i, "text": word, "start": t, "end": t + .3,
                     "quality": "uncertain" if uncertain else "aligned", "candidate": False})
        original.append({"text": word, "start": t, "end": t + .3, "probability": .98})
        t += .3
        if i == gap_after:
            t += gap
    duration = t + .3
    left = rows[gap_after]["end"]
    right = rows[gap_after + 1]["start"]
    energy = [{"t": round(float(t), 3), "dbfs": -65 if left <= t <= right else -20}
              for t in np.arange(.02, duration, .02)]
    return {"words": original, "word_timing": rows, "audio": {"duration": duration}, "issues": [],
            "reference": reference or "", "text_comparison": {"matched": True if reference else None},
            "acoustics": {"energy": energy}}


def test_sentence_and_inside_noun_phrase_are_different():
    r = fixture("The children are happy. They enjoy music.", 3, 1.5,
                "The children are happy. They enjoy music.")
    report, issues = analyze_phrasing(r)
    assert report["boundaries"][0]["kind"] == "sentence"
    assert report["boundaries"][0]["source"] == "用户原文标点"
    assert issues[0]["title"] == "句间停顿偏长候选"
    r = fixture("The young children are happy.", 0, .7)
    report, issues = analyze_phrasing(r)
    assert report["boundaries"][0]["kind"] == "cohesive_split"
    assert issues and "候选" in issues[0]["title"]
    assert json.loads(json.dumps(report, ensure_ascii=False, allow_nan=False)) == report


def test_reference_punctuation_overrides_asr_inference():
    r = fixture("Hello. John is here.", 0, .7, "Hello, John is here.")
    report, _ = analyze_phrasing(r)
    assert report["boundaries"][0]["kind"] == "clause"
    assert report["boundaries"][0]["source"] == "用户原文标点"


def test_uncertain_boundaries_and_mismatched_text_do_not_diagnose():
    for mismatch, uncertain in [(True, False), (False, True)]:
        r = fixture("The young children are happy.", 0, 1.4, uncertain=uncertain)
        if mismatch:
            r["text_comparison"]["matched"] = False
        report, issues = analyze_phrasing(r)
        assert report["boundaries"]
        assert not issues


def test_word_gap_without_quiet_audio_not_reported_as_pause():
    r = fixture("The young children are happy.", 0, 1.2)
    for p in r["acoustics"]["energy"]:
        p["dbfs"] = -20
    report, issues = analyze_phrasing(r)
    assert report["boundaries"] == [] and not issues


def test_background_noise_floor_does_not_hide_long_pause():
    r=fixture("The young children are happy.",0,1.2)
    for p in r["acoustics"]["energy"]:
        if p["dbfs"]==-65:p["dbfs"]=-36
    report,issues=analyze_phrasing(r)
    assert report["boundaries"] and issues
    assert report["boundaries"][0]["kind"]=="cohesive_split"
    assert report["boundaries"][0]["seconds"]==pytest.approx(1.2,abs=.04)


def test_alignment_chunk_prefers_sentence_and_has_all_word_occurrences():
    words=[{"text":"word.","start":i*.4,"end":i*.4+.3} if i==24 else
           {"text":"word","start":i*.4,"end":i*.4+.3} for i in range(70)]
    groups=alignment_groups(words)
    assert groups[0][-1]==24
    assert [i for group in groups for i in group]==list(range(70))
    assert all(words[g[-1]]["end"]-words[g[0]]["start"]<=18 for g in groups)


def test_short_boundary_pause_is_observation_not_error():
    r = fixture("Hello. John is here.", 0, .35, "Hello. John is here.")
    report, issues = analyze_phrasing(r)
    assert report["boundaries"][0]["kind"] == "sentence"
    assert not issues


def test_ctc_text_normalization_and_actual_frame_spacing():
    from types import SimpleNamespace
    assert spoken_form("10") == "TEN"
    assert spoken_form("family's,") == "FAMILY'S"
    assert frame_geometry(SimpleNamespace(conv_kernel=[10,3,3,3,3,2,2],conv_stride=[5,2,2,2,2,2,2])) == (400,320)


def test_clip_contains_exact_selected_samples(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path))
    samples = np.arange(16000, dtype=np.int16)
    source = tmp_path / "original.wav"
    with wave.open(str(source), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(samples.tobytes())
    before = source.read_bytes()
    path, start, end = extract_clip(source, .2, .6)
    with wave.open(str(path), "rb") as f:
        extracted = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
        assert f.getnframes() == 6400
    assert np.array_equal(extracted, samples[3200:9600])
    assert source.read_bytes() == before
    assert (start, end) == (.2, .6)
    with pytest.raises(ValueError):
        extract_clip(source, .6, .2)


def test_join_is_not_a_measured_pause_for_comparison():
    result = fixture('The young children are happy.',0,.7)
    result['synthesis_segments']=[dict(first=0,stop=1,start=0,end=.65),dict(first=1,stop=5,start=1.2,end=3.)]
    report,issues = analyze_phrasing(result)
    assert not issues and report['boundaries'][0]['kind']=='synthesis_join'
    assert report['boundaries'][0]['aligned'] is False
