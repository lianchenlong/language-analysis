import copy
import json
import wave
from pathlib import Path
import numpy as np
import pytest
from ptecoach.clips import listening_bounds, extract_clip
from ptecoach.reference_audio import display_annotations


def test_tail_context_preserves_weak_sound_without_rewriting_measurements(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME",str(tmp_path/"data"))
    source=tmp_path/"tail.wav"
    audio=np.zeros(16000,dtype="<i2")
    audio[4000:8500]=800
    audio[8500:9200]=120  # Low-energy tail beyond the hypothetical model end.
    with wave.open(str(source),"wb") as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(audio.tobytes())
    r={"audio":{"duration":1.},"word_timing":[{"start":.25,"end":.53},{"start":.65,"end":.85}]}
    before=copy.deepcopy(r)
    a,b=listening_bounds(r,0,0)
    assert a==.225 and .575<=b<=.62
    path,start,end=extract_clip(source,a,b)
    with wave.open(str(path),"rb") as wav:
        recovered=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2")
    assert np.array_equal(recovered,audio[round(start*16000):round(end*16000)])
    assert np.count_nonzero(recovered==120)==700
    assert r==before
    assert listening_bounds(r,0,0,False)==(.25,.53)


def test_tail_does_not_consume_entire_following_short_word_or_exceed_file():
    r={"audio":{"duration":1.},"words":[{"start":0.,"end":.4},{"start":.4,"end":.44},{"start":.45,"end":1.}]}
    assert listening_bounds(r,0,0)==pytest.approx((0,.41))
    assert listening_bounds(r,2,2)[1]==1.
    assert listening_bounds(r,0,2)==(0,1.)


def test_every_eligible_issue_is_reachable_in_transcript_without_mutation():
    r=json.loads((Path(__file__).parent/"fixtures/analysis.json").read_text("utf8"))
    before=copy.deepcopy(r)
    notes=display_annotations(r)
    linked={n["issue_index"] for group in notes.values() for n in group if n["type"]=="issue_link"}
    assert linked==set(range(len(r["issues"])))
    assert r==before
