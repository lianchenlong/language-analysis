import copy
import json
from pathlib import Path

import numpy as np
from ptecoach.reference_audio import (compare_reference, display_annotations, mapped_range,
                                     relative_trace, text_signature)
from ptecoach.analysis import revise
from ptecoach.report import report_html


def pair():
    user = json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))
    reference = copy.deepcopy(user)
    reference["target_signature"] = text_signature(user)
    reference["provenance"] = {"kind": "synthetic", "label": "本地合成示范", "voice": "test"}
    return user, reference


def test_identical_audio_has_no_reference_difference_and_does_not_mutate():
    user, reference = pair()
    before = copy.deepcopy(user)
    comparison = compare_reference(user, reference)
    assert comparison["usable"] and comparison["coverage"] == 1
    assert comparison["pace_scale"] == 1
    assert comparison["annotations"] == {}
    display_annotations(user, comparison)
    assert user == before
    assert mapped_range(user, reference, comparison, 2, 5) is not None


def test_uniform_rate_change_is_not_local_word_error():
    user, reference = pair()
    for r in user["word_timing"]:
        r["duration_ms"] *= 2
    result = compare_reference(user, reference)
    assert result["pace_scale"] == 2
    assert not result["annotations"]


def test_local_duration_deviation_requires_context_and_reliable_boundaries():
    user, reference = pair()
    target = 3
    user["word_timing"][target]["duration_ms"] *= 2
    result = compare_reference(user, reference)
    assert result["annotations"][str(target)][0]["type"] == "reference_duration"
    user["word_timing"][target]["quality"] = "uncertain"
    assert str(target) not in compare_reference(user, reference)["annotations"]
    assert mapped_range(user, reference, result, 2, 5) is None
    user["word_timing"][target]["quality"] = "aligned"
    reference["word_timing"][target]["boundary"] = True
    assert str(target) not in compare_reference(user, reference)["annotations"]


def test_mismatch_and_stale_text_abstain():
    user, reference = pair()
    reference["words"] = [{"text": "different"}] * 12
    comparison = compare_reference(user, reference)
    assert not comparison["usable"] and not comparison["mapping"]
    user, reference = pair()
    user["words"][0]["text"] = "Changed"
    assert "文本已修改" in compare_reference(user, reference)["status"]


def test_partial_match_does_not_compare_across_edit():
    user, reference = pair()
    reference["words"][4]["text"] = "changed"
    comparison = compare_reference(user, reference)
    assert comparison["usable"] and comparison["coverage"] > .9
    assert mapped_range(user, reference, comparison, 3, 6) is None
    user["word_timing"][3]["duration_ms"] *= 2
    assert "3" not in compare_reference(user, reference)["annotations"]


def test_repeat_words_map_occurrences_in_order():
    user, reference = pair()
    comparison = compare_reference(user, reference)
    assert comparison["mapping"] == {i:i for i in range(len(user["words"]))}


def test_pause_difference_requires_two_measured_pauses():
    user, reference = pair()
    p = user["phrasing"]["boundaries"][0]
    i, j = p["after_word"], p["before_word"]
    for r in (user["word_timing"][i], user["word_timing"][j],
              reference["word_timing"][i], reference["word_timing"][j]):
        r["quality"] = "aligned"
    p["seconds"] += .4
    assert any(n["type"] == "reference_pause" for n in compare_reference(user, reference)["annotations"][str(i)])
    reference["phrasing"]["boundaries"] = []
    assert str(i) not in compare_reference(user, reference)["annotations"]


def test_pitch_and_energy_invariant_to_global_offset_with_gaps_preserved():
    user, reference = pair()
    a, b, baseline = relative_trace(user, 3, 8, "pitch")
    assert a and baseline > 0
    for p in reference["acoustics"]["pitch"]:
        if p["hz"]:
            p["hz"] *= 2
    c, d, _ = relative_trace(reference, 3, 8, "pitch")
    assert a == c and np.allclose(b, d, equal_nan=True)
    a, b, _ = relative_trace(user, 3, 8, "energy")
    for p in reference["acoustics"]["energy"]:
        p["dbfs"] -= 15
    c, d, _ = relative_trace(reference, 3, 8, "energy")
    assert a == c and np.allclose(b, d, equal_nan=True)
    user["acoustics"]["pitch"] = [{"t":2, "hz":None}]
    assert relative_trace(user, 3, 8, "pitch") == ([], [], None)


def test_revision_withdraws_reference_and_export_has_source():
    user, reference = pair()
    user["speech_reference"] = reference
    original = copy.deepcopy(user)
    result = revise(user, user["transcript"], user["reference"])
    assert "speech_reference" not in result and user == original
    assert "本地合成示范" in report_html(user)


