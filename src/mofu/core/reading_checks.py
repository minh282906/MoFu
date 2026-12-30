"""Judging what a model read: stuck in a loop, made up, or which of two readings to keep."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from difflib import SequenceMatcher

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


def latin_choice(mine: str, tight: str, wide: str) -> str:
    """A block the reader took for Latin letters without being sure (HOFTERZLUBERBANG!), after two looks by the manga
    VLM: what the two agree on, "" when the closer one sees no lettering, or else mine. Fancy lettering is what the
    reader is weakest at; it may even be Japanese."""
    if not tight:
        return ""
    a, b = ("".join(c for c in t.casefold() if c.isalnum()) for t in (tight, wide))
    if (not a or not b or len(a) > 3 * len(mine) or any(looped(t) or gibberish(t) for t in (tight, wide))
            or not (a in b or SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.7)):
        return mine
    letters = iter(b)
    return wide if a not in b and all(c in letters for c in a) else tight     # the closer look dropped letters inside


_WRITTEN = re.compile(r"[ぁ-ゖァ-ヺ一-鿿々A-Za-z0-9\u3099]")
_SMALL = dict(zip("あいうえおつやゆよわアイウエオツヤユヨワ", "ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮ"))

_LARGE = {small: large for large, small in _SMALL.items()}
_TO_LARGE = str.maketrans(_LARGE)


def swaps(mine: str, theirs: str) -> dict[int, str]:
    """{index in mine: their character} where two readings are letter for letter the same but for one or two."""
    at = [i for i, c in enumerate(mine) if _WRITTEN.match(c)]
    letters = _WRITTEN.findall(theirs)
    if len(at) != len(letters) or len(at) < 3:
        return {}
    other = {i: c for i, c in zip(at, letters) if mine[i] != c}
    return other if len(other) <= 2 and 2 * len(other) < len(at) else {}


def _recounted(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, where two other readers agree letter for letter on a text one to three letters longer or shorter: letters
    put in that it missed (りす, りすか), one of a pair it doubled (いいっぱい) or one too many in a cry (ははははは,
    いやいやいや), a Latin word spelt anew (Vtuleeri). Nothing else is taken out, for they skip letters too (するなん, すなん)."""
    at = [i for i, c in enumerate(mine) if _WRITTEN.match(c)]
    a = "".join(mine[i] for i in at)

    def letters(text: str) -> str:                 # they take エ for ェ: a small vowel mine has only large stays large
        return "".join(_LARGE[c] if c in "ぁぃぅぇぉァィゥェォ" and c not in a and _LARGE[c] in a else c for c in _WRITTEN.findall(text))

    b = letters(line)
    if a == b or min(len(a), len(b)) < 3 or abs(len(a) - len(b)) > 3:
        return mine
    changes = [c for c in SequenceMatcher(None, a, b, False).get_opcodes() if c[0] != "equal"]
    latin = all((a[i:j] + b[x:y]).isascii() for _, i, j, x, y in changes)
    if (len(changes) > 2 and not latin) or 2 * sum(max(j - i, y - x) for _, i, j, x, y in changes) >= len(a):
        return mine
    for kind, i, j, _, _ in changes:
        old = a[i:j]
        if kind == "delete" and not (latin and re.search("[A-Za-z]", a[max(0, i - 1):i] + a[j:j + 1])) and not (
                len(old) <= 3 and old in (a[max(0, i - len(old)):i], a[j:j + len(old)])):
            return mine
        if kind == "replace" and not latin:
            return mine
    if b != letters(second()):
        return mine
    out = list(mine) + [""]
    for _, i, j, x, y in changes:
        spot = at[i] if i < j else at[i - 1] + 1 if i else at[0]
        for n in range(spot, at[j - 1] + 1 if i < j else spot):
            out[n] = ""
        out[spot] = b[x:y] + out[spot]
    return "".join(out)


_PAIRS = dict(zip("「『(〈《【[“", "」』)〉》】]”"))
_BRACKET = re.compile("[" + re.escape("".join(_PAIRS) + "".join(_PAIRS.values())) + "]")


