"""Offline SpeechOcean762 adult word audit. No downloads or history writes."""
import argparse
from collections import Counter
import difflib
import hashlib
import json
import statistics
from pathlib import Path
import random
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ptecoach.analysis import analyze, tokens
from ptecoach.paths import AnalysisConfig, configuration, locations

# Exclude speakers inspected in the original pilot, even from development.
PILOT = {'0036', '0135', '0482', '0024', '0120', '0157'}


def select(root, split, count, per_speaker, excluded=()):
    def mapping(name):
        lines = (root / split / name).read_text('utf8').splitlines()
        return dict(line.split(maxsplit=1) for line in lines if line.strip())
    speakers = sorted(s for s, age in mapping('spk2age').items() if int(age) >= 18 and s not in PILOT)
    random.Random(762).shuffle(speakers)
    speakers = [s for s in speakers if s not in excluded]
    if len(speakers) < count:
        raise ValueError('Not enough adult speakers')
    utt, paths = mapping('utt2spk'), mapping('wav.scp')
    for n, speaker in enumerate(speakers[:count]):
        fold = 'test' if split == 'test' else ('dev' if n % 2 else 'train')
        ids = sorted(i for i, s in utt.items() if s == speaker)[:per_speaker]
        if len(ids) < per_speaker:
            raise ValueError('Not enough utterances')
        for identity in ids:
            path = (root / paths[identity]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError('Missing or invalid local recording: ' + identity)
            yield fold, speaker, identity, path


def observations(annotation, result, mode):
    gold = annotation['words']
    target = [' '.join(tokens(w['text'])) for w in gold]
    spoken = [' '.join(tokens(w['text'])) for w in result['words']]
    mapping = {}
    for tag, a, b, c, d in difflib.SequenceMatcher(None, target, spoken, autojunk=False).get_opcodes():
        if tag == 'equal' or (tag == 'replace' and b-a == d-c == 1):
            mapping.update((k, c+k-a) for k in range(a, b))
    normal = {p['word_index']: p for p in result['phonemes']}
    alternatives = {p['word_index']: p for p in result.get('phone_hypotheses', []) if p['alternative'] == 'target'}
    whole = {p['word_index']: p for p in result.get('phone_hypotheses', []) if p['alternative'] == 'whole'}
    for i, word in enumerate(gold):
        j = mapping.get(i)
        row = dict(index=i, positive=min(word['phones-accuracy']) < 1., mode=mode, covered=False,
                   matched=j is not None and target[i] == spoken[j], aligned=False)
        if j is not None:
            p = normal.get(j, whole.get(j)) if row['matched'] else alternatives.get(j)
            timing = result.get('word_timing', [])
            row['aligned'] = j < len(timing) and timing[j]['quality'] == 'aligned'
            if p:
                margins = [s['log_margin'] for s in p['phone_spans'] if s.get('log_margin') is not None]
                row.update(covered=True, difference=p['difference'], feature=p['feature_distance'],
                           whole=p.get('alternative') == 'whole', supported=p.get('supported_distance'),
                           margin=-min(margins) if margins else None, length=min(len(v.split()) for v in p['expected']),
                           probability=result['words'][j].get('probability'), candidate=p['candidate'])
        if not row['covered']:
            if result.get('text_comparison', {}).get('matched') is False:
                row['abstention'] = 'text_mismatch'
            elif j is None:
                row['abstention'] = 'unmapped'
            elif not row['aligned'] and result['words'][j].get('start') is None:
                row['abstention'] = 'no_word_clock'
            else:
                row['abstention'] = 'no_phone_path'
        yield row


def prior_samples(paths):
    speakers, hashes = set(), set()
    for path in paths:
        for line in path.read_text('utf8').splitlines():
            record = json.loads(line)
            if not record['speaker'] or not record['sha256']:
                raise ValueError('Missing prior speaker or audio digest')
            speakers.add(record['speaker'])
            hashes.add(record['sha256'])
    return speakers, hashes


def collect(root, speakers, utterances, cpu, output, *, exclude=(), review_dir=None):
    scores = json.loads((root / 'resource/scores.json').read_text('utf8'))
    excluded, seen = prior_samples(exclude)
    samples = [*select(root, 'train', 2*speakers, utterances, excluded),
               *select(root, 'test', speakers, utterances, excluded)]
    if len({s for _, s, _, _ in samples}) != 3*speakers:
        raise ValueError('Speaker leakage')
    hashes = {}
    for _, _, identity, path in samples:
        if not identity.isascii() or not identity.isdecimal():
            raise ValueError('Invalid utterance ID')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen or identity in hashes:
            raise ValueError('Duplicate or previously evaluated audio')
        hashes[identity] = digest
        seen.add(digest)
    if output.exists():
        raise FileExistsError(output)
    if review_dir is not None:
        review_dir.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='pte-audit-') as home, configuration(AnalysisConfig(home, locations()[1])):
        with output.open('x', encoding='utf8') as stream:
            for fold, speaker, identity, path in samples:
                annotation = scores[identity]
                words = [w['text'] for w in annotation['words']]
                for mode in ('known', 'asr'):
                    result = analyze(str(path), ' '.join(words), lambda *a: None, force_cpu=cpu,
                                     known_words=words if mode == 'known' else None)
                    record = dict(fold=fold, speaker=speaker, id=identity, mode=mode, versions=result['versions'],
                                  status=result['status'], sha256=hashes[identity], expected_records=2*len(samples),
                                  rows=list(observations(annotation, result, mode)))
                    if review_dir is not None and mode == 'known':
                        # Keep measurements separate from the blinded reviewer's audio and text.
                        measured = {k: result[k] for k in ('recording_fingerprint', 'words', 'word_timing', 'phrasing')}
                        measured['audio'] = {'duration': result['audio']['duration']}
                        measured['review_split'] = {'speaker': speaker, 'fold': fold}
                        (review_dir / f'{identity}.json').write_text(json.dumps(measured, allow_nan=False), 'utf8')
                    stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + '\n')
                    stream.flush()
                    print(fold, speaker, identity, mode, result['status'], sum(r['covered'] for r in record['rows']),
                          len(words), file=sys.stderr, flush=True)


