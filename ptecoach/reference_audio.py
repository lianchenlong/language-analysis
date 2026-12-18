"""Same-text acoustic comparison, never a pronunciation correctness score."""
import copy
import difflib
import hashlib
import json
import math
import statistics



def word_keys(result):
    from .analysis import tokens
    return [" ".join(tokens(w["text"])) for w in result.get("words", [])]


def text_signature(result):
    return hashlib.sha256(json.dumps(word_keys(result), ensure_ascii=False).encode("utf8")).hexdigest()


def reliable(row):
    return (row.get("quality") == "aligned" and row.get("start") is not None
            and row.get("end") is not None and row["end"] > row["start"]
            and row.get("duration_ms") is not None and row["duration_ms"] > 0)


def compare_reference(user, reference, *, duration_ratio=1.6, pause_delta=.2):
    """Ordered matching; a missing/unreliable word is not a pronunciation error."""
    output = _compare(user, reference, duration_ratio, pause_delta)
    if not output["usable"]:
        return output
    output["reliable_coverage"] = len(output["pairs"]) / len(user["words"])
    output["prosody"] = paired_prosody(user, reference, output["pairs"])
    output["phone_contrasts"] = phone_contrasts(user, reference, output["pairs"])
    add_group_rhythm(user, reference, output)
    secondary = reference.get("cross_check")
    if secondary is not None:
        check = _compare(user, secondary, duration_ratio, pause_delta)
        output["secondary_contrasts"] = phone_contrasts(user, secondary, check["pairs"])
        output["cross_check"] = {"voice": secondary.get("provenance", {}).get("voice"),
                                 "reliable_pairs": len(check["pairs"]), "usable": check["usable"]}
        # The second reading can veto a cue, never change the main mapping.
        for index, notes in list(output["annotations"].items()):
            supported = {n["type"]: n for n in check["annotations"].get(index, [])}
            confirmed = []
            for note in notes:
                other = supported.get(note["type"])
                if not other:
                    continue
                a, b = sorted((note["expected"], other["expected"]))
                if (b-a >= pause_delta if note["type"] == "reference_pause" else b >= duration_ratio*a and b-a >= 80):
                    continue
                confirmed.append({**note, "cross_checked": True})
            if confirmed:
                output["annotations"][index] = confirmed
            else:
                del output["annotations"][index]
    return output


def phone_contrasts(user, reference, pairs):
    from .phone_evidence import paired_margins
    def evidence(record):
        return {p['word_index']: p for p in record.get('phonemes', [])
                if p.get('word_index') is not None and not p.get('alternative')}
    left, right = evidence(user), evidence(reference)
    out = {}
    for pair in pairs:
        i, j = pair['user_index'], pair['reference_index']
        if i in left and j in right:
            values = paired_margins(left[i], right[j])
            if values:
                out[str(i)] = values
    return out


def add_group_rhythm(user, reference, comparison):
    """Relative word length only inside complete, equally bounded phrase groups."""
    groups = {(g["first_word"], g["last_word"]) for g in reference.get("phrasing", {}).get("groups", [])}
    pairs = {p["user_index"]: p for p in comparison["pairs"]}
    joins = {s["stop"]-1 for s in reference.get("synthesis_segments", [])[:-1]}
    for group in user.get("phrasing", {}).get("groups", []):
        first, last = group["first_word"], group["last_word"]
        if last-first < 2 or first not in pairs:
            continue
        start = pairs[first]["reference_index"]
        if (start, start+last-first) not in groups:
            continue
        indices = range(first, last+1)
        if any(i not in pairs or pairs[i]["reference_index"] != start+i-first or
               pairs[i]["reference_index"] in joins for i in indices):
            continue
        medians = [statistics.median(pairs[i][key] for i in indices) for key in ("user_ms", "reference_ms")]
        for i in indices:
            a, b = pairs[i]["user_ms"]/medians[0], pairs[i]["reference_ms"]/medians[1]
            comparison["prosody"][str(i)]["group_ratio"] = {
                "user": round(a, 3), "reference": round(b, 3), "delta": round(a-b, 3)}


