"""Lexical-stress and function-word practice, separated from correctness scoring."""
import copy
import math
import statistics

import numpy as np

from .audio import SAMPLE_RATE
from .lexicon import normalize

REVISION = "stress-coach-3"
VOWELS = set("aeiouyɑɐɒæəɛɜɞɤɨɪʉʊʌɔœøɶɚɝɘɵ")
CONTENT_POS = {"NOUN", "PROPN", "VERB", "ADJ", "ADV"}
# References are teaching alternatives in neutral connected speech, not a
# transcript of what this user actually pronounced.
WEAK_FORMS = {
    "a": ({"DET"}, "ə", "eɪ", "接到后面的名词短语，不要把冠词单独拉长。"),
    "an": ({"DET"}, "ən", "æn", "保留 n 的连接，轻快进入下一个词。"),
    "the": ({"DET"}, "ðə / ði", "ðiː", "元音前后有不同常见变体，不把所有位置统一成一个音。"),
    "to": ({"PART", "ADP"}, "tə", "tuː", "把 to 和后面的动词或名词连成一个表达块。"),
    "of": ({"ADP"}, "əv", "ɒv / ʌv", "保留辅音线索，把 of 附着到前后短语；不要机械吞掉 v。"),
    "for": ({"ADP"}, "fə / fɚ", "fɔː / fɔɹ", "非强调时缩短元音，卷舌与否随口音，不照搬另一口音。"),
    "and": ({"CCONJ"}, "ən / ənd", "ænd", "连接两个信息词，先保留完整可理解度，再练非重读形式。"),
    "but": ({"CCONJ"}, "bət", "bʌt", "若承担对比转折重点可以重读，不应一律弱化。"),
    "at": ({"ADP"}, "ət", "æt", "练整个地点/时间短语，不在 at 后重新起读。"),
    "from": ({"ADP"}, "frəm", "frɒm / frʌm", "缩短非强调介词，仍保留起始辅音群。"),
    "can": ({"AUX"}, "kən", "kæn", "句末短答或反驳中的 CAN 常可强读；非强调时随动词轻带过去。"),
    "have": ({"AUX"}, "həv / əv", "hæv", "仅在助动词用法提供此练习；实义动词 have 不自动套用。"),
    "has": ({"AUX"}, "həz / əz", "hæz", "保留时态语法线索，不为提速删除整个词。"),
    "had": ({"AUX"}, "həd / əd", "hæd", "先确认是助动词；强调过去完成关系时可强读。"),
    "are": ({"AUX"}, "ə / ɚ", "ɑː / ɑɹ", "短答和对比强调中可以强读。"),
    "was": ({"AUX"}, "wəz", "wɒz / wʌz", "练 was 加谓语/补语，而不把 was 单独占一拍。"),
    "were": ({"AUX"}, "wə / wɚ", "wɜː / wɝ", "根据意义确定强调；先保持词清楚，再缩短非重读位置。"),
}


def is_nucleus(phone):
    return any(c in VOWELS for c in phone) or "̩" in phone


def measurement(samples, start, end, pitch):
    values = samples[max(0, round(start * SAMPLE_RATE)):min(len(samples), round(end * SAMPLE_RATE))]
    if not len(values):
        return None
    rms = float(np.sqrt(np.mean(values.astype(np.float64) ** 2)))
    f0 = [p["hz"] for p in pitch if p.get("hz") and start <= p["t"] <= end]
    return {"duration_ms": round((end - start) * 1000, 1),
            "energy_dbfs": round(20 * math.log10(max(rms, 1e-6)), 2),
            "f0_hz": round(statistics.median(f0), 1) if len(f0) >= 2 else None}


