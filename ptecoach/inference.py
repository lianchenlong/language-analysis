import gc
import os
from pathlib import Path

import numpy as np

from .audio import SAMPLE_RATE
from .models import model_status
from .paths import models_dir

_DLL_HANDLES = []


def setup_dlls():
    """Allow CTranslate2 to use CUDA DLLs shipped with a CUDA-enabled torch wheel."""
    import torch
    directory = Path(torch.__file__).parent / "lib"
    if os.name == "nt" and directory.is_dir():
        _DLL_HANDLES.append(os.add_dll_directory(str(directory)))
        os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")


def detect_speech(samples):
    import onnxruntime as ort
    if not model_status("vad"):
        raise ValueError("Silero 模型尚未准备，请先打开「模型管理」。")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(models_dir() / "vad" / "silero_vad.onnx"),
                                   sess_options=options, providers=["CPUExecutionProvider"])
    state = np.zeros((2, 1, 128), dtype=np.float32)
    context = np.zeros((1, 64), dtype=np.float32)
    probabilities = []
    for start in range(0, len(samples), 512):
        chunk = samples[start:start + 512]
        if len(chunk) < 512:
            chunk = np.pad(chunk, (0, 512 - len(chunk)))
        chunk = chunk.reshape(1, -1)
        inputs = np.concatenate([context, chunk], axis=1)
        out, state = session.run(None, {"input": inputs, "state": state, "sr": np.array(SAMPLE_RATE, dtype=np.int64)})
        context = inputs[:, -64:]
        probabilities.append(float(out[0][0]))
    # Hysteresis, no padding: measurements retain all inter-utterance gaps.
    regions = []
    active = None
    silence_start = None
    duration = len(samples) / SAMPLE_RATE
    for i, probability in enumerate(probabilities):
        position = i * 512 / SAMPLE_RATE
        if active is None and probability >= 0.5:
            active = position
        if active is not None:
            if probability < 0.35:
                if silence_start is None:
                    silence_start = position
                if position - silence_start >= 0.16:
                    if silence_start - active >= 0.12:
                        regions.append({"start": round(active, 3), "end": round(silence_start, 3)})
                    active = silence_start = None
            else:
                silence_start = None
    if active is not None and duration - active >= 0.12:
        regions.append({"start": round(active, 3), "end": round(silence_start or duration, 3)})
    return regions


def transcribe(samples, progress, force_cpu=False, *, resources=None):
    from faster_whisper import WhisperModel
    import ctranslate2
    if not resources or "whisper" not in resources:
        setup_dlls()
    if not model_status("whisper"):
        raise ValueError("转写模型尚未准备。")
    device = "cuda" if not force_cpu and ctranslate2.get_cuda_device_count() else "cpu"
    warning = None
    for attempt in range(2):
        model = None
        try:
            progress("英语转写", f"{device.upper()} · large-v3", None)
            if resources is not None and resources.get("whisper_device") == device:
                model = resources["whisper"]
            else:
                model = WhisperModel(str(models_dir() / "whisper"), device=device,
                                     compute_type="int8_float16" if device == "cuda" else "int8",
                                     cpu_threads=min(12, os.cpu_count() or 4), local_files_only=True)
                if resources is not None:
                    resources.update(whisper=model, whisper_device=device)
            segments, info = model.transcribe(samples, language="en", word_timestamps=True,
                                             vad_filter=False, condition_on_previous_text=False,
                                             beam_size=5, temperature=0)
            words, texts = [], []
            for segment in segments:
                if segment.no_speech_prob > 0.8:
                    continue
                texts.append(segment.text.strip())
                for word in segment.words or []:
                    words.append({"text": word.word.strip(), "start": round(float(word.start), 3),
                                  "end": round(float(word.end), 3), "probability": round(float(word.probability), 4),
                                  "timing": "asr"})
                progress("英语转写", f"已处理 {min(segment.end, len(samples) / SAMPLE_RATE):.1f} 秒", float(min(1, segment.end * SAMPLE_RATE / len(samples))))
            return " ".join(texts), words, device, warning
        except Exception as error:
            if device == "cuda":
                warning = f"GPU 转写不可用，已回退 CPU：{type(error).__name__}: {str(error)[:180]}"
                progress("切换 CPU", warning, None)
                device = "cpu"
            else:
                raise
        finally:
            del model
            if resources is None:
                gc.collect()
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()