def _compare(user, reference, duration_ratio, pause_delta):
    output = {"status": "未添加示范", "mapping": {}, "coverage": 0., "usable": False,
              "annotations": {}, "pace_scale": None, "pairs": [], "reliable_coverage": 0., "prosody": {}}
    if not reference:
        return output
    if reference.get("target_signature") != text_signature(user):
        output["status"] = "文本已修改，请重新添加同文本示范"
        return output
    a, b = word_keys(user), word_keys(reference)
    if not a or not b:
        output["status"] = "转写不可用，暂不能逐词对比"
        return output
    mapping = {}
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            if a[block.a + offset]:
                mapping[block.a + offset] = block.b + offset
    coverage = len(mapping) / max(len(a), len(b))
    output["coverage"] = coverage
    if coverage < .9:
        output["status"] = f"文本匹配 {coverage:.0%}，不足 90%；仅保留整段试听"
        return output
    output.update(mapping=mapping, usable=True, status=f"同文本匹配 {coverage:.0%} · 差异需回听")
    left, right = user.get("word_timing", []), reference.get("word_timing", [])
    for i, j in mapping.items():
        if i < len(left) and j < len(right) and reliable(left[i]) and reliable(right[j]):
            output["pairs"].append({"user_index": i, "reference_index": j,
                                    "user_ms": left[i]["duration_ms"], "reference_ms": right[j]["duration_ms"]})
    joins = {s["stop"]-1 for s in reference.get("synthesis_segments", [])[:-1]}
    edges = joins | {i+1 for i in joins}
    baselines = [p for p in output["pairs"] if p["reference_index"] not in edges
                 and not left[p["user_index"]].get("boundary") and not right[p["reference_index"]].get("boundary")]
    if len(baselines) >= 8:
        scale = statistics.median(p["user_ms"] / p["reference_ms"] for p in baselines)
        output["pace_scale"] = scale
        for pair in baselines:
            i, j = pair["user_index"], pair["reference_index"]
            # Context adjacent to edits cannot support a local emphasis comparison.
            if mapping.get(i - 1) != j - 1 or mapping.get(i + 1) != j + 1:
                continue
            expected = pair["reference_ms"] * scale
            ratio = pair["user_ms"] / expected
            if ratio >= duration_ratio and pair["user_ms"] - expected >= 80:
                output["annotations"].setdefault(str(i), []).append({
                    "type": "reference_duration", "severity": "compare", "expected": expected,
                    "label": f"相对示范局部偏长 {ratio:.1f}×（已按整段语速折算）；强调或句意不同也会造成差异"})
    ref_pauses = {(p["after_word"], p["before_word"]): p
                  for p in reference.get("phrasing", {}).get("boundaries", []) if p.get("aligned")}
    for pause in user.get("phrasing", {}).get("boundaries", []):
        i, k = pause["after_word"], pause["before_word"]
        j, m = mapping.get(i), mapping.get(k)
        other = ref_pauses.get((j, m))
        if not pause.get("aligned") or other is None or j is None or m != j + 1 or j in joins:
            continue
        if i >= len(left) or k >= len(left) or m >= len(right):
            continue
        if not all(reliable(r) for r in (left[i], left[k], right[j], right[m])):
            continue
        delta = pause["seconds"] - other["seconds"]
        if delta >= pause_delta:
            output["annotations"].setdefault(str(i), []).append({
                "type": "reference_pause", "severity": "compare", "expected": other["seconds"],
                "label": f"此处停顿：你 {pause['seconds']:.2f}s / 示范 {other['seconds']:.2f}s；回听是否为合理换气"})
    return output


