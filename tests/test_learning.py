import copy
import json
from pathlib import Path

import numpy as np

from ptecoach.analysis import analyze, revise
from ptecoach.coaching import compare_practice, lesson
from ptecoach.learning import (priorities, recurring_cues, learning_html, habits_html,
                               focus_assignment, range_assignment)
from ptecoach.coaching_view import inspection_html
from ptecoach.report import report_html
from ptecoach.store import Store
from test_core import make_wav


def real_result():
    return json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))


def test_priorities_diversify_without_promoting_unvalidated_phonemes():
    result = real_result()
    result["issues"].insert(0, {**result["issues"][0], "category": "phoneme", "priority": 999})
    original = copy.deepcopy(result)
    plan = priorities(result)
    assert len(plan) <= 3
    assert len({item["category"] for item in plan}) == len(plan)
    assert all(item["category"] != "phoneme" for item in plan)
    assert result == original
    assert sum(item["count"] for item in plan) == len(result["issues"]) - 1


def test_quality_and_alignment_precede_acoustic_training():
    result = real_result()
    result["task_type"] = "ra"
    result["quality"]["clipping_ratio"] = .01
    result["text_comparison"] = {"matched": False}
    plan = priorities(result)
    assert [p["kind"] for p in plan[:2]] == ["gate", "alignment"]
    assert len(plan) == 3
    result["words"] = []
    assert len(priorities(result)) == 1
    assert priorities(result)[0]["kind"] == "gate"


def test_legacy_task_metadata_never_changes_audio_priorities():
    result = real_result()
    plan = priorities(result)
    rendered = learning_html(result)
    result["task_type"] = "sgd"
    result["task_context"] = "不得作为内容自检或练法依据"
    assert priorities(result) == plan
    assert learning_html(result) == rendered
    assert "题型" not in learning_html(result)


def test_reference_is_audio_assistance_regardless_of_legacy_task(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path / "data"))
    audio = tmp_path / "silence.wav"
    make_wav(audio, np.zeros(16000))
    result = analyze(str(audio), "Not an answer script", lambda *args: None,
                     True, "di", "图中增长趋势")
    assert result["reference"] == "Not an answer script"
    assert result["text_comparison"]["matched"] is False
    assert result["task_type"] == "di" and result["task_context"] == "图中增长趋势"
    assert len(result["recording_fingerprint"]) == 64
    store = Store()
    store.save(result)
    assert store.get(result["id"]) == result
    revised = revise(result, "", "Correct recording text")
    assert revised["reference"] == "Correct recording text" and revised["task_type"] == "di"
    assert revised["recording_fingerprint"] == result["recording_fingerprint"]
    fresh = analyze(str(audio), "", lambda *args: None, True)
    assert "task_type" not in fresh and "task_context" not in fresh


def test_recurring_cues_exclude_drills_duplicates_but_include_all_speech():
    current = real_result()
    current.update(id="current", task_type="ra", recording_fingerprint="same-audio")
    previous = copy.deepcopy(current)
    previous.update(id="previous", recording_fingerprint="other-audio")
    duplicate = {**current, "id": "copy"}
    drill = {**previous, "id": "drill", "recording_fingerprint": "drill", "practice": {"parent_id": "current"}}
    other = {**previous, "id": "di", "recording_fingerprint": "di", "task_type": "di"}
    summary = recurring_cues(current, [current, previous, duplicate, drill, other])
    assert summary["sample_size"] == 3
    assert summary["cues"] and all(item["records"] == 3 for item in summary["cues"])
    assert "已确认的语言习惯" in habits_html(current, [previous])
    assert recurring_cues(current, [])["cues"] == []


def test_generic_fluency_drill_does_not_use_stress_metrics():
    parent = real_result()
    issue = next(i for i in parent["issues"] if i["category"] == "word_pacing")
    assignment = focus_assignment(parent, issue)
    assert assignment["kind"] == "fluency"
    assert issue["exercise"] in assignment["steps"]
    child = {"words": parent["words"][assignment["first"]:assignment["last"] + 1]}
    comparison = compare_practice(parent, child, assignment)
    assert not comparison["comparable"] and comparison["measures"] == {}
    assert "同短语已匹配" in comparison["note"]
    child["words"] = [{"text": "different"}]
    assert "不同" in compare_practice(parent, child, assignment)["note"]


def test_single_syllable_word_has_no_multisyllabic_stress_assignment():
    result = real_result()
    index = next(r["index"] for r in result["word_timing"] if r["text"].lower().strip(".,") == "speech")
    assignment = lesson(result, index)
    assert assignment["kind"] == "fluency"
    assert "单音节词" in assignment["steps"][1]


def test_pause_drill_contains_both_sides_of_boundary():
    parent = real_result()
    rows = parent["word_timing"]
    issue = {"category": "phrasing", "title": "意群核查", "exercise": "检查意群完整性",
             "start": rows[8]["start"], "end": rows[9]["end"]}
    assignment = focus_assignment(parent, issue)
    assert assignment["first"] <= 8 and assignment["last"] >= 9
    assert assignment["kind"] == "fluency"


def test_report_and_ui_share_priorities_and_escape_user_material():
    result = real_result()
    result["task_type"] = "rts"
    result["task_context"] = "OLD TASK NOTES"
    result["reference"] = "<script>alert('x')</script>"
    exported = report_html(result)
    assert "<script>" not in exported
    assert "&lt;script&gt;" in exported
    assert all(item["title"] in exported for item in priorities(result))
    assert "本次优先线索" in exported and "本题内容自检" not in exported
    assert "OLD TASK NOTES" not in exported
    assert "drill:" not in exported and "review:" not in exported
    assert "inspect:" in learning_html(result, interactive=True)


def test_legacy_report_read_is_nonmutating():
    result = real_result()
    for key in ("task_type", "task_context", "recording_fingerprint"):
        result.pop(key, None)
    original = copy.deepcopy(result)
    report_html(result)
    habits_html(result, [result])
    assert result == original


def test_selected_phrase_is_exact_and_no_stress_metrics_are_implied():
    result = real_result()
    assignment = range_assignment(result, 3, 6)
    assert assignment["text"] == " ".join(w["text"] for w in result["words"][3:7])
    assert assignment["first"] == 3 and assignment["last"] == 6
    assert assignment["kind"] == "fluency"
    assert compare_practice(result, {"words": result["words"][3:7]}, assignment)["measures"] == {}


def test_missing_measurements_are_not_zero_and_invalid_phonemes_stay_out():
    result = real_result()
    result.pop("coaching", None)
    result["metrics"]["speech_rate_wpm"] = None
    assert "未测得" in learning_html(result)
    fake = {**result["issues"][0], "category": "phoneme", "title": "DO NOT DIAGNOSE"}
    result["issues"].append(fake)
    assert "DO NOT DIAGNOSE" not in learning_html(result)
    assert "不自动判定音素对错" in learning_html(result)


def test_inspector_keeps_practice_first_and_measurements_optional():
    result = real_result()
    assignment = lesson(result, 3)
    brief = inspection_html(result, assignment, 3)
    detail = inspection_html(result, assignment, 3, detailed=True)
    assert assignment["text"] in brief and assignment["goal"] in brief
    assert "词级声学测量" not in brief and "词级声学测量" in detail
    assert detail.index("练习目标") < detail.index("词级声学测量")
    result["words"][3]["text"] = "<script>"
    assert "<script>" not in inspection_html(result, assignment, 3, detailed=True)