def lexical_profile(row, evidence, samples, pitch):
    """Measure vowel nuclei, never divide a word into equal synthetic syllables."""
    item = {"word_index": row["index"], "word": row["text"], "nuclei": [], "status": "unavailable",
            "reason": "", "patterns": row["dictionary"].get("stress_patterns", []),
            "primary_index": None, "contrast": None, "candidate": False, "prominent_index": None}
    if not evidence or evidence.get("phone_evidence_revision") != "nuclei-1":
        item["reason"] = "尚无音节核心元音对齐证据。"
        return item
    if row["start"] is None or row["end"] is None:
        item["reason"] = "词界不可用，不推算音节时间。"
        return item
    nuclei = [p for p in evidence.get("phone_spans", []) if is_nucleus(p["phone"])]
    patterns = [p.split("-") for p in item["patterns"] if p]
    distinct = {tuple(p) for p in patterns}
    single_core=bool(len(nuclei)==1 and patterns and all(len(p)==1 for p in patterns))
    if not single_core and (len(distinct) != 1 or not patterns or len(patterns[0]) != len(nuclei)):
        item["reason"] = "词典音节/重音有多种分析，或模型核心元音数不一致；不自动选一个答案。"
        return item
    pattern = [None] if single_core and len(distinct)>1 else patterns[0]
    if not single_core and ([p["stress"] for p in nuclei] != [int(p) for p in pattern]
                            or not evidence.get("stress_tokens_matched")):
        item["reason"] = "英/美发音参照与词典重音不一致；保留变体，不强制评价。"
        return item
    if len(nuclei) == 0:
        item["reason"] = "缺少可测的核心元音。"
        return item
    reliable = row["quality"] not in ("uncertain", "unavailable")
    for n, p in enumerate(nuclei):
        stats = measurement(samples, p["start"], p["end"], pitch) if samples is not None else p.get("measurements")
        if stats is None:
            item["reason"] = "需要本地原音才能计算核心元音能量。"
            return item
        row_valid = (p["confidence"] >= .5 and .035 <= p["end"] - p["start"] <= .6
                     and p["start"] >= row["start"] - .12 and p["end"] <= row["end"] + .12
                     and stats["energy_dbfs"] > -55)
        reliable = reliable and row_valid
        item["nuclei"].append({"number": n + 1, "phone": p["phone"],
                              "stress":int(pattern[n]) if pattern[n] is not None else None,
                              "start": p["start"], "end": p["end"], "confidence": p["confidence"],
                              **stats})
    item["status"] = "measured" if reliable else "uncertain"
    item["reason"] = ("模型估计核心元音，不等于完整音节；词典重音是参考，声学反差不是发音评分。"
                      if reliable else "词界、音素置信或元音时长不可靠，只供回听，不生成训练判定。")
    if single_core:
        item["primary_index"]=0 if pattern==["1"] else None
        if reliable:
            item["reason"]="单核心元音可测；用于语境内突出程度比较，强弱读变体仍全部保留。"
        return item
    if pattern.count("1") != 1:
        return item
    primary = pattern.index("1")
    item["primary_index"] = primary
    unstressed = [p for p in item["nuclei"] if p["stress"] == 0]
    if not unstressed:
        return item
    main = item["nuclei"][primary]
    duration_ratio = main["duration_ms"] / max(statistics.median(p["duration_ms"] for p in unstressed), 1)
    energy_difference = main["energy_dbfs"] - statistics.median(p["energy_dbfs"] for p in unstressed)
    others_f0 = [p["f0_hz"] for p in unstressed if p["f0_hz"]]
    f0_difference = (12 * math.log2(main["f0_hz"] / statistics.median(others_f0))
                     if main["f0_hz"] and others_f0 else None)
    durations = [p["duration_ms"] for p in item["nuclei"] if p["stress"] != 2]
    energies = [p["energy_dbfs"] for p in item["nuclei"] if p["stress"] != 2]
    flat_duration = max(durations) / max(min(durations), 1) <= 1.35
    flat_energy = max(energies) - min(energies) <= 3
    item["contrast"] = {
        "duration_ratio": round(duration_ratio, 3), "energy_difference_db": round(energy_difference, 2),
        "f0_difference_semitones": round(f0_difference, 2) if f0_difference is not None else None,
        "duration_spread_ratio": round(max(durations) / max(min(durations), 1), 3),
        "energy_spread_db": round(max(energies) - min(energies), 2),
        "duration_energy_similar": bool(flat_duration and flat_energy),
    }
    pitch_prominent = f0_difference is not None and f0_difference >= 2
    enough_resolution = min(durations) >= 60
    item["candidate"] = bool(reliable and len(nuclei) >= 2 and flat_duration and flat_energy
                             and not pitch_prominent and enough_resolution)
    # A different prominence peak needs agreement of duration, intensity AND F0.
    # Exclude phrase-final lengthening and secondary stress. This is a listening
    # cue, not a validated lexical-stress classifier or a vowel-quality diagnosis.
    if reliable and enough_resolution and not row.get("boundary") and main["f0_hz"]:
        peaks=[n for n in item["nuclei"] if n["stress"]==0 and n["f0_hz"]
               and n["duration_ms"]>=1.5*main["duration_ms"]
               and n["energy_dbfs"]-main["energy_dbfs"]>=3
               and 12*math.log2(n["f0_hz"]/main["f0_hz"])>=2]
        if len(peaks)==1:
            item["candidate"]=True
            item["prominent_index"]=peaks[0]["number"]-1
            item["reason"]=(f"第 {peaks[0]['number']} 个核心元音在时长、能量和音高上同时突出；"
                            f"词典主重音在第 {primary+1} 音节，建议回听重音位置。")
    if reliable and not enough_resolution:
        item["reason"] += "短元音接近模型帧分辨率，不据相等时长推断反差不足。"
    if reliable and flat_duration and flat_energy and pitch_prominent:
        item["reason"] += "时长和能量较接近，但主重音已有音高突出线索，不据此判平。"
    return item


