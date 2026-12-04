import copy
import json
from pathlib import Path
import numpy as np
import pytest
from ptecoach.audio_compare import display_context, word_alignment, mapped_time, aligned_trace, aligned_spectrum
from ptecoach.reference_audio import compare_reference, text_signature
from ptecoach.stress_marks import spelling_stress, word_stress


def pair():
    user=json.loads((Path(__file__).parent/"fixtures/analysis.json").read_text("utf8"))
    ref=copy.deepcopy(user)
    ref["target_signature"]=text_signature(user)
    return user,ref


def test_ordered_word_mapping_agrees_at_both_ends_and_is_invertible():
    user,ref=pair()
    for r in ref["word_timing"]:
        r["start"]=r["start"]*1.3+.7;r["end"]=r["end"]*1.3+.7;r["duration_ms"]*=1.3
    before=copy.deepcopy((user,ref))
    segments=word_alignment(user,ref,compare_reference(user,ref))
    assert len(segments)>8
    for s in segments:
        assert s["u1"]>s["u0"] and s["r1"]>s["r0"]
        mid=(s["r0"]+s["r1"])/2
        target=mapped_time(mid,segments)
        assert target==pytest.approx((s["u0"]+s["u1"])/2)
        assert mapped_time(target,segments,True)==pytest.approx(mid)
    assert (user,ref)==before


def test_low_confidence_keeps_audio_but_does_not_become_diagnostic_evidence():
    user,ref=pair()
    ref["word_timing"][3]["quality"]="uncertain"
    segments=word_alignment(user,ref,compare_reference(user,ref))
    center=(ref["word_timing"][3]["start"]+ref["word_timing"][3]["end"])/2
    assert mapped_time(center,segments) is not None
    assert any(s["reference_index"]==3 and s["approximate"] for s in segments if s["kind"]=="word")
    assert all(p["reference_index"]!=3 for p in compare_reference(user,ref)["pairs"])
    ref["target_signature"]="bad"
    ctx=display_context(user,ref,compare_reference(user,ref),"compare")
    assert not ctx["active"] and ctx["requested_mode"]=="compare"
    assert ctx["mode"]=="user"


def test_three_modes_have_separate_domains_without_editing_audio():
    user,ref=pair();ref["audio"]["duration"]=40.
    comp=compare_reference(user,ref)
    assert display_context(user,ref,comp,"reference")["end"]==40.
    assert display_context(user,ref,comp,"user")["end"]==user["audio"]["duration"]
    ctx=display_context(user,ref,comp,"compare")
    assert ctx["end"]==user["audio"]["duration"] and ctx["active"]
    assert display_context(user,None,{},"reference")["requested_mode"]=="reference"


def test_aligned_curves_and_spectrum_keep_uncertain_audio():
    user,ref=pair();ref["word_timing"][3]["quality"]="uncertain"
    seg=word_alignment(user,ref,compare_reference(user,ref))
    data=aligned_trace(ref,"waveform",seg)
    assert len(data["x"])==len(data["y"])==len(data["lo"])
    assert any(np.isnan(data["y"]))
    s=user["word_timing"][3]
    assert any(s["start"]<x<s["end"] and np.isfinite(v) for x,v in zip(data["x"],data["y"]))
    spec=aligned_spectrum(ref,seg,user["audio"]["duration"])
    centers=np.arange(len(spec["data"]))*spec["width"]/len(spec["data"])+spec["width"]/len(spec["data"])/2
    missing=(centers>s["start"]) & (centers<s["end"])
    assert np.isfinite(spec["data"][missing]).any()


def test_collapsed_word_bridges_only_short_complete_text_run():
    user,ref=pair()
    before=copy.deepcopy((user,ref))
    ref["word_timing"][3].update(start=None,end=None,quality="unavailable")
    ref["word_timing"][4]["start"]=ref["word_timing"][2]["end"]
    comparison=compare_reference(user,ref)
    segments=word_alignment(user,ref,comparison)
    assert any(s["kind"]=="gap" and s["approximate"] and s["user_index"]==2 for s in segments)
    assert all(s["u1"]>s["u0"] and s["r1"]>s["r0"] for s in segments)
    assert all(a["u1"]<=b["u0"] and a["r1"]<=b["r0"] for a,b in zip(segments,segments[1:]))
    comparison["mapping"].pop(3)
    segments=word_alignment(user,ref,comparison)
    center=(user["word_timing"][3]["start"]+user["word_timing"][3]["end"])/2
    assert mapped_time(center,segments,inverse=True) is None
    assert user==before[0]


@pytest.mark.parametrize("word,expected",[
    ("developing","vel"),("babies","ba"),("music","mu"),("pregnant","preg"),
    ("classical","clas"),("building","buil"),("early","ear"),("native","na"),
])
def test_known_spelling_stress_examples(word,expected):
    spans=spelling_stress(word)
    assert "".join(word[a:b] for a,b,level in spans if level==1)==expected
    assert all(0<=a<b<=len(word) for a,b,_ in spans)


def test_unknown_ambiguous_single_syllable_and_punctuation_abstain():
    for word in ("xyzabcq","record","adult","speech","a-b","123"):
        assert spelling_stress(word)==[]
    user,_=pair();user["words"][3]["text"]="(Developing),"
    r=word_stress(user,3)
    assert r["spans"]==[(3,6,1)]
    assert user["words"][3]["text"][3:6]=="vel"