def ratio(a, b):
    return round(a/b, 5) if b else None


def wilson_lower(tp, n):
    if not n:
        return None
    p, z = tp/n, 1.96
    return max(0., (p + z*z/(2*n) - z*(p*(1-p)/n + z*z/(4*n*n))**.5)/(1+z*z/n))


def evaluate(rows, rule):
    tp = fp = positives = covered = covered_positives = 0
    flagged_speakers, positive_speakers, hit_speakers = set(), set(), set()
    for r in rows:
        positives += r['positive']
        if r['positive']:
            positive_speakers.add(r['speaker'])
        if not r['covered']:
            continue
        feature, cut, length, probability = rule
        if r.get('whole') and feature not in ('supported', 'recovered'):
            continue
        if feature == 'recovered':
            feature = 'feature'
        if feature == 'legacy_intersection':
            if not r['matched'] or r['supported'] is None:
                continue
            predicted = r['candidate'] and r['supported'] >= cut
        elif feature == 'legacy':
            if not r['matched']:
                continue
            predicted = (r['candidate'] if r['mode'] == 'asr' else
                         r['difference'] >= .5 and r['length'] >= 3)
        else:
            if r[feature] is None:
                continue
            predicted = (r[feature] >= cut and r['length'] >= length and
                         (probability is None or (r['probability'] is not None and r['probability'] >= probability)))
        covered += 1
        covered_positives += r['positive']
        if predicted:
            flagged_speakers.add(r['speaker'])
            if r['positive']:
                hit_speakers.add(r['speaker'])
            tp += r['positive']
            fp += not r['positive']
    n = len(rows)
    return dict(words=n, tp=tp, fp=fp, fn=positives-tp, tn=n-positives-fp, precision=ratio(tp, tp+fp),
                precision_lower95=wilson_lower(tp, tp+fp), flagged_speakers=len(flagged_speakers),
                positive_speakers=len(positive_speakers), hit_speakers=len(hit_speakers),
                positive_abstentions=positives-covered_positives,
                recall=ratio(tp, positives), fpr=ratio(fp, n-positives), coverage=ratio(covered, n),
                abstentions=n-covered, abstention_rate=ratio(n-covered, n),
                reliable_timing=ratio(sum(r['aligned'] for r in rows), n))