def test_agreement_only_vetoes_annotations_and_preserves_primary_audio():
    user, ref = pair()
    user['word_timing'][3]['duration_ms'] *= 2
    single = compare_reference(user, ref)
    assert '3' in single['annotations']
    ref['cross_check'] = copy.deepcopy(ref)
    both = compare_reference(user, ref)
    assert both['annotations']['3'][0]['cross_checked']
    ref['cross_check']['word_timing'][3]['duration_ms'] *= 2
    split = compare_reference(user, ref)
    assert '3' not in split['annotations']
    assert split['mapping'] == single['mapping'] and split['pairs'] == single['pairs']
    ref['cross_check']['target_signature'] = 'outdated'
    assert not compare_reference(user, ref)['annotations']


def test_paired_prosody_is_relative_and_never_alerts():
    user, ref = pair()
    for i, (a,b) in enumerate(zip(user['word_timing'], ref['word_timing'])):
        a.update(f0_median=100+i, energy_dbfs=-40+i)
        b.update(f0_median=2*(100+i), energy_dbfs=-25+i)
    user['word_timing'][3]['f0_peak_fraction'] = .1
    ref['word_timing'][3]['f0_peak_fraction'] = .9
    user['word_timing'][4]['f0_median'] = None
    ref['word_timing'][4]['f0_median'] = None
    comp = compare_reference(user, ref)
    assert comp['prosody']['3']['pitch_st']['delta'] == 0
    assert comp['prosody']['3']['energy_db']['delta'] == 0
    assert comp['prosody']['3']['f0_peak_fraction']['delta'] == -.8
    assert 'pitch_st' not in comp['prosody']['4'] and not comp['annotations']
    assert comp['reliable_coverage'] == len(comp['pairs']) / len(user['words'])
    ref['word_timing'][3]['quality'] = 'uncertain'
    assert '3' not in compare_reference(user, ref)['prosody']


def test_synthetic_skips_recognition_and_never_publishes_anchors_as_word_times(monkeypatch,tmp_path):
    from ptecoach import analysis, alignment, worker, neural_voice
    monkeypatch.setenv('PTECOACH_HOME',str(tmp_path))
    monkeypatch.setattr(worker, 'progress', lambda *a: None)
    monkeypatch.setattr(neural_voice, 'synthesize', lambda *a, **kw: ('demo.wav', {
        'culture': 'en-us', 'segments':[dict(first=0, stop=3, start=0., end=2.)]}))
    monkeypatch.setattr(analysis, 'import_audio', lambda *a: (np.ones(32000,np.float32)*.1, {'duration':2.}))
    monkeypatch.setattr(analysis, 'detect_speech', lambda s:[dict(start=.1, end=1.9)])
    monkeypatch.setattr(analysis, 'pitch_trace', lambda s:[])
    calls = []
    def asr(*args):
        calls.append(1)
        return 'Only two', [], 'cpu', None
    monkeypatch.setattr(analysis,'transcribe',asr)
    def fail_alignment(samples,words,*args,segments):
        if words:
            assert segments[0]['stop']==3
        return [],dict(status='unavailable')
    monkeypatch.setattr(alignment,'force_align',fail_alignment)
    parent = {'words':[dict(text=t) for t in ['In','2025,','Smith.']]}
    result = worker.make_reference(parent,dict(synthetic=True))
    assert not calls and not result['original_words'] and not result['original_transcript']
    assert result['text_source']=='synthesis' and result['transcript']=='In 2025, Smith.'
    assert all(w['probability'] is None and w['start'] is None for w in result['words'])
    assert not compare_reference(parent,result)['pairs']
    assert all(r['quality']=='unavailable' for r in result['word_timing'])
    imported=worker.make_reference(parent,dict(source='imported.wav'))
    assert calls==[1] and imported['original_transcript']=='Only two'
    assert not compare_reference(parent,imported)['usable']


def test_voice_segments_use_real_samples_and_only_missing_pause():
    from ptecoach.neural_voice import render, VOICES, chunks
    assert len(VOICES)==28 and VOICES['bm_george'][1]=='en-gb'
    assert list(chunks('A short sentence. And another.'.split()))==[(0,5)]
    words=['we']*19+['agree.']+['we']*15
    class Engine:
        def create(self, text, **kwargs):
            assert kwargs['lang']=='en-gb'
            return np.r_[np.zeros(50),np.ones(400),np.zeros(100)],1000
    samples, rate, segments = render(Engine(),words,'bm_george')
    assert segments==[dict(first=0,stop=20,start=0,end=.55),dict(first=20,stop=35,start=.65,end=1.2)]
    assert len(samples)==1200 and np.all(samples[450:700]==0)