def context_range(result, index, radius=3):
    rows = result.get("word_timing", [])
    first, last = max(0, index - radius), min(len(rows) - 1, index + radius)
    for boundary in result.get("phrasing", {}).get("boundaries", []):
        edge = boundary["after_word"]
        if edge < index:
            first = max(first, edge + 1)
        elif edge >= index:
            last = min(last, edge)
    return first, last


def function_profile(result, row, lexical):
    index, word = row["index"], normalize(row["text"])
    definition = WEAK_FORMS.get(word)
    if not definition:
        return None
    pos = result.get("phrasing", {}).get("syntax", {}).get("pos", {}).get(str(index))
    if pos not in definition[0]:
        return None
    first, last = context_range(result, index, radius=5)
    emphatic = index in result.get("intentional_focus", [])
    blocked = (row["boundary"] or emphatic or result.get("text_comparison", {}).get("matched") is False
               or row["quality"] in ("uncertain", "unavailable"))
    profile = {"word_index": index, "word": row["text"], "pos": pos, "weak_reference": definition[1],
               "strong_reference": definition[2], "guidance": definition[3],
               "context": [first, last], "intentional_focus": emphatic,
               "candidate": False, "status": "context_review", "comparison": None,
               "reason": "强弱读取决于意义；非强调位置才考虑轻带过去，不机械压低音量。"}
    if blocked:
        profile["reason"] = ("已标为有意强调，保留强读，不生成抢拍提示。" if emphatic else
                             "边界、原文或词界不确定；这里不自动建议弱读，仍可主动练习。")
        return profile
    current = lexical.get(index)
    if not current or current["status"] != "measured" or not current["nuclei"]:
        profile["reason"] += " 缺少可靠核心元音测量，不能比较突出程度。"
        return profile
    pos_map = result.get("phrasing", {}).get("syntax", {}).get("pos", {})
    neighbors = []
    for i in range(first, last + 1):
        item = lexical.get(i)
        if i != index and pos_map.get(str(i)) in CONTENT_POS and item and item["status"] == "measured":
            p = item.get("primary_index")
            if p is not None:
                neighbors.append((i, item["nuclei"][p]))
    if len(neighbors) < 2:
        profile["reason"] += " 同意群可靠内容词不足两个，不建立局部参照。"
        return profile
    nuclei = current["nuclei"]
    duration = statistics.median(n["duration_ms"] for n in nuclei)
    energy = statistics.median(n["energy_dbfs"] for n in nuclei)
    ref_duration = statistics.median(n["duration_ms"] for _, n in neighbors)
    ref_energy = statistics.median(n["energy_dbfs"] for _, n in neighbors)
    ratio, delta = duration / max(ref_duration, 1), energy - ref_energy
    profile["comparison"] = {"duration_ratio": round(ratio, 3), "energy_difference_db": round(delta, 2),
                              "neighbors": [i for i, _ in neighbors], "reference": "同意群邻近内容词的主重音核心元音中位数"}
    profile["candidate"] = bool(ratio >= 1.1 and delta >= -1)
    profile["status"] = "review" if profile["candidate"] else "observed"
    profile["reason"] = ("该虚词核心元音比局部内容词参照更长且不更轻；先确认是否刻意对比/强调，再练弱读。"
                         if profile["candidate"] else
                         "当前时长/能量组合未触发回听筛选；不代表实际弱读元音已经正确。")
    return profile