def paired_intervals(rows, rules, draws=2000):
    """Resample whole speakers, keeping each rule on exactly the same test recordings."""
    import numpy as np
    grouped = {}
    for row in rows:
        grouped.setdefault(row['speaker'], []).append(row)
    n = len(grouped)
    if n < 2:
        return None
    indices = np.random.default_rng(762).integers(n, size=(draws, n))
    rates = {}
    for name in ('legacy', 'weighted', 'supported'):
        if name not in rules:
            continue
        counts = [evaluate(group, rules[name]) for group in grouped.values()]
        tp, fp, fn = np.array([[c['tp'], c['fp'], c['fn']] for c in counts])[indices].sum(axis=1).T
        with np.errstate(invalid='ignore'):
            rates[name] = {'precision': tp/(tp+fp), 'recall': tp/(tp+fn)}
    rates['weighted_minus_legacy'] = {key: values-rates['legacy'][key] for key, values in rates['weighted'].items()}
    if 'supported' in rates:
        rates['supported_minus_weighted'] = {key: values-rates['weighted'][key]
                                             for key, values in rates['supported'].items()}

    def interval(samples):
        finite = samples[np.isfinite(samples)]
        # A conditional interval over very few defined draws would hide unstable denominators.
        bounds = np.quantile(finite, [.025, .975]).round(5).tolist() if len(finite) >= .95*draws else None
        return dict(defined=len(finite), interval95=bounds)
    return dict(speakers=n, draws=draws, seed=762,
                rates={name: {k: interval(v) for k, v in metrics.items()} for name, metrics in rates.items()})


def calibrate(folds, mode, goal):
    """Nominate on train, validate on dev. Test is read only after freezing."""
    fixed = {'legacy': ('legacy', .5, 3, None), 'weighted': ('feature', .5, 3, None),
             'margin': ('margin', 0., 3, None)}
    covered = [r for r in folds['train'] if r['covered']]
    if covered and all('supported' in r for r in covered):
        fixed['recovered'] = ('recovered', .5, 3, None)
        fixed['supported'] = ('supported', .5, 3, None)
        if mode == 'asr':
            fixed['legacy_intersection'] = ('legacy_intersection', .5, 3, .65)
    candidates = []
    for feature, cuts in [('feature', (.35, .5, .65)), ('margin', (0., 1., 2.)), ('difference', (.4, .5, .6))]:
        for cut in cuts:
            for length in (2, 3, 4):
                for probability in ((None, .65, .8) if mode == 'asr' else (None,)):
                    rule = (feature, cut, length, probability)
                    train = evaluate(folds['train'], rule)
                    if (train['precision'] or 0) >= goal:
                        candidates.append(rule)
    eligible = []
    for rule in candidates:
        dev = evaluate(folds['dev'], rule)
        if (dev['precision_lower95'] or 0) >= goal and dev['flagged_speakers'] >= 3:
            eligible.append((dev['recall'] or 0, dev['precision'], rule))
    if eligible:
        fixed['selected'] = max(eligible, key=lambda item: item[:2])[2]
    return {'rules': fixed, 'selected': fixed.get('selected'),
            'test_speaker_bootstrap': paired_intervals(folds['test'], fixed),
            'metrics': {k: {name: evaluate(rows, rule) for name, rule in fixed.items()} for k, rows in folds.items()}}


