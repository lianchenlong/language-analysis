"""Shared bilingual evidence tables for detailed inspection and exported reports."""
from html import escape
from .i18n import language


def label(zh, en):
    return en if language() == 'en' else zh


def comparison_html(result, comparison, index=None):
    if not comparison.get('usable'):
        return ''
    parts = [f"<p>{label('可靠词对', 'Reliable pairs')}: {len(comparison['pairs'])}/{len(result['words'])}"]
    check = comparison.get('cross_check')
    if check:
        parts.append(f" · {label('辅助核对', 'Cross-check')}: {escape(str(check['voice']))} ({check['reliable_pairs']})")
    parts.append('</p>')
    contrasts = []
    for field, name in [('phone_contrasts', label('主示范', 'Primary')),
                        ('secondary_contrasts', label('辅助示范', 'Secondary'))]:
        for key, values in comparison.get(field, {}).items():
            if index is not None and int(key) != index:
                continue
            word = escape(result['words'][int(key)]['text'])
            differences = ' · '.join(f"{escape(v['phone'])} {v['delta']:+.2f}" for v in values)
            shared = ', '.join(f"#{v['position']+1} {escape(v['phone'])}" for v in values if v.get('shared_edit'))
            note = ''
            if shared:
                note = '<br>' + shared + ' · ' + label(
                    '示范也出现相同解码分歧，不能据此归因于你的发音。',
                    'The same decoded difference appears in the reference. This does not isolate your pronunciation.')
            contrasts.append(f'<p>{int(key)+1}. {word} / {name}: {differences}{note}</p>')
    fields = [('pitch_st', label('相对音高', 'Relative F0'), 'st'),
              ('f0_range_semitones', label('音高范围', 'F0 range'), 'st'),
              ('f0_peak_fraction', label('峰值位置', 'Peak position'), '%'),
              ('f0_movement_st', label('词尾相对词首', 'F0 end vs. start'), 'st'),
              ('energy_db', label('相对能量', 'Relative energy'), 'dB'),
              ('group_ratio', label('时长 / 意群中位数', 'Duration / phrase median'), '×'),
              ('nucleus_share', label('主重读核时长占比', 'Primary nucleus share'), '%')]
    rows = []
    for key, values in comparison['prosody'].items():
        if index is not None and int(key) != index:
            continue
        for field, name, unit in fields:
            if field not in values:
                continue
            v = values[field]
            factor = 100 if unit == '%' else 1
            word = escape(result['words'][int(key)]['text'])
            rows.append(f"<tr><td>{int(key)+1}. {word}</td><td>{name} ({unit})</td>"
                        f"<td>{factor*v['user']:.1f}</td><td>{factor*v['reference']:.1f}</td>"
                        f"<td>{factor*v['delta']:+.1f}</td></tr>")
    if rows:
        parts.append('<h3>' + label('语流对比 · 仅供回听', 'Prosody · Listening evidence') + '</h3><p>' +
                     label('相对值以各自可靠配对词的中位数为基准。差值为你减去主示范，比例差为百分点。',
                           'Levels use each speaker’s median over reliable pairs. Differences are yours minus the primary reference; shares differ in percentage points.') + '</p>')
        headings = label(('词', '测量', '你', '主示范', '差值'), ('Word', 'Measure', 'You', 'Reference', 'Difference'))
        parts.append('<table cellpadding="4"><tr>' + ''.join(f'<th>{h}</th>' for h in headings) + '</tr>' + ''.join(rows) + '</table>')
    if contrasts:
        parts.append('<h3>' + label('音素对照 · 模型分歧', 'Phone contrasts · Model evidence') + '</h3>')
        parts.append('<p>' + label(
            '你的区间对数差减去示范值，仅比较音素序列相同且词界可靠的词。负值不代表读错，先听原音与示范。',
            'Your log margin minus the reference, only for reliable words with identical phone sequences. Negative values do not imply errors. Listen to both recordings.') + '</p>')
        parts.extend(contrasts)
    return ''.join(parts)


