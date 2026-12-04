"""Audio-led speech practice; observations stay separate from judgments."""
import html
from .i18n import language

CATEGORIES = {
    "phrasing": "意群与停顿", "text": "重复与填充",
    "word_pacing": "词内节奏", "stress_contrast": "音节轻重",
    "function_weight": "虚词突出",
}
def eligible_issues(result):
    # Keep the established validity boundary even for externally loaded reports.
    return [item for item in result.get("issues", [])
            if item.get("category") != "phoneme"
            or result.get("capabilities", {}).get("phoneme_diagnosis_validated", False)]


def priorities(result):
    """Recording and alignment quality precede category-diverse audio cues."""
    items = []
    words = result.get("words", [])
    if not words or not result.get("regions"):
        return [{"title": "先取得可分析的录音", "detail": result.get("status", "语音或转写证据不足。"),
                 "action": "检查录音音量和内容，再重新分析。", "kind": "gate"}]
    quality = result.get("quality", {})
    if quality.get("clipping_ratio", 0) > .001:
        items.append({"title": "先改善录音质量", "detail": "存在削波线索，可能影响后续发音观察。",
                      "action": "降低输入增益，保持设备和距离稳定后重录。", "kind": "gate"})
    comparison = result.get("text_comparison", {})
    if comparison.get("matched") is False:
        items.append({"title": "先核对辅助文本与转写", "detail": "文本差异较大，会影响词音对齐和逐词测量。",
                      "action": "回听录音，修正识别文字或辅助文本；文字差异不能直接当成发音错误。", "kind": "alignment"})
    grouped = {}
    issues = eligible_issues(result)
    for item in sorted(issues, key=lambda row: (-row.get("priority", 0), row.get("start", 0))):
        if item.get("title") == "录音存在削波线索":
            continue
        category = item.get("category", "acoustic")
        grouped.setdefault(category, []).append(item)
    for category, group in grouped.items():
        item = group[0]
        items.append({"title": item["title"], "detail": item["detail"], "action": item["exercise"],
                      "kind": "review", "category": category, "count": len(group),
                      "issue_index": result["issues"].index(item), "issue": item})
    if not items:
        items.append({"title": "主动回听一段完整语流", "detail": "本次未形成优先线索，不等于发音无误。",
                      "action": "检查关键词和词尾是否清楚、重音是否传意，再选一段复录；换句话检验是否能迁移。",
                      "kind": "listen"})
    return items[:3]


def recurring_cues(current, records):
    """Count record-level candidates, excluding drills and known duplicate audio."""
    records = sorted([current] + list(records), key=lambda r: r.get("created", ""), reverse=True)
    seen, selected = set(), []
    for record in records:
        if record.get("practice"):
            continue
        identity = record.get("recording_fingerprint") or record.get("id")
        if identity in seen or not record.get("words") or not record.get("regions"):
            continue
        seen.add(identity)
        selected.append(record)
        if len(selected) >= 20:
            break
    counts = {category: sum(any(i.get("category") == category for i in eligible_issues(r)) for r in selected)
              for category in CATEGORIES}
    return {"sample_size": len(selected), "records": selected, "cues": [
        {"category": category, "title": CATEGORIES[category], "records": count}
        for category, count in sorted(counts.items(), key=lambda pair: -pair[1]) if count >= 2]}


def habits_html(result, records):
    if language() == "en":
        from .english_views import habits_html as render
        return render(result, records)
    esc = lambda value: html.escape(str(value))
    recurring = recurring_cues(result, records)
    parts = ["<h2>近期反复出现的线索</h2>",
             f"<p>最近 {recurring['sample_size']} 条可分析主录音（最多 20 条），不按材料来源分类。</p>",
             "<p>排除关联短语复录与已识别的同音频副本。只统计候选出现的记录数，不按错误次数排名。</p>"]
    for cue in recurring["cues"]:
        parts.append(f"<h3>{esc(cue['title'])} · {cue['records']} 条记录</h3>")
        for record in recurring["records"]:
            if any(i.get("category") == cue["category"] for i in eligible_issues(record)):
                parts.append(f'<p><a href="record:{esc(record["id"])}">{esc(record["created"][:16])} · '
                             f'{esc(record["audio"]["name"])}</a></p>')
    if not recurring["cues"]:
        parts.append("<p>尚无跨记录重复线索，或可用样本不足。</p>")
    parts.append("<p>这些是重复出现的模型线索，不是已确认的语言习惯。点击记录回听复核；旧记录可能无法识别音频副本。"
                 "需确认录音来自同一人；不同内容中都出现且回听确认后，才值得作为持续训练目标。"
                 "录音长度、说话情境与设备不同，不能直接比较问题总数来判断进步。</p>")
    return "".join(parts)


