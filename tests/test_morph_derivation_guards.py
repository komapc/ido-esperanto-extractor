#!/usr/bin/env python3
"""Tests for the derivation guards of build_morphological_expansion.

io.wiktionary's Morfologio line wins over a derivation the expansion guesses
from the spelling: termino is termin.o, so it is not termo + -in- (banejino).
A gloss identical to the Ido word is kept (the shared international word), and
a closed-class word (sive "either/whether") is never derived from a root.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from build_morphological_expansion import (
    derivation_guard, load_wiktionary_facts, morfologio_boundaries)


def test_boundaries_from_raw_line_with_trailing_categories():
    assert morfologio_boundaries('termin.oKategorio:IoTE', 'termino') == {6}
    assert morfologio_boundaries('siv.eKategorio:IoSIKategorio:Fonto=Latina', 'sive') == {3}


def test_boundaries_of_a_multi_morpheme_word():
    assert morfologio_boundaries('trans.port.ar', 'transportar') == {5, 9}


def test_unreadable_lines_give_none():
    assert morfologio_boundaries('', 'termino') is None
    assert morfologio_boundaries('termino', 'termino') is None          # no split
    assert morfologio_boundaries('term.in.o', 'terminalo') is None      # another word
    assert morfologio_boundaries('Kategorio:IoTE', 'termino') is None


def test_boundaries_ignore_case_and_stray_marks():
    assert morfologio_boundaries("Termin.o '' ", 'termino') == {6}


SEGS = {'termino': [frozenset({6})], 'albino': [frozenset({4})],
        'bovino': [frozenset({3}), frozenset({3, 5})]}
CLOSED = {'sive'}


def test_segmentation_contradiction_drops_derived_gloss():
    # term + ino, but the page says termin.o
    assert derivation_guard('termino', 'term', 'banejino', SEGS, CLOSED) == 'segmentation'


def test_identical_gloss_survives_contradiction():
    # albin.o is not alb + ino, but "albino" is the same word in both languages
    assert derivation_guard('albino', 'alb', 'albino', SEGS, CLOSED) is None


def test_any_matching_segmentation_allows_the_derivation():
    assert derivation_guard('bovino', 'bov', 'bovino', SEGS, CLOSED) is None
    assert derivation_guard('bovino', 'bov', 'virbovino', SEGS, CLOSED) is None


def test_word_without_morfologio_is_not_guarded():
    assert derivation_guard('hundino', 'hund', 'hundino', SEGS, CLOSED) is None


def test_closed_class_word_is_never_derived():
    assert derivation_guard('sive', 'siv', 'kribrile', SEGS, CLOSED) == 'closed'


def test_load_wiktionary_facts_collects_homographs_and_closed_class():
    entries = [
        {'lemma': 'sive', 'pos': 'cnjcoo', 'morphology': {'raw': 'siv.eKategorio:IoSI'}},
        {'lemma': 'bovino', 'pos': 'n', 'morphology': {'raw': 'bov.in.o'}},
        {'lemma': 'bovino', 'pos': 'n', 'morphology': {'raw': 'bovin.o'}},
        {'lemma': 'hundo', 'pos': 'n', 'morphology': {}},
        {'lemma': 'tala', 'pos': 'det', 'morphology': {'raw': 'tal.a'}},
    ]
    segs, closed = load_wiktionary_facts(entries)
    assert sorted(map(sorted, segs['bovino'])) == [[3, 5], [5]]
    assert 'hundo' not in segs
    assert closed == {'sive', 'tala'}
