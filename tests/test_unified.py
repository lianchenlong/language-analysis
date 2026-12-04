import copy
import json
from pathlib import Path
import numpy as np
import pytest
from ptecoach.audio_compare import trace, spectral_slice
from ptecoach.reference_audio import compare_reference, text_signature
from ptecoach.stress_marks import stress_reference, word_stress, stress_map, stress_html


def pair():
    user=json.loads((Path(__file__).parent/"fixtures/analysis.json").read_text("utf8"))
    reference=copy.deepcopy(user)
    reference["target_signature"]=text_signature(user)
    return user,reference


def test_overlay_normalizes_without_warp_and_keeps_gaps():
    a,b=pair()
    limits=(1.,5.)
    for p in b["acoustics"]["pitch"]:
        if p["hz"]: p["hz"]*=2
    for p in b["acoustics"]["energy"]:
        p["dbfs"]-=12
    for p in b["acoustics"]["waveform"]:
        p["hi"]*=.3;p["lo"]*=.3
    for kind in ("pitch","energy","waveform"):
        user=trace(a,kind,limits,relative=True)
        ref=trace(b,kind,limits,2.,True)
        assert np.allclose(np.array(user["x"])+2,ref["x"])
        assert np.allclose(user["y"],ref["y"],equal_nan=True)
        assert all(limits[0]<=x<=limits[1] for x in user["x"])
    original=trace(a,"energy",limits)
    assert original["baseline"] is None
    assert original["y"]==[p["dbfs"] for p in a["acoustics"]["energy"] if limits[0]<=p["t"]<=limits[1]]


def test_missing_signals_remain_missing():
    a,b=pair()
    a["acoustics"]["pitch"]=[{"t":1.,"hz":None},{"t":1.1,"hz":None}]
    assert trace(a,"pitch",(0,2),relative=True)["y"]==[]
    assert all(np.isnan(v) for v in trace(a,"pitch",(0,2))["y"])
    assert spectral_slice({"acoustics":{}},(0,2)) is None
    a["acoustics"]["waveform"]=[{"t":1,"hi":0,"lo":0}]
    assert trace(a,"waveform",(0,2),relative=True)["y"]==[0]


def test_spectrum_is_cropped_not_time_stretched():
    a,_=pair()
    spec=a["acoustics"]["spectrogram"]
    bounds=(2.,3.)
    selected=spectral_slice(a,bounds)
    indices=[i for i,t in enumerate(spec["times"]) if bounds[0]<=t<=bounds[1]]
    assert selected["data"]==spec["db"][indices[0]:indices[-1]+1]
    assert selected["width"]==pytest.approx(len(indices)*spec["hop_seconds"])
    assert selected["start"]==pytest.approx(spec["times"][indices[0]]-spec["hop_seconds"]/2)


def test_stress_primary_secondary_and_ambiguity_are_lexical():
    r=stress_reference({"stress_patterns":["0-1-0-0"]})
    assert r["badge"]=="〔2★/4〕"
    assert "第 2 音节" in r["summary"]
    assert "次重音第 1 音节" in stress_reference({"stress_patterns":["2-0-1"]})["summary"]
    variants=stress_reference({"stress_patterns":["1-0","0-1"]})
    assert variants["badge"]=="〔重音变体〕" and len(variants["patterns"])==2
    assert not stress_reference({"stress_patterns":["1"]})["available"]
    assert not stress_reference({"stress_patterns":["0-0","nonsense","1-1"]})["available"]


def test_stress_does_not_invent_spelling_split_or_mutate_history():
    a,_=pair();before=copy.deepcopy(a)
    r=word_stress(a,3)
    assert r["badge"]=="〔2★/4〕"
    assert stress_map(a)["3"]==r
    assert "developing" in stress_html(a,3) and "2★" in stress_html(a,3)
    assert a==before
    a["words"][3]["text"]="<script>"
    assert "<script>" not in stress_html(a,3)