def learning_html(result, interactive=False):
    if language() == "en":
        from .english_views import learning_html as render
        return render(result, interactive)
    esc = lambda value: html.escape(str(value))
    metrics, coaching = result.get("metrics", {}), result.get("coaching", {})
    counts = coaching.get("counts", {})
    shown = lambda value: "未测得" if value is None else str(value)
    parts = ["<h2>本次优先线索</h2>"]
    if not interactive:
        parts.append("<p>从声音找到线索，回听确认后，一次只练一个目标。</p>")
    parts.append("<table cellpadding='4' width='100%'>"
                 "<tr><td>发音清晰度</td><td>需回听核查，不自动判定音素对错</td></tr>"
                 f"<tr><td>停顿与连贯</td><td>{shown(metrics.get('pause_count'))} 处 VAD 停顿 · "
                 f"{shown(metrics.get('speech_rate_wpm'))} 词/分</td></tr>"
                 f"<tr><td>词内重音</td><td>{shown(counts.get('multisyllabic_measured'))} 个可测多音节词 · "
                 f"{shown(counts.get('contrast_review'))} 条核查线索</td></tr>"
                 f"<tr><td>句中强弱读</td><td>{shown(counts.get('function_review'))} 条核查线索</td></tr></table>"
                 "<p><small>候选数量不是分数；没有线索也不代表全部正确。</small></p>")
    queue = priorities(result)
    if result.get("practice"):
        parts.append("<p>当前是短语复录，可打开「复录结果」查看前后对比。</p>")
    for n, item in enumerate(queue, 1):
        parts.append(f"<h3>{n}. {esc(item['title'])}</h3>")
        if item["kind"] == "review":
            issue = item["issue"]
            if interactive:
                i = item["issue_index"]
                parts.append(f'<p><a href="review:{i}">回听这一处</a>　<a href="inspect:{i}">查看依据与练法 →</a></p>')
            parts.append(f"<p><small>同类 {item['count']} 处 · 待回听核查</small></p>" if interactive else
                         f"<p><small>{esc(issue['confidence'])} · 同类 {item['count']} 处</small></p>")
        if not interactive or item["kind"] != "review":
            parts.append(f"<p>{esc(item['detail'])}</p>")
        if not interactive or item["kind"] != "review":
            parts.append(f"<p><b>行动：</b>{esc(item['action'])}</p>")
        if item["kind"] == "alignment":
            differences = result.get("text_comparison", {}).get("differences", [])
            for difference in differences[:5]:
                parts.append(f"<p>原文「{esc(difference['reference'])}」→ 转写「{esc(difference['spoken'])}」</p>")
            if len(differences) > 5:
                parts.append("<p>其余文字差异见完整报告。</p>")
        if interactive and item["kind"] in ("alignment", "listen"):
            parts.append('<p><a href="listen:all">回听整段</a></p>')
    parts.append("<p><small>点线索看图 → 只改一处 → 复录回听</small></p>" if interactive else
                 "<p><small>保留词尾和音节完整性，以同短语 A/B 回听确认，再换句话检验；不以条形图更长、更短或更响作为练成标准。</small></p>")
    return "".join(parts)


def range_assignment(result, first, last):
    """An explicitly selected phrase must remain the exact re-recording target."""
    if not 0 <= first <= last < len(result.get("words", [])):
        raise ValueError("请先选择录音中的词或短语。")
    rows = result.get("word_timing", [])
    if last >= len(rows) or rows[first].get("start") is None or rows[last].get("end") is None:
        raise ValueError("选区端点缺少时间，请先重新对齐。")
    return {"parent_id": result["id"], "target_index": first, "first": first, "last": last,
            "word": "所选短语", "kind": "fluency",
            "text": " ".join(w["text"] for w in result["words"][first:last + 1]),
            "goal": "在完整意群中保持发音清楚、重音有主次、语流连贯",
            "steps": ["回听选区，选定一个要改善的地方：词尾、停顿或重弱读。",
                      "先慢读保持完整，再恢复自然节奏；不要为提速吞音。",
                      "录下同一短语作 A/B 回听；最后换一个句子检验。"]}


def focus_assignment(result, issue):
    from .coaching import lesson
    rows = result.get("word_timing", [])
    index = issue.get("word_index")
    if index is None:
        middle = (issue["start"] + issue["end"]) / 2
        timed = [row for row in rows if row.get("start") is not None and row.get("end") is not None]
        if not timed:
            raise ValueError("缺少可靠的词时间，先修正转写并重新对齐，或回听完整回答。")
        index = min(timed, key=lambda row: abs((row["start"] + row["end"]) / 2 - middle))["index"]
    if not 0 <= index < len(rows):
        raise ValueError("当前词时间不完整，请先重新对齐。")
    assignment = lesson(result, index)
    if issue.get("category") not in ("stress_contrast", "function_weight"):
        # Include both sides of a pause, even when context_range stops at it.
        covered = [r["index"] for r in rows if r.get("start") is not None and r.get("end") is not None
                   and r["start"] <= issue["end"] and r["end"] >= issue["start"]]
        if covered:
            assignment["first"] = min(assignment["first"], min(covered))
            assignment["last"] = max(assignment["last"], max(covered))
            assignment["text"] = " ".join(w["text"] for w in result["words"][assignment["first"]:assignment["last"] + 1])
        assignment.update(kind="fluency", goal=issue["title"],
                          steps=["回听并核查这个线索是否真实；识别或词界有误时先修正。",
                                 issue["exercise"], "录同一短语作 A/B 回听，确认清晰度和完整性，再换句检验。"])
    return assignment
