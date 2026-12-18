import html
import json
from pathlib import Path
from .i18n import language
from .evidence_view import phone_html, comparison_html

DISCLAIMER = "本报告用于回听与练习，不提供 PTE 评分。模型线索需结合原音核查。"
METRICS = {
    "word_count": ("转写词数", "词"),
    "speech_rate_wpm": ("语速（含句内停顿）", "词/分"),
    "articulation_rate_wpm": ("发声语速（排除 VAD 非语音区间）", "词/分"),
    "speech_seconds": ("检测到的语音", "秒"),
    "leading_silence": ("开头非语音", "秒"),
    "trailing_silence": ("结尾非语音", "秒"),
    "pause_count": ("句间 / 句内停顿", "处"),
    "pause_seconds": ("内部停顿总长", "秒"),
    "longest_run": ("最长连续语音", "秒"),
    "local_rate_cv": ("局部语速变异系数", ""),
}


def esc(value):
    return html.escape(str(value))


def report_html(result, interactive=False):
    if language() == "en":
        from .english_views import report_html as render
        return render(result, interactive)
    from .learning import learning_html
    reference_section = ""
    if result.get("speech_reference"):
        from .reference_audio import compare_reference
        reference = result["speech_reference"]
        comparison_audio = compare_reference(result, reference)
        provenance = reference.get("provenance", {})
        reference_section = (f"<h2>同文本示范对比</h2><p>{esc(provenance.get('label', '用户导入示范'))} · "
                             f"{esc(provenance.get('voice', reference['audio']['name']))}<br>"
                             f"{esc(comparison_audio['status'])}</p>"
                             "<p>示范不是唯一正确读法；合成语音未作真人标准验收。时长筛选先折算整段语速，"
                             "音高/能量图以各自中位数归一化；对比视图按可靠词界映射显示时间，原音和真实测量不变。图形差异不直接判断发音对错。</p>")
        reference_section += comparison_html(result, comparison_audio)
        for key, notes in comparison_audio["annotations"].items():
            reference_section += f"<p><b>{esc(result['words'][int(key)]['text'])}</b>：" + "；".join(esc(n["label"]) for n in notes) + "</p>"
    metrics = result.get("metrics", {})
    cards = [
        f"<td><small>{label}</small><br><b>{esc(metrics.get(key)) if metrics.get(key) is not None else '不可用'}</b> {unit}</td>"
        for key, (label, unit) in METRICS.items()]
    metric_rows = "".join("<tr>" + "".join(cards[i:i + 3]) + "</tr>" for i in range(0, len(cards), 3))
    issues = []
    for issue in result.get("issues", []):
        position = f"{issue['start']:.2f}–{issue['end']:.2f} 秒"
        if interactive:
            position = f'<a href="seek:{issue["start"]:.3f}:{issue["end"]:.3f}">回听 {position}</a>'
        issues.append(f"""<article><span class="tag">{esc(issue['kind'])} · {esc(issue['confidence'])}</span>
        <h3>{esc(issue['title'])}</h3><p>{position}</p><p>{esc(issue['detail'])}</p>
        <p><b>练习：</b>{esc(issue['exercise'])}</p></article>""")
    words = []
    for word in result.get("words", []):
        text = esc(word["text"])
        if interactive and word.get("start") is not None:
            text = f'<a href="seek:{word["start"]:.3f}:{word["end"]:.3f}">{text}</a>'
        words.append(text)
    warnings = "".join(f"<li>{esc(w)}</li>" for w in result.get("limitations", []))
    original = result.get("original_transcript", "")
    revised = result.get("transcript", "")
    comparison = result.get("text_comparison") or {}
    differences = "".join(f"<li>{esc(d['label'])}：原文「{esc(d['reference'])}」 / 转写「{esc(d['spoken'])}」</li>"
                          for d in comparison.get("differences", []))
    phonemes = "".join(
        f"<tr><td>{esc(p['word'])}</td><td>{esc(' / '.join(p['expected']))}</td>"
        f"<td>{esc(p['observed'])}</td><td>{p['start']:.2f}–{p['end']:.2f}s</td>"
        f"<td>{'差异较大，需核查' if p['candidate'] and 'supported_distance' not in p else '不作正确性判断'}</td></tr>"
        for p in result.get("phonemes", []))
    timing_rows = []
    for row in result.get("word_timing", []):
        word = esc(row["text"])
        if interactive and row.get("start") is not None:
            word = f'<a href="seek:{row["start"]}:{row["end"]}">{word}</a>'
        timing_rows.append("<tr>" + "".join(f"<td>{value}</td>" for value in (
            word, str(row["duration_ms"]) if row["duration_ms"] is not None else "不可用",
            "/".join(map(str, row["syllables"])) or "未知",
            str(row["ms_per_syllable"]) if row["ms_per_syllable"] is not None else "变体 / 未知",
            str(row["ratio"]) if row.get("ratio") is not None else "不可用",
            "待回听" if row["candidate"] else ("边界词" if row["boundary"] else "观察"),
            esc(row["dictionary"].get("phonetic") or ""),
            esc(row["dictionary"].get("translation") or "").replace("\n", "<br>"))) + "</tr>")
    prosody_section = ""
    if timing_rows:
        prosody_section = f"""<h2>逐词节奏与查词</h2>
        <p>本段自身中位数：{result.get('prosody', {}).get('baseline_ms_per_syllable')} ms/音节。
        不是正常速度阈值；词界是模型估计，句末和重音可自然延长。</p>
        <table><tr><th>词</th><th>时长 ms</th><th>音节</th><th>ms/音节</th><th>相对自身倍数</th><th>说明</th><th>词典音标</th><th>中文释义</th></tr>
        {''.join(timing_rows)}</table>"""
    phrasing = result.get("phrasing", {})
    boundaries_html = []
    for boundary in phrasing.get("boundaries", []):
        text = esc(boundary["status"])
        if interactive:
            text = f'<a href="boundary:{boundary["id"]}">{text}</a>'
        boundaries_html.append(
            f"<tr><td>{boundary['start']:.2f}–{boundary['end']:.2f}s</td><td>{boundary['seconds']:.2f}s</td>"
            f"<td>{text}</td><td>{esc(boundary['source'])}</td><td>{esc('、'.join(boundary['relations']))}</td></tr>")
    phrasing_section = ""
    if phrasing:
        phrasing_section = ("<h2>意群与停顿</h2><p>低能量区间独立于转写词界测量。"
                            "紧密词组断开、句中/句间长停顿是回听候选，不是确定错误或官方扣分。</p>"
                            "<table><tr><th>位置</th><th>时长</th><th>训练观察</th><th>位置依据</th><th>句法线索</th></tr>"
                            + "".join(boundaries_html) + "</table>")
        phrasing_section += "<h3>按实测停顿划分的语流块</h3>"
        for group in phrasing.get("groups", []):
            text = esc(group["text"])
            if interactive and group.get("start") is not None and group.get("end") is not None:
                text = f'<a href="seek:{group["start"]}:{group["end"]}">{text}</a>'
            phrasing_section += f"<p>{text}</p>"
        phrasing_section += "<p>这描述实际语流，不是唯一推荐意群。</p>"
    alignment = result.get("alignment", {})
    coaching = result.get("coaching", {})
    coaching_section = ""
    if coaching:
        coaching_section = ("<h2>音节轻重与虚词训练</h2><p>以下是核心元音的模型估计，不是完整音节边界或重音正确性评分。"
                            "词典主重音参考与实测值分开；音高、元音性质、语境和固有元音长度都可能影响突出程度。</p>"
                            "<table><tr><th>词</th><th>词典重音</th><th>核心元音：时长 / 相对能量</th><th>状态</th></tr>")
        for item in coaching.get("words", []):
            if not item["patterns"] or all(len(p.split("-")) < 2 for p in item["patterns"]):
                continue
            nuclei = item["nuclei"]
            peak = max((p["energy_dbfs"] for p in nuclei), default=0)
            measures = "<br>".join(f"第{p['number']} /{esc(p['phone'])}/：{p['duration_ms']:.0f} ms / {p['energy_dbfs']-peak:+.1f} dB"
                                   for p in nuclei) or "不可用"
            coaching_section += (f"<tr><td>{esc(item['word'])}</td><td>{esc(' / '.join(item['patterns']))}</td>"
                                 f"<td>{measures}</td><td>{'反差核查线索' if item['candidate'] else esc(item['status'])}"
                                 f"<br>{esc(item['reason'])}</td></tr>")
        coaching_section += "</table><h3>虚词的语境检查</h3>"
        for item in coaching.get("function_words", []):
            function_comparison = item.get("comparison")
            numbers = (f"局部相对时长 {function_comparison['duration_ratio']:.2f} 倍；能量差 {function_comparison['energy_difference_db']:+.1f} dB。"
                       if function_comparison else "参照不足，不推算突出程度。")
            coaching_section += (f"<p><b>{esc(item['word'])}</b>：非强调参考 /{esc(item['weak_reference'])}/；"
                                 f"强读 /{esc(item['strong_reference'])}/。{numbers}<br>"
                                 f"{esc(item['reason'])}<br>练习：{esc(item['guidance'])}</p>")
        coaching_section += "<p>" + " ".join(esc(n) for n in coaching.get("notes", [])) + "</p>"
    if result.get("practice"):
        from .coaching_view import practice_html
        coaching_section += practice_html(result).replace('<a href="practice-audio:compare">原录音 / 复录 A-B 回听</a>',
                                                          "在桌面程序中打开此记录可 A/B 回听原录音与复录。")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <title>PTE 练声 · {esc(result['audio']['name'])}</title><style>
    body{{font-family:'Microsoft YaHei','Segoe UI',sans-serif;background:#f5f7fb;color:#24344b;max-width:1100px;margin:32px auto;padding:24px;line-height:1.65}}
    h1{{color:#102d41}}h2{{margin-top:30px;color:#164d59}}small,.muted{{color:#64748b}}
    table{{width:100%;border-collapse:collapse}}td,th{{padding:12px;border:1px solid #dce6ec;text-align:left}}
    td b{{font-size:22px}}article{{background:#fff;border:1px solid #dce6ec;border-radius:12px;padding:16px;margin:12px 0}}
    .tag{{color:#007d77;font-size:12px}}a{{color:#007d77;text-decoration:none}}.note{{background:#e5f2f0;padding:16px;border-radius:12px}}
    @media print{{body{{margin:0;background:#fff}}article{{break-inside:avoid}}}}
    </style></head><body><small>LOCAL SPEECH LAB · 本地英语训练</small>
    <h1>{esc(result['audio']['name'])}</h1>
    <p class="muted">{esc(result['created'])} · {result['audio']['duration']:.2f} 秒 · {esc(result.get('status', ''))}</p>
    <p class="note">{DISCLAIMER}</p>
    {learning_html(result, interactive=interactive)}
    {reference_section}
    <h2>客观测量</h2><p>停顿检测参数：≥ {result.get('settings', {}).get('pause_threshold', 0.30):.2f} 秒；不是培生扣分线。语速来自转写词数，不代表好坏。</p>
    <table>{metric_rows}</table>
    <h2>转写与回听</h2><p>{' '.join(words) or esc(revised) or '不可用'}</p>
    <p class="muted">原始识别：{esc(original) or '不可用'}</p>
    {f'<p>人工修订：{esc(revised)}</p>' if original != revised else ''}
    {prosody_section}
    {phrasing_section}
    {coaching_section}
    <h2>原文对照</h2><p>{esc(result.get('reference')) or '未提供原文，不判断漏读和增读。'}</p>
    <p>{esc(comparison.get('status', ''))}</p><ul>{differences}</ul>
    <h2>音素证据 · 待回听核查</h2><p>下表是模型观察，不是音素分数；自然连读、弱读和口音变体可能造成差异。</p>
    <table><tr><th>词</th><th>美 / 英参考音素</th><th>模型观察</th><th>位置</th><th>说明</th></tr>{phonemes}</table>
    {phone_html(result)}
    <h2>全部观察与待核查线索</h2>{''.join(issues) or '<p>无更多线索。</p>'}
    <h2>能力与限制</h2><ul>{warnings}</ul>
    <p>独立对齐：{esc(alignment.get('status', '未运行'))}；
    声学对齐词数 {alignment.get('aligned', 0)} / {alignment.get('total', len(result.get('words', [])))}。
    原始转写时间保留；模型对齐依然可能存在误差。</p>
    <p class="muted">引擎：{esc(json.dumps(result.get('versions', {}), ensure_ascii=False))}<br>
    性能：{esc(json.dumps(result.get('performance', {}), ensure_ascii=False))}</p>
    <p>官方依据：<a href="https://www.pearsonpte.com/content/dam/ELL/pte/pearsonpte/pdfs/pte-academic-pdfs/PTE-Academic-Test-Taker-Score-Guide.pdf">Pearson PTE Academic Score Guide</a></p>
    </body></html>"""


def export_report(result, path):
    path = Path(path)
    text = (json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
            if path.suffix.lower() == ".json" else report_html(result))
    path.write_text(text, "utf-8")
