"""Judging what a model read: stuck in a loop, made up, or which of two readings to keep."""

from __future__ import annotations

import re
import unicodedata

LONE_EFFECT_CONF = 0.55        # a sound effect read as one letter needs the detector to be this sure


LOOP_SINGLE = 16      # one character this many times in a row: a laugh or a rumble stops well short of it


LOOP_UNIT = 7         # a unit of two to four different characters this many times in a row


_NOT_A_LOOP = set(".…‥・ー-~〜!?！？。、 ")


def looped(text: str) -> bool:
    """Whether a reading is the decoder stuck in a loop (版版版…, グイグイグイ…, 後の後の後の…), which writing
    never does: laughs and rumbles of eight or ten letters are real, these run to dozens or hundreds."""
    compact = text.replace(" ", "")
    for size, times in ((1, LOOP_SINGLE), (2, LOOP_UNIT), (3, LOOP_UNIT), (4, LOOP_UNIT)):
        for match in re.finditer(r"(.{%d})\1{%d,}" % (size, times - 1), compact, re.S):
            unit = match.group(1)
            if not set(unit) <= _NOT_A_LOOP and (size == 1 or len(set(unit)) > 1):    # ゴゴ x6 is the single-character case
                return True
    return False


_MARKS = re.compile(r"[\s.…‥・]")
_JAPANESE = re.compile(r"[぀-ヿ一-鿿]")
REGION_VLM_MIN_PROB = 0.50
REGION_VLM_MEAN_PROB = 0.65


def same_reading(first: str, second: str) -> bool:
    """Both readers saw the same letters, whatever the marks and spaces."""
    a, b = ("".join(c for c in unicodedata.normalize("NFKC", t) if c.isalnum() or c == "ー") for t in (first, second))
    return bool(a) and a == b


def net_word(text: str, mean_prob: float, line: bool) -> bool:
    """Whether lettering only the safety net found is worth keeping. Strokes of the art read as one stray kana, so a
    single letter must be sure, and a bare line needs two letters with a kanji or three kana."""
    letters = re.findall(r"[ぁ-ゖァ-ヺ一-鿿々]", text)
    if not line:
        return bool(letters) and (len(letters) > 1 or mean_prob >= 0.7)
    kanji = any(c >= "一" or c == "々" for c in letters)
    return mean_prob >= 0.75 and len(letters) >= (2 if kanji else 3)


def effect_choice(mine: str, theirs: str) -> str:
    """Which of two readings of one sound effect to keep. mine is the reader's, theirs the manga VLM's. On 137
    effects the two agreed on 61% and differed on the rest: the VLM was right on large, bold, stylised effects less
    often than the reader (it takes the art behind them for letters: ド34, ドスン) and more often on small or odd
    ones. So the reader stays unless it is plainly weak: nothing or one stray mark, Latin letters only where the VLM
    sees Japanese, or the same letters with one or two cut off at the end."""
    m, t = _MARKS.sub("", mine), _MARKS.sub("", theirs)
    if not t or looped(theirs) or gibberish(theirs):
        return "" if not t and len(m) <= 1 else mine              # the VLM sees no text and the reader a lone mark
    if not m:
        return theirs
    if m == t:
        return mine
    if len(m) <= 1 or (m.isascii() and not _JAPANESE.search(m) and _JAPANESE.search(t)):
        return theirs
    if t.startswith(m) and len(t) - len(m) <= 2:
        return theirs
    return mine


def referee(kept: str, mine: str, theirs: str, third: str) -> str:
    """Two readers differ on a sound effect: a third one decides when it saw what exactly one of them did. On 282
    effects of two graded sets this set 9 right and spoiled none. kept is what effect_choice made of the two.
    It drops Latin letters (スウェットA, Bam), so it has no say where one is read."""
    m, t, p = (re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s)) for s in (mine, theirs, third))
    if not p or (p == m) == (p == t) or re.search(r"[A-Za-z]", m + t):
        return kept
    return mine if p == m else theirs


def region_choice(mine: str, probs: list[float], theirs: str) -> str:
    """Pick between hayai (mine, with token probs) and manga VLM (theirs) inside a manual region.
    Keeps normal confident hayai dialogue untouched; accepts VLM only when hayai is empty/weak,
    cleanly truncated from the front of VLM, or uncertain on stylised/hard text."""
    m, t = _MARKS.sub("", mine), _MARKS.sub("", theirs)
    if not t or looped(theirs) or gibberish(theirs):
        return "" if not t and len(m) <= 1 else mine
    if not m:
        return theirs
    if m == t:
        return mine
    if len(m) <= 1 and len(t) >= 2:
        return theirs
    if m.isascii() and not _JAPANESE.search(m) and _JAPANESE.search(t):
        return theirs
    if t.startswith(m) and 0 < len(t) - len(m) <= max(4, len(m)):
        return theirs
    if probs and min(probs) < REGION_VLM_MIN_PROB and _JAPANESE.search(t):
        if len(m) < len(t) <= max(len(m) * 3, len(m) + 6):
            return theirs
        if len(t) == len(m) and (sum(probs) / len(probs)) < REGION_VLM_MEAN_PROB:
            return theirs
    return mine


def gibberish(text: str) -> bool:
    """A long run of Latin letters with hardly a space in it: what the reader invents when it cannot read small
    print (real English has gaps between its words)."""
    if len(text) < 30:
        return False
    latin = sum(c.isascii() and c.isalpha() for c in text)
    return latin >= 0.75 * len(text) and text.count(" ") < 0.08 * len(text)


def weak_effect(text: str, confidence: float) -> bool:
    """A drawing mistaken for a sound effect: the detector hardly believes in it and the reader sees one letter."""
    return confidence < LONE_EFFECT_CONF and sum(c.isalpha() for c in text) < 2


def agreed(first: str, others: list[str]) -> str:
    """The reading of a long sound effect, given two more looks at it. The reader miscounts a repeated letter
    ("ドドドン" for two ド), so a majority decides how often it repeats; other differences are not trusted."""
    for other in others:
        if others.count(other) == len(others) and re.sub(r"(.)\1+", r"\1", other) == re.sub(r"(.)\1+", r"\1", first):
            return other
    return first
