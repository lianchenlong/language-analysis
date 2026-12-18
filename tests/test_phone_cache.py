"""Offline unit fixtures only. The optional sklearn environment is not required."""

import copy
import json
from pathlib import Path

import numpy as np
import pytest
from ptecoach.phone_evidence import segment_stats, paired_margins
from ptecoach.reference_audio import compare_reference, text_signature
from ptecoach.worker import compact_check
from ptecoach.evidence_view import comparison_html
from ptecoach.i18n import using_language
from ptecoach.store import Store
from scripts.public_phone_cache import corresponds, feature_rows, decode_edits, cached
from scripts.public_phone_experiment import (
    eligible,
    controls,
    features,
    matched_margin,
    index_synthetic,
    alternate_distances,
    load,
)
from scripts.public_phone_review import candidates


def test_segment_competitor_uses_interval_means_and_excludes_blank():
    p = np.array([[90.0, 8.0, 1.0, -1.0], [100.0, -10.0, 1.0, -1.0]])
    assert segment_stats(p, 1, {1, 2, 3}) == (-2.0, -1.0, 2)
    assert segment_stats(p[:0], 1, {1, 2, 3}) == (None, None, None)
    assert segment_stats(p, 1, {1}) == (None, None, None)


def phones():
    spans = [
        dict(
            phone=s,
            log_margin=-0.5,
            mean_log_posterior=-2.0,
            competitor="d",
            frames=4,
            confidence=0.75,
            start=i * 0.08,
            end=(i + 1) * 0.08,
        )
        for i, s in enumerate(["θ", "ɪ", "ŋ", "k"])
    ]
    return dict(
        word_index=0,
        phone_spans=spans,
        expected=["θ ɪ ŋ k", "θ ɪ ŋ k"],
        decoded=["s", "ɪ", "ŋ", "ə"],
        reference_accent="en-us",
        alignment_score=-0.2,
        supported_distance=0.6,
        edits=[
            dict(position=0, expected="θ", observed="s", operation="substitution"),
            dict(position=3, expected="k", observed=None, operation="deletion"),
            dict(position=4, expected=None, observed="ə", operation="insertion"),
        ],
    )


def corpus_rows():
    word = dict(
        text="THINK",
        phones=["TH", "IH1", "NG", "K"],
        **{"phones-accuracy": [0.0, 2.0, 2.0, 1.4]},
        mispronunciations=[{"index": 0, "canonical-phone": "TH", "pronounced-phone": "S"}],
    )
    return (
        ["think"],
        [dict(method="ctc_forced", confidence=0.84)],
        [phones()],
        {0: "VERB"},
        {0: 0.91},
        [word],
    )


def test_strict_phone_mapping_and_gap_ownership():
    assert corresponds(["DH", "AH0"], ["ð", "ə"])
    assert not corresponds(["DH", "AH0"], ["ð"])
    assert not corresponds(["AE1"], ["ɛ"])
    rows = list(feature_rows(*corpus_rows()))
    assert len(rows) == 4 and rows[0]["human_realization"] == "S" and rows[0]["decoded"] == "s"
    assert rows[-1]["decoded"] is None and rows[-1]["inserted_after"] == ["ə"]
    assert rows[0]["whisper"] == 0.91 and rows[1]["human_score"] == 2.0
    args = corpus_rows()
    args[5][0]["phones"][2] = "T"
    missing = list(feature_rows(*args))
    assert len(missing) == 4 and all(
        r["abstain"] == "inventory_mismatch" and r["expected"] is None for r in missing
    )
    args[5][0]["mispronunciations"][0]["index"] = 1
    assert all(r["abstain"] == "annotation_conflict" for r in feature_rows(*args))
    invalid = phones()
    invalid["decoded"] = []
    with pytest.raises(ValueError, match="Decoded"):
        decode_edits(invalid)


def test_matched_reference_occurrence_and_no_human_label_in_features():
    rows = [dict(**r, utterance="1") for r in feature_rows(*corpus_rows())]
    ref = copy.deepcopy(rows)
    ref[0]["log_margin"] = 1.0
    assert matched_margin(rows[0], index_synthetic(ref)) == -1.5
    ref[1]["expected"] = "ə"
    assert matched_margin(rows[0], index_synthetic(ref)) is None
    assert matched_margin(dict(rows[0], word_index=1), index_synthetic(rows)) is None
    base = controls(rows)
    assert base[0]["θ"] == 1 and base[1]["θ→s"] == 1
    row = rows[0]
    assert features(row, base) == features(dict(row, human_score=2.0, human_realization="K"), base)
    assert (
        eligible(dict(row, pos="PROPN"))
        and eligible(dict(row, word="12"))
        and eligible(dict(row, decoded="ə5"))
    )
    original = copy.deepcopy(rows)
    alternate_distances(rows, {"think": [["TH", "IH1", "NG", "K"]]})
    assert all(r["variant_gain"] >= 0 for r in rows) and all(
        prev.items() <= r.items() for r, prev in zip(rows, original)
    )


def test_frozen_partitions_are_unreadable_and_incomplete_cache_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Frozen"):
        list(load(tmp_path, "ocean", "frozen"))
    dst = tmp_path / "1.jsonl"
    dst.write_text(json.dumps({"row_count": 2, "speaker": "a"}), "utf8")
    with pytest.raises(ValueError, match="incomplete"):
        cached(dst, {"speaker": "a"})
    dst.write_text(json.dumps({"row_count": 1, "speaker": "a"}), "utf8")
    assert cached(dst, {"speaker": "a"})
    with pytest.raises(ValueError):
        cached(dst, {"speaker": "b"})


