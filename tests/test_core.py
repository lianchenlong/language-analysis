import json
import socket
import wave
from pathlib import Path

import numpy as np
import pytest

from ptecoach.analysis import compare_text, fluency, revise, analyze, add_phoneme_issues
from ptecoach.audio import decode, quality, import_audio
from ptecoach.inference import ctc_align, edit_distance
from ptecoach.report import report_html, export_report
from ptecoach.store import Store


def make_wav(path, samples, rate=16000):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


@pytest.fixture
def base_result(tmp_path, monkeypatch):
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path / "data"))
    samples = np.zeros(32000)
    source = tmp_path / "中文静音.wav"
    make_wav(source, samples)
    return analyze(str(source), "", lambda *args: None, True)


def test_known_pause_and_rate():
    regions = [{"start": 1, "end": 3}, {"start": 4, "end": 7}]
    words = [{"text": w, "start": i + 1, "end": i + 1.5} for i, w in enumerate(["a", "short", "test"])]
    metrics, pauses, issues = fluency(regions, 8, words, "a short test")
    assert metrics["leading_silence"] == 1
    assert metrics["trailing_silence"] == 1
    assert metrics["speech_seconds"] == 5
    assert metrics["speech_rate_wpm"] == 30
    assert metrics["articulation_rate_wpm"] == 36
    assert metrics["pause_seconds"] == 1
    assert len(pauses) == 1
    assert issues[0]["kind"] == "客观测量"


def test_no_speech_has_no_fake_scores(base_result):
    assert "无法诊断" in base_result["status"]
    assert not base_result["words"]
    assert all(value is None for value in base_result["metrics"].values())
    assert not base_result["issues"]


def test_reference_mismatch_and_no_reference():
    assert compare_text("", "hello world")["matched"] is None
    assert compare_text("The cat sleeps.", "the cat sleeps")["matched"] is True
    assert compare_text("The cat sleeps.", "Economic policy changed dramatically.")["matched"] is False
    differences = compare_text("The cat sleeps.", "the dog sleeps")["differences"]
    assert differences[0]["label"] == "文字差异"


def test_ctc_repeated_token_requires_blank():
    # Greedy path a,blank,a,b. Consecutive a tokens cannot skip their blank.
    probabilities = np.array([[.05, .9, .05], [.9, .05, .05], [.05, .9, .05], [.05, .05, .9]])
    spans, score = ctc_align(np.log(probabilities), [1, 1, 2], 0)
    assert spans == [(0, 1), (2, 3), (3, 4)]
    assert np.isfinite(score)
    with pytest.raises(ValueError):
        ctc_align(np.log(probabilities[:1]), [1, 1], 0)


def test_chinese_path_decode_and_clipping(tmp_path):
    path = tmp_path / "中文录音.wav"
    make_wav(path, np.ones(16000))
    samples, info = decode(path)
    assert info["duration"] == 1
    assert quality(samples)["clipping_ratio"] == 1


def test_corrupt_audio_rejected(tmp_path):
    path = tmp_path / "broken.wav"
    path.write_bytes(b"not a wav")
    with pytest.raises(ValueError):
        decode(path)


def test_revision_keeps_original_and_does_not_invent_timing(base_result):
    base_result.update(original_transcript="hello world", transcript="hello world",
                       original_words=[{"text": "hello", "start": 0.1, "end": 0.6, "probability": .9},
                                       {"text": "world", "start": .8, "end": 1.3, "probability": .9}],
                       phonemes=[{"word": "world"}])
    result = revise(base_result, "hello beautiful world", "hello beautiful world")
    assert result["original_transcript"] == "hello world"
    assert result["words"][1]["start"] is None
    assert result["words"][2]["start"] == .8
    assert result["phonemes"] == []
    assert "beautiful" in report_html(result, interactive=True)


def test_history_roundtrip_safe_delete_and_export(base_result, tmp_path):
    source = tmp_path / "user-original.wav"
    source.write_bytes(b"keep")
    store = Store()
    store.save(base_result)
    assert store.get(base_result["id"]) == base_result
    # Crafted result paths must not influence deletion targets.
    base_result["audio"]["original_path"] = str(source)
    store.save(base_result)
    export_report(base_result, tmp_path / "report.json")
    assert json.loads((tmp_path / "report.json").read_text("utf-8"))["schema_version"] == base_result["schema_version"]
    store.delete(base_result["id"])
    assert source.exists()
    assert store.get(base_result["id"]) is None
    with pytest.raises(ValueError):
        store.delete("../../outside")


def test_html_escapes_input(base_result):
    base_result["audio"]["name"] = "<script>alert(1)</script>"
    assert "<script>" not in report_html(base_result)
    assert "&lt;script&gt;" in report_html(base_result)


def test_local_import_has_no_network(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network attempted")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    path = tmp_path / "sample.wav"
    make_wav(path, np.zeros(16000))
    samples, info = import_audio(str(path), tmp_path / "copy", lambda *args: None)
    assert len(samples) == 16000
    assert path.exists()


def test_edit_distance_variants():
    assert edit_distance(["h", "ə", "l", "oʊ"], ["h", "ə", "l", "oʊ"]) == 0
    assert edit_distance(["t", "i"], ["t", "ɪ"]) == 1


def test_unvalidated_phoneme_candidates_not_training_priorities(base_result):
    base_result["phonemes"] = [{"candidate": True}]
    add_phoneme_issues(base_result)
    assert base_result["issues"] == []


def test_short_vad_gap_does_not_split_fluency_run():
    metrics, pauses, _ = fluency([{"start": 0, "end": 1}, {"start": 1.2, "end": 3}], 3, [], "")
    assert pauses == []
    assert metrics["longest_run"] == 3
    assert metrics["speech_seconds"] == 2.8


def test_gpu_failure_retries_cpu(monkeypatch):
    import types
    import ptecoach.inference as inference
    import ctranslate2
    import faster_whisper
    calls = []
    class FakeWhisper:
        def __init__(self, path, device, **kwargs):
            calls.append(device)
            if device == "cuda":
                raise RuntimeError("simulated driver failure")
        def transcribe(self, samples, **kwargs):
            word = types.SimpleNamespace(word="hello", start=np.float32(0), end=np.float32(1),
                                         probability=np.float32(.9))
            segment = types.SimpleNamespace(no_speech_prob=0, text="hello", words=[word], end=1.)
            return iter([segment]), None
    monkeypatch.setattr(inference, "model_status", lambda key: True)
    monkeypatch.setattr(inference, "setup_dlls", lambda: None)
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeWhisper)
    text, words, device, warning = inference.transcribe(np.zeros(16000), lambda *a: None)
    assert calls == ["cuda", "cpu"]
    assert device == "cpu" and "回退" in warning
    json.dumps(words, allow_nan=False)
