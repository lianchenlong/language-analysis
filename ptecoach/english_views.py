"""English HTML presentation over immutable, language-neutral result fields."""
import html
import json
from .i18n import message


def esc(value):
    return html.escape(str(value if value is not None else "Not measured"))


def text(value):
    return esc(message(value))


def metadata(value):
    if isinstance(value, dict):
        return {key: metadata(item) for key, item in value.items()}
    if isinstance(value, list):
        return [metadata(item) for item in value]
    return message(value)


def table(headers, rows):
    return ("<table cellpadding='5'><tr>" + "".join("<th>" + esc(h) + "</th>" for h in headers)
            + "</tr>" + "".join("<tr>" + "".join("<td>" + str(c) + "</td>" for c in row)
                               + "</tr>" for row in rows) + "</table>")


def issue_html(issue):
    return (f"<h3>{text(issue.get('title', 'Review cue'))}</h3>"
            f"<p>{text(issue.get('detail', ''))}</p><p>{text(issue.get('exercise', ''))}</p>"
            f"<p><small>{text(issue.get('kind', ''))} · {text(issue.get('confidence', ''))}</small></p>")


def assignment_html(assignment):
    if not assignment:
        return ""
    return (f"<h3>Practice: {text(assignment.get('goal', ''))}</h3>"
            f"<p>{esc(assignment.get('text', ''))}</p><ol>"
            + "".join(f"<li>{text(step)}</li>" for step in assignment.get("steps", [])) + "</ol>")


def word_measurements_html(result, index):
    rows = result.get("word_timing", [])
    if index >= len(rows):
        return "<p>No word measurements. Update the analysis first.</p>"
    row = rows[index]
    fields = (("Duration", "duration_ms", "ms"), ("Per syllable", "ms_per_syllable", "ms"),
              ("Relative duration", "ratio", "×"), ("Gap before", "gap_before_ms", "ms"),
              ("Gap after", "gap_after_ms", "ms"), ("Median F0", "f0_median", "Hz"),
              ("F0 range", "f0_range_semitones", "st"), ("Energy", "energy_dbfs", "dBFS"))
    measurements = [(label, esc(row.get(key)), unit) for label, key, unit in fields]
    return ("<h3>Word measurements</h3>" + table(("Measure", "Value", "Unit"), measurements)
            + f"<p>{text(row.get('note', ''))}</p><p>{text(row.get('timing_source', ''))}</p>"
            + "<p>Word gaps are not necessarily silence. The recording median is not a target speed.</p>")


def coaching_html(result, index, include_practice=True):
    item = next((r for r in result.get("coaching", {}).get("words", [])
                 if r["word_index"] == index), None)
    parts = [f"<h2>{esc(result['words'][index]['text'])} · Stress</h2>"]
    if not item:
        return "".join(parts) + "<p>No vowel-nucleus evidence. Update stress analysis in Resources.</p>"
    parts.append("<p>Lexical stress: " + esc(" / ".join(item.get("patterns", [])))
                 + " (1 primary, 2 secondary, 0 unstressed)</p>")
    parts.append("<p>" + text(item.get("reason", "")) + "</p>")
    rows = []
    for n in item.get("nuclei", []):
        link = f'<a href="seek:{n["start"]}:{n["end"]}">{n["number"]}: /{esc(n["phone"])}/</a>'
        rows.append((link, esc(n.get("duration_ms")), esc(n.get("energy_dbfs")),
                     esc(n.get("f0_hz")), esc(n.get("stress"))))
    parts.append(table(("Nucleus", "ms", "dBFS", "F0 Hz", "Lexical stress"), rows))
    contrast = item.get("contrast")
    if contrast:
        parts.append("<p>Primary / unstressed median: duration " + esc(contrast.get("duration_ratio"))
                     + "×; energy " + esc(contrast.get("energy_difference_db"))
                     + " dB; pitch " + esc(contrast.get("f0_difference_semitones")) + " st.</p>")
    function = next((r for r in result.get("coaching", {}).get("function_words", [])
                     if r["word_index"] == index), None)
    if function:
        parts.append(f"<h3>Contextual forms</h3><p>Weak /{esc(function['weak_reference'])}/; "
                     f"strong /{esc(function['strong_reference'])}/.</p>"
                     f"<p>{text(function['reason'])}</p><p>{text(function['guidance'])}</p>")
    if include_practice:
        from .coaching import lesson
        parts.append(assignment_html(lesson(result, index)))
    parts.append("<p><small>Nuclei are model estimates, not complete syllable boundaries. "
                 "Stress depends on vowel quality, pitch and context; these values are not scores.</small></p>")
    return "".join(parts)