def ctc_align(log_probs, tokens, blank):
    """Viterbi forced alignment with blank and repeated-token constraints."""
    if not tokens:
        raise ValueError("空音素序列")
    extended = [blank]
    for token in tokens:
        extended.extend([token, blank])
    states = len(extended)
    frames = len(log_probs)
    if frames < len(tokens):
        raise ValueError("录音不足以对齐目标音素")
    previous = np.full(states, -np.inf, dtype=np.float32)
    previous[0] = log_probs[0, blank]
    previous[1] = log_probs[0, tokens[0]]
    back = np.zeros((frames, states), dtype=np.int8)
    skip_allowed = np.array([i > 1 and extended[i] != blank and extended[i] != extended[i - 2]
                             for i in range(states)])
    for t in range(1, frames):
        stay = previous
        step = np.r_[-np.inf, previous[:-1]]
        skip = np.r_[-np.inf, -np.inf, previous[:-2]]
        skip = np.where(skip_allowed, skip, -np.inf)
        choices = np.stack([stay, step, skip])
        best = np.argmax(choices, axis=0)
        back[t] = best
        previous = choices[best, np.arange(states)] + log_probs[t, extended]
    state = states - 1 if previous[-1] > previous[-2] else states - 2
    score = float(previous[state])
    if not np.isfinite(score):
        raise ValueError("音素对齐失败")
    path = [state]
    for t in range(frames - 1, 0, -1):
        state -= int(back[t, state])
        path.append(state)
    path.reverse()
    intervals = []
    for i in range(len(tokens)):
        positions = np.flatnonzero(np.asarray(path) == 2 * i + 1)
        if not len(positions):
            raise ValueError("音素对齐缺少帧")
        intervals.append((int(positions[0]), int(positions[-1]) + 1))
    return intervals, score / frames


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def dense_phone_alignment(log_probs, tokens, ctc_intervals, blank):
    """Monotonic phone-state alignment after removing the CTC blank channel.

    CTC spike widths are not phone durations. This second path allocates acoustic
    frames to ordered phone states, bounded by the independent CTC peak anchors.
    It is an approximate segmentation, and is not a phonetic ground truth.
    """
    first, last = ctc_intervals[0][0], ctc_intervals[-1][1]
    logits = log_probs[first:last].copy()
    logits[:, blank] = -np.inf
    maximum = logits.max(axis=1, keepdims=True)
    norm = maximum + np.log(np.exp(logits - maximum).sum(axis=1, keepdims=True))
    emission = logits[:, tokens] - norm
    # Three-frame average dampens the peaky CTC evidence without changing time.
    if len(emission) >= 3:
        padded = np.pad(emission, ((1, 1), (0, 0)), mode="edge")
        emission = (padded[:-2] + padded[1:-1] + padded[2:]) / 3
    centers = np.array([(a + b - 1) / 2 - first for a, b in ctc_intervals])
    frames, states = emission.shape
    if frames < states:
        return ctc_intervals
    previous = np.full(states, -np.inf)
    previous[0] = emission[0, 0]
    back = np.zeros((frames, states), dtype=np.uint8)
    lower = np.r_[0, centers[:-1]]
    upper = np.r_[centers[1:], frames - 1]
    for frame in range(1, frames):
        step = np.r_[-np.inf, previous[:-1]]
        advance = step > previous
        best = np.maximum(previous, step) + emission[frame]
        # A phone may not wander beyond its immediate neighbor's anchor.
        best[(frame < lower - 1) | (frame > upper + 1)] = -np.inf
        back[frame] = advance.astype(np.uint8)
        previous = best
    if not np.isfinite(previous[-1]):
        return ctc_intervals
    state, path = states - 1, [states - 1]
    for frame in range(frames - 1, 0, -1):
        state -= int(back[frame, state])
        path.append(state)
    path = np.array(path[::-1])
    output = []
    for state in range(states):
        indices = np.flatnonzero(path == state)
        if not len(indices):
            return ctc_intervals
        output.append((first + int(indices[0]), first + int(indices[-1]) + 1))
    return output


def setup_espeak():
    import espeakng_loader
    import shutil
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    from .paths import data_dir
    # eSpeak's C runtime cannot open UTF-8 Chinese paths on Windows.
    # Materialize its read-only dictionary in the user's app-data directory.
    dictionary = data_dir() / "engines" / "espeak-ng-data"
    if not (dictionary / "phontab").exists():
        shutil.copytree(espeakng_loader.get_data_path(), dictionary, dirs_exist_ok=True)
    dictionary_path = str(dictionary)
    if os.name == "nt" and not dictionary_path.isascii():
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(dictionary_path, buffer, len(buffer)):
            dictionary_path = buffer.value
        if not dictionary_path.isascii():
            raise RuntimeError("eSpeak 需要可用的短路径。请通过 PTECOACH_HOME 设置 ASCII 数据目录。")
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(dictionary_path)
    return dictionary_path


