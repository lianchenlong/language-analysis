"""Conservative pedagogic phrasing cues, with explicit evidence and provenance."""
import functools
import re
import statistics

import numpy as np

from .lexicon import normalize

REVISION = "phrasing-2"


def parser():
    from .resources import syntax_path
    path = syntax_path()
    return _parser(str(path) if (path / "config.cfg").is_file() else "en_core_web_sm")


@functools.lru_cache(maxsize=4)
def _parser(location):
    import spacy
    return spacy.load(location, disable=["ner"])


def syntax_evidence(words, reference="", reference_matched=None):
    """Dependency evidence from English tokens, mapped to recording word indices."""
    import difflib
    text = " ".join(w["text"] for w in words)
    offsets, offset = [], 0
    for w in words:
        offsets.append((offset, offset + len(w["text"])))
        offset += len(w["text"]) + 1
    doc = parser()(text)
    mapping = {}
    for t in doc:
        for i, (start, end) in enumerate(offsets):
            if start <= t.idx < end:
                mapping[t.i] = i
                break
    sentences, clauses, cohesive, pos = {}, {}, {}, {}
    for t in doc:
        i = mapping.get(t.i)
        if i is None:
            continue
        if not t.is_punct:
            pos[i] = t.pos_
        if t.is_sent_end and i < len(words) - 1:
            sentences[i] = "转写标点/句法推测"
        if t.text in (",", ";", ":") and i < len(words) - 1:
            clauses[i] = "转写标点推测"
        head = mapping.get(t.head.i)
        # Only short, tight dependencies: not all dependencies imply indivisible groups.
        relation = {
            "det": "限定词与名词", "poss": "所属词与名词", "amod": "形容词与名词",
            "compound": "复合名词", "nummod": "数词与名词",
            "aux": "助动词与谓语", "auxpass": "助动词与谓语", "neg": "否定词与谓语",
            "prt": "短语动词内部", "pobj": "介词与宾语",
        }.get(t.dep_)
        if relation and head is not None and head != i and abs(head - i) <= 4:
            low, high = sorted([i, head])
            for edge in range(low, high):
                if edge not in sentences and edge not in clauses:
                    cohesive.setdefault(edge, []).append(relation)
    # Reference punctuation replaces inferred punctuation only at exact contiguous matches.
    if reference.strip() and reference_matched is not False:
        chunks = reference.split()
        matcher = difflib.SequenceMatcher(None, [normalize(x) for x in chunks],
                                          [normalize(w["text"]) for w in words], autojunk=False)
        reference_map = {}
        for block in matcher.get_matching_blocks():
            reference_map.update({block.b + k: block.a + k for k in range(block.size)})
        for edge in range(len(words) - 1):
            ref_i = reference_map.get(edge)
            if ref_i is not None and reference_map.get(edge + 1) == ref_i + 1:
                sentences.pop(edge, None)
                clauses.pop(edge, None)
                if re.search(r'[.!?]["\')]*$', chunks[ref_i]):
                    sentences[edge] = "用户原文标点"
                elif re.search(r'[,;:]["\')]*$', chunks[ref_i]):
                    clauses[edge] = "用户原文标点"
    for edge in set(sentences) | set(clauses):
        cohesive.pop(edge, None)
    return {"sentence_edges": sentences, "clause_edges": clauses, "cohesive_edges": cohesive,
            "pos": pos, "parser": "spaCy en_core_web_sm 3.8.0"}


def quiet_intervals(acoustics, duration):
    """Low-energy intervals measured independently of ASR punctuation/word gaps."""
    energy = acoustics.get("energy", [])
    if len(energy) < 10:
        return [], None
    db = np.array([p["dbfs"] for p in energy])
    # A relative gate is not a voice-activity detector. Use it only as quiet evidence.
    threshold = min(-32., max(-58., float(np.percentile(db, 70)) - 24.))
    # A fixed 24 dB contrast misses pauses on recordings with a noise floor.
    # Estimate that floor within this recording; still require 12 dB contrast
    # to speech and a sustained interval, not merely an ASR timestamp gap.
    floor_gate=min(-32.,float(np.percentile(db,10))+6,float(np.percentile(db,70))-12)
    threshold=max(threshold,floor_gate)
    quiet = db <= threshold
    intervals, start = [], None
    for i, flag in enumerate(quiet):
        if flag and start is None:
            start = i
        if start is not None and (not flag or i == len(quiet) - 1):
            last = i - 1 if not flag else i
            # RMS windows smear edges; report the measured window centers +/- half hop.
            left = max(0, energy[start]["t"] - .01)
            right = min(duration, energy[last]["t"] + .01)
            if right - left >= .18:
                intervals.append({"start": round(left, 3), "end": round(right, 3),
                                  "seconds": round(right - left, 3), "method": "RMS低能量区间"})
            start = None
    return intervals, round(threshold, 1)


