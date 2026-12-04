import copy
import difflib
import hashlib
import re
import time
import uuid
from datetime import datetime

import numpy as np
import psutil

from . import __version__
from .audio import import_audio, pitch_trace, quality, waveform
from .inference import detect_speech, phoneme_evidence, transcribe
from .models import MODELS, model_status
from .paths import runs_dir


def tokens(text):
    return re.findall(r"[a-z]+(?:'[a-z]+)?|\d+(?:\.\d+)?", text.lower().replace("’", "'"))


def issue(title, start, end, detail, exercise, kind="客观测量", confidence="可复核", priority=1, category="acoustic"):
    return dict(title=title, start=round(start, 3), end=round(end, 3), detail=detail,
                exercise=exercise, kind=kind, confidence=confidence, priority=priority, category=category)


def compare_text(reference, transcript):
    if not reference.strip():
        return {"status": "未提供原文", "matched": None, "differences": []}
    ref, spoken = tokens(reference), tokens(transcript)
    matcher = difflib.SequenceMatcher(None, ref, spoken, autojunk=False)
    ratio = matcher.ratio()
    differences = []
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag != "equal":
            differences.append({"label": {"replace": "文字差异", "delete": "转写未出现", "insert": "转写额外出现"}[tag],
                                "reference": " ".join(ref[a:b]), "spoken": " ".join(spoken[c:d]),
                                "reference_indices": [a, b], "spoken_indices": [c, d]})
    matched = bool(ref and spoken and ratio >= 0.55)
    return {"matched": matched, "similarity": round(ratio, 3),
            "status": "原文可用于辅助检查；文字差异不等于发音错误。" if matched else "原文与转写差异较大，停止精细音素对齐，仅保留基础分析。",
            "differences": differences}


