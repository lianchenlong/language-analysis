import json
import numpy as np
import pytest

from ptecoach.analysis import phone_targets
from ptecoach.phone_evidence import cost, margin, phone_edits, supported_distance
from scripts.public_speech_audit import (calibrate, collect, evaluate, observations, paired_intervals,
                                         prior_samples, select, summarize)


def test_weighted_edits_identify_position_and_unseen_phones():
    assert 0 < cost('t','d') < cost('t','æ') == cost('?','k') == 1
    for expected, observed, operation, position in [
        ('θɪŋk','sɪŋk','substitution',0), ('best','bes','deletion',3), ('skuːl','əskuːl','insertion',0)]:
        score, edits = phone_edits(list(expected),list(observed))
        assert score > 0 and len(edits)==1
        assert (edits[0]['operation'],edits[0]['position'])==(operation,position)
    assert phone_edits(['a','a'],['a','a'])==(0.,[])


def test_margin_is_not_peak_and_ignores_blank_and_special_channels():
    logits=np.array([[100,30,1,0,-2],[90,10,-5,0,-1]],float)
    assert margin(logits,2,[2,3,4]) == -2
    assert margin(logits+np.array([[80],[-30]]),2,[2,3,4]) == -2
    assert margin(logits[:0],2,[2,3,4]) is None


def test_evidence_vetoes_accent_tokenization_and_window_artifacts():
    options = [['b', 'ɛ', 'ɾ', 'ɚ'], ['b', 'ɛ', 't', 'ə']]
    observed = ['p', 'ɛ', 't', 'ə']
    assert phone_edits(options[0], observed)[0] >= .5
    assert supported_distance(options, observed, observed) == .125
    assert supported_distance([['ð', 'ɛɹ', 'z']], ['ð', 'ɛ', 'ɹ', 'z'], ['ð', 'ɛ', 'ɹ', 'z']) == 0
    assert supported_distance([['a']], ['a'], ['n', 'a', 'd']) == 0
    assert supported_distance([['a']], ['ɑ5'], ['ɑ5']) is None
    assert supported_distance(options, [], observed) is None
    assert supported_distance([['b']], ['s'], ['s']) == 1


def test_rejected_character_clock_can_only_supply_short_known_phone_hypotheses(monkeypatch):
    import ptecoach.analysis as analysis
    words = [dict(text=t, start=None, end=None) for t in ('A', 'word')]
    result = dict(text_source='provided', words=words, audio={'duration': 1.5},
                  reference='A word', text_comparison={'matched': True}, regions=[dict(start=.1, end=1.)],
                  aligned_words=[dict(method='asr_fallback') for _ in words],
                  alignment={'status': 'partial', 'aligned': 0})
    def fake(samples, targets, *args):
        assert all(w['whole_reading'] and 'start' not in w and 'end' not in w for w in targets)
        return [dict(word_index=0, alternative='whole')], 'cpu'
    monkeypatch.setattr(analysis, 'phoneme_evidence', fake)
    assert analysis.collect_phones(result, None, None, True) == []
    assert result['phone_hypotheses'] == [dict(word_index=0, alternative='whole')]
    assert all(w['start'] is None for w in result['words'])
    for overrides in (dict(text_source=None), dict(text_comparison={'matched': False}), dict(reference='A phrase'),
                      dict(audio={'duration': 12.1}), dict(regions=[]),
                      dict(alignment={'status': 'unavailable', 'aligned': 0}),
                      dict(synthesis_segments=[{}, {}])):
        assert phone_targets({**result, **overrides}) == []


def test_whole_reading_does_not_inflate_baseline_and_abstention_reasons_are_explicit():
    gold = dict(words=[{'text': 'best', 'phones-accuracy': [0, 2, 2, 2]}])
    phone = dict(word_index=0, alternative='whole', phone_spans=[], difference=.5, feature_distance=.75,
                 supported_distance=None, expected=['b ɛ s t'], candidate=False)
    result = dict(words=[{'text': 'best'}], phonemes=[], phone_hypotheses=[phone])
    row = next(observations(gold, result, 'known'))
    row['speaker'] = 'adult'
    assert row['whole'] and not row['aligned']
    for rule in ('legacy', 'feature', 'margin', 'supported'):
        assert evaluate([row], (rule, .5, 3, None))['positive_abstentions'] == 1
    assert evaluate([row], ('recovered', .5, 3, None))['tp'] == 1
    result['phone_hypotheses'] = []
    assert next(observations(gold, result, 'known'))['abstention'] == 'no_word_clock'
    result['text_comparison'] = {'matched': False}
    assert next(observations(gold, result, 'asr'))['abstention'] == 'text_mismatch'


