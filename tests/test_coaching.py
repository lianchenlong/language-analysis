import copy
import json
from types import SimpleNamespace

import numpy as np
import pytest

from ptecoach.coaching import (lexical_profile, function_profile, add_coaching, compare_practice,
                               lesson, is_nucleus)
from ptecoach.inference import dense_phone_alignment
from ptecoach.audio import pcm_to_int16


def lexical_fixture(durations=(.08, .08), amplitudes=(.1, .1), f0=(None, None), confidence=.9):
    total = sum(durations) + .2
    samples = np.zeros(round(total * 16000), np.float32)
    spans, pitch, start = [], [], .1
    for i, (duration, amplitude) in enumerate(zip(durations, amplitudes)):
        end = start + duration
        t = np.arange(round((end - start) * 16000)) / 16000
        a, b = round(start * 16000), round(end * 16000)
        samples[a:b] = amplitude * np.sin(2 * np.pi * 200 * np.arange(b-a) / 16000)
        spans.append({"phone": "eɪ" if i == 0 else "ə", "stress": 1 if i == 0 else 0,
                      "start": start, "end": end, "confidence": confidence})
        pitch += [{"t": float(x), "hz": f0[i]} for x in np.arange(start + .01, end, .02)]
        start = end
    row = {"index": 0, "text": "paper", "start": .1, "end": start, "quality": "aligned",
           "dictionary": {"stress_patterns": ["1-0"]}}
    evidence = {"phone_evidence_revision": "nuclei-1", "phone_spans": spans,
                "stress_tokens_matched": True, "word_index": 0}
    return row, evidence, samples, pitch


def test_flat_duration_energy_is_observation_not_correctness_score():
    args = lexical_fixture()
    p = lexical_profile(*args)
    assert p["status"] == "measured"
    assert p["candidate"]
    assert p["contrast"]["duration_ratio"] == pytest.approx(1)
    assert p["contrast"]["energy_difference_db"] == pytest.approx(0, abs=.1)
    assert p["nuclei"][0]["duration_ms"] == 80
    assert "score" not in p


def test_duration_intensity_and_pitch_contribute_separately():
    assert not lexical_profile(*lexical_fixture((.16,.08),(.2,.1)))["candidate"]
    p = lexical_profile(*lexical_fixture(f0=(240,180)))
    assert p["contrast"]["duration_energy_similar"]
    assert not p["candidate"]
    assert "音高" in p["reason"]


def test_low_confidence_single_spike_and_ambiguous_stress_abstain():
    assert not lexical_profile(*lexical_fixture(confidence=.1))["candidate"]
    assert lexical_profile(*lexical_fixture((.02,.02)))["status"] == "uncertain"
    row,evidence,samples,pitch = lexical_fixture()
    row["dictionary"]["stress_patterns"] = ["1-0", "0-1"]
    p = lexical_profile(row,evidence,samples,pitch)
    assert p["status"] == "unavailable" and not p["candidate"]


def test_no_audio_does_not_invent_nuclei_measurements():
    row,evidence,_,pitch=lexical_fixture()
    p=lexical_profile(row,evidence,None,pitch)
    assert p["status"]=="unavailable" and p["contrast"] is None
    assert is_nucleus("əl") and not is_nucleus("t")


def test_stress_position_cue_requires_three_cues_and_not_boundary():
    p=lexical_profile(*lexical_fixture((.08,.16),(.1,.2),(160,220)))
    assert p["candidate"] and p["prominent_index"]==1 and p["primary_index"]==0
    for args in [lexical_fixture((.08,.16),(.1,.2),(None,None)),
                 lexical_fixture((.08,.16),(.1,.1),(160,220)),
                 lexical_fixture((.08,.08),(.1,.2),(160,220))]:
        assert lexical_profile(*args)["prominent_index"] is None
    row,evidence,samples,pitch=lexical_fixture((.08,.16),(.1,.2),(160,220))
    row["boundary"]=True
    assert lexical_profile(row,evidence,samples,pitch)["prominent_index"] is None