def fluency(regions, duration, words, transcript, reference="", threshold=0.3):
    pauses = []
    for left, right in zip(regions, regions[1:]):
        if right["start"] - left["end"] >= threshold:
            pauses.append({"start": left["end"], "end": right["start"], "type": "internal"})
    metrics = {key: None for key in ("word_count", "speech_rate_wpm", "articulation_rate_wpm",
                                    "speech_seconds", "leading_silence", "trailing_silence",
                                    "pause_count", "pause_seconds", "longest_run", "local_rate_cv")}
    if not regions:
        return metrics, pauses, []
    speech = sum(r["end"] - r["start"] for r in regions)
    span = regions[-1]["end"] - regions[0]["start"]
    runs = []
    run_start, run_end = regions[0]["start"], regions[0]["end"]
    for region in regions[1:]:
        if region["start"] - run_end >= threshold:
            runs.append(run_end - run_start)
            run_start = region["start"]
        run_end = region["end"]
    runs.append(run_end - run_start)
    count = len(tokens(transcript)) if transcript.strip() else None
    metrics.update({
        "word_count": count,
        "speech_seconds": round(speech, 2),
        "leading_silence": round(regions[0]["start"], 2),
        "trailing_silence": round(max(0, duration - regions[-1]["end"]), 2),
        "pause_count": len(pauses),
        "pause_seconds": round(sum(p["end"] - p["start"] for p in pauses), 2),
        "speech_rate_wpm": round(count / span * 60, 1) if count is not None and span else None,
        "articulation_rate_wpm": round(count / speech * 60, 1) if count is not None and speech else None,
        "longest_run": round(max(runs), 2),
    })
    local_rates = []
    timed = [w for w in words if w.get("start") is not None]
    for start in np.arange(regions[0]["start"], regions[-1]["end"] - 4, 5):
        n = sum(start <= (w["start"] + w["end"]) / 2 < start + 5 for w in timed)
        local_rates.append(n * 12)
    if len(local_rates) >= 3 and np.mean(local_rates) > 0:
        metrics["local_rate_cv"] = round(float(np.std(local_rates) / np.mean(local_rates)), 3)
    issues = []
    # Only an actual matching reference can supply punctuation cues.
    comparison = compare_text(reference, transcript)
    boundary_indices = set()
    if comparison["matched"]:
        ref_chunks = reference.split()
        ref_boundaries = set()
        index = -1
        for chunk in ref_chunks:
            index += len(tokens(chunk))
            if tokens(chunk) and re.search(r"[,;:.!?]$", chunk):
                ref_boundaries.add(index)
        flat_words = [t for word in timed for t in tokens(word["text"])]
        match = difflib.SequenceMatcher(None, tokens(reference), flat_words, autojunk=False)
        mapped = {block.b + i for block in match.get_matching_blocks()
                  for i in range(block.size) if block.a + i in ref_boundaries}
        index = -1
        for word_index, word in enumerate(timed):
            index += len(tokens(word["text"]))
            if index in mapped:
                boundary_indices.add(word_index)
    for pause in pauses:
        length = pause["end"] - pause["start"]
        if length >= 0.8:
            before = [i for i, w in enumerate(timed) if w["end"] <= pause["start"] + 0.15]
            boundary = bool(before and before[-1] in boundary_indices)
            detail = f"检测到 {length:.2f} 秒非语音区间。"
            detail += "邻近原文标点，可能属于合理分组，请结合语义回听。" if boundary else "停顿原因需结合呼吸和语义回听，时长本身不等于扣分。"
            issues.append(issue("回听较长停顿", max(0, pause["start"] - 0.5), min(duration, pause["end"] + 0.5),
                                detail, "先按意群标出停顿，再把该片段连续读三次；保留必要换气。",
                                priority=1 if boundary else 2))
    if metrics["leading_silence"] >= 2:
        issues.append(issue("开头等待较长", 0, regions[0]["start"],
                            f"开头 {regions[0]['start']:.2f} 秒未检测到语音；也可能是录音准备时间。",
                            "回听确认是否准备时间。练习时先预览开头意群，再稳定起读。", priority=1))
    previous = None
    for word in timed:
        normalized = tokens(word["text"])
        if not normalized:
            continue
        token = normalized[0]
        if token in ("um", "uh", "erm", "hmm"):
            issues.append(issue("疑似填充词", word["start"], word["end"],
                                f"转写出现「{word['text']}」，请先回听确认识别是否正确。",
                                "在该意群开始前准备关键词，用短暂安静换气代替无意识填充。",
                                "模型推测", "待回听", 2, "text"))
        if previous and token == previous[0] and word["start"] - previous[1]["end"] < 1.5:
            issues.append(issue("疑似重复或重新起句", previous[1]["start"], word["end"],
                                f"转写连续出现「{word['text']}」；也可能是原文重复或识别重复。",
                                "确认不是原文重复后，以慢速完整读出这一意群，不从中间回头修正。",
                                "模型推测", "待回听", 2, "text"))
        previous = (token, word)
    return metrics, pauses, issues


def add_phoneme_issues(result):
    # The speaker-disjoint pilot did not establish useful precision. Preserve
    # raw, inspectable evidence but do not promote it into training priorities.
    if not result.get("capabilities", {}).get("phoneme_diagnosis_validated", False):
        return
    for phone in result["phonemes"]:
        if phone["candidate"]:
            result["issues"].append(issue(
                f"建议核查：{phone['word']}", phone["start"], phone["end"],
                f"参考音素 {' / '.join(phone['expected'])}；模型观察 {phone['observed'] or '不稳定'}。差异可能来自连读、口音或识别误差。",
                "先回听原片段，再慢读该词并放回原句；核对辅音收尾和元音，不刻意拆散自然连读。",
                "需要回听确认", "实验性线索，未校准", 1, "phoneme"))


