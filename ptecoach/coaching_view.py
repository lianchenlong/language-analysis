"""Teaching explanation: lexical reference and measurements are visually separate."""
from .report import esc
from .i18n import language


def bar(value, maximum, color):
    width = max(2, min(100, round(value / max(maximum, .01) * 100)))
    return f'<table width="100%" cellspacing="0"><tr><td width="{width}%" bgcolor="{color}">&nbsp;</td><td>&nbsp;</td></tr></table>'


def coaching_html(result, index, include_practice=True):
    if language() == "en":
        from .english_views import coaching_html as render
        return render(result, index, include_practice)
    coaching = result.get("coaching", {})
    item = next((p for p in coaching.get("words", []) if p["word_index"] == index), None)
    function = next((p for p in coaching.get("function_words", []) if p["word_index"] == index), None)
    text = result["words"][index]["text"]
    parts = [f"<h2>{esc(text)} · 轻重训练</h2>"]
    if not item:
        return "".join(parts) + "<p>尚未生成音节证据，可用「更多 → 维护与模型 → 补充轻重分析」。</p>"
    if function:
        parts.append("<h3>先决定：这里要强调它吗？</h3>"
                     f"<p>非强调时常见参考：/{esc(function['weak_reference'])}/<br>强读参考：/{esc(function['strong_reference'])}/</p>"
                     f"<p>{esc(function['reason'])}</p><p>{esc(function['guidance'])}</p>")
        comparison = function.get("comparison")
        if comparison:
            parts.append(f"<p>与同意群内容词的主重音核心元音相比：<br>"
                         f"时长 {comparison['duration_ratio']:.2f} 倍 · 能量差 {comparison['energy_difference_db']:+.1f} dB。</p>")
        parts.append("<p><small>这是相对测量，不是强弱读评分。对比、焦点、句末短答可强读；弱读不等于只降低音量或删除音节。</small></p>")
    patterns = item["patterns"]
    if patterns:
        parts.append("<h3>词典重音参考</h3><p>" + " / ".join(
            " — ".join(f"<b>第{i+1}主重音</b>" if p=="1" else f"第{i+1}次重音" if p=="2" else f"第{i+1}轻"
                       for i,p in enumerate(pattern.split("-"))) for pattern in patterns) + "</p>")
    if item["status"] != "measured":
        parts.append(f"<p><b>证据不足，当前不自动判定轻重。</b><br>{esc(item['reason'])}</p>")
    nuclei = item["nuclei"]
    if nuclei:
        max_duration = max(n["duration_ms"] for n in nuclei)
        max_db = max(n["energy_dbfs"] for n in nuclei)
        parts.append("<h3>核心元音的估计区间</h3><p><small>青色为词典主重音，其他为非主重音；条长是测量值，不是目标。"
                     "短核心片段仅用于定位，练习优先回听完整词和上下文。</small></p>")
        for n in nuclei:
            color = "#17867f" if n["stress"] == 1 else "#91a9b8"
            relative_db = n["energy_dbfs"] - max_db
            parts.append(f'<p><a href="seek:{n["start"]}:{n["end"]}">回听第{n["number"]}核 /{esc(n["phone"])}/</a> '
                         f'{"单核心·强弱读变体" if n["stress"] is None else "主重音" if n["stress"]==1 else "次重音" if n["stress"]==2 else "非重读"}<br>'
                         f'{n["duration_ms"]:.0f} ms · 相对本词最响核 {relative_db:+.1f} dB'
                         f' · F0 {str(n["f0_hz"])+" Hz" if n["f0_hz"] else "不可用"}</p>'
                         + bar(n["duration_ms"], max_duration, color))
        contrast = item.get("contrast")
        if contrast:
            parts.append(f"<p>主重音核 / 非重读核中位数：时长 <b>{contrast['duration_ratio']:.2f} 倍</b>；"
                         f"能量 <b>{contrast['energy_difference_db']:+.1f} dB</b>。"
                         f"音高差 {str(contrast['f0_difference_semitones'])+' 半音' if contrast['f0_difference_semitones'] is not None else '不可用'}。</p>")
    cue_title=("待回听：突出位置与词典主重音不同" if item.get("prominent_index") is not None else
               "待回听：音节轻重反差偏小") if item["candidate"] else "测量说明"
    parts.append(f"<p><b>{cue_title}</b><br>{esc(item['reason'])}</p>")
    if item["status"] != "measured":
        parts.append("<p><b>当前不据这些区间判定轻重是否正确。</b>仍可根据词典重音做下面的主动练习。</p>")
    if include_practice:
        from .coaching import lesson
        assignment = lesson(result, index)
        parts.append(f"<h3>这次只练：{esc(assignment['goal'])}</h3>"
                     f"<p>{esc(assignment['text'])}</p>"
                     + "".join(f"<p>{i+1}. {esc(step)}</p>" for i,step in enumerate(assignment["steps"])))
    parts.append("<p><small>核心元音区间由模型估计，不等于完整音节长度。不同元音固有时长不同；不要求每个重音核都最长最响。"
                 "已有音高或元音性质反差时，不应只为了条形图增加音量。</small></p>")
    return "".join(parts)


