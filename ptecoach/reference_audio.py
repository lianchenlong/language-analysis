"""Same-text acoustic comparison, never a pronunciation correctness score."""
import copy
import difflib
import hashlib
import json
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


def compare_reference(user, reference):
    """Ordered matching; a missing/unreliable word is not a pronunciation error."""
    output = {"status": "未添加示范", "mapping": {}, "coverage": 0., "usable": False,
              "annotations": {}, "pace_scale": None, "pairs": []}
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
    baselines = [p for p in output["pairs"]
                 if not left[p["user_index"]].get("boundary") and not right[p["reference_index"]].get("boundary")]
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
            if ratio >= 1.6 and pair["user_ms"] - expected >= 80:
                output["annotations"].setdefault(str(i), []).append({
                    "type": "reference_duration", "severity": "compare",
                    "label": f"相对示范局部偏长 {ratio:.1f}×（已按整段语速折算）；强调或句意不同也会造成差异"})
    ref_pauses = {(p["after_word"], p["before_word"]): p
                  for p in reference.get("phrasing", {}).get("boundaries", []) if p.get("aligned")}
    for pause in user.get("phrasing", {}).get("boundaries", []):
        i, k = pause["after_word"], pause["before_word"]
        j, m = mapping.get(i), mapping.get(k)
        other = ref_pauses.get((j, m))
        if not pause.get("aligned") or other is None or j is None or m != j + 1:
            continue
        if i >= len(left) or k >= len(left) or m >= len(right):
            continue
        if not all(reliable(r) for r in (left[i], left[k], right[j], right[m])):
            continue
        delta = pause["seconds"] - other["seconds"]
        if delta >= .2:
            output["annotations"].setdefault(str(i), []).append({
                "type": "reference_pause", "severity": "compare",
                "label": f"此处停顿：你 {pause['seconds']:.2f}s / 示范 {other['seconds']:.2f}s；回听是否为合理换气"})
    return output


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