def analyze(source, reference, progress, force_cpu=False, task_type=None, task_context=""):
    started = time.perf_counter()
    identity = uuid.uuid4().hex
    folder = runs_dir() / identity
    samples, audio = import_audio(source, folder, progress)
    q = quality(samples)
    result = {
        "schema_version": 1, "id": identity, "created": datetime.now().astimezone().isoformat(timespec="seconds"),
        "recording_fingerprint": hashlib.sha256(samples.tobytes()).hexdigest(),
        "audio": audio, "reference": reference.strip(), "original_transcript": "", "transcript": "", "words": [],
        "original_words": [], "regions": [], "pauses": [], "waveform": waveform(samples), "pitch": [],
        "quality": q, "metrics": {}, "issues": [], "phonemes": [], "status": "分析完成",
        "capabilities": {"phoneme_diagnosis_validated": False},
        "limitations": ["音素规则的小样本成人审计误报偏多，尚未通过有效性验收；只展示实验性证据，不生成发音优先问题。",
                        "转写模型可能遗漏填充词或修正口误；没有发现问题不代表达到 PTE 目标。",
                        "音高、能量和时长仅为声学线索，不能据此自动判定重音正确与否。"],
        "settings": {"pause_threshold": 0.3, "long_pause_hint": 0.8, "reference_similarity_min": 0.55},
        "versions": {"application": __version__, "models": {k: v["revision"] for k, v in MODELS.items()}},
    }
    # Retain explicitly supplied legacy metadata without task-dependent behavior.
    if task_type is not None:
        result.update(task_type=task_type, task_context=task_context.strip())
    if q["duration"] < 1:
        result["status"] = "录音太短，无法诊断"
    elif q["rms_dbfs"] < -55:
        result["status"] = "音量过低或接近静音，无法诊断"
    else:
        progress("检测语音", "本地 Silero VAD", None)
        try:
            result["regions"] = detect_speech(samples)
        except Exception as error:
            result["limitations"].append(f"语音区间检测不可用：{error}")
            result["status"] = "分析不完整：语音区间不可用"
        speech_seconds = sum(r["end"] - r["start"] for r in result["regions"])
        if speech_seconds < 0.5:
            result["status"] = "未检测到足够语音，无法诊断"
        else:
            try:
                text, words, device, warning = transcribe(samples, progress, force_cpu)
                result.update(transcript=text, original_transcript=text, words=words, original_words=copy.deepcopy(words))
                result["versions"]["transcription_device"] = device
                if warning:
                    result["limitations"].append(warning)
                if len(tokens(text)) < 2:
                    result["status"] = "可识别英语不足，仅提供声学信息"
            except Exception as error:
                result["limitations"].append(f"转写不可用：{type(error).__name__}: {error}")
                result["status"] = "分析不完整：转写不可用"
            result["pitch"] = pitch_trace(samples)
    result["text_comparison"] = compare_text(reference, result["transcript"])
    result["metrics"], result["pauses"], result["issues"] = fluency(
        result["regions"], audio["duration"], result["words"], result["transcript"], reference)
    if q["clipping_ratio"] > 0.001:
        result["issues"].insert(0, issue("录音存在削波线索", 0, min(audio["duration"], 5),
                                        f"{q['clipping_ratio']:.2%} 的采样接近数字满幅，可能影响发音判断。",
                                        "降低麦克风增益并保持距离，重新录制后比较。", priority=3))
    from .alignment import apply_alignment
    result = apply_alignment(result, samples, progress, force_cpu)
    if result["words"] and result["text_comparison"]["matched"] is not False:
        progress("音素证据", "加载本地模型，结果仅供回听核查", None)
        try:
            target_words = []
            for i, word in enumerate(result["words"]):
                aligned = result.get("aligned_words", [])
                timing = aligned[i] if len(aligned) == len(result["words"]) and aligned[i].get("method") == "ctc_forced" else word
                target_words.append({**word, "start": timing.get("start"), "end": timing.get("end"), "index": i})
            if reference.strip():
                # Do not align a supplied word which is absent from the spoken
                # transcript, or present an ASR substitution as its pronunciation.
                ref_words = tokens(reference)
                spoken_words = [" ".join(tokens(w["text"])) for w in target_words]
                matches = difflib.SequenceMatcher(None, ref_words, spoken_words, autojunk=False)
                confirmed = {block.b + i for block in matches.get_matching_blocks() for i in range(block.size)}
                target_words = [word for i, word in enumerate(target_words) if i in confirmed]
                result["limitations"].append("有原文时仅对齐原文与转写一致的词；文字差异处不生成音素诊断。")
            result["phonemes"], device = phoneme_evidence(samples, target_words, progress, force_cpu)
            result["versions"]["phoneme_device"] = device
            if device == "cpu" and result["versions"].get("transcription_device") == "cuda":
                result["limitations"].append("音素模型使用 CPU；转写模型使用 GPU。运行设备差异不代表评分差异。")
            add_phoneme_issues(result)
            if not result["phonemes"]:
                result["limitations"].append("音素未能完成对齐；当前没有逐词音素证据。")
        except Exception as error:
            result["limitations"].append(f"音素分析不可用：{type(error).__name__}: {str(error)[:350]}")
            result["status"] = "基础分析完成，音素分析不可用"
    elif result["text_comparison"]["matched"] is False:
        result["limitations"].append("原文不匹配，已停用精细音素对齐。请先核对原文和转写。")
    if not reference.strip():
        result["limitations"].append("未提供原文，音素参考来自识别文本；不能判断漏读、增读或内容正确性。")
    progress("逐词节奏与声学轨道", "音节时长 · 音高 · 能量 · 频谱", None)
    from .prosody import enrich
    try:
        result = enrich(result, samples)
    except Exception as error:
        result["limitations"].append(f"进阶节奏分析不可用：{error}")
    result["issues"].sort(key=lambda item: (-item["priority"], item["start"]))
    memory = psutil.Process().memory_info()
    result["performance"] = {"elapsed_seconds": round(time.perf_counter() - started, 2),
                             "peak_working_set_mb": round(getattr(memory, "peak_wset", memory.rss) / 1024 ** 2, 1),
                             "process": "当前分析调用进程；操作系统缓存可能影响速度"}
    return result


