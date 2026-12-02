#!/usr/bin/env python3
"""Shared lexicon cleaning — junk-lemma rejection and EO-candidate dedup.

Consolidates the junk logic that was duplicated across export_vortaro
(`is_junk_lemma`) and build_one_big_bidix_json (`_IDO_LEMMA_RE`), and adds the
case-variant dedup the candidate audit found (3,877 entries carry the same EO
term twice differing only by capitalisation — a capitalised langlink/wikidata
title alongside the lowercase Wiktionary noun, e.g. `['abato', 'Abato']`).

Used by both build_one_big_bidix_json.py (so the monodix benefits too) and
eval_vortaro.py (so measurement sees the same candidates the export emits).
"""
from __future__ import annotations

import re
from typing import List, Sequence, Tuple

Candidate = Tuple[str, List[str]]  # (eo term, sources)

# --------------------------------------------------------------------------- #
# Junk lemma rejection
# --------------------------------------------------------------------------- #
# Ido orthography is plain ASCII a-z; any non-ASCII letter (é, ñ, ç, ł, ı, ý…)
# means a foreign spelling leaked in from a langlink/wikidata title — the real
# Ido form would be ASCII. (The BERT path already applied this to its vocab;
# this generalises it to every source.)
_NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")
# MediaWiki / HTML layout tokens that slipped through as "words". Not <sub>:
# sub is the Ido preposition "under".
_MEDIAWIKI_RE = re.compile(
    r"^(thumb|left|right|center|centre|displaytitle|redirect|colspan|rowspan|"
    r"bgcolor|rowcolor|style|px|small|big|border|align|valign|background|font|"
    r"nbsp|sup|br|hr|ref|nowrap|width|height|color)$",
    re.IGNORECASE,
)
_NUMERIC_JUNK_RES = (
    re.compile(r"^-?\d+(\.\d+)?$"),        # pure numbers
    re.compile(r"^\d+[,;:]"),              # corrupted (2000,, 2011,)
    re.compile(r"^[\d.,%\-]+$"),           # percentages / corrupted decimals
    re.compile(r"^\d+(ma|st|nd|rd|th|ĝa|a|esma)$"),  # ordinals (1ma, 6ma…)
    re.compile(r"^\w{0,3}\d{2,}\w{0,3}$"), # codes mostly digits
)


def is_junk_lemma(lemma: str) -> bool:
    """True if the Ido lemma is non-lexical junk and should not enter the dict."""
    if not lemma or not isinstance(lemma, str):
        return True
    lemma = lemma.strip()
    if not lemma:
        return True
    if _NON_ASCII_RE.search(lemma):
        return True
    if _MEDIAWIKI_RE.match(lemma):
        return True
    return any(rx.match(lemma) for rx in _NUMERIC_JUNK_RES)


def is_junk_verb(lemma: str, pos=None, paradigm: str = "") -> bool:
    """True for single-letter-stem verbs (par/car/mar/ir/ar...).

    Real Ido -ar/-ir/-or verbs have a stem of >= 2 chars. A 3-char "verb" like
    `par` (or bare `ar`/`ir`) yields a <=1-char stem whose ar__vblex paradigm
    over-generates common words as spurious conjugations — e.g. p+os = "pos"
    hijacks the preposition pos->post (giving "par"). These leak from
    io_wiktionary mis-parses + BERT cognate noise (par->par, car->car).
    Used by both build_one_big_bidix_json (bidix) and export_apertium (monodix
    vocab) so the junk verb is dropped on both paths.
    """
    lm = (lemma or "").strip().lower()
    if not lm:
        return False
    is_verb = pos == "vblex" or (paradigm or "").endswith("__vblex")
    if not is_verb:
        return False
    stem = lm[:-2] if lm[-2:] in ("ar", "ir", "or") else lm
    return len(stem) <= 1


# --------------------------------------------------------------------------- #
# EO-candidate dedup (case variants), with lemma-driven casing
# --------------------------------------------------------------------------- #
def _prefer_casing(variants: Sequence[str], lemma: str) -> str:
    """Choose the surviving spelling among case-variants of one EO term.

    Driven by the Ido lemma's case (advisor): a lowercase common-noun lemma
    keeps the lowercase gloss; a capitalised proper-noun lemma keeps the capital
    (`Aachen → Akeno`, not `akeno`). Falls back to the first-seen variant.
    """
    lemma_proper = bool(lemma) and lemma[:1].isupper()
    lower = [v for v in variants if not v[:1].isupper()]
    upper = [v for v in variants if v[:1].isupper()]
    if lemma_proper:
        return (upper or lower or list(variants))[0]
    return (lower or upper or list(variants))[0]