def test_stress_shift_content_context_focus_and_text_mismatch_gates():
    row,evidence,samples,pitch=lexical_fixture((.08,.16),(.1,.2),(160,220))
    row["boundary"]=False
    result={"words":[{"text":"paper"}],"word_timing":[row],"phonemes":[evidence],
            "acoustics":{"pitch":pitch},"phrasing":{"annotations":{},"syntax":{"pos":{"0":"NOUN"}}},
            "issues":[]}
    measured=add_coaching(result,samples)
    assert measured["coaching"]["words"][0]["prominent_index"]==1
    assert any(i["category"]=="stress_contrast" and "位置" in i["title"] for i in measured["issues"])
    measured["intentional_focus"]=[0]
    assert not add_coaching(measured)["coaching"]["words"][0]["candidate"]
    measured["intentional_focus"]=[]
    assert add_coaching(measured)["coaching"]["words"][0]["candidate"]
    measured["phrasing"]["syntax"]["pos"]["0"]="AUX"
    assert not add_coaching(measured)["coaching"]["words"][0]["candidate"]
    measured["phrasing"]["syntax"]["pos"]["0"]="NOUN"
    measured["text_comparison"]={"matched":False}
    assert not add_coaching(measured)["coaching"]["words"][0]["candidate"]


def test_single_nucleus_weak_strong_variants_do_not_block_context_measurement():
    row,evidence,samples,pitch=lexical_fixture((.1,),(.1,),(160,))
    row["text"]="to";row["dictionary"]["stress_patterns"]=["0","1"]
    evidence["stress_tokens_matched"]=False
    item=lexical_profile(row,evidence,samples,pitch)
    assert item["status"]=="measured" and item["primary_index"] is None
    assert item["patterns"]==["0","1"] and item["nuclei"][0]["stress"] is None
    assert not item["candidate"] and item["contrast"] is None
    evidence["phone_spans"][0]["confidence"]=.1
    assert lexical_profile(row,evidence,samples,pitch)["status"]=="uncertain"


def function_fixture():
    words = ["the", "children", "love", "books"]
    rows = [{"index":i,"text":word,"quality":"aligned","boundary":i==3,
             "start":i,"end":i+.5,"dictionary":{"stress_patterns":["1"]}} for i,word in enumerate(words)]
    profiles = {i:{"word_index":i,"status":"measured","primary_index":0,
                    "nuclei":[{"duration_ms":180 if i==0 else 100,"energy_dbfs":-19 if i==0 else -20}]}
                for i in range(4)}
    result={"id":"parent","words":[{"text":w} for w in words],"word_timing":rows,
            "phrasing":{"syntax":{"pos":{"0":"DET","1":"NOUN","2":"VERB","3":"NOUN"}},"boundaries":[]},
            "text_comparison":{"matched":True}}
    return result,rows,profiles


def test_function_comparison_is_contextual_and_abstains_for_focus():
    result,rows,profiles=function_fixture()
    item=function_profile(result,rows[0],profiles)
    assert item["candidate"] and item["comparison"]["duration_ratio"] == 1.8
    result["intentional_focus"]=[0]
    assert not function_profile(result,rows[0],profiles)["candidate"]
    result["intentional_focus"]=[]
    rows[0]["boundary"]=True
    assert not function_profile(result,rows[0],profiles)["candidate"]


def test_can_noun_not_weak_auxiliary_and_missing_context_no_numeric_claim():
    result,rows,profiles=function_fixture()
    rows[0]["text"]="can"
    result["phrasing"]["syntax"]["pos"]["0"]="NOUN"
    assert function_profile(result,rows[0],profiles) is None
    rows[0]["text"]="the"
    result["phrasing"]["syntax"]["pos"]["0"]="DET"
    p=function_profile(result,rows[0],{0:profiles[0],1:profiles[1]})
    assert p["comparison"] is None and not p["candidate"]