def summarize(path, goal=.9):
    records = [json.loads(line) for line in path.read_text('utf8').splitlines()]
    folds = ('train', 'dev', 'test')
    identities, owners, seen, recordings = {}, {}, set(), {}
    for rec in records:
        key = rec['id'], rec['mode']
        if (key in seen or rec['fold'] not in folds or rec['mode'] not in ('known','asr') or
                recordings.setdefault(rec['sha256'], rec['id']) != rec['id'] or
                owners.setdefault(rec['speaker'], rec['fold']) != rec['fold'] or
                identities.setdefault(rec['id'], (rec['speaker'], rec['sha256'])) != (rec['speaker'], rec['sha256'])):
            raise ValueError('Duplicate, invalid split or speaker leakage')
        seen.add(key)
    if (len(seen) != 2*len(identities) or set(owners.values()) != set(folds)
            or any(r.get('expected_records', len(records)) != len(records) for r in records)):
        raise ValueError('Incomplete paired audit')
    labels = {}
    for record in records:
        gold = [r['positive'] for r in record['rows']]
        if (not gold or labels.setdefault(record['id'], gold) != gold or
                any(row['mode'] != record['mode'] or row['index'] != i or type(row['positive']) is not bool
                    for i, row in enumerate(record['rows']))):
            raise ValueError('Mismatched word labels or occurrence indices')
    report = dict(target_precision=goal, speakers={f: sorted(s for s in owners if owners[s]==f) for f in folds},
                  recordings=len(identities), words=sum(map(len, labels.values())),
                  corpus='speechocean762, Zhang et al. (2021), CC BY 4.0, https://www.openslr.org/101/',
                  label='minimum human phone accuracy < 1.0', validated=False, timing_error_ms=None,
                  limitations='Word-level proxy only. Abstentions count as no alert. Wilson screening ignores clustering. Test intervals resample speakers, not words. No timing or local prosody labels.')
    for mode in ('known', 'asr'):
        rows = {fold: [{**r, 'speaker': rec['speaker']} for rec in records if rec['mode']==mode and rec['fold']==fold
                       for r in rec['rows']] for fold in folds}
        covered = [r for group in rows.values() for r in group if r['covered']]
        if any('supported' in r for r in covered) and not all('supported' in r for r in covered):
            raise ValueError('Mixed phone comparison versions')
        report[mode] = calibrate(rows, mode, goal)
        report[mode]['evidence'] = {
            fold: dict(whole_reading_words=sum(r.get('whole', False) for r in group),
                       no_path=dict(Counter(r.get('abstention', 'unknown') for r in group if not r['covered'])),
                       positive_no_path=dict(Counter(r.get('abstention', 'unknown') for r in group
                                                     if not r['covered'] and r['positive'])))
            for fold, group in rows.items()}
    return report


