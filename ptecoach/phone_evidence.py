"""Experimental acoustic evidence. Costs are hypotheses, not correctness probabilities."""
import numpy as np

MAX_GROUP_SECONDS = 12
MAX_GROUP_WORDS = 24

# Place, manner and voicing; unknown/non-English symbols retain unit cost.
_CONSONANTS = {p: (place, manner, voice) for place, manner, pair in (
    ('lip', 'stop', 'pb'), ('ridge', 'stop', 'td'), ('velar', 'stop', 'kɡ'),
    ('lip-tooth', 'fricative', 'fv'), ('dental', 'fricative', 'θð'),
    ('ridge', 'fricative', 'sz'), ('post', 'fricative', 'ʃʒ'),
    ('lip', 'nasal', '-m'), ('ridge', 'nasal', '-n'), ('velar', 'nasal', '-ŋ'),
    ('ridge', 'lateral', '-l'), ('post', 'approximant', '-ɹ'),
    ('palatal', 'approximant', '-j'), ('labio-velar', 'approximant', '-w'),
    ('glottal', 'fricative', 'h-')) for voice, p in enumerate(pair) if p != '-'}
_CONSONANTS.update({'tʃ': ('post', 'affricate', 0), 'dʒ': ('post', 'affricate', 1)})
# Approximate height and backness, roundedness and length for monophthongs.
_VOWELS = {p: (height, back, p in 'uʊoɔɒ') for back, column in enumerate(
    ('iɪeɛæa', 'ɨ-əɜɐ-', 'uʊoɔʌɑ')) for height, p in enumerate(column) if p != '-'}
_VOWELS['ɒ'] = (5, 2, True)


def cost(a, b):
    if a == b:
        return 0.
    if a in _CONSONANTS and b in _CONSONANTS:
        return .25 + .25 * sum(x != y for x, y in zip(_CONSONANTS[a], _CONSONANTS[b]))
    x, y = a.rstrip('ː'), b.rstrip('ː')
    if x in _VOWELS and y in _VOWELS:
        h, k, r = _VOWELS[x]
        j, l, s = _VOWELS[y]
        return min(1., .25 + .1*abs(h-j) + .15*abs(k-l) + .15*(r != s) + .1*(a.endswith('ː') != b.endswith('ː')))
    return 1.


def phone_edits(expected, observed):
    """Weighted sequence alignment with explicit, occurrence-indexed edits."""
    m, n = len(expected), len(observed)
    scores = [list(range(n+1))]
    steps = [[2]*(n+1)]
    for i, a in enumerate(expected, 1):
        row, directions = [i], [1]
        for j, b in enumerate(observed, 1):
            options = (scores[-1][j-1] + cost(a, b), scores[-1][j]+1, row[-1]+1)
            row.append(min(options))
            directions.append(options.index(row[-1]))
        scores.append(row)
        steps.append(directions)
    edits = []
    i, j = m, n
    while i or j:
        step = steps[i][j]
        i -= step != 2
        j -= step != 1
        a, b = expected[i] if step != 2 else None, observed[j] if step != 1 else None
        if a != b:
            edits.append(dict(operation=('substitution', 'deletion', 'insertion')[step],
                              position=i, observed_position=j, expected=a, observed=b))
    return round(scores[m][n]/max(m, 1), 4), edits[::-1]


def supported_distance(expected, core, extended):
    """Conservative evidence across both accent choices and decoding windows.

    An extra phone at the edge might belong to the next word. A multilingual
    tone token isn't an English substitution. Keep raw decodes for inspection.
    """
    if not core or not extended or not expected or not all(expected):
        return None
    if any(c.isdigit() for phone in (*core, *extended) for c in phone):
        return None
    distances = []
    windows = (core,) if core == extended else (core, extended)
    for option in dict.fromkeys(map(tuple, expected)):
        for observed in windows:
            # One inventory may encode e.g. ɛɹ as one symbol, another as two.
            if ''.join(option) == ''.join(observed):
                return 0.
            distances.append(phone_edits(option, observed)[0])
    return min(distances)


def segment_stats(log_probs, target, phones):
    """Mean log posterior minus strongest competing segment mean (natural log).

    Subtracting the same framewise non-blank normalizer from both terms
    cancels exactly. Never include blank or other special tokens as rivals.
    """
    others = sorted(p for p in phones if p != target)
    if not len(log_probs) or not others:
        return None, None, None
    means = log_probs.mean(axis=0)
    rival = others[int(np.argmax(means[others]))]
    value = means[target] - means[rival]
    if not np.isfinite(value):
        return None, None, None
    return round(float(value), 4), round(float(means[target]), 4), rival


def margin(log_probs, target, phones):
    return segment_stats(log_probs, target, phones)[0]


def paired_margins(left, right):
    """Same word occurrence, same complete phone sequence, independent clocks."""
    a, b = left.get('phone_spans', []), right.get('phone_spans', [])
    if not a or [p['phone'] for p in a] != [p['phone'] for p in b]:
        return []
    def changes(record):
        if record.get('supported_distance') is None:
            return set()
        return {(e['position'], e['expected'], e['observed']) for e in record.get('edits', [])
                if e['operation'] in ('substitution', 'deletion')}
    shared = {e[0] for e in changes(left) & changes(right)}
    return [dict(phone=p['phone'], position=i, delta=round(p['log_margin']-q['log_margin'], 4),
                 shared_edit=i in shared)
            for i, (p, q) in enumerate(zip(a, b))
            if p.get('log_margin') is not None and q.get('log_margin') is not None
            and np.isfinite(p['log_margin']) and np.isfinite(q['log_margin'])]