def inspection_html(result, assignment=None, index=None, issue=None, boundary=None, detailed=False):
    if index is None and assignment is None and boundary is None:
        return "<h2>Select a word or phrase</h2><p>Review the audio, measurements and practice guidance here.</p>"
    title = result["words"][index]["text"] if index is not None else "Selected phrase"
    parts = [f"<h2>{esc(title)}</h2>"]
    if issue:
        parts.append(issue_html(issue))
    if boundary:
        parts.append(f"<p>Pause: {boundary['seconds']:.2f} s, "
                     f"{boundary['start']:.2f}–{boundary['end']:.2f}s.</p>"
                     f"<p>{text(boundary.get('status', ''))} · {text(boundary.get('source', ''))}</p>"
                     "<p>Check breathing and phrasing; duration alone is not an error.</p>")
        if detailed:
            parts.append("<p>" + text(boundary.get("method", "")) + "</p>"
                         + "<p>" + "; ".join(text(r) for r in boundary.get("relations", [])) + "</p>")
            for key, label in (("f0_reset_semitones", "Pitch reset (st)"),
                               ("preceding_duration_ratio", "Preceding duration ratio")):
                if boundary.get(key) is not None:
                    parts.append(f"<p>{label}: {esc(boundary[key])}</p>")
    if index is not None and not boundary:
        item = next((row for row in result.get("coaching", {}).get("words", [])
                     if row["word_index"] == index), None)
        if item:
            parts.append("<p>Lexical stress: " + esc(" / ".join(item.get("patterns", [])))
                         + " (1 primary, 2 secondary, 0 unstressed).</p>"
                         + "<p>" + text(item.get("reason", "")) + "</p>")
    parts.append(assignment_html(assignment) or
                 "<p>No reliable phrase bounds for practice comparison. Check the transcript and alignment.</p>")
    if detailed and index is not None and not boundary:
        from .evidence_view import details_html
        parts.append(word_measurements_html(result, index))
        parts.append(details_html(result, index))
        parts.append(coaching_html(result, index, include_practice=False))
    return "".join(parts)


def practice_html(result):
    practice = result.get("practice", {})
    parts = ["<h2>Practice comparison</h2>", assignment_html(practice.get("assignment"))]
    for name, values in practice.get("measures", {}).items():
        label = "Relative duration" if name == "duration_ratio" else "Within-recording energy contrast (dB)"
        parts.append(f"<p>{label}: {esc(values['before'])} → {esc(values['after'])}</p>")
    parts.append(f"<p>{text(practice.get('note', ''))}</p>"
                 '<p><a href="practice-audio:compare">Original / Practice A-B</a></p>'
                 "<p>Check clarity and complete word endings, then practice the expression in a new sentence.</p>")
    return "".join(parts)


def learning_html(result, interactive=False):
    from .learning import priorities
    parts = ["<h2>Review priorities</h2><p>Listen to confirm a cue before practicing it.</p>"]
    for item in priorities(result):
        title = text(item["title"])
        if interactive and "issue_index" in item:
            title = f'<a href="inspect:{item["issue_index"]}">{title}</a>'
        parts.append(f"<h3>{title}</h3><p>{text(item.get('detail', ''))}</p>"
                     f"<p>{text(item.get('action', ''))}</p>")
    return "".join(parts)


def habits_html(result, records):
    from .learning import recurring_cues
    summary = recurring_cues(result, records)
    parts = [f"<h2>Recurring cues</h2><p>{summary['sample_size']} distinct recordings reviewed.</p>"]
    for cue in summary["cues"]:
        parts.append(f"<h3>{text(cue['title'])} · {cue['records']} recordings</h3>")
    for record in summary["records"]:
        parts.append(f'<p><a href="record:{esc(record["id"])}">{esc(record["created"][:16])} · '
                     f'{esc(record["audio"]["name"])}</a></p>')
    parts.append("<p>Repeated model cues are not established habits. Compare similar contexts and "
                 "confirm that recordings belong to the same speaker.</p>")
    return "".join(parts)