def add_coaching(result, samples=None, evidence=None):
    result = copy.deepcopy(result)
    if evidence is not None:
        result["syllable_evidence"] = evidence
    source = result.get("syllable_evidence", result.get("phonemes", []))
    index_map = {p["word_index"]: p for p in source if p.get("word_index") is not None}
    # Old word text alone is not enough to identify repeated occurrences.
    rows = result.get("word_timing", [])
    cached_revision=result.get("coaching",{}).get("revision")
    use_cached=samples is None and cached_revision in ("stress-coach-1","stress-coach-2",REVISION)
    if use_cached:
        lexical = {p["word_index"]: p for p in result["coaching"].get("words", [])}
    else:
        lexical = {row["index"]: lexical_profile(row, index_map.get(row["index"]), samples,
                                                 result.get("acoustics", {}).get("pitch", []))
                   for row in rows}
    functions = [p for row in rows if (p := function_profile(result, row, lexical)) is not None]
    for item in lexical.values():
        item.setdefault("acoustic_candidate", item["candidate"])
        item["candidate"] = item["acoustic_candidate"]
        if item.get("prominent_index") is not None:
            pos=result.get("phrasing",{}).get("syntax",{}).get("pos",{}).get(str(item["word_index"]))
            if pos not in CONTENT_POS:
                item["candidate"]=False
        if result.get("text_comparison",{}).get("matched") is False:
            item["candidate"]=False
    for index in result.get("intentional_focus", []):
        if index in lexical:
            lexical[index]["candidate"] = False
    result["coaching"] = {
        "revision": cached_revision if use_cached else REVISION,
        "words": list(lexical.values()), "function_words": functions,
        "counts": {"multisyllabic_measured": sum(p["status"] == "measured" and len(p["nuclei"]) >= 2 for p in lexical.values()),
                   "contrast_review": sum(p["candidate"] for p in lexical.values()),
                   "function_review": sum(p["candidate"] for p in functions)},
        "settings": {"duration_spread_max": 1.35, "energy_spread_max_db": 3,
                     "pitch_prominence_caution_semitones": 2, "function_duration_ratio_min": 1.1,
                     "function_energy_delta_min_db": -1,
                     "stress_shift_duration_ratio_min":1.5, "stress_shift_energy_delta_min_db":3,
                     "stress_shift_f0_delta_min_semitones":2,
                     "meaning": "工程回听筛选，不是正常值、PTE阈值或经验证的重音分类器"},
        "notes": ["测的是核心元音片段，不把整个词平均切成音节。固有元音长短也影响时长。",
                  "能量为本录音内相对值；不能用不同录音的绝对音量直接判断进步。",
                  "词重音还涉及元音性质、音高与语境。反差小线索不等于重音错误。",
                  "虚词在对比、句末和焦点位置可强读。弱读不是把所有元音都变成 ə，也不是吞掉词。"],
    }
    result["issues"] = [i for i in result.get("issues", []) if i.get("category") not in ("stress_contrast", "function_weight")]
    annotations = result.setdefault("phrasing", {}).setdefault("annotations", {})
    for key in annotations:
        annotations[key] = [n for n in annotations[key] if n["type"] not in ("stress_contrast", "function_weight")]
    for item in list(lexical.values()) + functions:
        if not item["candidate"]:
            continue
        index = item["word_index"]
        function = "weak_reference" in item
        category = "function_weight" if function else "stress_contrast"
        title = (f"虚词偏重：{item['word']}" if function else
                 f"重音位置待回听：{item['word']}" if item.get("prominent_index") is not None else
                 f"音节轻重不足：{item['word']}")
        exercise = ("先明确句子要强调的内容词，把虚词带到后面的短语中；不删除词尾。若是有意强调，请勾选保留强读。"
                    if function else
                    "先确认词典主重音位置，用手势带出主次；保持主重音清楚，让非重读音节紧凑，随后放回短语复录。不要靠喊响制造重音。")
        result["issues"].append({"title": title, "start": rows[index]["start"], "end": rows[index]["end"],
                                 "detail": item["reason"], "exercise": exercise, "word_index": index,
                                 "category": category, "priority": 2, "kind": "声学对比＋教学参照",
                                 "confidence": "实验性训练线索，需回听/教师复核"})
        annotations.setdefault(str(index), []).append({"type": category, "label": title, "severity": "review"})
    result["issues"].sort(key=lambda item: (-item.get("priority", 0), item["start"]))
    result["schema_version"] = max(4, result.get("schema_version", 1))
    return result