def analyze_phrasing(result):
    rows = result.get("word_timing", [])
    words = result.get("words", [])
    report = {"revision": REVISION, "boundaries": [], "groups": [], "annotations": {},
              "syntax_status": "available", "settings": {
                  "quiet_min_seconds": .18, "cohesive_pause_hint": .25,
                  "mid_clause_long_hint": .8, "sentence_long_hint": 1.2,
                  "noise_floor_percentile":10, "noise_floor_margin_db":6, "speech_contrast_min_db":12,
                  "threshold_type": "可回听训练筛选参数，不是语言学统一标准或PTE扣分线"},
              "notes": ["停顿不等于意群错误。修辞强调、换气、思考和句子复杂度都会影响停顿。",
                        "无原文时句号及句法来自识别文本，可能错误；只提供候选，不确定判错。",
                        "意群图按可观测停顿组织，不宣称唯一正确的韵律分组。"]}
    if not rows:
        return report, []
    try:
        syntax = syntax_evidence(words, result.get("reference", ""),
                                 result.get("text_comparison", {}).get("matched"))
    except Exception as error:
        syntax = {"sentence_edges": {}, "clause_edges": {}, "cohesive_edges": {}, "pos": {}}
        report["syntax_status"] = f"unavailable: {type(error).__name__}"
        report["notes"].append("句法不可用，仅显示声学停顿，不推测意群错误。")
    # Persist JSON-stable keys; keep integer-indexed working maps local.
    report["syntax"] = {key: {str(i): value for i, value in values.items()} if isinstance(values, dict) else values
                        for key, values in syntax.items()}
    intervals, gate = quiet_intervals(result.get("acoustics", {}), result["audio"]["duration"])
    report["settings"]["energy_gate_dbfs"] = gate
    issues = []
    used_edges = set()
    for interval in intervals:
        center = (interval["start"] + interval["end"]) / 2
        candidates = []
        for i, (a, b) in enumerate(zip(rows, rows[1:])):
            if a["end"] is None or b["start"] is None:
                continue
            # Actual quiet interval must sit between, or within 100 ms of, the two word edges.
            if a["end"] <= center + .10 and b["start"] >= center - .10:
                gap_center = (a["end"] + b["start"]) / 2
                if abs(gap_center - center) <= max(.25, interval["seconds"] / 2):
                    candidates.append((abs(gap_center - center), i))
        if not candidates:
            continue
        edge = min(candidates)[1]
        if edge in used_edges:
            continue
        used_edges.add(edge)
        left, right = rows[edge], rows[edge + 1]
        sentence = syntax["sentence_edges"].get(edge)
        clause = syntax["clause_edges"].get(edge)
        relation = syntax["cohesive_edges"].get(edge, [])
        status, kind, priority = "观察到停顿", "observed", 0
        reliable = all(r["quality"] not in ("unavailable", "uncertain") for r in (left, right))
        if sentence:
            kind = "sentence"
            if interval["seconds"] >= 1.2:
                status, priority = "句间停顿偏长候选", 2
        elif relation and interval["seconds"] >= .25 and reliable:
            kind, status, priority = "cohesive_split", "紧密词组内断开候选", 3
        elif clause:
            kind = "clause"
            if interval["seconds"] >= 1.2:
                status, priority = "意群边界停顿偏长候选", 1
        else:
            kind = "within_clause"
            if interval["seconds"] >= .8:
                status, priority = "句中停顿偏长候选", 2
        source = sentence or clause or "句法模型/录音位置推测"
        if result.get("text_comparison", {}).get("matched") is False:
            kind, status, priority = "unverified", "原文不匹配，仅展示停顿", 0
        if not reliable and priority:
            status, priority = "停顿可见，词界待核查", 0
        if any(s["stop"] == edge + 1 or interval["start"] <= s["end"] <= interval["end"]
               for s in result.get("synthesis_segments", [])[:-1]):
            kind, status, priority, reliable = "synthesis_join", "合成拼接处，不比较停顿", 0, False
        boundary = {**interval, "after_word": edge, "before_word": edge + 1, "kind": kind,
                    "status": status, "source": source, "relations": sorted(set(relation)),
                    "confidence": "可测时长；功能解释待回听", "priority": priority,
                    "aligned": reliable, "id": len(report["boundaries"])}
        report["boundaries"].append(boundary)
        pitch = result.get("acoustics", {}).get("pitch", [])
        before_f0 = [p["hz"] for p in pitch if p.get("hz") and interval["start"] - .35 <= p["t"] < interval["start"]]
        after_f0 = [p["hz"] for p in pitch if p.get("hz") and interval["end"] < p["t"] <= interval["end"] + .35]
        boundary["f0_reset_semitones"] = (
            round(float(12 * np.log2(statistics.median(after_f0) / statistics.median(before_f0))), 2)
            if len(before_f0) >= 3 and len(after_f0) >= 3 else None)
        boundary["preceding_duration_ratio"] = left.get("ratio")
        boundary["prosodic_note"] = "音高重置和前词时长只作边界线索，不单独判定意群对错。"
        report["annotations"].setdefault(str(edge), []).append(
            {"type": kind, "label": f"停 {interval['seconds']:.2f}s", "boundary_id": boundary["id"],
             "severity": "review" if priority else "neutral"})
        if priority:
            detail = (f"「{left['text']} / {right['text']}」之间测得约 {interval['seconds']:.2f} 秒低能量区间；"
                      f"位置依据：{source}。")
            if kind == "cohesive_split":
                detail += f"句法关系为{'、'.join(sorted(set(relation)))}，宜优先核查是否打断紧密词组。"
                exercise = "先连读这两个词及其短语，再把换气移到短语结束或从句边界；若是刻意对比强调，可保留停顿。"
            else:
                detail += "时长超过工具的回听筛选值，不等于考试扣分；确认是否为必要换气或思考。"
                exercise = "回听停顿前后的完整意群，再做三次复读；先准备下一意群，保留必要呼吸，避免机械消除所有停顿。"
            issues.append({"title": status, "start": max(0, left["start"]), "end": right["end"],
                           "detail": detail, "exercise": exercise, "kind": "声学测量＋句法推测",
                           "confidence": "待回听确认", "priority": priority, "category": "phrasing",
                           "boundary_id": boundary["id"]})
    # Phrase units reflect actual pauses, with source clearly separated from recommendations.
    first = 0
    for boundary in report["boundaries"]:
        last = boundary["after_word"]
        if last >= first:
            report["groups"].append(group(rows, first, last, boundary["id"]))
            first = last + 1
    if first < len(rows):
        report["groups"].append(group(rows, first, len(rows) - 1, None))
    for row in rows:
        if row.get("candidate"):
            report["annotations"].setdefault(str(row["index"]), []).append(
                {"type": "duration", "label": "相对延长，需回听", "severity": "review"})
        if row.get("quality") in ("uncertain", "unavailable"):
            report["annotations"].setdefault(str(row["index"]), []).append(
                {"type": "alignment", "label": "词界待核查", "severity": "uncertain"})
    for issue in result.get("issues", []):
        if issue.get("category") == "text":
            for row in rows:
                if row["start"] is not None and row["start"] <= issue["start"] <= row["end"]:
                    report["annotations"].setdefault(str(row["index"]), []).append(
                        {"type": "repair", "label": issue["title"], "severity": "review"})
                    break
    report["counts"] = {
        "observed_pauses": len(report["boundaries"]),
        "cohesive_split_candidates": sum(b["kind"] == "cohesive_split" and b["priority"] > 0 for b in report["boundaries"]),
        "long_sentence_pause_candidates": sum(b["kind"] == "sentence" and b["priority"] > 0 for b in report["boundaries"]),
    }
    return report, issues


def group(rows, first, last, boundary_id):
    return {"first_word": first, "last_word": last,
            "text": " ".join(r["text"] for r in rows[first:last + 1]),
            "start": rows[first]["start"], "end": rows[last]["end"],
            "boundary_id": boundary_id, "source": "按可观测低能量停顿分组，非唯一推荐意群"}