def report_html(result, interactive=False):
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><title>PTECoach report</title>'
             '<style>body{font-family:sans-serif;max-width:1100px;margin:32px auto;padding:24px;line-height:1.6}'
             'table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccd;padding:8px;text-align:left}'
             'h2{margin-top:28px}a{color:#087f79}</style></head><body>',
             f"<h1>{esc(result['audio']['name'])}</h1><p>{esc(result['created'])} · "
             f"{result['audio']['duration']:.2f}s · {text(result.get('status', ''))}</p>",
             "<p>This is a local listening report, not a PTE score or a validated pronunciation diagnosis.</p>",
             learning_html(result, interactive)]
    metrics = result.get("metrics", {})
    from .report import METRICS
    parts.append("<h2>Measurements</h2>" + table(("Measure", "Value", "Unit"), [
        (text(label), esc(metrics.get(key)), text(unit)) for key, (label, unit) in METRICS.items()]))
    words = []
    for word in result.get("words", []):
        content = esc(word["text"])
        if interactive and word.get("start") is not None:
            content = f'<a href="seek:{word["start"]}:{word["end"]}">{content}</a>'
        words.append(content)
    parts.append("<h2>Transcript</h2><p>" + (" ".join(words) or esc(result.get("transcript", "")))
                 + "</p><p>Original ASR: " + esc(result.get("original_transcript", "")) + "</p>"
                 + "<h2>Reference text</h2><p>" + esc(result.get("reference", "")) + "</p>")
    for row in result.get("text_comparison", {}).get("differences", []):
        parts.append(f"<p>{text(row['label'])}: {esc(row['reference'])} / {esc(row['spoken'])}</p>")
    parts.append("<h2>Word timing</h2>" + table(
        ("Word", "Duration ms", "Syllables", "ms/syllable", "Ratio", "Quality", "Dictionary IPA", "Original definition"),
        [(esc(r["text"]), esc(r.get("duration_ms")), esc(r.get("syllables")),
          esc(r.get("ms_per_syllable")), esc(r.get("ratio")), text(r.get("quality")),
          esc(r.get("dictionary", {}).get("phonetic", "")),
          esc(r.get("dictionary", {}).get("translation", ""))) for r in result.get("word_timing", [])]))
    parts.append("<p>Per-syllable baseline: " + esc(result.get("prosody", {}).get("baseline_ms_per_syllable"))
                 + " ms. This recording's baseline is not a target speed.</p>")
    parts.append("<h2>Pauses</h2>" + table(("Start s", "End s", "Duration s", "Observation", "Source"),
        [(esc(b["start"]), esc(b["end"]), esc(b["seconds"]), text(b.get("status")),
          text(b.get("source"))) for b in result.get("phrasing", {}).get("boundaries", [])]))
    parts.append("<h3>Observed phrase groups</h3>" + "".join(
        "<p>" + esc(group["text"]) + "</p>" for group in result.get("phrasing", {}).get("groups", [])))
    reference = result.get("speech_reference")
    from .evidence_view import phone_html, comparison_html
    if reference:
        from .reference_audio import compare_reference
        comparison = compare_reference(result, reference)
        source = reference.get("provenance", {})
        parts.append("<h2>Reference audio</h2><p>" + text(source.get("label", "Reference"))
                     + " · " + esc(source.get("voice", reference["audio"]["name"])) + "</p>"
                     + "<p>" + text(comparison["status"]) + "</p>"
                     + "<p>Display alignment does not change original sound or measured duration.</p>")
        parts.append(comparison_html(result, comparison))
        for index, notes in comparison["annotations"].items():
            parts.append("<p>" + esc(result["words"][int(index)]["text"]) + ": "
                         + "; ".join(text(note["label"]) for note in notes) + "</p>")
    if result.get("practice"):
        parts.append(practice_html(result).replace(
            '<a href="practice-audio:compare">Original / Practice A-B</a>', "A/B playback is available in the desktop app."))
    if result.get("coaching", {}).get("words"):
        parts.append("<h2>Stress and vowel nuclei</h2>")
        for item in result["coaching"]["words"]:
            index = item["word_index"]
            if 0 <= index < len(result.get("words", [])):
                parts.append(coaching_html(result, index, include_practice=False))
    parts.append("<h2>Review cues</h2>" + "".join(issue_html(i) for i in result.get("issues", [])))
    parts.append("<h2>Phoneme evidence · Experimental</h2>" + table(
        ("Word", "Reference", "Observed", "Start", "End"),
        [(esc(p["word"]), esc(" / ".join(p["expected"])), esc(p["observed"]),
          esc(p["start"]), esc(p["end"])) for p in result.get("phonemes", [])]))
    parts.append(phone_html(result))
    parts.append("<h2>Limits</h2><ul>" + "".join("<li>" + text(v) + "</li>"
                 for v in result.get("limitations", [])) + "</ul>")
    parts.append("<h2>Analysis metadata</h2><pre>" + esc(json.dumps(
        metadata({key: result.get(key) for key in ("versions", "capabilities", "alignment", "performance")}),
        ensure_ascii=False, indent=2)) + "</pre>")
    parts.append("</body></html>")
    return "".join(parts)