def balanced(text: str) -> bool:
    """Every bracket opened is closed by its own kind."""
    wait: list[str] = []
    for c in _BRACKET.findall(unicodedata.normalize("NFKC", text)):
        if c in _PAIRS:
            wait.append(_PAIRS[c])
        elif not wait or wait.pop() != c:
            return False
    return not wait


def _paired(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, where a bracket has no partner (〈砦”), with the brackets two other readers both see there (〈砦〉)."""
    at = [m.start() for m in _BRACKET.finditer(mine)]
    seen = _BRACKET.findall(unicodedata.normalize("NFKC", line))
    if balanced(mine) or len(seen) != len(at) or not balanced(line) or seen != _BRACKET.findall(unicodedata.normalize("NFKC", second())):
        return mine
    out = list(mine)
    for i, c in zip(at, seen):
        out[i] = c
    return "".join(out)


def _cry_start(mine: str, line: str, second: Callable[[], str]) -> str:
    """A cry of one letter (エエエエエ) whose first one two other readers see as another, the same (ぐエエエエ)."""
    cry = re.match(r"([ぁ-ゖァ-ヺ])\1{2,}(?!\w)", mine)
    if not cry or len(set(_WRITTEN.findall(mine))) > 1:
        return mine
    first = set(_WRITTEN.findall(line)) - {cry[1]}
    if len(first) != 1 or not re.fullmatch(f"{(start := first.pop())}{cry[1]}+", "".join(_WRITTEN.findall(second()))):
        return mine
    return start + mine[1:]


def vowels_kept_small(mine: str, voted: str, looks: Iterable[str]) -> str:
    """voted, with a small vowel of mine (なぁ) it made large put back, unless mine's own reader sees it large in one
    of its closer looks (めんどくせぇ, めんどくせえ): the other two see small vowels large."""
    if len(mine) != len(voted):
        return voted
    grown = [i for i, (a, b) in enumerate(zip(mine, voted)) if a != b and a in "ぁぃぅぇぉァィゥェォ" and _LARGE[a] == b]
    if not grown or any(voted[max(0, i - 1):i + 1] in look for look in looks for i in grown):
        return voted
    return "".join(mine[i] if i in grown else c for i, c in enumerate(voted))


def cry_vowels_small(text: str, looks: Iterable[Callable[[], str]], second: Callable[[], str]) -> str:
    """text, a cry of two to six kana (はあ...), with a vowel after its first letter made small (はぁ...) where all but one
    of the closer looks see it so and the other reader too, which is not asked about a letter said twice (うぅ)."""
    kana = [i for i, c in enumerate(text) if "ぁ" <= c <= "ヺ"]
    if not 2 <= len(kana) <= 6 or any(c.isalnum() and c != "ー" and i not in kana for i, c in enumerate(text)):
        return text
    large = {i for i in kana[1:] if text[i] in "あいうえおアイウエオ"}
    against = dict.fromkeys(large, 0)
    for look in looks if large else ():
        seen = [c for c in look() if "ぁ" <= c <= "ヺ"][:len(kana)]
        same = "".join(seen).translate(_TO_LARGE) == "".join(text[i] for i in kana).translate(_TO_LARGE)
        for i, c in zip(kana, seen if same else text[kana[0]] * len(kana)):
            if i in against:
                against[i] += c not in "ぁぃぅぇぉァィゥェォ"
        if min(against.values()) > 1:
            return text
    small = {i for i in against if against[i] < 2}
    if any(text[i - 1] != text[i] for i in small):
        seen = [c for c in second() if "ぁ" <= c <= "ヺ"]
        small = {i for i in small if text[i - 1] == text[i] or seen[kana.index(i):kana.index(i) + 1] == [_SMALL[text[i]]]}
    return "".join(_SMALL[c] if i in small else c for i, c in enumerate(text))


def same_but_code(mine: str, theirs: str) -> str:
    """theirs, where it is mine but for Latin letters, digits and dashes (喜べDIO!!, 喜べD-01!!); else mine."""
    def japanese(text: str) -> str:
        return re.sub("[^ぁ-ゖァ-ヺ一-鿿]", "", text)

    def code(text: str) -> str:
        return "".join(re.findall("[A-Za-z0-9-]", unicodedata.normalize("NFKC", text)))
    if japanese(mine) != japanese(theirs) or not re.search("[0-9]", code(theirs)) or code(mine) == code(theirs):
        return mine
    return theirs.replace("…", "...")


def letter_put_back(mine: str, theirs: str, looks: Iterable[Callable[[], str]]) -> str:
    """theirs, where it has one or two letters more inside mine (っちゃん, っちゃもん) and mine's own reader sees it so at
    one of its closer looks: a slanted line loses a letter by where it is cut. A long text may have lost more (the date
    before 12時-15時); then a look that has all but the ends of it will do."""
    def letters(text: str) -> str:
        return "".join(_WRITTEN.findall(unicodedata.normalize("NFKC", text)))
    a, b = letters(mine), letters(theirs)
    if len(a) < 5 or len(b) <= len(a) or a[0] != b[0] or a[-1] != b[-1]:
        return mine
    kinds = [k for k, *_ in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if k != "equal"]
    long = len(a) >= 10 and len(b) - len(a) >= 3 and "replace" not in kinds
    if not long and (kinds != ["insert"] or len(b) - len(a) > 2):
        return mine
    if not any(seen == b or long and len(seen) >= 0.9 * len(b) and seen in b for seen in map(letters, (look() for look in looks))):
        return mine
    return theirs.replace("…", "...")


def end_put_back(mine: str, theirs: str, looks: Iterable[Callable[[], str]]) -> str:
    """theirs, where it is mine with one kanji more at its end (江垣沼, the 沼 below a line of Latin) and mine's own reader sees
    it so each time it looks no further than the block."""
    if not (len(mine) >= 2 and theirs[:-1] == mine and "一" <= theirs[-1] <= "鿿" and theirs[-1] != mine[-1]):
        return mine
    return theirs if all(len(seen) == len(theirs) and seen[-1] == theirs[-1] for seen in (look() for look in looks)) else mine


PLUSES = re.compile(r"[+＋十\s]{2,}")


def no_sound(text: str) -> bool:
    """Whether an effect is nothing but small tsu (っつっ, ーっ): strokes of surprise. With dots or ! it can be a gasp (ッ!!)."""
    return bool(re.fullmatch("[ーっッつツ]{2,}", text) and re.search("[っッ]", text))


def same_letter(a: str, b: str) -> bool:
    """Whether two readings have a letter in common, whatever its size and kana."""
    a, b = ({chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in "".join(_WRITTEN.findall(t)).translate(_TO_LARGE)} - {"ー"}
            for t in (a, b))
    return bool(a & b)


def shared(a: str, b: str) -> float:
    a, b = "".join(_WRITTEN.findall(a)), "".join(_WRITTEN.findall(b))
    return sum(m.size for m in SequenceMatcher(None, a, b, False).get_matching_blocks()) / max(1, len(a), len(b))


def new_reading(seen: str, text: str) -> bool:
    """Whether seen is part of text read otherwise (コミコミで in フミコミでヨロシク): two letters or more that do not stand in
    it so, half of which do. A scream or Latin letters another reader makes something else of (はわん, あざとすぎ) are none."""
    a, b = ("".join(c for c in unicodedata.normalize("NFKC", t) if c.isalnum()).translate(_TO_LARGE) for t in (seen, text))
    held = sum(m.size for m in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return len(a) >= 2 and a not in b and 2 * held >= len(a)


def outvoted(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, with the letters (_changed, _cry_start) and brackets (_paired) two other readers agree on. Where it is far
    from both (コレや) and they are close to each other (っしゃ, コしゃ), it is the line reader's text."""
    if len(_WRITTEN.findall(line)) >= 3 and shared(mine, line) <= 0.35 and shared(mine, second()) <= 0.35 and shared(line, second()) >= 0.6:
        return line.replace("…", "...")
    return _paired(_cry_start(_changed(mine, line, second), line, second), line, second)


def second_thoughts(mine: str, looks: list[Callable[[], str]], others: Callable[[], list[str]], doubted: bool = False) -> str:
    """mine, with what two of its reader's three closer looks have in its place and another reader has too (テムメェ, テんメェ).
    A change of size alone (おぉ, おお) takes all three looks. So does leaving letters out (よいい for よ…): no reader may have
    them, and kanji are never left out. Where mine is doubted and all its looks end there or go on (すみません), another reader's text
    that goes on for 3 letters or more is taken whole."""
    def letters(text: str) -> str:
        return "".join(_WRITTEN.findall(unicodedata.normalize("NFKC", text)))

    def changes(b: str) -> set[tuple[int, int, str]]:
        return {(i, j, b[x:y]) for kind, i, j, x, y in SequenceMatcher(None, a, b, False).get_opcodes() if kind != "equal"}

    a, at = letters(mine), [i for i, c in enumerate(mine) if _WRITTEN.match(c)]
    if len(a) < 3 or len(at) != len(a):
        return mine
    seen = [letters(look()) for look in looks[:2]]
    if seen == [a, a] or doubted and all(b.startswith(a) for b in seen):
        texts = others() if doubted else []
        whole = next((t for t in texts if letters(t).startswith(a) and len(letters(t)) >= len(a) + 3), "")
        if seen == [a, a] and a in map(letters, texts):                 # 筋肉痛 to the other too: 月にT is the drawing below it
            whole = ""
        if whole or seen == [a, a]:
            return whole.replace("…", "...").replace("~", "〜") or mine
    seen += [letters(look()) for look in looks[2:]]
    votes = Counter(change for b in seen for change in changes(b))
    if not (votes := {c: n for c, n in votes.items() if n >= 2 and max(c[1] - c[0], len(c[2])) <= 3 and 2 * (c[1] - c[0]) <= len(a)
                                                       and (c[0] < c[1] or 2 * len(c[2]) <= len(a) + 1)}):
        return mine
    texts = others()
    theirs = [letters(t) for t in texts]
    out = list(mine) + [""]
    for (i, j, new), n in votes.items():
        old = a[i:j]
        if not new:
            if n < 3 or re.search("[一-鿿々]", old) or any(old in t for t in theirs):
                continue
            if j == len(a) and any(re.search("(…|[.]{3})$", t) for t in texts):
                new = "..."
        elif not any((i, j, new) in changes(t) for t in theirs) or (n < 3 and old.translate(_TO_LARGE) == new.translate(_TO_LARGE)):
            continue
        spot = at[i] if i < j else at[i - 1] + 1 if i else at[0]
        for k in range(spot, at[j - 1] + 1 if i < j else spot):
            out[k] = ""
        out[spot] = new + out[spot]
    return "".join(out)


def _changed(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, with a character changed where two other readers both see the same other one there (バン, パン, パン). The
    second of them is asked only when the first differs. Both tend to take a large kana for a small one: never つ, and
    a vowel only where a small one is written, after the same vowel (うぅ) or closing the word (おぇっ). Where all three
    see another kanji (観面, 覿面, 覧面) the line reader's is taken: it is the one that knows the rare ones."""
    first = swaps(mine, line)
    if (short := re.match(r"([ぁ-ゖ])([あいうえお])(?!\w)", mine)) and line.startswith(short[1] + _SMALL[short[2]]):
        first = {1: _SMALL[short[2]]}                  # はあ: too short for swaps, but はぁ is written so
        return mine[0] + first[1] + mine[2:] if second().startswith(short[1] + first[1]) else mine
    if not first:
        return _recounted(mine, line, second)
    other = second()
    seen, out = swaps(mine, other), list(mine)
    for i, c in first.items():
        if seen.get(i) != c and not (i in seen and all("一" <= k <= "鿿" for k in (mine[i], c, seen[i]))):
            continue
        if _SMALL.get(mine[i]) == c and (mine[i] in "つツ" or not (
                mine[i - 1:i] == mine[i] or not _WRITTEN.match(mine[i + 1:i + 2]) or mine[i + 1] in "っッ")):
            continue
        out[i] = c
        if i and mine[i - 1] in "/|" and mine[i - 1] not in line + other:      # a stroke of it read on its own (/II for ハエ)
            out[i - 1] = ""
    return "".join(out)


def agreed_kanji(voted: str, second: Callable[[], str], whole: Callable[[], str]) -> str:
    """voted, with a kanji only the line reader saw (咲) as the second reader has it (次), if the line reader sees that too
    in the block whole: a column cut close loses the outline of heavy lettering."""
    def odd(i: int) -> bool:
        return voted[i] != other[i] and all("一" <= c <= "鿿" for c in (voted[i], other[i]))

    other = second()
    if len(other) != len(voted) or not any(map(odd, range(len(voted)))):
        return voted
    again = whole()
    return "".join(other[i] if odd(i) and again[i] == other[i] else c for i, c in enumerate(voted)) if len(again) == len(voted) else voted


def seen_closer(mine: str, looks: Iterable[str], second: Callable[[], str], third: Callable[[], str] = str) -> str:
    """mine, or what the same reader makes of the block cut closer to the print, where another reader sees letter for
    letter the same as that (役宮さんともいっぱい for 役居さんともいいっぱい). A closer look that agrees with mine ends it.
    Where the ends differ (美花ちゃん, 花ちゃん cut off), only the letters both see in place of mine are changed, unless
    the third reader sees mine there more often than the other (ナニワ, ナミワ)."""
    def letters(text: str) -> str:
        return "".join(_WRITTEN.findall(unicodedata.normalize("NFKC", text)))

    def exchanged(theirs: str) -> list[set[tuple[int, str]]]:
        """For each run of letters seen as another one, (place in a, letter) of those that changed."""
        return [{(i + k, theirs[x + k]) for k in range(j - i) if a[i + k].translate(_TO_LARGE) != theirs[x + k].translate(_TO_LARGE)}
                for kind, i, j, x, y in SequenceMatcher(None, a, theirs, False).get_opcodes() if kind == "replace" and j - i == y - x]

    a = letters(mine)
    if len(a) < 3:
        return mine
    other, written = None, mine
    at = [i for i, c in enumerate(mine) if _WRITTEN.match(c)]
    for again in looks:
        b = letters(again)
        if b == a:
            return mine
        if other is None:
            seen = second()
            other = letters(seen)
            if a == other and not re.search("[.…‥・]", seen) and "..." not in again:
                return re.sub(r"(?<=\w)\.\.\.(?=\w)", "", mine)              # dots nobody else sees inside a line
        theirs = set().union(*exchanged(other))
        same = set().union(*exchanged(b)) & theirs
        whole = set().union(*(run for run in exchanged(b) if run <= theirs))
        if same and 2 * len(same) < len(a) and len(same) <= 2 and len(at) == len(a) and written == mine:
            line = letters(third())
            put = {}
            for i, c in same:
                before, after = a[max(0, i - 1):i], a[i + 1:i + 2]
                old, new = line.count(before + a[i] + after), line.count(before + c + after)
                if (i, c) not in whole:       # わけで for ゆたら is no vote for わ, but 七夢 and 七号 for 1話 with 第七 are three
                    sure = not old and any(len(s) == 2 and s in line for s in (before + c, c + after))
                else:
                    sure = old <= new
                if sure:
                    put[at[i]] = c
            written = "".join(put.get(i, c) for i, c in enumerate(mine))
        if b == other and SequenceMatcher(None, a, b, False).ratio() >= 0.6:
            if a.startswith(b) or len(b) >= len(a) + 2 and (b.startswith(a) or b.endswith(a)):
                return written                    # its end lay outside the cut, or a neighbour's text came into it
            lost = [(i, a[i:j]) for kind, i, j, _, _ in SequenceMatcher(None, a, b, False).get_opcodes() if kind == "delete"]
            if len(b) <= len(a) and any(not s.isascii() and not (len(s) == 1 and s in (a[i - 1:i], a[i + 1:i + 2])) for i, s in lost) or any(
                    m in mine and m not in unicodedata.normalize("NFKC", again) for m in "?!"):
                return written                    # a letter or mark at the edge cut off, or skipped by both (するなん, すなん)
            large = [c.translate(_TO_LARGE) for c in (a, b)]
            return mine if large[0] == large[1] else again                # only the size of a kana: neither is sure of it
    return written


_REPEATED_KANA = re.compile(r"([ぁ-ゖァ-ヺ])\1+")


def counted(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, with a cry drawn out (やれエエエエエ) as long as the two other readers both count it (やれェエエエ):
    the first reader puts in a letter or two too many. The size of the kana stays as it was read."""
    def runs(text: str) -> dict[str, list[tuple[int, int]]]:
        found: dict[str, list[tuple[int, int]]] = {}
        for m in _REPEATED_KANA.finditer(text.translate(_TO_LARGE)):
            found.setdefault(m[1], []).append(m.span())
        return found

    for letter, spans in runs(mine).items():
        if len(spans) != 1 or spans[0][1] - spans[0][0] < 3:
            continue
        others = [runs(t).get(letter, []) for t in (line, second())]
        if any(len(o) != 1 for o in others):
            continue
        (start, end), counts = spans[0], {b - a for (a, b), in others}
        if len(counts) == 1 and (count := counts.pop()) != end - start:
            mine = mine[:start] + (mine[start:end] + mine[end - 1] * count)[:count] + mine[end:]
            break                                                       # places after it have moved
    return mine


def made_level(mine: str, looks: list[tuple[str, str, str]]) -> str:
    """mine, with one of its lines as it reads once that line is cut alone and made level: letters that lean are taken for
    others (フミコミ for コミコミ). looks are the readings of the first reader and of two others at several slants. Where
    the first and another say the same new thing, more often than they say what mine has there, that is the text; which
    letters of mine the line holds follows from a look that still reads them the old way."""
    at = [i for i, c in enumerate(mine) if c.isalnum() and c != "ー"]
    plain = "".join(mine[i] for i in at)
    read = [["".join(c for c in unicodedata.normalize("NFC", t) if c.isalnum() and c != "ー") for t in look] for look in looks]
    both = Counter(first for first, *others in read if first in others)
    if not both:
        return mine
    new, times = both.most_common(1)[0]
    if len(new) < 2 or new in plain:
        return mine

    def bare(text: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFD", text) if c not in "\u3099\u309a").translate(_TO_LARGE)

    best = None
    for old in {t for look in read for t in look if len(t) >= 2 and plain.count(t) == 1}:
        a = b = 0
        while a < min(len(old), len(new)) and old[a] == new[a]:
            a += 1
        while b < min(len(old), len(new)) - a and old[-1 - b] == new[-1 - b]:
            b += 1
        odd = max(len(old), len(new)) - a - b
        if (len(old) - a - b and 0 <= len(new) - len(old) <= 1 and odd <= len(old) // 3 + 1 and both[old] < times
                and bare(old) != bare(new) and (best is None or (odd, -len(old)) < best[0])):
            start = plain.index(old)
            best = (odd, -len(old)), at[start + a], at[start + len(old) - b - 1] + 1, new[a:len(new) - b]
    return mine if best is None else mine[:best[1]] + best[3] + mine[best[2]:]


def sign_before(mine: str, looks: Iterable[str]) -> str:
    """The sign (⛋, ◇) that the line reader sees in front of the first letters of mine in most of its looks at them, ""
    when it does not."""
    looks = [t.strip() for t in looks]
    seen = Counter(t[0] for t in looks if len(t) > 2 and unicodedata.category(t[0]) in ("So", "Sm", "Sk")
                   and t[0] not in "♡♥♪♫~+=<>|" and mine.startswith(t[1:3]))
    return seen.most_common(1)[0][0] if seen.total() > len(looks) / 2 else ""


_OLD_NUMBER = re.compile(r"第([壱弐参肆伍])(?=[話章])")


def line_agreed(mine: str, line: str, second: Callable[[], str]) -> str:
    """mine, one long level line, with the letters inside it that two other readers both see otherwise, when those two
    read the whole line alike (第肆話 for 第一課話, ブラナハ for ブラナバ). What they lack at either end was cut off, and what
    they add may be a sign mine has (<, く): both stay as they are. An old numeral only the line reader knows (第弐話, seen as
    第1話 and 第式話) is taken when the two others do not agree on it."""
    def letters(text: str) -> tuple[str, list[int]]:
        text = unicodedata.normalize("NFC", text)
        at = [i for i, c in enumerate(text) if _WRITTEN.match(unicodedata.normalize("NFKC", c))]
        return "".join(unicodedata.normalize("NFKC", text[i])[0] for i in at), at

    def apart(text: str) -> set[int]:
        """Where a blank stands between two kanji: the place of the second among the letters."""
        return {len(letters(text[:m.start() + 1])[0]) for m in re.finditer(r"(?<=[一-鿿])[ \u3000]+(?=[一-鿿])", text)}

    (a, at), (b, _) = letters(mine), letters(line)
    if a == b and not apart(line) or len(b) < 4:
        return mine
    seen = second()
    other = letters(seen)[0]
    if b == other:
        for kind, i, j, x, y in reversed(SequenceMatcher(None, a, b, False).get_opcodes()):
            stutter = kind == "delete" and a[i:j] in (a[max(0, 2 * i - j):i], a[j:2 * j - i])      # 奇妙妙な
            slip = kind == "replace" and (j - i == y - x <= 2 or i and j < len(a) and max(j - i, y - x) <= 2)
            if slip or stutter and (j - i > 1 or i and j < len(a)):
                mine = mine[:at[i]] + b[x:y] + mine[at[j - 1] + 1:]
        again, at = letters(mine)
        for i in sorted(apart(line) & apart(seen), reverse=True) if again == b else ():             # 変わりゆく心 変わらぬ心
            if at[i] == at[i - 1] + 1:
                mine = mine[:at[i]] + " " + mine[at[i]:]
        return mine
    number, own, theirs = _OLD_NUMBER.search(b), re.search("第(.)(?=[話章])", a), re.search("第(.)(?=[話章])", other)
    if number and own and theirs and len({number[1], own[1], theirs[1]}) == 3 and number.start() == own.start():
        mine = mine[:at[own.start(1)]] + number[1] + mine[at[own.start(1)] + 1:]
    return mine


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
    It drops Latin letters (スウェットA, Bam), so it has no say where one is read, nor over a ッ at the end alone
    (ギャッ, ちっ): readers miss that small mark, or take it for ツ, more often than they make it up."""
    m, t, p = (re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s)) for s in (mine, theirs, third))
    if (not p or (p == m) == (p == t) or re.search(r"[A-Za-z]", m + t) or m.isdigit() != t.isdigit()      # ヨロ, 30
            or re.sub("[っッツ]$", "", m) == re.sub("[っッツ]$", "", t)):
        return kept
    return mine if p == m else theirs


def _shapes(text: str) -> str:
    """Its letters, whatever the voicing, size and script of a kana (き, ギ, キ)."""
    plain = "".join(c for c in unicodedata.normalize("NFD", unicodedata.normalize("NFKC", text)) if c.isalnum())
    large = "".join(_LARGE.get(c, c) for c in plain.upper())
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in large)


def alone(mine: str, others: str) -> bool:
    """No other reader sees a single letter of mine."""
    return bool(_shapes(mine)) and not set(_shapes(mine)) & set(_shapes(others))


def unshared_choice(mine: str, theirs: str, third: str) -> str:
    """What to make of a sound effect no other reader saw a letter of, after a closer look by the manga VLM (theirs).
    Of 1386 effects 39 were so, and not one was read right: take what the two others agree on (ふぁ for うな), "" where
    one of them sees no lettering at all (men running, read as RAPH), or else keep mine."""
    t, p = _shapes(theirs), _shapes(third)
    if not alone(mine, theirs + third):
        return mine
    if len(t) > 1 and t == p and _JAPANESE.search(theirs):
        return theirs
    return mine if t and p else ""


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


def reread_kanji(text: str, look: str) -> set[tuple[int, str]]:
    """{(place in text, kanji)}: kanji of another look that stand before the same two letters as another kanji of text."""
    return {(at, letter) for k, letter in enumerate(look[:-2]) if "一" <= letter <= "鿿"
            for at in range(len(text) - 2)
            if "一" <= text[at] <= "鿿" and text[at] != letter and text[at + 1:at + 3] == look[k + 1:k + 3]}
