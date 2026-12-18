"""A single monotonic acoustic clock, separate from the original ASR timestamps."""
import copy
import gc
import json
import re
import unicodedata

import numpy as np

from .audio import SAMPLE_RATE
from .inference import ctc_align
from .models import MODELS, model_status
from .paths import models_dir

REVISION = "ctc-word-2"


def alignment_groups(words, maximum=18):
    """Prefer a natural gap/sentence over cutting a connected word sequence."""
    groups=[]
    first=0
    while first<len(words):
        if words[first].get("start") is None or words[first].get("end") is None or not spoken_form(words[first]["text"]):
            first+=1
            continue
        end=first+1
        while end<len(words):
            w=words[end]
            if (w.get("start") is None or w.get("end") is None or not spoken_form(w["text"])
                    or w["end"]-words[first]["start"]>maximum
                    or w["start"]-words[end-1]["end"]>1.5):
                break
            end+=1
        if end<len(words) and end-first>1 and words[end].get("end") is not None and words[end]["end"]-words[first]["start"]>maximum:
            choices=[k for k in range(first+1,end+1)
                     if words[k-1]["end"]-words[first]["start"]>=maximum/2]
            if choices:
                def rank(k):
                    gap=(words[k].get("start") or words[k-1]["end"])-words[k-1]["end"] if k<len(words) else 0
                    return (bool(re.search(r"[.!?;]$",words[k-1]["text"])),round(max(0,gap),2),k)
                end=max(choices,key=rank)
        groups.append(list(range(first,end)))
        first=end
    return groups


def spoken_form(text):
    from num2words import num2words
    text = unicodedata.normalize("NFKD", text.replace("’", "'"))
    def number(match):
        value = match.group()
        try:
            if len(value) > 12:
                return " ".join(num2words(int(d)) for d in value if d.isdigit())
            return num2words(float(value) if "." in value else int(value))
        except (ValueError, OverflowError):
            return ""
    text = re.sub(r"\d+(?:\.\d+)?", number, text)
    return re.sub(r"[^A-Z' ]", "", text.upper().replace("-", " ")).strip()


def frame_geometry(config):
    """Output frame center and stride in input samples, not duration / frames."""
    field, stride = 1, 1
    for kernel, step in zip(config.conv_kernel, config.conv_stride):
        field += (kernel - 1) * stride
        stride *= step
    return field, stride