def paired_prosody(user, reference, pairs):
    """Descriptive only. Compare within-speaker contrasts over the same reliable words."""
    def profiles(record, key, paired_key, other):
        rows = [record["word_timing"][p[key]] for p in pairs]
        counterparts = [other["word_timing"][p[paired_key]] for p in pairs]
        nuclei = {p["word_index"]: p for p in record.get("coaching", {}).get("words", [])
                  if p.get("status") == "measured"}
        def baseline(field):
            data = [r[field] for r, s in zip(rows, counterparts)
                    if r.get(field) is not None and s.get(field) is not None]
            return statistics.median(data) if len(data) >= 3 else None
        pitch, energy = baseline("f0_median"), baseline("energy_dbfs")
        for pair, row in zip(pairs, rows):
            values = {}
            if pitch and row.get("f0_median"):
                values["pitch_st"] = 12*math.log2(row["f0_median"]/pitch)
            if energy is not None and row.get("energy_dbfs") is not None:
                values["energy_db"] = row["energy_dbfs"] - energy
            for name in ("f0_range_semitones", "f0_peak_fraction", "f0_movement_st"):
                if row.get(name) is not None:
                    values[name] = row[name]
            item = nuclei.get(pair[key])
            if item and len(item["nuclei"]) > 1 and item.get("primary_index") is not None:
                lengths = [n["duration_ms"] for n in item["nuclei"]]
                if sum(lengths):
                    values["nucleus_share"] = lengths[item["primary_index"]]/sum(lengths)
            yield values
    result = {}
    for pair, a, b in zip(pairs, profiles(user, "user_index", "reference_index", reference),
                          profiles(reference, "reference_index", "user_index", user)):
        result[str(pair["user_index"])] = {
            k: {"user": round(v, 3), "reference": round(b[k], 3), "delta": round(v-b[k], 3)}
            for k, v in a.items() if k in b}
    return result


def display_annotations(result, comparison=None):
    annotations = copy.deepcopy(result.get("phrasing", {}).get("annotations", {}))
    # Preserve every actionable issue's identity, including those formerly only
    # listed in the overview. Match by occurrence/time, never by word spelling.
    from .learning import eligible_issues
    from .feedback import issue_cue
    rows=result.get("word_timing") or result.get("words",[])
    for issue in eligible_issues(result):
        issue_index=result["issues"].index(issue)
        index=issue.get("word_index")
        if issue.get("category")=="phrasing":
            boundary=next((p for p in result.get("phrasing",{}).get("boundaries",[])
                           if p["id"]==issue.get("boundary_id")),None)
            if boundary:
                index=boundary["after_word"]
        if index is None and rows:
            middle=(issue["start"]+issue["end"])/2
            timed=[(i,r) for i,r in enumerate(rows) if r.get("start") is not None and r.get("end") is not None]
            if timed:
                index=min(timed,key=lambda pair:abs((pair[1]["start"]+pair[1]["end"])/2-middle))[0]
        if index is not None:
            annotations.setdefault(str(index),[]).append({
                "type":"issue_link","issue_index":issue_index,"category":issue.get("category","acoustic"),
                "label":issue["title"]+"："+issue["detail"],"severity":"review",
                **issue_cue(issue,result)})
    for key, notes in (comparison or {}).get("annotations", {}).items():
        annotations.setdefault(key, []).extend(copy.deepcopy(notes))
    return annotations


def mapped_range(user, reference, comparison, first, last):
    """Only a complete, consecutive, reliable phrase supports paired playback."""
    mapping = comparison.get("mapping", {})
    indices = [mapping.get(i) for i in range(first, last + 1)]
    if not indices or any(i is None for i in indices):
        return None
    if indices != list(range(indices[0], indices[0] + len(indices))):
        return None
    left, right = user.get("word_timing", []), reference.get("word_timing", [])
    if last >= len(left) or indices[-1] >= len(right):
        return None
    if not all(reliable(left[i]) and reliable(right[j])
               for i, j in zip(range(first, last + 1), indices)):
        return None
    return (right[indices[0]]["start"], right[indices[-1]]["end"])


def relative_trace(result, first, last, kind):
    """Historical phrase API delegates to the shared main-graph calculation."""
    from .audio_compare import trace
    rows=result.get("word_timing",[])
    if not 0 <= first <= last < len(rows):
        return [],[],None
    start,end=rows[first].get("start"),rows[last].get("end")
    if start is None or end is None:
        return [],[],None
    values=trace(result,kind,(start,end),-start,relative=True)
    return values["x"],values["y"],values["baseline"]