def revise(result, text, reference):
    """Recompute text-dependent facts; never invent timestamps for inserted words."""
    result = copy.deepcopy(result)
    old_words = result["original_words"]
    old_tokens = [" ".join(tokens(w["text"])) for w in old_words]
    new_texts = text.split()
    new_tokens = [" ".join(tokens(w)) for w in new_texts]
    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    mapped = {}
    for block in matcher.get_matching_blocks():
        for index in range(block.size):
            mapped[block.b + index] = old_words[block.a + index]
    new_words = []
    for index, word in enumerate(new_texts):
        if index in mapped:
            new_words.append({**mapped[index], "text": word})
        else:
            new_words.append({"text": word, "start": None, "end": None, "probability": None, "timing": "unavailable"})
    result.update(transcript=text.strip(), reference=reference.strip(), words=new_words,
                  text_comparison=compare_text(reference, text))
    result.pop("aligned_words", None)
    result.pop("alignment", None)
    result.pop("coaching", None)
    result.pop("syllable_evidence", None)
    result.pop("practice", None)
    result.pop("intentional_focus", None)
    result.pop("speech_reference", None)
    metrics, pauses, issues = fluency(result["regions"], result["audio"]["duration"], new_words, text, reference)
    quality_issues = [item for item in result["issues"] if item["title"] == "录音存在削波线索"]
    result.update(metrics=metrics, pauses=pauses, issues=quality_issues + issues, phonemes=[])
    result["limitations"] = [line for line in result["limitations"] if not line.startswith(("未提供原文", "原文不匹配", "人工修订"))]
    result["limitations"].append("人工修订后已重算文字和流利度指标；改动词没有可靠时间戳，原音素证据已撤回。原始识别保留。")
    if not reference.strip():
        result["limitations"].append("未提供原文，不判断漏读和增读。")
    result["status"] = "已按人工修订重算；音素证据需重新分析"
    result["issues"].sort(key=lambda item: (-item["priority"], item["start"]))
    from .prosody import enrich
    return enrich(result)