def force_align(samples, words, progress=lambda *a: None, force_cpu=False, *, segments=None, resources=None):
    import torch
    from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC, Wav2Vec2Config
    output = [dict(index=i, text=w["text"], start=w.get("start"), end=w.get("end"),
                   method="unavailable" if segments else "asr_fallback", confidence=None, status="未完成声学对齐")
              for i, w in enumerate(words)]
    meta = {"revision": REVISION, "model": MODELS["aligner"]["revision"], "aligned": 0,
            "total": len(words), "warnings": [], "status": "complete"}
    if not words:
        return output, meta
    words = copy.deepcopy(words)
    # Edited words have no published timestamp. Give the aligner chunk anchors
    # only; actual returned boundaries must still come from acoustic evidence.
    duration = len(samples) / SAMPLE_RATE
    i = 0
    while not segments and i < len(words):
        if words[i].get("start") is not None and words[i].get("end") is not None:
            i += 1
            continue
        first = i
        while i < len(words) and (words[i].get("start") is None or words[i].get("end") is None):
            i += 1
        left = words[first - 1]["end"] if first else 0.
        right = words[i]["start"] if i < len(words) else duration
        for j in range(first, i):
            words[j]["start"] = left + (right - left) * (j - first) / (i - first)
            words[j]["end"] = left + (right - left) * (j - first + 1) / (i - first)
    if not model_status("aligner"):
        meta.update(status="unavailable", warnings=["未完成声学对齐" if segments else "对齐模型未准备，保留原转写时间估计。"])
        return output, meta
    root = models_dir() / "aligner"
    vocab = json.loads((root / "vocab.json").read_text("utf8"))
    device = "cuda" if torch.cuda.is_available() and not force_cpu else "cpu"
    torch.set_num_threads(8)
    if resources is not None and "aligner" in resources:
        extractor, model = resources["aligner"]
    else:
        extractor = Wav2Vec2FeatureExtractor.from_pretrained(str(root), local_files_only=True)
        config = Wav2Vec2Config.from_pretrained(str(root), local_files_only=True)
        # Inference does not use training-time SpecAugment or its random mask vector.
        config.mask_time_prob = config.mask_feature_prob = 0.
        config.apply_spec_augment = False
        model = Wav2Vec2ForCTC.from_pretrained(str(root), config=config, local_files_only=True).eval()
        if resources is not None:
            resources["aligner"] = extractor, model
    try:
        model.to(device)
    except RuntimeError:
        device = "cpu"
        model.cpu()
        meta["warnings"].append("对齐模型加载 GPU 失败，使用 CPU。")
    field, stride = frame_geometry(model.config)
    blank = model.config.pad_token_id
    # A synthesis boundary is a hard limit, not a guessed word timestamp.
    if segments:
        groups = []
        previous_stop, previous_end = 0, 0.
        for segment in segments:
            first, stop = segment["first"], segment["stop"]
            left, right = segment["start"], min(duration, segment["end"])
            if not (previous_stop == first < stop <= len(words) and previous_end <= left < right):
                raise ValueError("Invalid synthesis segment")
            previous_stop, previous_end = stop, right
            if right-left > 30:
                meta["warnings"].append("合成片段过长，跳过逐词对齐。")
                continue
            indices = [i for i in range(first, stop) if spoken_form(words[i]["text"])]
            if indices:
                groups.append((indices, left, right))
        if previous_stop != len(words):
            raise ValueError("Incomplete synthesis segments")
    else:
        groups = [(indices, None, None) for indices in alignment_groups(words)]
    for group_number, (indices, segment_start, segment_end) in enumerate(groups):
        if segment_start is not None:
            left, right = segment_start, segment_end
            clip = samples[round(left * SAMPLE_RATE):round(right * SAMPLE_RATE)]
        else:
            first, last = indices[0], indices[-1]
            # Bound chunks at gaps between neighboring ASR words, with context.
            left = max(0, words[first]["start"] - .4)
            right = min(duration, words[last]["end"] + .4)
            # Neighboring chunks must not both consume the same acoustic words.
            if first and words[first-1].get("end") is not None:
                left=max(left,(words[first-1]["end"]+words[first]["start"])/2)
            if last+1<len(words) and words[last+1].get("start") is not None:
                right=min(right,(words[last]["end"]+words[last+1]["start"])/2)
            clip = samples[int(left * SAMPLE_RATE):int(right * SAMPLE_RATE)]
        forms, tokens, ownership = [], [], []
        for idx in indices:
            form = spoken_form(words[idx]["text"]).replace(" ", "|")
            if tokens:
                tokens.append(vocab["|"])
                ownership.append(None)
            forms.append(form)
            for char in form:
                if char in vocab:
                    tokens.append(vocab[char])
                    ownership.append(idx if char != "|" else None)
        if len(clip) < field or not tokens:
            continue
        try:
            inputs = extractor(clip, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_values
            try:
                with torch.inference_mode():
                    logits = model(inputs.to(device)).logits[0].float().log_softmax(-1).cpu().numpy()
            except RuntimeError:
                if device == "cpu":
                    raise
                device = "cpu"
                model.cpu()
                torch.cuda.empty_cache()
                meta["warnings"].append("对齐 GPU 推理失败，已回退 CPU。")
                with torch.inference_mode():
                    logits = model(inputs).logits[0].float().log_softmax(-1).numpy()
            intervals, score = ctc_align(logits, tokens, blank)
            candidates = []
            for idx in indices:
                owned = [j for j, owner in enumerate(ownership) if owner == idx]
                if not owned:
                    continue
                a, b = intervals[owned[0]][0], intervals[owned[-1]][1]
                probabilities = [float(np.exp(np.max(logits[s:e, tokens[j]])))
                                 for j in owned for s, e in [intervals[j]]]
                confidence = float(np.mean(probabilities))
                # CTC non-blank spikes occur inside phones. Add modest edge context;
                # midpoint reconciliation below ensures there is no overlap.
                start = max(left, left + (a * stride + field / 2) / SAMPLE_RATE - .035)
                end = min(right, left + ((b - 1) * stride + field / 2) / SAMPLE_RATE + .045)
                status = "声学对齐" if confidence >= .5 else "对齐置信不足，需核查"
                candidates.append(dict(index=idx, text=words[idx]["text"], start=round(start, 4),
                                       end=round(end, 4), method="ctc_forced", confidence=round(confidence, 4),
                                       status=status, frame_ms=round(stride / SAMPLE_RATE * 1000, 2)))
            # Reject whole failed chunks rather than mixing unrelated clocks.
            trusted = [c for c in candidates if c["confidence"] >= .35]
            if len(candidates) != len(indices) or len(trusted) < .7 * len(indices):
                meta["warnings"].append(f"第 {group_number + 1} 段对齐证据不足，保留原时间。")
                continue
            for candidate in candidates:
                output[candidate["index"]] = candidate
        except (ValueError, RuntimeError) as error:
            meta["warnings"].append(f"第 {group_number + 1} 段对齐失败：{str(error)[:160]}")
        progress("逐词声学对齐", f"{group_number + 1}/{len(groups)} · {device.upper()}", (group_number + 1) / len(groups))
    # Do not cross unknown/untimed words or invent their intervals.
    for a, b in zip(output, output[1:]):
        if a["end"] is not None and b["start"] is not None and a["end"] > b["start"]:
            if a["start"] is not None and b["end"] is not None and a["start"] < b["end"]:
                boundary = min(b["end"], max(a["start"], (a["end"] + b["start"]) / 2))
                a["end"] = b["start"] = round(boundary, 4)
                a["status"] += "；相邻边界已协调"
                b["status"] += "；相邻边界已协调"
    meta["aligned"] = sum(w["method"] == "ctc_forced" for w in output)
    meta["device"] = device
    if meta["aligned"] < len(words):
        meta["status"] = "partial"
    del model
    if resources is None:
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return output, meta


def apply_alignment(result, samples, progress=lambda *a: None, force_cpu=False):
    result = copy.deepcopy(result)
    try:
        result["aligned_words"], result["alignment"] = force_align(
            samples, result["words"], progress, force_cpu, segments=result.get("synthesis_segments"))
    except Exception as error:
        result["alignment"] = {"revision": REVISION, "status": "unavailable", "warnings": [str(error)],
                               "aligned": 0, "total": len(result["words"])}
        result["aligned_words"] = []
    return result
