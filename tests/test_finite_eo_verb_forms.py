#!/usr/bin/env python3
"""Tests for the finite-form filter on Ido verb glosses.

An Esperanto verb is cited in the infinitive. A single-word -as/-is/-os/-us
gloss on an Ido verb is a conjugated corpus token (bert_embeddings: elektesar ->
elektas, nomizar -> nomigis) and is dropped, never rewritten to an infinitive
no source gave. A record that only such tokens created goes entirely.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from lexicon_filters import drop_finite_eo_verb_forms, is_verb_record
from build_one_big_bidix_json import build_big_bidix


def _terms(cands):
    return [t for t, _ in cands]


def test_finite_forms_are_dropped_infinitive_kept():
    cands = [('elektas', ['bert_embeddings']), ('elekti', ['io_wiktionary']),
             ('elektis', ['bert_embeddings']), ('elektos', ['x']), ('elektus', ['x'])]
    assert _terms(drop_finite_eo_verb_forms(cands)) == ['elekti']


def test_participles_and_phrases_are_kept():
    cands = [('elektita', ['x']), ('elektante', ['x']), ('esti elektita', ['x']),
             ('fari paŭzon', ['x'])]
    assert _terms(drop_finite_eo_verb_forms(cands)) == _terms(cands)


def test_multiword_ending_in_as_is_kept():
    # Only single tokens are conjugated forms; a phrase is left alone.
    assert _terms(drop_finite_eo_verb_forms([('kion vi diras', ['x'])])) == ['kion vi diras']


def test_is_verb_record():
    assert is_verb_record('vblex', 'ar__vblex')
    assert is_verb_record(None, 'ar__vblex')
    assert is_verb_record('vblex', '')
    assert is_verb_record('vblex', None)
    # A paradigm that is not a verb wins over a stray verb POS.
    assert not is_verb_record('vblex', 'o__n')
    assert not is_verb_record('n', 'o__n')
    assert not is_verb_record(None, None)


def _entry(lemma, term, source, pos='vblex', provenance=True):
    # Real bert_embeddings rows carry no entry-level provenance.
    return {'lemma': lemma, 'pos': pos, 'language': 'io',
            'morphology': {'paradigm': 'ar__vblex'} if pos == 'vblex' else {'paradigm': 'o__n'},
            'senses': [{'translations': [{'lang': 'eo', 'term': term, 'source': source}]}],
            'provenance': [{'source': source}] if provenance and source != 'bert_embeddings' else []}


def test_build_big_bidix_applies_the_filter(tmp_path):
    src = tmp_path / 'final_vocabulary.json'
    src.write_text(json.dumps([
        # finite BERT token beside a real infinitive: only the infinitive stays
        _entry('elektar', 'elekti', 'io_wiktionary'),
        _entry('elektar', 'elektis', 'bert_embeddings'),
        # only a finite BERT token: the record goes
        _entry('nomizesar', 'nomis', 'bert_embeddings'),
        # a non-verb keeps its -as/-is/-os/-us gloss (a noun is not conjugated)
        _entry('pelikano', 'pelikanus', 'io_wiktionary', pos='n'),
    ]))
    out = {e['lemma']: [t['term'] for s in e['senses'] for t in s['translations']]
           for e in build_big_bidix([src])}
    assert out['elektar'] == ['elekti']
    assert 'nomizesar' not in out
    assert out['pelikano'] == ['pelikanus']


def test_record_with_another_source_is_kept_without_finite_gloss(tmp_path):
    # A source other than BERT attests the verb, so it stays (untranslated)
    # rather than vanishing with its only, finite, gloss.
    src = tmp_path / 'final_vocabulary.json'
    src.write_text(json.dumps([_entry('riadmisar', 'readmis', 'io_wiktionary')]))
    out = {e['lemma']: e for e in build_big_bidix([src])}
    assert 'riadmisar' in out
    assert out['riadmisar']['senses'] == []


def test_unprovenanced_record_with_a_non_bert_finite_gloss_is_kept(tmp_path):
    # No entry provenance, but the finite gloss came from a real source: the
    # gloss goes, the record does not (only BERT-made records vanish).
    src = tmp_path / 'final_vocabulary.json'
    src.write_text(json.dumps([_entry('riadmisar', 'readmis', 'io_wiktionary', provenance=False)]))
    out = {e['lemma']: e for e in build_big_bidix([src])}
    assert 'riadmisar' in out
    assert out['riadmisar']['senses'] == []