def test_experimental_intersection_is_a_subset_of_original_candidates():
    base = dict(mode='asr', speaker='s', covered=True, positive=False, aligned=True,
                matched=True, candidate=True, supported=.7)
    rows = [base, dict(base, positive=True, candidate=False), dict(base, supported=None),
            dict(base, supported=.25), dict(base, matched=False)]
    previous = evaluate(rows, ('legacy', .5, 3, None))
    current = evaluate(rows, ('legacy_intersection', .5, 3, .65))
    assert previous['fp'] == 3 and current['fp'] == 1
    assert current['abstentions'] == 2 and current['tp'] == 0


def test_report_keeps_raw_decodes_but_withholds_unstable_edit_labels():
    from ptecoach.evidence_view import phone_html
    from ptecoach.i18n import using_language
    phone = dict(word_index=0, word='was', reference_accent='en-gb', decoded=['w', 'a5'],
                 phone_spans=[], candidate=True, feature_distance=.67, supported_distance=None,
                 edits=[dict(operation='substitution', expected='ɒ', observed='a5', position=1)])
    with using_language('en'):
        text = phone_html(dict(phonemes=[phone]))
        assert 'w a5' in text and 'withheld' in text and 'Substitution #' not in text
        phone.update(supported_distance=.25, alternative='whole', decoded=['w', 'a'])
        text = phone_html(dict(phone_hypotheses=[phone]))
        assert 'Whole-reading hypothesis' in text and 'this path only' in text


def test_target_hypotheses_keep_word_occurrences_and_do_not_invent_omissions():
    result=dict(reference='I think it is really good',words=[dict(text=t) for t in 'I sink it is good'.split()],
                aligned_words=[dict(start=i,end=i+.5,method='ctc_forced',confidence=.8) for i in range(5)],
                regions=[dict(start=3.5,end=3.75)])
    targets=phone_targets(result)
    assert targets[1]['text']=='sink' and targets[1]['target_text']=='think'
    assert [w['index'] for w in targets]==list(range(5))
    assert result['unmatched_windows']==[dict(before_word=4,start=3.5,end=4,vad_seconds=.25,target='really')]
    result.pop('unmatched_windows')
    result['aligned_words'][3]['confidence']=.1
    assert len(phone_targets(result))==5 and 'unmatched_windows' not in result
    result['reference']=''
    assert not any(w['target_text'] for w in phone_targets(result))


def test_abstained_positives_are_not_silently_excluded_and_no_small_sample_promotion():
    one=dict(covered=True,matched=True,speaker='a',mode='asr',positive=True,aligned=True,feature=.9,difference=.9,
             margin=2.,length=4,probability=.7,candidate=True)
    rows=[one,dict(one,covered=False),dict(one,positive=False,matched=False,probability=.1,candidate=False)]
    old=evaluate(rows,('legacy',.5,3,None))
    assert old['precision']==1 and old['recall']==.5 and old['abstentions']==2
    assert old['positive_abstentions'] == 1 and old['hit_speakers'] == old['positive_speakers'] == 1
    assert evaluate(rows,('feature',.5,3,.65))['fp']==0
    assert evaluate(rows,('feature',.5,3,None))['fp']==1
    folds=dict(train=[one],dev=[one],test=[one]*100)
    assert calibrate(folds,'asr',.9)['selected'] is None


def test_reject_speaker_leakage_and_partial_records(tmp_path):
    path=tmp_path/'records.jsonl'
    records=[dict(fold=k,id=k,sha256=k,speaker='same',mode='asr') for k in ('train','test')]
    path.write_text('\n'.join(map(json.dumps,records)))
    with pytest.raises(ValueError,match='leakage'):
        summarize(path)
    path.write_text(json.dumps(records[0]))
    with pytest.raises(ValueError,match='Incomplete'):
        summarize(path)


def test_hypotheses_do_not_feed_coaching_or_mismatched_text(monkeypatch):
    import ptecoach.analysis as analysis
    result=dict(reference='I think it is good',words=[dict(text=t,start=i,end=i+.5)
                for i,t in enumerate('I sink it is good'.split())],text_comparison={'matched':True})
    def evidence(samples,words,*args):
        assert words[1]['target_text']=='think'
        return [dict(word_index=0),dict(word_index=1,alternative='target'),dict(word_index=1,alternative='asr')], 'cpu'
    monkeypatch.setattr(analysis,'phoneme_evidence',evidence)
    assert analysis.collect_phones(result,None,None,True)==[dict(word_index=0)]
    assert len(result['phone_hypotheses'])==2
    result['text_comparison']['matched']=False
    assert analysis.collect_phones(result,None,None,True)==[]
    assert 'phone_hypotheses' not in result


def test_refresh_does_not_promote_alternatives_or_mutate_source(monkeypatch):
    import ptecoach.analysis as analysis
    from ptecoach.coaching import refresh_coaching
    result=dict(reference='I think it is good',words=[dict(text=t,start=i,end=i+.5)
                for i,t in enumerate('I sink it is good'.split())],text_comparison={'matched':True},
                issues=[],word_timing=[],phonemes=[],limitations=[],phrasing={'annotations':{}})
    monkeypatch.setattr(analysis,'phoneme_evidence',lambda *a: ([dict(word_index=1,alternative='target')],'cpu'))
    refreshed=refresh_coaching(result,None)
    assert 'phone_hypotheses' not in result and len(refreshed['phone_hypotheses'])==1
    assert not refreshed['phonemes'] and not refreshed['syllable_evidence'] and not refreshed['issues']