def listening_review(path, goal):
    """Optional independent labels keyed by word occurrence in local JSON exports."""
    from ptecoach.reference_audio import compare_reference, reliable
    folds = ('train', 'dev', 'test')
    root = path.resolve().parent
    owners, seen = {}, set()
    errors = {fold: [] for fold in folds}
    grid = {'reference_duration': ('duration_ratio', (1.4, 1.6, 1.8, 2.)),
            'reference_pause': ('pause_delta', (.15, .2, .25, .3))}
    counts = {name: {cut: {f: [] for f in folds} for cut in cuts} for name, (_, cuts) in grid.items()}
    paired = {name: {variant: {f: [] for f in folds} for variant in ('primary', 'dual')} for name in grid}
    for line in path.read_text('utf8').splitlines():
        entry = json.loads(line)
        speaker, fold = entry['speaker'], entry['fold']
        source = (root / entry['result']).resolve()
        if (not speaker or fold not in folds or owners.setdefault(speaker, fold) != fold or
                not source.is_relative_to(root) or source.suffix.lower() != '.json'):
            raise ValueError('Invalid review path or speaker leakage')
        result = json.loads(source.read_text('utf8'))
        fingerprint = result['recording_fingerprint']
        if not fingerprint or fingerprint in seen or fingerprint != entry['fingerprint']:
            raise ValueError('Duplicate or mismatched recording')
        if 'review_split' in result and result['review_split'] != {'speaker': speaker, 'fold': fold}:
            raise ValueError('Review speaker or split changed')
        seen.add(fingerprint)
        rows = result['word_timing']
        reference = result.get('speech_reference')
        indices = set()
        for item in entry['labels']:
            i = item['index']
            if type(i) is not int or not 0 <= i < len(rows) or i in indices or result['words'][i]['text'] != item['word']:
                raise ValueError('Stale or duplicate label')
            indices.add(i)
            if item.get('bounds') is not None:
                start, end = item['bounds']
                if (any(type(t) not in (int, float) for t in (start, end)) or
                        not 0 <= start < end <= result['audio']['duration']):
                    raise ValueError('Invalid human word boundary')
                if reliable(rows[i]):
                    errors[fold].extend([abs(start-rows[i]['start'])*1000, abs(end-rows[i]['end'])*1000])
        if not any(item.get(name) is not None for item in entry['labels'] for name in grid):
            continue
        current = compare_reference(result, reference)
        if not current['usable']:
            raise ValueError('Missing or stale reference for listening labels')
        if reference.get('cross_check'):
            primary = compare_reference(result, {k: v for k, v in reference.items() if k != 'cross_check'})
            for name in grid:
                for item in entry['labels']:
                    if item.get(name) is None:
                        continue
                    for variant, comparison in [('primary', primary), ('dual', current)]:
                        notes = comparison['annotations'].get(str(item['index']), [])
                        paired[name][variant][fold].append((speaker, item[name], any(n['type']==name for n in notes)))
        for name, (field, cuts) in grid.items():
            for cut in cuts:
                comp = current if cut == cuts[1] else compare_reference(result, reference, **{field: cut})
                for item in entry['labels']:
                    if item.get(name) is None:
                        continue
                    if not isinstance(item[name], bool):
                        raise ValueError('Expected boolean review or null')
                    notes = comp['annotations'].get(str(item['index']), [])
                    counts[name][cut][fold].append((speaker, item[name], any(n['type']==name for n in notes)))
    if set(owners.values()) != set(folds):
        raise ValueError('Need three independent speaker groups')
    report = {'validated': False, 'timing': {f: dict(edges=len(v), mae_ms=statistics.mean(v) if v else None)
                                             for f, v in errors.items()}}
    for name, grid_counts in counts.items():
        def score(items):
            tp = sum(p and a for _, p, a in items)
            fp = sum(not p and a for _, p, a in items)
            positives = sum(p for _, p, _ in items)
            return dict(labels=len(items), tp=tp, fp=fp, fn=positives-tp, precision=ratio(tp, tp+fp),
                        recall=ratio(tp, positives), precision_lower95=wilson_lower(tp, tp+fp),
                        flagged_speakers=len({s for s, _, a in items if a}))
        eligible = []
        for cut, data in grid_counts.items():
            train, dev = score(data['train']), score(data['dev'])
            if ((train['precision'] or 0) >= goal and (dev['precision_lower95'] or 0) >= goal
                    and dev['flagged_speakers'] >= 3):
                eligible.append((dev['recall'], cut))
        selected = max(eligible)[1] if eligible else None
        current = grid[name][1][1]
        report[name] = dict(selected=selected, current=current, metrics={
            cut: {f: score(data[f]) for f in folds} for cut, data in grid_counts.items() if cut in (current, selected)})
        report[name]['paired_at_defaults'] = {
            variant: {f: score(items) for f, items in data.items()} for variant, data in paired[name].items()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', type=Path, help='new JSONL output, or existing records to summarize')
    parser.add_argument('--corpus', type=Path, help='collect from the extracted dataset instead of only summarizing')
    parser.add_argument('--speakers', type=int, default=6, help='adult speakers per fold')
    parser.add_argument('--utterances', type=int, default=2, help='per speaker')
    parser.add_argument('--cpu', action='store_true')
    parser.add_argument('--exclude', type=Path, action='append', default=[],
                        help='prior audit JSONL; exclude its speakers and reject repeated WAVs (repeatable)')
    parser.add_argument('--review-dir', type=Path, help='new directory for known-text listening measurements')
    parser.add_argument('--reviews', type=Path, help='optional independent listening labels (JSONL)')
    parser.add_argument('--precision', type=float, default=.9)
    args = parser.parse_args()
    if min(args.speakers, args.utterances) < 1 or not 0 < args.precision <= 1:
        parser.error('Invalid sample size or precision')
    if (args.exclude or args.review_dir) and not args.corpus:
        parser.error('--exclude and --review-dir require --corpus')
    if args.corpus:
        collect(args.corpus.resolve(), args.speakers, args.utterances, args.cpu, args.records,
                exclude=args.exclude, review_dir=args.review_dir)
    report = summarize(args.records, args.precision)
    if args.reviews:
        report['listening'] = listening_review(args.reviews, args.precision)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