def test_development_review_does_not_call_raw_edits_classifier_alerts():
    sample = dict(
        source="ocean",
        fold="dev",
        utterance="1",
        phone_index=0,
        word_index=0,
        operation="substitution",
        human_score=2.0,
        probability=0.2,
    )
    high = dict(sample, phone_index=1, probability=0.9)
    assert list(candidates([sample, high, dict(sample, word_index=1, human_score=0.0)])) == [high]
    with pytest.raises(ValueError):
        list(candidates([dict(sample, fold="frozen")]))


def test_review_tally_separates_sources_and_unreviewed_cases():
    from scripts.public_phone_review import summarize_feedback

    manifest = [dict(case="1", source_kind="classifier"), dict(case="2", source_kind="raw_decode")]
    answers = [dict(manifest[0], cause="unknown"), dict(manifest[1], cause="")]
    report = summarize_feedback(manifest, answers)
    assert report["classifier"] == {"unknown": 1}
    assert report["raw_decode"] == {"unreviewed": 1}
    with pytest.raises(ValueError):
        summarize_feedback(manifest, answers[::-1])


def recording():
    r = json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))
    r["recording_fingerprint"] = "wave-one"
    r["phonemes"] = [phones()]
    r["word_timing"][0].update(quality="aligned", start=0.01, end=0.4, duration_ms=390)
    return r


def test_primary_and_secondary_use_matching_sequences_and_never_promote_candidates():
    user = recording()
    ref = copy.deepcopy(user)
    ref["target_signature"] = text_signature(user)
    check = compact_check(ref)
    ref["cross_check"] = check
    ref["phonemes"][0]["phone_spans"][0]["log_margin"] = 0.3
    check["phonemes"][0]["phone_spans"][0]["log_margin"] = 0.6
    comp = compare_reference(user, ref)
    assert comp["phone_contrasts"]["0"][0]["delta"] == -0.8
    assert comp["secondary_contrasts"]["0"][0]["delta"] == -1.1 and not comp["annotations"]
    assert comp["secondary_contrasts"]["0"][0]["shared_edit"]
    assert not comp["secondary_contrasts"]["0"][1]["shared_edit"]
    with using_language("en"):
        text = comparison_html(user, comp, 0)
        assert "Primary" in text and "Secondary" in text and "-1.10" in text
        assert "same decoded difference" in text
    check["phonemes"][0]["phone_spans"][1]["phone"] = "e"
    assert not compare_reference(user, ref)["secondary_contrasts"]
    assert not paired_margins(phones(), {})
    user["word_timing"][0]["quality"] = "uncertain"
    assert not compare_reference(user, ref)["phone_contrasts"]


def test_local_review_never_exported_and_stale_answers_invalidated(monkeypatch, tmp_path):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path))
    store = Store()
    r = recording()
    store.save(r)
    assert store.listening_answer(r, 0) is None
    assert store.set_listening_answer(r, 0, "heard") and store.listening_answer(r, 0) == "heard"
    assert store.get(r["id"]) == r
    assert store.set_listening_answer(r, 0, None) and store.listening_answer(r, 0) is None
    assert store.set_listening_answer(r, 0, "unsure")
    newer = copy.deepcopy(r)
    newer["reference"] = "revised"
    store.save(newer)
    assert not store.set_listening_answer(r, 0, "heard") and store.listening_answer(r, 0) is None
    assert store.set_listening_answer(newer, 0, "not_heard")
    store.delete(r["id"])
    assert store.listening_answer(newer, 0) is None and not store.set_listening_answer(newer, 0, "heard")


def test_exact_support_separates_human_grade_from_specific_edit():
    from scripts.public_phone_experiment import exact_support, paired_comparison

    rows = [
        dict(speaker="1", operation="substitution", decoded="s", human_realization=note, human_score=0.2)
        for note in ["S", "R", "<unk>", None, "S*"]
    ]
    rows.append(
        dict(speaker="2", operation="deletion", decoded=None, human_realization="<DEL>", human_score=0.4)
    )
    probs = np.ones(len(rows))
    assert exact_support(rows, probs) == {"supported": 2, "different_edit": 1, "unverified": 3}
    result = paired_comparison(rows, probs, probs)
    assert result["precision"]["interval95"] == [0.0, 0.0] and result["speakers"] == 2


def test_repeated_pattern_requires_different_recordings_and_human_support():
    pytest.importorskip("scipy")
    from scripts.public_phone_experiment import repeated

    row = next(feature_rows(*corpus_rows()))
    controls = [
        dict(row, speaker=str(i), utterance=str(i), audio_sha256=str(i), operation="match", decoded="θ")
        for i in range(40)
    ]
    rows = [dict(row, speaker="a", utterance=str(i), audio_sha256=str(i)) for i in range(4)]
    assert repeated(rows[:2] * 8, controls)["speakers_with_cues"] == 0
    report = repeated(rows, controls)
    assert report["hits"] == 1 and report["top3"]["a"][0]["opportunities"] == 4
    assert repeated([dict(r, human_realization=None) for r in rows], controls)["hits"] == 0


def test_speaker_split_and_grouped_calibration():
    pytest.importorskip("sklearn")
    from scripts.public_phone_experiment import fit

    row = next(feature_rows(*corpus_rows()))
    train = [
        dict(row, speaker=str(i), human_score=float(k), log_margin=k - 1.0)
        for i in range(10)
        for k in range(3)
    ]
    dev = [dict(r, speaker="dev") for r in train[:3]]
    with pytest.raises(ValueError, match="leakage"):
        fit(train, train, controls(train), {}, False)
    result, probs = fit(train, dev, controls(train), {}, False)
    assert len(result["folds"]) == 5 and len(set(sum(result["folds"], []))) == 10
    assert len(probs) == 3 and np.isfinite(probs).all()
    assert all(not cat["enabled"] for cat in result["categories"].values())
