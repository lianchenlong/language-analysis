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


def margin(log_probs, target, phones):
    """Mean log posterior minus strongest competing segment mean (natural log).

    Subtracting the same framewise non-blank normalizer from both terms
    cancels exactly. Never include blank or other special tokens as rivals.
    """
    others = [p for p in phones if p != target]
    if not len(log_probs) or not others:
        return None
    means = log_probs.mean(axis=0)
    value = means[target] - np.max(means[others])
    return round(float(value), 4) if np.isfinite(value) else None