def word_measurements_html(result, index):
    if language() == "en":
        from .english_views import word_measurements_html as render
        return render(result, index)
    rows = result.get("word_timing", [])
    if index >= len(rows):
        return "<p>当前没有逐词测量；可在管理中补充分析。</p>"
    row = rows[index]
    value = lambda key, unit="": "未测得" if row.get(key) is None else f"{esc(row[key])}{unit}"
    parts = ["<h3>词级声学测量</h3><table cellpadding='5'>",
             f"<tr><td>词内总时长</td><td>{value('duration_ms', ' ms')}</td></tr>",
             f"<tr><td>词典音节数</td><td>{esc(' / '.join(map(str, row.get('syllables', []))) or '未收录')}</td></tr>",
             f"<tr><td>每音节耗时</td><td>{value('ms_per_syllable', ' ms')}</td></tr>",
             f"<tr><td>相对本段中位数</td><td>{value('ratio', ' 倍')}</td></tr>",
             f"<tr><td>前 / 后词界间隙</td><td>{value('gap_before_ms', ' ms')} / {value('gap_after_ms', ' ms')}</td></tr>",
             f"<tr><td>中位音高 / 变化</td><td>{value('f0_median', ' Hz')} / {value('f0_range_semitones', ' 半音')}</td></tr>",
             f"<tr><td>中位能量</td><td>{value('energy_dbfs', ' dBFS')}</td></tr></table>",
             f"<p>{esc(row.get('note', ''))}<br><small>{esc(row.get('timing_source', '模型估计'))}。"
             "词界间隙不一定为静音；自身中位数不是标准语速。</small></p>"]
    if row.get("start") is not None and row.get("end") is not None:
        candidates = [p for p in result.get("phonemes", [])
                      if p["word"].lower().strip(".,!?;:") == row["text"].lower().strip(".,!?;:")
                      and p["end"] >= row["start"] and p["start"] <= row["end"]]
        if candidates:
            phone = min(candidates, key=lambda p: abs(p["start"] - row["start"]))
            parts.append(f"<h3>音素线索 · 实验性</h3><p>词典 / 模型参考：{esc(' / '.join(phone['expected']))}<br>"
                         f"模型观察：{esc(phone['observed'] or '不稳定')}</p>"
                         "<p>差异也可能来自连读、弱读、口音变体或识别误差。未经有效性验证，不直接判音素对错。</p>")
    return "".join(parts)