def test_dense_alignment_uses_blank_frames_not_peak_width():
    # Three phone identities occupy 3/5/4 frames. CTC peaks are each one frame.
    log=np.full((12,4),-7.,dtype=np.float32)
    log[:,0]=-.01
    log[:3,1]=-1
    log[3:8,2]=-1
    log[8:,3]=-1
    bounds=dense_phone_alignment(log,[1,2,3],[(1,2),(5,6),(10,11)],0)
    lengths=[b-a for a,b in bounds]
    assert max(lengths)>1 and len(set(lengths))>1
    assert all(a[1] <= b[0] for a,b in zip(bounds,bounds[1:]))


@pytest.mark.parametrize("fmt,values",[
    ("Float",np.array([-.5,.0,.5],dtype="<f4")),
    ("Int32",np.array([-1073741824,0,1073741824],dtype="<i4")),
    ("UInt8",np.array([64,128,192],dtype="u1")),
])
def test_record_pcm_conversion(fmt, values):
    converted=np.frombuffer(pcm_to_int16(values.tobytes(),fmt,1),dtype="<i2")
    assert np.array_equal(converted,[-16384,0,16384])


def test_record_frame_truncation_and_nan():
    raw=np.array([.1,np.nan,np.inf,-np.inf],dtype="<f4").tobytes()+b"x"
    values=np.frombuffer(pcm_to_int16(raw,"Float",2),dtype="<i2")
    assert list(values[1:])==[0,32767,-32768]


def test_practice_requires_same_text_and_matching_evidence():
    result,rows,_=function_fixture()
    parent=copy.deepcopy(result)
    parent["coaching"]={"words":[{"word_index":1,"status":"measured","patterns":["1-0"],
                                  "nuclei":[{},{}],"contrast":{"duration_ratio":1.,"energy_difference_db":0.}}]}
    child=copy.deepcopy(parent)
    child["coaching"]["words"][0]["contrast"]={"duration_ratio":1.3,"energy_difference_db":2.}
    assignment={"parent_id":"parent","first":0,"last":3,"target_index":1,"kind":"stress_contrast"}
    comparison=compare_practice(parent,child,assignment)
    assert comparison["comparable"] and comparison["measures"]["duration_ratio"]["after"]==1.3
    child["words"][1]["text"]="people"
    assert not compare_practice(parent,child,assignment)["comparable"]


def test_manual_focus_toggle_restores_original_candidate():
    row,e,s,pitch=lexical_fixture()
    row.update(boundary=False)
    result={"id":"p","words":[{"text":"paper"}],"word_timing":[row],"phonemes":[e],
            "acoustics":{"pitch":pitch},"phrasing":{"annotations":{}},"issues":[]}
    before=add_coaching(result,s)
    assert before["coaching"]["words"][0]["candidate"]
    before["intentional_focus"]=[0]
    focused=add_coaching(before)
    assert not focused["coaching"]["words"][0]["candidate"]
    focused["intentional_focus"]=[]
    after=add_coaching(focused)
    assert after["coaching"]["words"][0]["candidate"]
    assert json.loads(json.dumps(after,allow_nan=False))==after


def test_reference_mismatch_never_calls_phoneme_model(monkeypatch):
    import ptecoach.inference
    from ptecoach.coaching import refresh_coaching
    def forbidden(*a,**kw):raise AssertionError("model should not run")
    monkeypatch.setattr(ptecoach.inference,"phoneme_evidence",forbidden)
    result={"words":[],"word_timing":[],"issues":[],"phrasing":{"annotations":{}},
            "text_comparison":{"matched":False}}
    enriched=refresh_coaching(result,np.zeros(16000))
    assert enriched["coaching"]["counts"]["contrast_review"]==0
    assert "原文" in enriched["coaching"]["notes"][-1]


def test_report_keeps_text_comparison_with_unmeasured_function_word():
    from ptecoach.report import report_html
    r={"id":"p","created":"2026-12-02","audio":{"name":"test.wav","duration":1},
       "words":[],"metrics":{},"issues":[],"reference":"","transcript":"",
       "text_comparison":{"status":"原文对照保持"},"coaching":{"words":[],"notes":[],
       "function_words":[{"word":"to","comparison":None,"weak_reference":"tə","strong_reference":"tuː",
                          "reason":"不足","guidance":"练短语"}]}}
    html=report_html(r)
    assert "原文对照保持" in html and "参照不足" in html
