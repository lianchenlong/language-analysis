"""Small, deterministic development fixtures; no corpus or inference required."""

import numpy as np
import pytest

from scripts.public_phone_e1 import (
    REMOVALS,
    at_precision,
    clock_association,
    evaluate,
    paired,
    resampled,
    vector,
    within_word,
)
from scripts.public_phone_experiment import eligible, grouped_scores


def test_soft_arm_keeps_hard_exclusions_and_observed_low_ctc(monkeypatch):
    row = dict(
        abstain=None,
        word="red",
        pos="ADJ",
        whole=False,
        alignment="ctc_forced",
        alignment_confidence=0.2,
        alignment_score=-0.4,
        log_margin=-0.1,
        mean_log_posterior=-2,
        frames=3,
        decoded="d",
    )
    assert eligible(row) == "weak_clock"
    assert eligible(dict(row, alignment_confidence=0.5)) is None
    assert eligible(row, allow_weak=True) is None
    for changes, reason in [
        (dict(abstain="inventory_mismatch"), "inventory_mismatch"),
        (dict(log_margin=None), "no_acoustics"),
        (dict(pos="PROPN"), "unreliable_text"),
        (dict(decoded="d3"), "tone_token"),
    ]:
        assert eligible(dict(row, **changes), allow_weak=True) == reason
    monkeypatch.setattr(
        "scripts.public_phone_e1.features",
        lambda r, _: dict(ctc=r["alignment_confidence"], asr=0, asr_missing=1, frames=3),
    )
    assert vector(row, None, True, set())["ctc"] == 0.2
    assert vector(row, None, True, REMOVALS["no_clock_whisper"]) == {"frames": 3}
    missing = dict(row, alignment_confidence=None, whole=True)
    v = vector(missing, None, True, set())
    assert v["whole"] == 1 and v["ctc"] == 0 and v["alignment_score"] == -0.4


def test_envelope_never_splits_ties_or_uses_abstentions():
    y = np.array([True, False, True])
    p = np.array([0.3, 0.3, 0.99])
    mask = np.array([True, True, False])
    assert at_precision(y, p, mask, 0.5) == 0.3
    assert at_precision(y, p, mask, 0.7) is None
    assert at_precision(y, p, np.zeros_like(mask), 0.5) is None


def test_zero_abstention_auc_ceiling_and_coverage():
    pytest.importorskip("sklearn")
    y = np.array([True, False, True, False])
    p = np.array([0.8, 0.4, 0.9, 0.9])
    scored = np.array([True, True, False, False])
    result = evaluate(y, p, scored, np.ones_like(y), {"50": 0.9, "70": None})
    assert result["envelope_50"]["recall"] == 0.5
    assert result["train_locked_50"]["alerts"] == 0
    assert result["ap"] == 0.75 and result["ap_abstentions_no_credit"] == 0.5
    weak = result["by_clock"]["weak"]
    assert weak["auc"] == 1
    assert weak["auc_including_zero_abstentions"] == weak["auc_ceiling_with_zero_abstentions"] == 0.625
    assert result["by_clock"]["strong"]["auc"] is None


def test_bootstrap_matches_literal_whole_speaker_resampling():
    pytest.importorskip("sklearn")
    ids = np.array([0, 1, 1, 0, 1, 0])
    draws = np.array([[2, 0], [0, 2], [1, 1]])
    y = np.array([True, True, False, False, False, True])
    p = np.array([0.6, 0.7, 0.6, 0.2, 0.1, 0.7])
    mask = np.array([True, True, True, True, False, False])
    actual = resampled(y, p, mask, ids, draws)
    for weights, values in zip(draws, actual):
        ix = np.repeat(np.arange(len(y)), weights[ids])
        r = evaluate(y[ix], p[ix], mask[ix], mask[ix], {"50": None, "70": None})
        np.testing.assert_allclose(
            values,
            [r["ap"], r["ap_abstentions_no_credit"], r["envelope_50"]["recall"], r["envelope_70"]["recall"]],
        )
    delta = paired(y, (p, mask), (p, mask), ids, draws)
    assert all(d["observed"] == 0 and d["interval95"] == [0, 0] for d in delta.values())


def test_clock_stratification_and_within_word_pairs():
    # First utterance has table [2,1,1,2]; the all-weak second one cannot inform within-utterance OR.
    rows = [
        dict(
            speaker="s",
            utterance=u,
            word_index=0,
            phone_index=i,
            whole=weak,
            alignment="ctc_forced",
            alignment_confidence=1,
            human_score=grade,
        )
        for i, (u, weak, grade) in enumerate(
            [
                ("a", True, 0),
                ("a", True, 0),
                ("a", True, 1),
                ("a", False, 0),
                ("a", False, 1),
                ("a", False, 2),
                ("b", True, 2),
            ]
        )
    ]
    value = clock_association(rows, 1)
    assert value["table"] == [2, 2, 1, 2]
    assert value["pooled"]["odds_ratio"] == 2
    assert value["within"]["utterance"] == dict(odds_ratio=4, informative=1, strata=2)
    result = within_word(
        rows,
        np.array([r["human_score"] < 1 for r in rows]),
        np.array([0.4, 0.5, 0.4, 0, 0, 0, 0]),
        np.array([r["whole"] for r in rows]),
        np.zeros(len(rows), dtype=int),
        np.ones((2, 1)),
    )
    assert result["pairs"] == 2 and result["concordance"] == 0.75
    assert result["interval95"] is None


def test_fold_reuse_and_partition_guards():
    pytest.importorskip("sklearn")
    train = [dict(speaker=str(i), human_score=y, x=i + y) for i in range(5) for y in (0, 2)]
    dev = [dict(speaker="dev", x=3)]

    def features(r):
        return {"x": r["x"]}

    folds = grouped_scores(train, dev, features)["folds"]
    b = grouped_scores(train + train[:2], dev, features, speaker_folds=folds)
    assert b["folds"] == folds and len(b["oof"]) == len(train) + 2
    with pytest.raises(ValueError, match="overlapping"):
        grouped_scores(train, dev, features, speaker_folds=folds[:-1] + [folds[0]])
    with pytest.raises(ValueError, match="leakage"):
        grouped_scores(train, train[:1], features)