def inspection_html(result, assignment=None, index=None, issue=None, boundary=None, detailed=False):
    """One place for listening context, uncertainty, an exercise and its evidence."""
    if language() == "en":
        from .english_views import inspection_html as render
        return render(result, assignment, index, issue, boundary, detailed)
    if index is None and assignment is None and boundary is None:
        return ("<h2>选区依据与练习</h2><p>选择单词、标记或短语，查看原句、测量与练习建议。</p>")
    word = result["words"][index]["text"] if index is not None else "所选短语"
    title = boundary["status"] if boundary else issue["title"] if issue else word if assignment is None or assignment["word"] != "所选短语" else "所选短语"
    parts = [f"<h2>{esc(title)}</h2>"]
    if assignment:
        parts.append(f"<p style='font-size:12pt'><b>{esc(assignment['text'])}</b></p>")
    if issue:
        parts.append(f"<p><b>观察：</b>{esc(issue['detail'])}</p>"
                     f"<p><small>{esc(issue.get('kind', '模型线索'))} · {esc(issue.get('confidence', '待回听'))}</small></p>")
    if boundary:
        parts.append(f"<p><b>实测停顿：</b>{boundary['seconds']:.2f} 秒，位于 {boundary['start']:.2f}–{boundary['end']:.2f}s。</p>"
                     "<p>回听两侧意群，区分自然换气、语义分组与意外断开；时长本身不是错误。</p>")
        if detailed:
            parts.append(f"<h3>停顿依据</h3><p>位置来源：{esc(boundary['source'])}<br>"
                         f"句法线索：{esc('、'.join(boundary['relations']) or '无紧密词组断开证据')}<br>"
                         f"测量：{esc(boundary['method'])}；不是直接把词界间隙当静音。</p>")
            for key, label, unit in (("f0_reset_semitones", "边界前后音高变化", "半音"),
                                     ("preceding_duration_ratio", "前词时长相对本段基线", "倍")):
                if boundary.get(key) is not None:
                    parts.append(f"<p>{label}：{boundary[key]:.2f} {unit}（观察值）。</p>")
    if index is not None and not boundary:
        coaching = result.get("coaching", {})
        lexical = next((p for p in coaching.get("words", []) if p["word_index"] == index), None)
        function = next((p for p in coaching.get("function_words", []) if p["word_index"] == index), None)
        if lexical and lexical.get("patterns"):
            parts.append("<p><b>词典重音：</b>" + " / ".join(
                " — ".join(f"第{i+1}主重音" if p == "1" else f"第{i+1}次重音" if p == "2" else f"第{i+1}非重读"
                           for i, p in enumerate(pattern.split("-"))) for pattern in lexical["patterns"]) + "</p>")
        if function:
            parts.append(f"<p><b>语境读法：</b>非强调参考 /{esc(function['weak_reference'])}/；"
                         f"强读参考 /{esc(function['strong_reference'])}/。<br>{esc(function['reason'])}</p>")
        if lexical:
            state = "核心元音可测；不代表重音正确" if lexical.get("status") == "measured" else "核心元音证据不足，不自动判轻重"
            parts.append(f"<p><small>{state}。词典是参照，原音回听才是核查对象。</small></p>")
        else:
            parts.append("<p><small>音节证据暂不可用；可先回听词尾和连贯性。</small></p>")
    if assignment:
        parts.append(f"<h3>练习目标：{esc(assignment['goal'])}</h3>" +
                     "".join(f"<p>{n+1}. {esc(step)}</p>" for n, step in enumerate(assignment["steps"])))
    else:
        parts.append("<p>当前没有可靠的短语时间，暂不能建立复录比较；可先回听整段、修正转写并重新对齐。</p>")
    if detailed and index is not None and not boundary:
        from .evidence_view import details_html
        parts.append(word_measurements_html(result, index))
        parts.append(details_html(result, index))
        parts.append(coaching_html(result, index, include_practice=False))
    elif not detailed:
        parts.append("<p><small>声学数值只作回听参照；详细数值可从选区工具查看。</small></p>")
    return "".join(parts)


def practice_html(result):
    if language() == "en":
        from .english_views import practice_html as render
        return render(result)
    p = result.get("practice", {})
    assignment = p.get("assignment", {})
    parts = ["<h2>复录对比</h2>",
             f"<p>目标：{esc(assignment.get('goal', ''))}<br>{esc(assignment.get('text', ''))}</p>"]
    for name, values in p.get("measures", {}).items():
        title = "相对时长倍数" if name == "duration_ratio" else "录音内相对能量差（dB）"
        parts.append(f"<p><b>{title}</b><br>原录音 {values['before']} → 复录 {values['after']}</p>")
    parts.append(f"<p>{esc(p.get('note', ''))}</p>"
                 '<p><a href="practice-audio:compare">原录音 / 复录 A-B 回听</a></p>'
                 "<p>回听时先确认词没有漏音、吞音或用喊声制造重音。随后换一句使用同一表达，检验是否能迁移。</p>")
    return "".join(parts)