def refresh_coaching(result, samples, progress=lambda *a: None, force_cpu=False):
    from .inference import phoneme_evidence
    if result.get("text_comparison", {}).get("matched") is False:
        result = add_coaching(result, samples, [])
        result["coaching"]["notes"].append("原文明显不匹配，未运行音节证据分析。请先核对文本。")
        return result
    target = []
    for i, w in enumerate(result["words"]):
        aligned = result.get("aligned_words", [])
        timing = aligned[i] if len(aligned) == len(result["words"]) and aligned[i].get("method") == "ctc_forced" else w
        if timing.get("start") is not None and timing.get("end") is not None and timing["end"] > timing["start"]:
            target.append({**w, "index": i, "start": timing["start"], "end": timing["end"],
                           "probability": w.get("probability") if w.get("probability") is not None else 0.})
    try:
        evidence, _ = phoneme_evidence(samples, target, progress, force_cpu) if target else ([], "cpu")
        return add_coaching(result, samples, evidence)
    except Exception as error:
        result = add_coaching(result, samples, [])
        result["coaching"]["notes"].append(f"音节声学证据不可用：{type(error).__name__}: {str(error)[:180]}")
        return result


def lesson(result, index):
    row = result["word_timing"][index]
    word = next((p for p in result.get("coaching", {}).get("words", []) if p["word_index"] == index), None)
    function = next((p for p in result.get("coaching", {}).get("function_words", []) if p["word_index"] == index), None)
    # Prefer the actual short breath group rather than trusting a parser to
    # produce a natural practice prompt. Long groups remain bounded.
    first, last = context_range(result, index, radius=7 if function else 5)
    # Avoid stopping the practice prompt after "to/the" or inside a short
    # dependency. These are local phrase suggestions, not mandatory phrasing.
    syntax = result.get("phrasing", {}).get("syntax", {})
    pos = syntax.get("pos", {})
    tight = syntax.get("cohesive_edges", {})
    rows = result["word_timing"]
    allowed_first, allowed_last = context_range(result, index, radius=8)
    for _ in range(4):
        if last < allowed_last and (str(last) in tight or pos.get(str(last)) in {"ADP", "DET", "PART", "AUX"}):
            last += 1
        else:
            break
    for _ in range(3):
        if first > allowed_first and str(first - 1) in tight:
            first -= 1
        else:
            break
    words = result["words"][first:last + 1]
    assignment = {"parent_id": result["id"], "target_index": index, "first": first, "last": last,
            "word": row["text"], "kind": "function_weight" if function else "stress_contrast",
            "text": " ".join(w["text"] for w in words),
            "goal": ("非强调虚词跟随内容词，缩短而不吞音" if function else
                     "明确主重音，非重读音节紧凑，保持完整发音"),
            "steps": (["先说出句子真正要强调的词，再读完整短语。",
                       "非强调位置尝试词典弱读变体，保留辅音与语法信息。",
                       "录下同一短语，回听前后版本，再换一句使用相同虚词。"] if function else
                      ["回听词和核心元音，指出词典主重音落在哪个音节。",
                       "用轻重手势读词：主重音清楚，非重读紧凑；不要用喊声或删除音节提速。",
                       "把词放回短语录三次；然后换一个含相同词的新句。"]),
            "lexical": word, "function": function}
    if not function and (not word or not any(len(p.split("-")) > 1 for p in word.get("patterns", []))):
        assignment.update(kind="fluency", goal="清楚读出目标词，并自然连入完整意群",
                          steps=["回听目标词及上下文，检查词尾、辅音和元音是否清楚。",
                                 "保持完整发音，把目标词放回意群；单音节词不练词内多音节轻重反差。",
                                 "录下同一短语做 A/B 回听，再换句检验是否自然清楚。"])
    return assignment


