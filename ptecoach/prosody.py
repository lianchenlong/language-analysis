"""Evidence-first timing, acoustic tracks, and within-recording word pacing.

These are descriptions, not native-speaker norms or PTE score thresholds.
"""
import copy
import difflib
import math
import re
import statistics

import numpy as np

from .audio import SAMPLE_RATE, waveform
from .lexicon import lookup, normalize

ANALYSIS_REVISION = "timing-3.0"


def acoustic_tracks(samples):
    """Shared 20 ms clock. F0 gaps stay gaps; intensity covers all frames."""
    import parselmouth
    hop, window = 320, 640
    starts = np.arange(0, max(1, len(samples) - window + 1), hop)
    frames = np.stack([np.pad(samples[s:s + window], (0, max(0, window - len(samples[s:s + window]))))
                       for s in starts]).astype(np.float64)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-6))
    times = (starts + window / 2) / SAMPLE_RATE
    sound = parselmouth.Sound(samples.astype(np.float64), sampling_frequency=SAMPLE_RATE)
    f0, strength, f0_times = [], [], []
    if len(samples) / SAMPLE_RATE >= .12:
        pitch = sound.to_pitch_ac(time_step=.02, pitch_floor=60, pitch_ceiling=500,
                                  silence_threshold=.03, voicing_threshold=.45)
        f0 = pitch.selected_array["frequency"]
        strength = pitch.selected_array["strength"]
        f0_times = pitch.xs()
    trace = [{"t": round(float(t), 4), "hz": round(float(f), 2) if f > 0 else None,
              "confidence": round(float(c), 3)} for t, f, c in zip(f0_times, f0, strength)]
    # Windowed FFT: relative spectral power, not formants or a vowel score.
    transform = np.abs(np.fft.rfft(frames * np.hanning(window), n=1024, axis=1)) ** 2
    spectral_db = 10 * np.log10(np.maximum(transform, 1e-12))
    spectral_db -= float(np.max(spectral_db))
    # 0–8 kHz, every other FFT bin; <= 3000 columns even for a ten-minute recording.
    stride = max(1, math.ceil(len(frames) / 3000))
    spectrogram = np.clip(spectral_db[::stride, ::4], -80, 0)
    frequencies = np.fft.rfftfreq(1024, 1 / SAMPLE_RATE)[::4]
    return {
        "revision": ANALYSIS_REVISION, "f0_method": "Praat autocorrelation · 60–500 Hz · 20 ms",
        "intensity_method": "40 ms RMS / dBFS; not calibrated sound-pressure level",
        "waveform": waveform(samples, points=min(60000, max(1, len(samples) // 160))),
        "pitch": trace,
        "energy": [{"t": round(float(t), 4), "dbfs": round(float(v), 2)} for t, v in zip(times, db)],
        "spectrogram": {"times": np.round(times[::stride], 4).tolist(),
                        "frequencies": np.round(frequencies, 2).tolist(),
                        "db": np.round(spectrogram, 1).tolist(), "window_ms": 40, "fft_size": 1024,
                        "unit": "dB relative to recording maximum", "hop_seconds": round(.02 * stride, 4)},
    }


def reference_boundaries(result):
    """Map punctuation by sequence position, never by word text alone."""
    if not result.get("reference", "").strip() or result.get("text_comparison", {}).get("matched") is False:
        return set()
    chunks = result["reference"].split()
    reference = [normalize(chunk) for chunk in chunks]
    spoken = [normalize(word["text"]) for word in result["words"]]
    punctuation = {i for i, c in enumerate(chunks) if re.search(r"[,;:.!?]$", c)}
    matcher = difflib.SequenceMatcher(None, reference, spoken, autojunk=False)
    return {block.b + i for block in matcher.get_matching_blocks()
            for i in range(block.size) if block.a + i in punctuation}


def _phone_match(word, phonemes):
    candidates = [p for p in phonemes if normalize(p["word"]) == normalize(word["text"])
                  and p["end"] > word["start"] - .08 and p["start"] < word["end"] + .08]
    if not candidates:
        return None
    return min(candidates, key=lambda p: abs(p["start"] - word["start"]) + abs(p["end"] - word["end"]))


def build_word_timing(result):
    rows = []
    boundaries = reference_boundaries(result)
    regions = result.get("regions", [])
    acoustic = result.get("acoustics", {})
    for index, word in enumerate(result.get("words", [])):
        dictionary = lookup(word["text"])
        syllables = [n for n in dictionary["syllable_counts"] if n > 0]
        row = {"index": index, "text": word["text"], "start": None, "end": None,
               "duration_ms": None, "syllables": syllables, "ms_per_syllable": None,
               "ms_per_syllable_range": None, "ratio": None, "candidate": False,
               "boundary": index in boundaries, "timing_source": "无可靠时间戳",
               "quality": "unavailable", "gap_before_ms": None, "gap_after_ms": None,
               "f0_median": None, "f0_range_semitones": None, "energy_dbfs": None,
               "note": "", "dictionary": dictionary}
        aligned = result.get("aligned_words", [])
        aligned_word = aligned[index] if len(aligned) == len(result["words"]) else None
        clock = aligned_word if aligned_word and aligned_word.get("method") == "ctc_forced" else word
        if clock.get("start") is None or clock.get("end") is None:
            row["note"] = "修订词或未对齐词：不虚构时间戳或速度。"
            rows.append(row)
            continue
        start, end = float(clock["start"]), float(clock["end"])
        if not 0 <= start < end <= result["audio"]["duration"] + .1:
            row["note"] = "零长度或越界时间戳，不进入时长比较。"
            rows.append(row)
            continue
        # Remove only definite leading/trailing non-speech, not consonant gaps.
        if regions:
            start = max(start, regions[0]["start"])
            end = min(end, regions[-1]["end"])
        method, quality = "ASR 词边界估计", "estimated"
        if clock is aligned_word:
            method = "英文字符 CTC 强制对齐（统一声学时钟）"
            quality = "aligned" if clock.get("confidence", 0) >= .5 else "uncertain"
            row["alignment_confidence"] = clock.get("confidence")
            row["note"] = clock.get("status", "")
        phone = _phone_match(word, result.get("phonemes", [])) if clock is word else None
        if phone:
            disagreement = max(abs(phone["start"] - start), abs(phone["end"] - end))
            if disagreement <= .2 and phone["end"] - phone["start"] >= .06:
                # Keep one coherent word clock. Mixing independent CTC and ASR
                # endpoints creates overlaps and can double-count word duration.
                method, quality = "ASR 词边界 / CTC 一致性检查", "cross_checked"
            elif disagreement > .2:
                quality = "uncertain"
                row["note"] = "词边界模型差异较大，不进入慢词候选。"
        if end - start < .04:
            row["note"] = "边界太短或与非语音区间冲突，不进行速度比较。"
            rows.append(row)
            continue
        row.update(start=round(start, 4), end=round(end, 4),
                   duration_ms=round((end - start) * 1000, 1),
                   timing_source=method, quality=quality)
        if word.get("probability") is not None and word["probability"] < .65:
            row["quality"] = "uncertain"
            row["note"] = "转写置信较低，先核对单词再判断速度。"
        if syllables:
            slow, fast = (end - start) * 1000 / min(syllables), (end - start) * 1000 / max(syllables)
            row["ms_per_syllable_range"] = [round(fast, 1), round(slow, 1)]
            # Exact value only when lexical syllable alternatives agree.
            if len(syllables) == 1:
                row["ms_per_syllable"] = round(slow, 1)
        else:
            row["note"] = (row["note"] + " 词典无音节记录，不能换算每音节速度。").strip()
        # A sentence end inferred only by ASR is a caution, not reference truth.
        if index == len(result["words"]) - 1 or re.search(r"[.!?;,:]$", word["text"]):
            row["boundary"] = True
            row["boundary_source"] = "原文" if index in boundaries else "转写推测 / 录音末尾"
        elif index in boundaries:
            row["boundary_source"] = "原文"
        voiced = [p for p in acoustic.get("pitch", []) if p["hz"] and start <= p["t"] <= end]
        f0 = [p["hz"] for p in voiced]
        energy = [p["dbfs"] for p in acoustic.get("energy", []) if start <= p["t"] <= end]
        if f0:
            row["f0_median"] = round(statistics.median(f0), 1)
        if len(f0) >= 3:
            row["f0_range_semitones"] = round(float(12 * np.log2(np.percentile(f0, 90) / np.percentile(f0, 10))), 2)
            if max(f0) > min(f0) and f0.count(max(f0)) == 1:
                peak = voiced[f0.index(max(f0))]["t"]
                row["f0_peak_fraction"] = round((peak-start)/(end-start), 3)
            early = [p["hz"] for p in voiced if p["t"] <= start+(end-start)/3]
            late = [p["hz"] for p in voiced if p["t"] >= end-(end-start)/3]
            if early and late:
                row["f0_movement_st"] = round(12 * math.log2(statistics.median(late)/statistics.median(early)), 2)
        if energy:
            row["energy_dbfs"] = round(statistics.median(energy), 1)
        rows.append(row)
    for i, row in enumerate(rows):
        if row["start"] is None:
            continue
        if i > 0 and rows[i - 1]["end"] is not None:
            row["gap_before_ms"] = round(max(0, row["start"] - rows[i - 1]["end"]) * 1000, 1)
        if i + 1 < len(rows) and rows[i + 1]["start"] is not None:
            row["gap_after_ms"] = round(max(0, rows[i + 1]["start"] - row["end"]) * 1000, 1)
    eligible = [r for r in rows if r["ms_per_syllable"] is not None
                and r["quality"] != "uncertain" and not r["boundary"]]
    reference_median = None
    if len(eligible) >= 8:
        values = [r["ms_per_syllable"] for r in eligible]
        reference_median = statistics.median(values)
        mad = statistics.median(abs(v - reference_median) for v in values)
        for row in rows:
            if row["ms_per_syllable"] is None:
                continue
            row["ratio"] = round(row["ms_per_syllable"] / max(reference_median, 1), 2)
            row["candidate"] = bool(row in eligible and row["duration_ms"] >= 250
                                    and row["ms_per_syllable"] > max(reference_median * 1.5, reference_median + 2.5 * mad))
            if row["candidate"]:
                row["note"] = "每音节耗时高于本段自身基线；核查是否刻意强调或词内拖长，不自动判错。"
            elif row["boundary"]:
                row["note"] = (row["note"] + " 句末/意群边界可能自然延长，已排除慢词自动提示。").strip()
    return rows, reference_median


def enrich(result, samples=None):
    """Add v2 evidence without changing v1 fields or overwriting originals."""
    result = copy.deepcopy(result)
    result["schema_version"] = max(3, result.get("schema_version", 1))
    if samples is not None:
        result["acoustics"] = acoustic_tracks(samples)
    rows, baseline = build_word_timing(result)
    result["word_timing"] = rows
    matched = [r for r in rows if r["start"] is not None]
    unambiguous = [r for r in matched if len(r["syllables"]) == 1]
    span = (result["regions"][-1]["end"] - result["regions"][0]["start"]) if result.get("regions") else 0
    coverage = len(unambiguous) / len(rows) if rows else 0
    syllables = sum(r["syllables"][0] for r in unambiguous)
    speech = result.get("metrics", {}).get("speech_seconds")
    # Partial counts must not masquerade as a whole-recording syllabic rate.
    full_coverage = bool(rows) and len(unambiguous) == len(rows)
    voiced = [p["hz"] for p in result.get("acoustics", {}).get("pitch", []) if p["hz"] is not None]
    median_f0 = statistics.median(voiced) if voiced else None
    result["prosody"] = {
        "revision": ANALYSIS_REVISION, "word_timing_coverage": round(len(matched) / len(rows), 3) if rows else 0,
        "syllable_coverage": round(coverage, 3), "syllables_known": syllables,
        "syllables_per_second": round(syllables / span, 2) if full_coverage and span else None,
        "articulation_syllables_per_second": round(syllables / speech, 2) if full_coverage and speech else None,
        "baseline_ms_per_syllable": round(baseline, 1) if baseline is not None else None,
        "baseline_label": "本段非边界词中位数；不是母语者常模",
        "candidate_count": sum(r["candidate"] for r in rows),
        "f0_median_hz": round(median_f0, 1) if median_f0 else None,
        "f0_range_semitones": round(float(12 * np.log2(np.percentile(voiced, 90) / np.percentile(voiced, 10))), 2) if len(voiced) >= 5 else None,
        "speech_fraction": round(speech / span, 3) if speech and span else None,
        "dimensions": {
            "speed": {"words_per_minute": result.get("metrics", {}).get("speech_rate_wpm"),
                      "median_ms_per_syllable": round(baseline, 1) if baseline else None},
            "breakdown": {"pause_count": len(result.get("pauses", [])),
                          "pause_seconds": result.get("metrics", {}).get("pause_seconds")},
            "repair": {"suspected_events": sum(i.get("category") == "text" for i in result.get("issues", [])),
                       "status": "ASR 可能省略重复和填充，不等于完整人工计数"}
        },
        "method": "每词总时长、词典音节数、每音节耗时；相对中位数与 MAD，不作常模评分",
        "cautions": ["词边界是模型估计，连读中不存在总能唯一确定的词界。",
                     "句末延长、重音和信息重点均能使词变长；相对慢不等于错误。",
                     "整段都慢时，本段相对比较可能没有候选，仍须查看绝对时长和同原文练习变化。",
                     "频谱显示声能分布，不自动诊断元音位置、共振峰或发音器官问题。"],
    }
    result["issues"] = [i for i in result.get("issues", []) if i.get("category") != "word_pacing"]
    for row in rows:
        if row["candidate"]:
            result["issues"].append({
                "title": f"逐词节奏核查：{row['text']}", "start": row["start"], "end": row["end"],
                "detail": f"约 {row['duration_ms']:.0f} ms / {row['syllables'][0]} 音节；"
                          f"每音节 {row['ms_per_syllable']:.0f} ms，为本段自身中位数 {row['ratio']:.2f} 倍。"
                          "这只是相对延长线索，先回听是否为强调。",
                "exercise": "先清晰读词，再放回前后意群；比较三次录音的每音节时长。保留重读和辅音，不单纯追求快。",
                "kind": "模型边界测量", "confidence": "相对延长线索，需回听", "priority": 1,
                "category": "word_pacing", "word_index": row["index"],
            })
    result["issues"].sort(key=lambda i: (-i.get("priority", 0), i["start"]))
    from .phrasing import analyze_phrasing
    result["phrasing"], phrasing_issues = analyze_phrasing(result)
    result["issues"] = [i for i in result["issues"] if i.get("category") != "phrasing"] + phrasing_issues
    result["issues"].sort(key=lambda i: (-i.get("priority", 0), i["start"]))
    from .coaching import add_coaching
    return add_coaching(result, samples)


def compare_word_timing(current, previous):
    """Compare repeated lexical occurrences in sequence; never by text alone."""
    left = current.get("word_timing", [])
    right = previous.get("word_timing", [])
    if not left or not right:
        return []
    matcher = difflib.SequenceMatcher(None, [normalize(r["text"]) for r in left],
                                     [normalize(r["text"]) for r in right], autojunk=False)
    compared = []
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            a, b = left[block.a + offset], right[block.b + offset]
            if a.get("duration_ms") is None or b.get("duration_ms") is None:
                continue
            compared.append({"index": a["index"], "previous_index": b["index"], "word": a["text"],
                             "current_ms": a["duration_ms"], "previous_ms": b["duration_ms"],
                             "change_ms": round(a["duration_ms"] - b["duration_ms"], 1),
                             "current_ms_per_syllable": a.get("ms_per_syllable"),
                             "previous_ms_per_syllable": b.get("ms_per_syllable"),
                             "quality": "待核对" if "uncertain" in (a["quality"], b["quality"]) else "模型测量"})
    return compared