def test_followup_excludes_seen_adults_and_repeated_wav_before_inference(tmp_path, monkeypatch):
    import hashlib
    prior = tmp_path / 'prior.jsonl'
    prior.write_text(json.dumps(dict(speaker='1000', sha256=hashlib.sha256(b'duplicate').hexdigest())))
    root = tmp_path / 'corpus'
    (root / 'resource').mkdir(parents=True)
    (root / 'resource/scores.json').write_text('{}')
    for split, ids in [('train', ['1000', '1001', '1002']), ('test', ['1003'])]:
        folder = root / split
        folder.mkdir()
        (folder / 'spk2age').write_text(''.join(f'{s} 25\n' for s in ids) + '2000 15\n0036 29\n')
        (folder / 'utt2spk').write_text(''.join(f'{s}001 {s}\n' for s in ids))
        (folder / 'wav.scp').write_text(''.join(f'{s}001 {s}.wav\n' for s in ids))
        for s in ids:
            (root / f'{s}.wav').write_bytes(b'duplicate' if s == '1003' else s.encode())
    excluded, _ = prior_samples([prior])
    picked = list(select(root, 'train', 2, 1, excluded))
    assert {s for _, s, _, _ in picked} == {'1001', '1002'}
    assert [f for f, _, _, _ in picked] == ['train', 'dev']
    with pytest.raises(ValueError, match='Not enough adult speakers'):
        list(select(root, 'train', 3, 1, excluded))
    output = tmp_path / 'audit.jsonl'
    with pytest.raises(ValueError, match='previously evaluated'):
        collect(root, 1, 1, True, output, exclude=[prior])
    assert not output.exists()
    (root / '1003.wav').write_bytes(b'new recording')
    labels = {s+'001': {'words': [{'text': 'We', 'phones-accuracy': [2]}]} for s in ('1001', '1002', '1003')}
    (root / 'resource/scores.json').write_text(json.dumps(labels))

    def fake_analysis(source, reference, *args, **kwargs):
        return dict(words=[{'text': reference}], phonemes=[], versions={}, status='partial',
                    word_timing=[{'quality': 'unavailable'}], phrasing={}, audio={'duration': 1.},
                    recording_fingerprint=hashlib.sha256(source.encode()).hexdigest())
    monkeypatch.setattr('scripts.public_speech_audit.analyze', fake_analysis)
    measurements = tmp_path / 'measurements'
    collect(root, 1, 1, True, output, exclude=[prior], review_dir=measurements)
    assert summarize(output)['recordings'] == 3
    assert len(list(measurements.iterdir())) == 3
    result = json.loads((measurements / '1003001.json').read_text('utf8'))
    assert result['review_split'] == dict(speaker='1003', fold='test')
    assert 'phones-accuracy' not in str(result) and 'phonemes' not in result


def test_paired_bootstrap_preserves_speaker_clustering_and_missing_denominators():
    rule = ('feature', .5, 3, None)
    rules = dict(legacy=rule, weighted=rule)
    example = dict(aligned=True, covered=True, feature=.6, length=4, speaker='a', positive=True)
    rows = [example]*10 + [dict(example, speaker='b', positive=False)]*10
    result = paired_intervals(rows, rules, draws=250)
    assert result == paired_intervals(rows, rules, draws=250)
    assert result['speakers'] == 2
    assert result['rates']['weighted']['precision']['interval95'] == [0., 1.]
    assert result['rates']['weighted_minus_legacy']['precision']['interval95'] == [0., 0.]
    assert result['rates']['legacy']['recall']['interval95'] is None
    assert paired_intervals([example], rules) is None


def test_audit_rejects_truncated_whole_pairs_or_changed_gold(tmp_path):
    path = tmp_path / 'observations.jsonl'
    records = [dict(id=f, fold=f, sha256=f, speaker=f, mode=m, expected_records=8,
                    rows=[dict(mode=m, index=0, positive=True, aligned=False, covered=False, matched=False)])
               for f in ('train', 'dev', 'test') for m in ('known', 'asr')]
    path.write_text('\n'.join(map(json.dumps, records)))
    with pytest.raises(ValueError, match='Incomplete'):
        summarize(path)
    for r in records:
        r['expected_records'] = 6
    records[-1]['rows'][0]['positive'] = False
    path.write_text('\n'.join(map(json.dumps, records)))
    with pytest.raises(ValueError, match='labels'):
        summarize(path)
    records[-1]['rows'][0]['positive'] = True
    path.write_text('\n'.join(map(json.dumps, records)))
    report = summarize(path)
    assert report['words'] == 3 and report['recordings'] == 3
    assert report['asr']['metrics']['test']['weighted']['precision'] is None