def compare_practice(parent, result, assignment):
    """Same explicit phrase and occurrence only. No pass/fail or fabricated gain."""
    expected = [normalize(w["text"]) for w in parent["words"][assignment["first"]:assignment["last"] + 1]]
    actual = [normalize(w["text"]) for w in result["words"]]
    report = {"assignment": assignment, "parent_id": parent["id"], "comparable": False, "measures": {},
              "note": "同句变化不等于掌握；还需换句和延后复查。"}
    if expected != actual:
        report["note"] = "本次识别文本与指定短语不同，暂停数值对比；先核对是否漏读、替换或转写错误。"
        return report
    if assignment["kind"] == "fluency":
        report["note"] = ("同短语已匹配。请 A/B 回听停顿位置、连贯性与词尾完整性；"
                          "此练习不套用音节反差指标，也不自动判定进步。")
        return report
    target = assignment["target_index"]
    new_index = target - assignment["first"]
    key = "function_words" if assignment["kind"] == "function_weight" else "words"
    before = next((p for p in parent.get("coaching", {}).get(key, []) if p["word_index"] == target), None)
    after = next((p for p in result.get("coaching", {}).get(key, []) if p["word_index"] == new_index), None)
    if not before or not after or before.get("status") in ("unavailable", "uncertain") or after.get("status") in ("unavailable", "uncertain"):
        report["note"] = "两次的音节/词界证据不足，不能量化对比；可先做原音 A/B 回听。"
        return report
    metric = "comparison" if key == "function_words" else "contrast"
    old, new = before.get(metric), after.get(metric)
    if not old or not new:
        report["note"] = "缺少可比的局部参照或重音变体，先回听，不计算改善幅度。"
        return report
    if key == "words" and (before["patterns"] != after["patterns"] or len(before["nuclei"]) != len(after["nuclei"])):
        report["note"] = "两次词典变体/音节对齐不一致，不能作数值比较。"
        return report
    if key == "function_words":
        old_neighbors = sorted(i - assignment["first"] for i in old.get("neighbors", []))
        if old_neighbors != sorted(new.get("neighbors", [])):
            report["note"] = "两次可用内容词参照不同，不能直接比较虚词突出倍数；保留 A/B 回听。"
            return report
    names = ("duration_ratio", "energy_difference_db")
    report["measures"] = {name: {"before": old[name], "after": new[name]} for name in names}
    report["comparable"] = True
    report["target_new_index"] = new_index
    report["note"] = "只比较录音内部的相对反差，不比较绝对音量；变化方向不是分数，需确认没有漏音或过度强调。"
    return report