def phoneme_evidence(samples, words, progress, force_cpu=False, *, resources=None):
    import torch
    from transformers import Wav2Vec2ForCTC, Wav2Vec2FeatureExtractor
    from phonemizer.backend import EspeakBackend
    from phonemizer.separator import Separator
    import json

    if not model_status("phoneme"):
        raise ValueError("音素模型尚未准备。")
    root = models_dir() / "phoneme"
    vocab = json.loads((root / "vocab.json").read_text("utf-8"))
    from .phone_evidence import (segment_stats, phone_edits, supported_distance,
                                 MAX_GROUP_SECONDS, MAX_GROUP_WORDS)
    inverse = {v: k for k, v in vocab.items()}
    separator = Separator(phone=" ", word=" | ", syllable="")
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    device = "cuda" if not force_cpu and torch.cuda.is_available() else "cpu"
    if resources is not None and "phoneme" in resources:
        extractor, model, backends, stress_backends = resources["phoneme"]
    else:
        setup_espeak()
        backends, stress_backends = [
            [EspeakBackend(lang, preserve_punctuation=False, with_stress=stress) for lang in ("en-us", "en-gb")]
            for stress in (False, True)]
        extractor = Wav2Vec2FeatureExtractor.from_pretrained(str(root), local_files_only=True)
        model = Wav2Vec2ForCTC.from_pretrained(str(root), local_files_only=True).eval()
        if resources is not None:
            resources["phoneme"] = extractor, model, backends, stress_backends
    try:
        model = model.to(device)
    except RuntimeError:
        if device != "cuda":
            raise
        device = "cpu"
        model = model.cpu()
        torch.cuda.empty_cache()
        progress("音素分析", "GPU 加载失败，音素模型已回退 CPU。", None)
    blank = model.config.pad_token_id
    phones_only = {i for i, token in inverse.items() if i != blank and not token.startswith("<") and token != "|"}
    # Bounded chunks; avoids quadratic transformer memory use on long recordings.
    whole = bool(words and words[0].get("whole_reading"))
    if whole and (len(samples) > MAX_GROUP_SECONDS*SAMPLE_RATE or len(words) > MAX_GROUP_WORDS
                  or not all(w.get("whole_reading") for w in words)):
        raise ValueError("Invalid whole-reading phone window")
    groups, group = [], []
    for word in words:
        if not whole and group and (
                word["end"] - group[0]["start"] > MAX_GROUP_SECONDS or len(group) >= MAX_GROUP_WORDS
                or word["start"] - group[-1]["end"] > 0.5
                or word.get("target_text") or group[-1].get("target_text")
                or word.get("index", 0) > group[-1].get("index", 0) + 1):
            groups.append(group)
            group = []
        group.append(word)
    if group:
        groups.append(group)
    result = []
    for number, group in enumerate(groups):
        alternate = group[0].get("target_text")
        padding = 0 if alternate else .12
        start = 0. if whole else max(0, group[0]["start"] - padding)
        end = len(samples) / SAMPLE_RATE if whole else min(len(samples) / SAMPLE_RATE, group[-1]["end"] + padding)
        clip = samples if whole else samples[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)]
        if len(clip) < 640:
            continue
        inputs = extractor(clip, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_values.to(device)
        try:
            with torch.inference_mode():
                logits = model(inputs).logits[0].float().log_softmax(-1).cpu().numpy()
        except RuntimeError:
            if device != "cuda":
                raise
            device = "cpu"
            model = model.cpu()
            inputs = inputs.cpu()
            torch.cuda.empty_cache()
            progress("音素分析", "GPU 内存不足，音素模型已回退 CPU。", None)
            with torch.inference_mode():
                logits = model(inputs).logits[0].float().log_softmax(-1).numpy()
        # Both readings of a local substitution use exactly the same frames.
        hypotheses = [("asr", [word["text"] for word in group])]
        if alternate:
            hypotheses.append(("target", [alternate]))
        for hypothesis, texts in hypotheses:
            alternatives = [[p.strip().replace("|", "").split() for p in backend.phonemize(texts, separator=separator, strip=True)]
                            for backend in backends]
            stress_alternatives = [[p.strip().replace("|", "").split()
                                    for p in backend.phonemize(texts, separator=separator, strip=True)]
                                   for backend in stress_backends]
            if any(len(variant) != len(texts) for variant in alternatives + stress_alternatives):
                continue
            paths = []
            for variant in alternatives:
                flat = [phone for phones in variant for phone in phones]
                if not all(variant) or any(phone not in vocab for phone in flat):
                    paths.append(None)
                    continue
                try:
                    intervals, score = ctc_align(logits, [vocab[p] for p in flat], blank)
                    paths.append((intervals, score))
                except ValueError:
                    paths.append(None)
            valid = [i for i in range(len(paths)) if paths[i]]
            if not valid:
                continue
            best = max(valid, key=lambda i: paths[i][1])
            intervals, score = paths[best]
            flat_tokens = [vocab[p] for phones in alternatives[best] for p in phones]
            dense_intervals = dense_phone_alignment(logits, flat_tokens, intervals, blank)
            offset = 0
            seconds_per_frame = (end - start) / len(logits)
            greedy = logits.argmax(-1)
            # Effective acoustic frame geometry; keep old word-level values for
            # compatibility, store precise phone evidence separately.
            receptive, stride = 1, 1
            for kernel, step in zip(model.config.conv_kernel, model.config.conv_stride):
                receptive += (kernel - 1) * stride
                stride *= step
            for index, word in enumerate(group):
                phones = alternatives[best][index]
                if not phones:
                    continue
                bounds = intervals[offset:offset + len(phones)]
                dense_bounds = dense_intervals[offset:offset + len(phones)]
                offset += len(phones)
                first, last = bounds[0][0], bounds[-1][1]
                observed_ids = []
                previous = None
                for token in greedy[first:last]:
                    if token != previous and token != blank:
                        observed_ids.append(int(token))
                    previous = token
                observed = [inverse[token] for token in observed_ids if not inverse[token].startswith("<")]
                expected = [variant[index] for variant in alternatives]
                distances = [edit_distance(observed, option) / max(len(option), 1) for option in expected]
                difference = min(distances)
                # Bound free decoding by neighboring words, not by the target's
                # first/last non-blank spikes (which would hide edge insertions).
                lo, hi = 0, len(logits)
                if index:
                    lo = (intervals[offset-len(phones)-1][1] + first)//2
                elif not whole:
                    lo = min(first, max(0, round((word["start"]-start)/seconds_per_frame)))
                if offset < len(intervals):
                    hi = (last + intervals[offset][0])//2
                elif not whole:
                    hi = max(last, round((word["end"]-start)/seconds_per_frame))
                decoded = [inverse[int(t)] for k, t in enumerate(greedy[lo:hi], lo)
                           if (k == lo or t != greedy[k-1]) and t in phones_only]
                weighted, edits = phone_edits(phones, decoded)
                supported = supported_distance(expected, observed, decoded)
                stress_tokens = stress_alternatives[best][index]
                stress_matches = [p.replace("ˈ", "").replace("ˌ", "") for p in stress_tokens] == phones
                phone_spans = []
                for p, (a, b) in enumerate(dense_bounds):
                    center_a = start + (a * stride + receptive / 2) / SAMPLE_RATE
                    center_b = start + ((b - 1) * stride + receptive / 2) / SAMPLE_RATE
                    token = phones[p]
                    spike_a, spike_b = bounds[p]
                    confidence = float(np.exp(np.max(logits[spike_a:spike_b, vocab[token]])))
                    label = stress_tokens[p] if stress_matches else token
                    gap, posterior, rival = segment_stats(logits[a:b], vocab[token], phones_only)
                    phone_spans.append({
                        "phone": token, "stress": 1 if "ˈ" in label else 2 if "ˌ" in label else 0,
                        "start": round(max(start, center_a - stride / SAMPLE_RATE / 2), 4),
                        "end": round(min(end, center_b + stride / SAMPLE_RATE / 2), 4),
                        "confidence": round(confidence, 4),
                        "log_margin": gap, "mean_log_posterior": posterior,
                        "competitor": inverse.get(rival), "frames": b-a,
                        "segmentation": "blank-normalized monotonic acoustic path; CTC-anchored",
                    })
                result.append({
                    "word": texts[index], **({"alternative": "whole" if whole else hypothesis} if whole or alternate else {}),
                    "supported_distance": supported,
                    "decoded": decoded, "feature_distance": weighted, "edits": edits, "start": round(start + first * seconds_per_frame, 3),
                    "end": round(start + last * seconds_per_frame, 3),
                    "expected": [" ".join(option) for option in expected],
                    "observed": " ".join(observed), "difference": round(difference, 3),
                    "alignment_score": round(score, 3), "device": device,
                    "word_index": word.get("index"),
                    "phone_spans": phone_spans, "stress_tokens_matched": stress_matches,
                    "reference_accent": ("en-us", "en-gb")[best], "phone_evidence_revision": "nuclei-1",
                    # Avoid presenting very short function-word variation as a diagnosis.
                    "candidate": bool(not whole and not alternate and min(map(len, expected)) >= 3 and difference >= 0.5
                                      and (word.get("probability") or 0) >= 0.65),
                })
        progress("音素证据", f"片段 {number + 1}/{len(groups)} · {device.upper()}", (number + 1) / max(len(groups), 1))
    del model
    if resources is None:
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return result, device