def test_bilingual_evidence_is_escaped_and_withdrawn_on_revision():
    from ptecoach.coaching_view import inspection_html
    from ptecoach.i18n import using_language
    user,ref=pair()
    user['speech_reference']=ref
    user['phone_hypotheses']=[dict(word='<em>ab</em>',word_index=3,alternative='target',reference_accent='en-us',
                                   edits=[dict(position=0,operation='substitution',expected='θ',observed='s')],
                                   decoded=['s'],phone_spans=[dict(phone='θ',log_margin=-.3)])]
    user['unmatched_windows']=[dict(target='missing',start=.3,end=.6,before_word=3,vad_seconds=.12)]
    before=copy.deepcopy(user)
    for lang, label in [('zh-CN','原文假设'),('en','Target hypothesis')]:
        with using_language(lang):
            for text in [inspection_html(user,index=3,detailed=True),report_html(user)]:
                assert label in text and '&lt;em&gt;ab&lt;/em&gt;' in text and 'θ → s' in text and 'missing' in text
                assert '<em>ab</em>' not in text
    assert before==user
    changed=revise(user,user['transcript'],user['reference'])
    assert not {'phone_hypotheses','unmatched_windows','speech_reference'} & changed.keys()


def test_human_review_matches_occurrences_and_uses_only_supplied_labels(tmp_path):
    from scripts.public_speech_audit import listening_review
    user,ref=pair()
    user['speech_reference']=ref
    user['word_timing'][3]['duration_ms']*=2
    row=user['word_timing'][3]
    entries=[]
    for fold in ('train','dev','test'):
        user['recording_fingerprint']=fold
        (tmp_path/(fold+'.json')).write_text(json.dumps(user),'utf8')
        entries.append(dict(result=fold+'.json',fingerprint=fold,speaker=fold,fold=fold,labels=[dict(
            index=3,word=user['words'][3]['text'],reference_duration=True,reference_pause=None,
            bounds=[row['start']+.02,row['end']])]))
    path=tmp_path/'review.jsonl'
    path.write_text('\n'.join(map(json.dumps,entries)),'utf8')
    report=listening_review(path,.9)
    assert report['timing']['test']['edges']==2
    assert abs(report['timing']['test']['mae_ms']-10)<1e-5
    assert report['reference_duration']['metrics'][1.6]['test']['tp']==1
    assert report['reference_duration']['selected'] is None
    assert report['reference_pause']['metrics'][.2]['test']['precision'] is None


def test_blind_review_pairs_same_adjudicated_words_and_locks_speaker_split(tmp_path):
    import pytest
    from scripts.public_speech_audit import listening_review
    user, ref = pair()
    user['word_timing'][3]['duration_ms'] *= 2
    ref['cross_check'] = copy.deepcopy(ref)
    ref['cross_check']['word_timing'][3]['quality'] = 'uncertain'
    user['speech_reference'] = ref
    entries = []
    for fold in ('train', 'dev', 'test'):
        user['recording_fingerprint'] = fold
        user['review_split'] = dict(speaker=fold, fold=fold)
        (tmp_path / (fold+'.json')).write_text(json.dumps(user), 'utf8')
        entries.append(dict(result=fold+'.json', fingerprint=fold, speaker=fold, fold=fold, labels=[
            dict(index=3, word=user['words'][3]['text'], reference_duration=False),
            dict(index=4, word=user['words'][4]['text'], reference_duration=None)]))
    path = tmp_path / 'review.jsonl'
    path.write_text('\n'.join(map(json.dumps, entries)), 'utf8')
    paired = listening_review(path, .9)['reference_duration']['paired_at_defaults']
    assert paired['primary']['test']['labels'] == paired['dual']['test']['labels'] == 1
    assert paired['primary']['test']['fp'] == 1 and paired['dual']['test']['fp'] == 0
    entries[0]['speaker'] = 'reassigned'
    path.write_text('\n'.join(map(json.dumps, entries)), 'utf8')
    with pytest.raises(ValueError, match='split changed'):
        listening_review(path, .9)


def test_group_rhythm_requires_a_complete_common_phrase():
    user,ref=pair()
    for record in (user,ref):
        record['phrasing']['groups']=[dict(first_word=1,last_word=7)]
        for row in record['word_timing'][1:8]:
            row['quality']='aligned'
    assert compare_reference(user,ref)['prosody']['3']['group_ratio']['delta']==0
    ref['word_timing'][4]['quality']='uncertain'
    assert 'group_ratio' not in compare_reference(user,ref)['prosody']['3']


def test_dual_pause_disagreement_and_join_both_veto_annotations():
    user,ref=pair()
    second=copy.deepcopy(ref)
    ref['cross_check']=second
    pause=user['phrasing']['boundaries'][0]
    i,j=pause['after_word'],pause['before_word']
    for result in (user,ref,second):
        for k in (i,j):
            result['word_timing'][k]['quality']='aligned'
    pause['seconds']+=.8
    assert compare_reference(user,ref)['annotations'][str(i)][0]['cross_checked']
    second['phrasing']['boundaries'][0]['seconds']+=.3
    assert str(i) not in compare_reference(user,ref)['annotations']
    ref.pop('cross_check')
    ref['synthesis_segments']=[dict(stop=i+1),dict(stop=len(user['words']))]
    assert str(i) not in compare_reference(user,ref)['annotations']
