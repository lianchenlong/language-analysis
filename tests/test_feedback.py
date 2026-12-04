from ptecoach.feedback import issue_cue
from ptecoach.reference_audio import display_annotations


def test_phrasing_tag_attaches_to_exact_boundary_not_nearest_word_center():
    result={"word_timing":[{"start":0,"end":.1},{"start":3,"end":5}],
            "issues":[{"category":"phrasing","boundary_id":4,"start":0,"end":5,
                       "title":"断组","detail":"完整依据"}],
            "phrasing":{"boundaries":[{"id":4,"after_word":0,"kind":"cohesive_split"}]}}
    notes=display_annotations(result)
    assert "0" in notes and "1" not in notes
    cue=notes["0"][0]
    assert cue["short_label"]=="断组" and "连成一组" in cue["tooltip"]
    assert len(cue["tooltip"])<60 and "完整依据" in cue["label"]


def test_stress_tooltip_has_target_syllable_without_long_evidence():
    result={"coaching":{"words":[{"word_index":2,"primary_index":1,"prominent_index":0}]}}
    cue=issue_cue({"category":"stress_contrast","word_index":2},result)
    assert cue["short_label"]=="重音偏移"
    assert "第 2 音节" in cue["tooltip"]


def test_long_pause_and_function_word_keep_separate_actions_and_colors():
    long=issue_cue({"category":"phrasing"})
    weak=issue_cue({"category":"function_weight"})
    assert long["short_label"]=="长停" and "意群" in long["tooltip"]
    assert weak["short_label"]=="弱读" and "非强调" in weak["tooltip"]
    assert long["color"]!=weak["color"]