def phone_html(result, index=None):
    if result.get('words') and result.get('text_comparison', {}).get('matched') is False:
        return '<p>' + label(
            '转写和辅助文本差异过大，未做音素判断。先回听，再用「文本工具」修正有误的文本。转写只记录实际说出的词。',
            'The transcript and supplied text differ too much for phone comparison. Listen first, then correct the relevant text in Text tools. Transcribe only what was said.') + '</p>'
    evidence = result.get('phonemes', []) + result.get('phone_hypotheses', [])
    parts = []
    for p in sorted(evidence, key=lambda item: item.get('word_index') or 0):
        i = p.get('word_index')
        if 'edits' not in p or i is None or (index is not None and i != index):
            continue
        source = {'target': label('原文假设', 'Target hypothesis'), 'asr': label('转写假设', 'ASR hypothesis'),
                  'whole': label('整段音素假设，无可靠词界', 'Whole-reading hypothesis; unreliable word boundaries')
                  }.get(p.get('alternative'), '')
        accent = p['reference_accent']
        spans = ' · '.join(escape(s['phone']) + ' ' + (f"{s['log_margin']:+.2f}" if s.get('log_margin') is not None else '—') for s in p['phone_spans'])
        decoded = escape(' '.join(p['decoded'])) or '—'
        parts.append(f"<p><b>{i+1}. {escape(p['word'])} {source}</b> ({escape(accent)}) · {label('区间对数差', 'Log margins')}: {spans}"
                     f"<br>{label('扩展窗口解码', 'Window decode')}: {decoded}")
        if 'supported_distance' in p and p['edits']:
            distance = p['supported_distance']
            if distance is None:
                parts.append('<br>' + label('解码缺失或含声调符号，不推断英语音素差异。',
                                            'Missing decode or tone symbols: English phone edits withheld.') + '</p>')
                continue
            if distance < p['feature_distance']:
                parts.append('<br>' + label('换用另一口音或解码窗口后差异更小。以下只描述当前路径。',
                                            'Another accent or window gives a smaller difference. Edits describe this path only.'))
        changes = []
        for edit in p['edits']:
            kind = {'substitution': label('替换', 'Substitution'), 'insertion': label('插入', 'Insertion'),
                    'deletion': label('缺失', 'Deletion')}[edit['operation']]
            changes.append(f"{kind} #{edit['position']+1}: {escape(edit['expected'] or '∅')} → {escape(edit['observed'] or '∅')}")
        if changes:
            parts.append('<br>' + ' · '.join(changes))
        parts.append('</p>')
    for gap in result.get('unmatched_windows', []):
        if index is None or index in (gap['before_word']-1, gap['before_word']):
            parts.append(f"<p>{escape(gap['target'])} · {gap['start']:.2f}–{gap['end']:.2f}s · "
                         f"{label('词间检测到的语音时长，不证明漏读', 'Speech in gap, not evidence of omission')}: {gap['vad_seconds']:.2f}s</p>")
    if not parts:
        return ''
    if not result.get('reference'):
        parts.insert(0, '<p>' + label('没有辅助文本，期望读音来自转写，不能确认目标词。',
                                       'No supplied text: expected phones come from ASR, not a confirmed target.') + '</p>')
    return ('<h3>' + label('音素对照 · 实验性', 'Phone comparison · Experimental') + '</h3><p>' +
            label('差异是模型序列之间的差异，不是读错的结论。先核对原文和转写，再回听差异前后的连读及词尾。区间对数差不是分数。',
                  'Differences between model sequences are not diagnosed errors. Check the text, then listen for linking and word endings. Log margins are not scores.') +
            '</p>' + ''.join(parts))


def details_html(result, index):
    from .reference_audio import compare_reference
    parts = [phone_html(result, index)]
    if result.get('speech_reference'):
        parts.append(comparison_html(result, compare_reference(result, result['speech_reference']), index))
    return ''.join(parts)
