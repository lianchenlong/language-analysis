import copy
import json
from pathlib import Path

import numpy as np
from ptecoach.reference_audio import (compare_reference, display_annotations, mapped_range,
                                     relative_trace, text_signature)
from ptecoach.analysis import revise
from ptecoach.report import report_html


def pair():
    user = json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))
    reference = copy.deepcopy(user)
    reference["target_signature"] = text_signature(user)
    reference["provenance"] = {"kind": "synthetic", "label": "本地合成示范", "voice": "test"}
    return user, reference


def test_identical_audio_has_no_reference_difference_and_does_not_mutate():
    user, reference = pair()
    before = copy.deepcopy(user)
    comparison = compare_reference(user, reference)
    assert comparison["usable"] and comparison["coverage"] == 1
    assert comparison["pace_scale"] == 1
    assert comparison["annotations"] == {}
    display_annotations(user, comparison)
    assert user == before
    assert mapped_range(user, reference, comparison, 2, 5) is not None


def test_uniform_rate_change_is_not_local_word_error():
    user, reference = pair()
    for r in user["word_timing"]:
        r["duration_ms"] *= 2
    result = compare_reference(user, reference)
    assert result["pace_scale"] == 2
    assert not result["annotations"]


def test_local_duration_deviation_requires_context_and_reliable_boundaries():
    user, reference = pair()
    target = 3
    user["word_timing"][target]["duration_ms"] *= 2
    result = compare_reference(user, reference)
    assert result["annotations"][str(target)][0]["type"] == "reference_duration"
    user["word_timing"][target]["quality"] = "uncertain"
    assert str(target) not in compare_reference(user, reference)["annotations"]
    assert mapped_range(user, reference, result, 2, 5) is None
    user["word_timing"][target]["quality"] = "aligned"
    reference["word_timing"][target]["boundary"] = True
    assert str(target) not in compare_reference(user, reference)["annotations"]


def test_mismatch_and_stale_text_abstain():
    user, reference = pair()
    reference["words"] = [{"text": "different"}] * 12
    comparison = compare_reference(user, reference)
    assert not comparison["usable"] and not comparison["mapping"]
    user, reference = pair()
    user["words"][0]["text"] = "Changed"
    assert "文本已修改" in compare_reference(user, reference)["status"]


def test_partial_match_does_not_compare_across_edit():
    user, reference = pair()
    reference["words"][4]["text"] = "changed"
    comparison = compare_reference(user, reference)
    assert comparison["usable"] and comparison["coverage"] > .9
    assert mapped_range(user, reference, comparison, 3, 6) is None
    user["word_timing"][3]["duration_ms"] *= 2
    assert "3" not in compare_reference(user, reference)["annotations"]


def test_repeat_words_map_occurrences_in_order():
    user, reference = pair()
    comparison = compare_reference(user, reference)
    assert comparison["mapping"] == {i:i for i in range(len(user["words"]))}


def test_pause_difference_requires_two_measured_pauses():
    user, reference = pair()
    p = user["phrasing"]["boundaries"][0]
    i, j = p["after_word"], p["before_word"]
    for r in (user["word_timing"][i], user["word_timing"][j],
              reference["word_timing"][i], reference["word_timing"][j]):
        r["quality"] = "aligned"
    p["seconds"] += .4
    assert any(n["type"] == "reference_pause" for n in compare_reference(user, reference)["annotations"][str(i)])
    reference["phrasing"]["boundaries"] = []
    assert str(i) not in compare_reference(user, reference)["annotations"]


def test_pitch_and_energy_invariant_to_global_offset_with_gaps_preserved():
    user, reference = pair()
    a, b, baseline = relative_trace(user, 3, 8, "pitch")
    assert a and baseline > 0
    for p in reference["acoustics"]["pitch"]:
        if p["hz"]:
            p["hz"] *= 2
    c, d, _ = relative_trace(reference, 3, 8, "pitch")
    assert a == c and np.allclose(b, d, equal_nan=True)
    a, b, _ = relative_trace(user, 3, 8, "energy")
    for p in reference["acoustics"]["energy"]:
        p["dbfs"] -= 15
    c, d, _ = relative_trace(reference, 3, 8, "energy")
    assert a == c and np.allclose(b, d, equal_nan=True)
    user["acoustics"]["pitch"] = [{"t":2, "hz":None}]
    assert relative_trace(user, 3, 8, "pitch") == ([], [], None)


def test_revision_withdraws_reference_and_export_has_source():
    user, reference = pair()
    user["speech_reference"] = reference
    original = copy.deepcopy(user)
    result = revise(user, user["transcript"], user["reference"])
    assert "speech_reference" not in result and user == original
    assert "本地合成示范" in report_html(user)