def dedupe_eo_candidates(lemma: str, candidates: Sequence[Candidate]) -> List[Candidate]:
    """Merge EO candidates that differ only by letter-case.

    Dedup key is casefold only — NOT diacritic-folded, because ĉ/ĝ/ĥ/ĵ/ŝ/ŭ are
    distinct Esperanto letters. Merged groups keep the lemma-driven casing, the
    union of sources, and the earliest position (preserving insertion order so
    same-rank ties stay deterministic).
    """
    order: List[str] = []                 # group keys in first-seen order
    forms: dict[str, List[str]] = {}      # key -> variant spellings (in order)
    srcs: dict[str, List[str]] = {}       # key -> merged sources (dedup, in order)
    for term, sources in candidates:
        key = term.casefold()
        if key not in forms:
            order.append(key)
            forms[key] = []
            srcs[key] = []
        if term not in forms[key]:
            forms[key].append(term)
        for s in sources:
            if s not in srcs[key]:
                srcs[key].append(s)
    return [(_prefer_casing(forms[k], lemma), srcs[k]) for k in order]


# --------------------------------------------------------------------------- #
# EO-candidate dedup (inflected forms)
# --------------------------------------------------------------------------- #
# Esperanto regular inflection on the same lexeme: plural -j, accusative -n,
# both -jn. wikidata_labels in particular leaks the plural of a noun alongside
# the noun itself (`urbo` + `urboj`).
_EO_INFLECTION_SUFFIXES = ("jn", "j", "n")  # longest first


def fold_inflected_eo_duplicates(candidates: Sequence[Candidate]) -> List[Candidate]:
    """Fold an EO candidate that is the -j/-n/-jn inflection of another candidate
    present in the same entry into that base (e.g. `urbo` + `urboj` -> `urbo`).

    The base must itself be a candidate of the entry, so this never merges two
    distinct lexemes — only a word with its own plural/accusative. The surviving
    spelling is the base form; sources are unioned; order is the first-seen order
    of the resolved (base) terms. Robust to the inflected form preceding the base.
    """
    cands = list(candidates)
    bases = {t.casefold() for t, _ in cands}

    def resolve(term: str) -> str:
        key = term.casefold()
        for suf in _EO_INFLECTION_SUFFIXES:
            if key.endswith(suf):
                stem = key[: -len(suf)]
                # Only nouns (-o) and adjectives (-a) take same-lexeme -j/-n/-jn.
                # Requiring the base to end in o/a excludes directional adverbs
                # (`nenie`/`nenien`, `ree`/`reen`) and pronouns, which are distinct
                # lexemes that merely look like an accusative of one another.
                if stem and stem != key and stem[-1] in "oa" and stem in bases:
                    return stem
        return key

    order: List[str] = []                 # resolved keys, first-seen order
    term_for: dict[str, str] = {}         # resolved key -> surviving spelling (base)
    srcs: dict[str, List[str]] = {}       # resolved key -> merged sources
    for term, sources in cands:
        rkey = resolve(term)
        if rkey not in srcs:
            order.append(rkey)
            srcs[rkey] = []
            term_for[rkey] = term
        if term.casefold() == rkey:       # this IS the base — prefer its spelling
            term_for[rkey] = term
        for s in sources:
            if s not in srcs[rkey]:
                srcs[rkey].append(s)
    return [(term_for[k], srcs[k]) for k in order]


# --------------------------------------------------------------------------- #
# EO finite verb forms as glosses of an Ido verb
# --------------------------------------------------------------------------- #
# An Esperanto verb is cited in the infinitive (-i). A single-word -as/-is/-os/-us
# gloss on an Ido verb is a conjugated corpus token, almost always from
# bert_embeddings: elektesar -> elektas, nomizar -> nomigis, faligar -> falis.
# It names the wrong lexeme as often as the right one (nomizesar "be named" ->
# nomis "named"), so it is dropped, not rewritten to an infinitive no source
# gave. Multi-word glosses ("esti elektita") are left alone.
_EO_FINITE_VERB_RE = re.compile(r"^\S+(?:as|is|os|us)$")


def is_verb_record(pos, paradigm: str = "") -> bool:
    """An Ido verb: a verb paradigm, or no paradigm and a verb POS."""
    paradigm = paradigm or ""
    return paradigm.endswith("vblex") or (not paradigm and pos == "vblex")


def drop_finite_eo_verb_forms(candidates: Sequence[Candidate]) -> List[Candidate]:
    """Drop EO candidates of an Ido verb that are finite forms (elektas, nomis)."""
    return [(t, s) for t, s in candidates if not _EO_FINITE_VERB_RE.match(t.casefold())]
