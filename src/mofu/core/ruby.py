"""Printed furigana: find the small strips beside the columns of a text block, read each with the same
reader as the main text, and write it over the characters it stands beside, as ｜base《reading》.

A strip beside a vertical column belongs to the column on its left; its height says which characters. A
horizontal line, with its kana above, is the same thing turned a quarter to the right: it is looked for on the
turned page, and what is read is cut from the page as printed."""

from __future__ import annotations

import difflib
import gzip
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from difflib import SequenceMatcher
from functools import lru_cache, partial
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageFilter

KANJI = re.compile(r"[一-鿿㐀-䶿々]+")
KANA = re.compile(r"^[ぁ-ゟ゠-ヿー・]+$")
UNIT = re.compile(r"[.…・]{2,}|[!?！？]{2,}|.", re.S)   # pieces that each take about one character cell


HAIRLINE = 0.0016  # of the page width: a stroke thinner than this on average is a speed line, not lettering


FLAT_LINE = 2.5    # a box this many times wider than tall is one horizontal line


WIDE_COLUMN = 1.3   # a column this much wider than usual has something stuck to it


VOICED = dict(zip("かきくけこさしすせそたちつてとはひふへほ",
                  ["が", "ぎ", "ぐ", "げ", "ご", "ざ", "じ", "ず", "ぜ", "ぞ", "だ", "じぢ", "ずづ", "で", "ど", "ばぱ", "びぴ", "ぶぷ", "べぺ", "ぼぽ"]))
LATIN = re.compile(r"[A-Za-zＡ-Ｚａ-ｚ]+")
BASE = re.compile(r"[0-9０-９]*(?:[一-鿿㐀-䶿々][0-9０-９]*)+|[A-Za-zＡ-Ｚａ-ｚ]+")   # what furigana usually stands over
KATAKANA = re.compile(r"^[ァ-ヿー]+$")
MEASURE = re.compile("(?:キロ|センチ|ミリ|メートル|グラム|トン|リットル|パーセント|ワット|ボルト|ヘルツ|バイト|デシベル|マイル|インチ|フィート|ポンド)+")
KANA_NAME = re.compile(r"(?:^|[.…‥。、!?！？\s「『(（])([ぁ-ゖァ-ヺ]{1,3}[一-鿿]{1,2})$")      # せい子, a word by itself
KATA_WORD = re.compile(r"[ァ-ヿー]{2,}")
HAS_RUBY_BASE = re.compile(r"[一-鿿㐀-䶿々]|[ァ-ヿー]{2,}")
_BAD_TSU_NEXT = frozenset(
    "あいうえおなにぬねのまみむめもやゆよらりるれろわをんがぎぐげござじずぜぞだぢづでどばびぶべぼー"
    "ァィゥェォアイウエオナニヌネノマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボ"
)
SLICE = 6           # most listed pieces that make up one reading
WIDE = 8            # most characters one reading stands over
ALIKE = 0.5         # how alike a listed reading must be to what was seen at a place


def _runs(filled: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """[(start, end)] of the True stretches, joining those no further apart than gap."""
    found: list[list[int]] = []
    for i in np.flatnonzero(filled):
        if found and i - found[-1][1] <= gap:
            found[-1][1] = i + 1
        else:
            found.append([i, i + 1])
    return [(int(a), int(b)) for a, b in found]


def ink_rows(gray: np.ndarray) -> list[tuple[int, int]]:
    """The runs of rows with print in them, whatever stands out from the ground."""
    return _runs((np.abs(gray - np.median(gray)) > 70).sum(axis=1) >= 2, 0)


def _kana_sized(small: list[tuple]) -> list[tuple]:
    """Keep only strips large enough to be printed kana rather than halftone specks or punctuation."""
    return [(r, n) for r, n in small if min(r[2] - r[0], r[3] - r[1]) >= 8 and max(r[2] - r[0], r[3] - r[1]) >= 10]


def _half_strips(gray: np.ndarray, box: tuple, full_cols: list[tuple]) -> list[tuple]:
    """Fallback when strokes at one end of a tall single-column box join the column to its furigana across
    the whole height: look in each half separately, mapping kana-sized strips back to the full column."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    if len(full_cols) != 1 or y2 - y1 < 100 or x2 - x1 >= y2 - y1:
        return []
    mid = (y1 + y2) // 2
    found: list[tuple] = []
    fc = full_cols[0]
    for sub in ((x1, y1, x2, mid), (x1, mid, x2, y2)):
        sub_cols, sub_small = _strips(gray, sub, drop_lines=False)
        if len(sub_cols) != 1:
            continue
        for rect, n in _kana_sized(sub_small):
            sc = sub_cols[n]
            if min(sc[2], fc[2]) - max(sc[0], fc[0]) > 0:
                found.append((rect, 0))
    return found


def strips(gray: np.ndarray, box: tuple, allow_half: bool = True) -> tuple[list[tuple], list[tuple]]:
    """(columns right to left, [(rect of small text, number of its column)]) of a block of vertical text."""
    found = _strips(gray, box, drop_lines=False)
    if not found[1]:
        # Speed lines behind the lettering can join a column to the kana beside it: look again without them.
        # Only then, so that a block whose furigana is found is never changed by this.
        columns, small = _strips(gray, box, drop_lines=True)
        # on such a busy ground a lone mark passes for one kana: ask for room for two
        small = [(r, n) for r, n in small if r[3] - r[1] >= 1.4 * (r[2] - r[0])]
        if small:
            return columns, small
        if allow_half and len(found[0]) == 1:
            half = _half_strips(gray, box, found[0])
            if half:
                return found[0], half
    return found


def _raw_single_strips(raw_seen: np.ndarray, target_box: tuple) -> tuple[list[tuple], list[tuple]]:
    """Fallback at < 140 when a bright threshold turned halftone into ink: single vertical column only."""
    x1, y1, x2, y2 = (int(v) for v in target_box[:4])
    if x2 - x1 >= y2 - y1:
        return [], []
    raw_cols, raw_small = strips(raw_seen, target_box, allow_half=True)
    raw_small = _kana_sized(raw_small)
    if len(raw_cols) == 1 and raw_small and raw_cols[0][2] - raw_cols[0][0] < raw_cols[0][3] - raw_cols[0][1]:
        return raw_cols, raw_small
    return [], []


def _strips(gray: np.ndarray, box: tuple, drop_lines: bool) -> tuple[list[tuple], list[tuple]]:
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    if x2 - x1 > FLAT_LINE * (y2 - y1) or gray[y1:y2, x1:x2].size == 0:
        return [], []                                            # a horizontal line

    def inked(extra: int):
        left, top = max(0, x1 - 2), max(0, y1 - 2)
        ink = (gray[top:min(gray.shape[0], y2 + 2), left:min(gray.shape[1], x2 + extra)] < 140).astype(np.uint8)
        if (gray[y1:y2, x1:x2] < 128).mean() > 0.55:
            ink = 1 - ink
        count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        if drop_lines:
            thin = stats[:, 4] < HAIRLINE * gray.shape[1] * stats[:, 2:4].max(axis=1)
            thin[0] = False
            ink[thin[labels]] = 0
            count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
        return ink, count, labels, stats, left, top

    # size of one character of the main text: the larger shapes inside the box
    _, count, _, stats, _, _ = inked(2)
    sides = [max(w, h) for _, _, w, h, area in stats[1:count]
             if area >= 12 and w < 0.9 * (x2 - x1) + 2 and h < 0.5 * (y2 - y1) + 12]
    if not sides:
        return [], []
    char = float(np.percentile(sides, 80))
    ink, count, labels, stats, left, top = inked(int(0.8 * char))
    height, width = ink.shape
    for k in range(1, count):
        x, y, w, h, area = stats[k]
        border = x == 0 or y == 0 or x + w == width or y + h == height
        if area < 4 or w > 1.7 * char or h > 2.5 * char or (border and max(w, h) > 0.7 * char):
            ink[labels == k] = 0                                 # specks, balloon lines, frames
    across = _runs(ink.any(axis=0), 0)
    columns = [r for r in across if r[1] - r[0] > 0.66 * char]
    small = []
    for a, b in across:
        if not 0.2 * char <= b - a <= 0.66 * char:
            continue
        bases = [c for c in columns if c[0] < a and -0.15 * char <= a - c[1] <= 0.45 * char]
        if not bases:
            continue
        base = max(bases, key=lambda c: c[1])
        strip = ink[:, a:b]
        for c, d in _runs(strip.any(axis=1), int(0.9 * (b - a))):
            n, _, parts, _ = cv2.connectedComponentsWithStats(strip[c:d], 8)
            biggest = max((max(w, h) for _, _, w, h, _ in parts[1:n]), default=0)
            if d - c >= 0.7 * (b - a) and biggest >= 0.45 * (b - a):   # not dots or a lone mark
                small.append(((left + a, top + c, left + b, top + d), base))
    order = sorted(columns, key=lambda r: -r[0])
    boxes = []
    for a, b in order:
        rows = np.flatnonzero(ink[:, a:b].any(axis=1))
        boxes.append((left + a, top + int(rows[0]), left + b, top + int(rows[-1]) + 1))
    return boxes, [(rect, order.index(base)) for rect, base in small]


def _stuck(gray: np.ndarray, column: tuple, usual: float) -> tuple[tuple, list[tuple]] | None:
    """(the column without its side, the strips cut off it) for a column much wider than usual, cut where the
    ink is thinnest; None otherwise."""
    x1, y1, x2, y2 = column
    lo, hi = int(x1 + 0.75 * usual), int(x2 - 0.2 * usual)
    if x2 - x1 < WIDE_COLUMN * usual or hi <= lo:
        return None
    ink = gray[y1:y2, x1:x2] < 140
    cut = lo + int(np.argmin(ink.sum(axis=0)[lo - x1:hi - x1]))
    side = ink[:, cut - x1 + 1:cut - x1 + 1 + max(1, int(0.66 * usual))]     # kana are no wider than this
    found = [(cut + 1, y1 + a, cut + 1 + side.shape[1], y1 + b) for a, b in _runs(side.any(axis=1), int(0.9 * side.shape[1]))
             if b - a >= 0.7 * side.shape[1]]
    return ((x1, y1, cut, y2), found) if found else None


def units(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in UNIT.finditer(text)]


def place(text: str, columns: list[tuple], lengths: list[int], rect: tuple, number: int) -> tuple[int, int]:
    """The span of text beside the strip: lengths says how many character cells each column holds. A run of
    kanji at that height takes the reading whole."""
    cells = units(text)
    scale = len(cells) / sum(lengths)
    column = columns[number]
    pitch = max(1.0, (column[3] - column[1]) / lengths[number])

    def index(y: float) -> float:
        inside = min(lengths[number], max(0.0, (y - column[1]) / pitch))
        return (sum(lengths[:number]) + inside) * scale

    start, end = index(rect[1]), index(rect[3])
    words = []                                                   # (first cell, cell after, span in text)
    for pattern in (KANJI, KATA_WORD):
        for match in pattern.finditer(text):
            held = [k for k, (a, _) in enumerate(cells) if match.start() <= a < match.end()]
            if held:
                words.append((held[0], held[-1] + 1, match.span()))
    best = max(words, default=None,
               key=lambda w: (min(end, w[1]) - max(start, w[0]), -abs(start + end - w[0] - w[1])))
    if best and min(end, best[1]) - max(start, best[0]) > -0.8:
        return best[2]
    first = min(len(cells) - 1, max(0, round(start)))
    last = min(len(cells), max(first + 1, round(end)))
    return cells[first][0], cells[last - 1][1]


def mark(text: str, found: list[tuple[tuple[int, int], int, str]]) -> str:
    """Write the readings into text. found is [(span, height of the strip, reading)]; several strips over one
    span are joined top first, and a span overlapping one already written is left out."""
    joined: dict[tuple[int, int], str] = {}
    for span, _, reading in sorted(found, key=lambda f: f[1]):
        if reading == "っ" and span not in joined:
            continue                             # nothing begins with a small tsu: a speck above the word
        joined[span] = joined.get(span, "") + reading
    # stray marks: no reading starts with a long-vowel bar, and a katakana on its own is a stroke of the
    # drawing. Judged whole, since one reading often comes in several strips ("リ" and "リ").
    joined = {span: r for span, r in joined.items() if r[0] != "ー" and not (len(r) == 1 and "゠" <= r <= "ヿ")}
    for span, reading in list(joined.items()):
        base = text[span[0]:span[1]]
        # drawing read as kana: the same one over and over, or on plain kana a lone one or katakana. Such marks
        # are left out; a reading is never rewritten here.
        junk = re.search(r"(.)\1\1", reading)
        if junk or not KANJI.search(base) and not LATIN.fullmatch(base) and (len(reading) == 1 or any("゠" <= c <= "ヿ" for c in reading)):
            del joined[span]
    limit = len(text)
    for (a, b), reading in sorted(joined.items(), reverse=True):
        if b <= limit:
            text = f"{text[:a]}｜{text[a:b]}《{reading}》{text[b:]}"
            limit = a
    return text


def _enlarged(page: Image.Image, rect: tuple, flat: bool = False, size: int = 96, sharp: bool = False) -> Image.Image:
    pad = max(3, (rect[3] - rect[1] if flat else rect[2] - rect[0]) // 5)
    around = (pad, 1) if flat else (1, pad)
    crop = page.crop((rect[0] - around[0], rect[1] - around[1], rect[2] + around[0], rect[3] + around[1]))
    scale = max(1.0, size / max(1, crop.height if flat else crop.width))
    crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
    if sharp:
        crop = crop.filter(ImageFilter.UnsharpMask(radius=3, percent=200))
    canvas = Image.new("RGB", (crop.width + 32, crop.height + 32), "white")
    canvas.paste(crop, (16, 16))
    return canvas


def _share(part: str, text: str) -> tuple[int, float]:
    """(how many characters of part stand, in order, in text; their share of part)."""
    held = sum(size for _, _, size in difflib.SequenceMatcher(None, part, text, autojunk=False).get_matching_blocks())
    return held, held / max(1, len(part))


def clean(reading: str, base: str = "") -> str:
    """The kana of what the reader made of a strip, or "" when it is no reading. Specks around the kana come out
    as punctuation, which is dropped; letters or kanji mean it was something else."""
    reading = unicodedata.normalize("NFC", reading).replace("\u3099", "").replace("\u309a", "")
    reading = "".join(c for c in reading if c not in "・…‥" and (c == "ー" or not unicodedata.category(c).startswith(("P", "S", "Z"))))
    return reading if reading and KANA.match(reading) else ""


def _read_all(read: Callable, images: list[Any]) -> list[str]:
    """Read several independent crops in order, in parallel when read offers a .many helper."""
    if len(images) <= 1:
        return [read(img) for img in images]
    many = getattr(read, "many", None)
    return many(images) if many is not None else [read(img) for img in images]


def _regroup(columns: list, small: list, text: str, read_column: Callable) -> tuple[list, list, list]:
    """Put right what the shapes alone got wrong, going by what is written there. Returns (columns right to left,
    their text, [(strip, number of its column)])."""
    widest = max((c[2] - c[0] for c in columns), default=0)
    read_many_cols = getattr(read_column, "many", None)
    col_texts = read_many_cols(columns) if read_many_cols is not None and len(columns) > 1 else [read_column(c) for c in columns]
    mains = list(zip(columns, col_texts))
    strips_ = [r for r, _ in small]
    for rect in list(strips_):                          # as wide as a column: a column, or a piece of drawing
        if widest and rect[2] - rect[0] >= 0.8 * widest:
            strips_.remove(rect)
            part = read_column(rect)
            held, share = _share(part, text)
            if held >= 2 and share >= 0.6:
                mains.append((rect, part))
    mains.sort(key=lambda m: -m[0][0])
    # a whole column of kana that is nowhere in the block's text is the furigana of the column left of it
    for k in range(len(mains) - 2, -1, -1):
        rect, part = mains[k]
        if len(clean(part)) >= 2 and _share(clean(part), text)[1] < 0.6:      # one lone kana is drawing
            strips_.append(rect)
            del mains[k]
    # a column wider than the narrowest may carry kana stuck to its side: cut if the rest still reads as text
    if len(mains) > 1:
        widths = sorted(c[2] - c[0] for c, _ in mains)
        usual = widths[1] if len(widths) >= 4 else widths[0]
        for k, (rect, part) in enumerate(mains):
            if any(rect[2] - 2 <= s[0] <= rect[2] + 0.45 * (rect[2] - rect[0])
                   and s[1] < rect[3] and rect[1] < s[3] for s in strips_):
                continue
            cut = _stuck(read_column.gray, rect, usual)
            if cut:
                left = read_column(cut[0])
                held, share = _share(left, text)
                if share >= 0.8 and held >= _share(part, text)[0]:
                    mains[k] = (cut[0], left)
                    strips_ += cut[1]
    placed = []
    for rect in strips_:
        beside = [(c[2], k) for k, (c, _) in enumerate(mains) if c[0] < rect[0]]
        if beside:
            placed.append((rect, max(beside)[1]))
    return [c for c, _ in mains], [t for _, t in mains], placed


def _bad_small_tsu(reading: str) -> bool:
    """Phonotactically impossible small tsu: word-final っ/ッ (on 2+ kana readings) or before a vowel/sonorant/voiced kana."""
    return len(reading) >= 2 and (
        reading[-1] in "っッ"
        or any(reading[i] in "っッ" and reading[i + 1] in _BAD_TSU_NEXT for i in range(len(reading) - 1))
    )


def _fix_small_tsu(base: str, reading: str, after: str = "") -> str:
    """Canonicalize an impossible っ/ッ to つ/ツ only when the dictionary confirms the resulting reading for base.
    after: the letter that follows in the text. At the end of a reading a っ is sound before して or する (決《けっ》して)."""
    if not KANJI.fullmatch(base) or not _bad_small_tsu(reading):
        return reading
    if ("ぁ" <= after <= "ゖ" and after not in _BAD_TSU_NEXT and not _bad_small_tsu(reading + after)
            and _loose(reading) not in _ways(base)):
        return reading
    chars = list(reading)
    for i, ch in enumerate(chars):
        if ch in "っッ" and (i == len(chars) - 1 or chars[i + 1] in _BAD_TSU_NEXT):
            chars[i] = "つ" if ch == "っ" else "ツ"
    fixed = "".join(chars)
    return fixed if _can_read(base, _loose(fixed)) else reading


def _doubtful(reading: str) -> bool:
    """What the reader often gets wrong on tiny kana: ゜ for ゛ at the start, bad っ, or a lone っ or katakana."""
    return bool(reading) and (
        reading[0] in "ぱぴぷぺぽ"
        or _bad_small_tsu(reading)
        or len(reading) == 1 and (reading == "っ" or "゠" <= reading <= "ヿ")
    )


def _second_looks(page: Image.Image, rect: tuple, flat: bool, first: str, read: Callable) -> str:
    """Such a reading is taken four more ways and the majority stands (the first on a tie), so nothing changes
    unless the reader itself mostly sees something else: a printed ぴ stays ぴ."""
    views = [_enlarged(page, rect, flat, size, sharp)
             for size, sharp in ((64, False), (160, False), (96, True), (160, True))]
    looks = [first] + [clean(r) for r in _read_all(read, views)]
    return max(looks, key=looks.count)


NUMBERED = {"ひとり", "ふたり", "はたち", "はつか", "ついたち", "ふつか"}   # readings that take the number in
MARKED = re.compile(r"｜([^｜《》]+)《([^《》]*)》")
LISTED = re.compile(r"^[ぁ-ヿー]+$")
LISTED_KANJI = re.compile(r"^[ぁ-ヿー一-鿿㐀-䶿々]+$")


def _listed_words(listed: list[str], text: str, line_nums: bool = False) -> list:
    """Valid ruby tokens from OCR2 output: kana always, plus short kanji glosses not copied from text."""
    out = []
    for ln, line in enumerate(listed):
        for w in line.split():
            w = w.strip(".,。、・!?！？「」『』()（）")
            if not w:
                continue
            if LATIN.search(text) and (m := re.fullmatch("([ぁ-ゖ]{2,})([ァ-ヺー]{3,})", w)):        # over 先生公式X
                out += [(p, ln) if line_nums else p for p in m.groups()]
            elif LISTED.match(w) or (LISTED_KANJI.match(w) and len(w) <= 6 and w not in text and KANJI.search(w)):
                out.append((w, ln) if line_nums else w)
    return out


def _marks_in(marked: str) -> list[tuple[tuple[int, int], str]]:
    """[((start, end) in the plain text, reading)] of the marks written in marked."""
    out, removed = [], 0
    for m in MARKED.finditer(marked):
        start = m.start() - removed
        out.append(((start, start + len(m.group(1))), m.group(2)))
        removed += len(m.group(0)) - len(m.group(1))
    return out


def _kana_only(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in text if "ぁ" <= c <= "ヶ" or c == "ー")


def _bare_kana(text: str) -> str:
    """text without what a cut edge takes from small print: size, voicing marks and long dashes."""
    large = unicodedata.normalize("NFD", text.translate(str.maketrans("ぁぃぅぇぉっゃゅょゎ", "あいうえおつやゆよわ")))
    return "".join(c for c in large if c not in "\u3099\u309aー")


def marks_in(marked: str) -> list[tuple[tuple[int, int], str]]:
    return _marks_in(marked)


def with_marks(plain: str, marks: Iterable[tuple[tuple[int, int], str]]) -> str:
    """plain with each reading written over its stretch of letters."""
    for (a, b), reading in sorted(marks, reverse=True):
        plain = f"{plain[:a]}｜{plain[a:b]}《{reading}》{plain[b:]}"
    return plain


def kana_of(text: str) -> str:
    """text where it is nothing but kana, or ""."""
    text = re.sub(r"\s", "", text)
    return text if re.fullmatch("[ぁ-ゖァ-ヺー]+", text) else ""


def same_kana(a: str, b: str) -> bool:
    """Whether two readings are the same but for the size of their kana."""
    return _loose(a) == _loose(b)


def can_read(word: str, reading: str) -> bool:
    return _can_read(word, _loose(reading))


def runs_in(marked: str, start: int, end: int) -> list[tuple[int, int, str]]:
    """[(start, end, reading)] of the words with furigana in that stretch of the plain text, touching ones as one."""
    runs: list[tuple[int, int, str]] = []
    for (a, b), reading in _marks_in(marked):
        if start <= a and b <= end:
            if runs and runs[-1][1] == a:
                runs[-1] = (runs[-1][0], b, runs[-1][2] + reading)
            else:
                runs.append((a, b, reading))
    return runs


def alone_says(marked: str, run: tuple[int, int, str], looks: Sequence[Callable[[], str]]) -> str:
    """marked, with a letter lost or misread in the furigana of one run (七月《なつき》, 李《い》美人《びじん》) put right,
    where two of three readers shown nothing but that furigana see the same (ななつき, りびじん) and the word can be read so.
    looks: the three readers in turn, then the first two again at another size, asked only while no two agree."""
    start, end, reading = run
    seen: dict[str, set[int]] = {}                                      # what was seen, and by which readers
    new = ""
    for n, look in enumerate(looks):
        text = _kana_only(look())
        if text == _kana_only(reading):
            return marked
        seen.setdefault(text, set()).add(n % 3)
        if n >= 2 and (new := max(seen, key=lambda t: len(seen[t]))) and len(seen[new]) >= 2:
            break
    old = _bare_kana(_kana_only(reading))
    plain = MARKED.sub(r"\1", marked)
    if (len(seen.get(new, ())) < 2 or _bare_kana(new) == old or len(_bare_kana(new)) < len(old) or not _can_read(plain[start:end], new)
            or difflib.SequenceMatcher(None, new, _kana_only(reading), False).ratio() < 0.5):
        return marked
    marks = _marks_in(marked)
    inside = [i for i, ((a, b), _) in enumerate(marks) if start <= a and b <= end]
    for i in inside:                                                    # one word of the run takes the whole change
        before, after = "".join(marks[k][1] for k in inside if k < i), "".join(marks[k][1] for k in inside if k > i)
        mine = new[len(before):len(new) - len(after)]
        (a, b), _ = marks[i]
        if mine and before + mine + after == new and _can_read(plain[a:b], mine):
            marks[i] = ((a, b), mine)
            for (a, b), said in reversed(marks):
                plain = f"{plain[:a]}｜{plain[a:b]}《{said}》{plain[b:]}"
            return plain
    return marked


def rarer_kanji(marked: str, doubted: set[int], looks: Sequence[Callable[[], str]]) -> str:
    """marked, with a doubted kanji (its place in the plain text) as the second reader sees it at every margin, where the
    furigana printed beside it fits that one too: the first reader knows no 宥 and writes 有太《ゆうた》."""
    plain = MARKED.sub(r"\1", marked)
    for (start, end), reading in _marks_in(marked):
        for place in sorted(doubted & set(range(start, end))):
            new = ""
            for look in looks:
                seen = re.sub(r"\s", "", look())
                there = next((seen[c + place - a] for _, a, b, c, d in SequenceMatcher(None, plain, seen, False).get_opcodes()
                              if a <= place < b and b - a == d - c), "")
                if not KANJI.fullmatch(there) or there == plain[place] or new not in ("", there):
                    new = ""
                    break
                new = there
            word = plain[start:place] + new + plain[place + 1:end]
            if new and _can_read(word, reading):
                marked = marked.replace(f"｜{plain[start:end]}《{reading}》", f"｜{word}《{reading}》")
                plain = plain[:start] + word + plain[end:]
    return marked


def _atoms(text: str, marked: list) -> list[tuple[int, int, int]]:
    """[(start, end, run)]: each kanji, each Latin word, katakana words, and any other stretch with small print."""
    atoms = []
    run = 0
    for m in BASE.finditer(text):
        if LATIN.fullmatch(m.group()):
            atoms.append((m.start(), m.end(), run))
        else:
            atoms.extend((i, i + 1, run) for i in range(m.start(), m.end()))
        run += 1
    for m in KATA_WORD.finditer(text):
        if not any(x < m.end() and m.start() < y for x, y, _ in atoms):
            atoms.append((m.start(), m.end(), run))
            run += 1
    for n, ((a, b), _) in enumerate(marked):                    # furigana printed over kana
        if not any(x < b and a < y for x, y, _ in atoms):
            atoms.append((a, b, -1 - n))
    return sorted(atoms)


def attach(text: str, listed: list[str], located: Callable[[], str],
           again: Callable[[], list[str]] | None = None,
           places: Callable[[], list[tuple[int, int]]] | None = None) -> str:
    """_laid, with no word cut between two marks."""
    marked = whole_places(mend_seams(part_pronouns(ones_not_dashes(_laid(text, listed, located, again, places)))))
    return counter_apart(quoted_whole(over_small_ke(known_whole(marked), listed)))


def known_whole(marked: str) -> str:
    """marked, with the reading of a whole known word (能力《ちから》) not left on its last kanji, which can sound so alone."""
    for word, ways in KNOWN_COMPOUNDS.items():
        for reading in ways:
            for at in range(1, len(word)):
                marked = marked.replace(f"{word[:at]}｜{word[at:]}《{reading}》", f"｜{word}《{reading}》")
    return marked


def _laid(text: str, listed: list[str], located: Callable[[], str],
          again: Callable[[], list[str]] | None = None,
          places: Callable[[], list[tuple[int, int]]] | None = None) -> str:
    """Put the readings the furigana model listed over the words of text.

    The readings come in reading order with no positions. All the ways of laying them over the text, in that
    order and without overlap, are weighed at once, and the best one taken. A reading counts over characters
    when the dictionary can read them so, when small print stands there (places), which is all that can place an author's own
    reading, or when the first method (located: text with what it saw in each strip) saw something like it there. Characters may stay bare and a listed piece may be left out."""
    pairs = _listed_words(listed, text, line_nums=True)
    runs = [m.span() for m in KANJI.finditer(text)]
    pairs = [(part, ln) for w, ln in pairs for part in _over_two_words(w, [text[a:b] for a, b in runs])]
    words = [w for w, _ in pairs]
    line_of = [ln for _, ln in pairs]
    located = lru_cache(maxsize=1)(located)          # looking at the page costs readings of its own
    again = lru_cache(maxsize=1)(again) if again else None
    places = lru_cache(maxsize=1)(places) if places else None
    # When the dictionary alone accounts for every listed piece, the page need not be looked at again.
    marked, spots, atoms = [], set(), _atoms(text, [])

    def like(a, b):
        return difflib.SequenceMatcher(None, _loose(a), _loose(b), autojunk=False).ratio()

    def worth(i, j, a, b):
        """What it is worth to read words[i:j] over atoms[a..b], or None when nothing speaks for it."""
        span = atoms[a][0], atoms[b][1]
        base, reading = text[span[0]:span[1]], "".join(words[i:j])
        sound = _loose(reading)
        n = len(sound)
        if LATIN.fullmatch(base):                           # after a figure (20000G, 5m) it is a unit, read as one or not at all
            unit = text[:span[0]][-1:].isdigit()
            return 1 + 0.8 * n if (MEASURE.fullmatch(reading) if unit else KATAKANA.match(reading)) else None
        if KATA_WORD.fullmatch(base):
            if reading in text or sound in _loose(text) or sound == _loose(base) or n < 2 or n > 4 * len(base) + 2:
                return None
            if KATAKANA.match(reading) and not any(
                x < span[1] and span[0] < y and like(sound, seen) >= ALIKE for (x, y), seen in marked
            ):
                return None
            best = 0.6 * n + 1 if span in spots else None
            for (x, y), seen in marked:
                if x < span[1] and span[0] < y:
                    alike = like(sound, seen)
                    if alike >= ALIKE:
                        best = max(best or 0, alike * n + (1 if (x, y) == span else 0))
            return best
        if atoms[a][2] < 0:
            seen = marked[-1 - atoms[a][2]][1]
            return like(sound, seen) * n if like(sound, seen) >= ALIKE else None
        if KANJI.search(reading):
            if (j - i > 1 and not all(KANJI.search(w) for w in words[i:j])) or len(reading) > 6 or reading in text:
                return None
            # Kanji-as-furigana (e.g. 事件現場) is only accepted when backed by measured small print or strip match
            best = 0.8 * len(reading) + 1.5 if span in spots else None
            for (x, y), seen in marked:
                if x < span[1] and span[0] < y:
                    alike = like(sound, seen)
                    if alike >= ALIKE:
                        best = max(best or 0, alike * len(reading))
            return best
        if n > 4 * len(base) + 2:
            return None
        # Katakana over kanji is nearly always the author's own gloss (超能力《チカラ》): that the dictionary can
        # read one of the kanji so says little, and where the small print stands says most.
        gloss = KATAKANA.match(reading) is not None
        known = _can_read(base, sound)
        if known and not gloss:
            return 3 + n + (1 if span in spots else 0)
        best = 1 + 0.3 * n if known else None
        # the strip over just these kanji reads the same but for voicing, in a way the dictionary knows (でき, てき)
        if any((x, y) == span and _bare(seen) == _bare(sound) and _can_read(base, _loose(seen)) for (x, y), seen in marked):
            return 3 + n
        for (x, y), seen in marked:
            if x < span[1] and span[0] < y:
                alike = like(sound, seen)
                if alike >= ALIKE:
                    # breaks an exact tie for a word starting where the strip does: 日本, not 本 or 日 alone
                    best = max(best or 0, alike * n + (1 if (x, y) == span else 0.001 * (b - a) if span[0] == x else 0))
                elif (x, y) == span and len(words) >= len(marked):
                    best = max(best or 0, 0.3 * n + 0.4)          # the strip was misread
                elif n > 1 and len(seen) > n and (span[1] == y or span[0] == x):
                    # one of several readings in a strip: held against its own end of the strip, not all of it
                    alike = like(sound, seen[-n:] if span[1] == y else seen[:n])
                    if alike >= ALIKE:
                        best = max(best or 0, alike * n)
        if span in spots:
            best = max(best or 0, (0.6 * n + 2 if gloss else 0.6 * n + 1) + (1 if known else 0))
        if not spots and j - i == 1 and len(words) == len(runs) and runs[i] == span and reading not in text and sound not in _loose(text):
            best = max(best or 0, 0.3 * n + 0.5)                  # as many readings as words, taken in turn
        return best

    def search() -> tuple[list, int]:
        # Where a reading may start: its first kana belongs to the kanji, or the page shows small print there,
        # or it is a Latin word or kana the strips read. Everywhere else the dictionary cannot say yes.
        evidence = {a for a, (x, y, run) in enumerate(atoms)
                    if run < 0 or LATIN.fullmatch(text[x:y]) or any(p < y and x < q for p, q in spots)
                    or any(p < y and x < q for (p, q), _ in marked)
                    or (len(words) == len(runs) and any(x == p for p, _ in runs))}
        compound_starts = {
            a_idx
            for comp in KNOWN_COMPOUNDS
            if comp in text
            for a_idx, (ax, _, _) in enumerate(atoms)
            if text.startswith(comp, ax)
        }
        said = {_loose("".join(words[i:j])) for i in range(len(words)) for j in range(i + 1, min(len(words), i + SLICE) + 1)}
        compound_starts |= {a for a, (x, _, run) in enumerate(atoms) if run >= 0 for y in range(x + 2, min(len(text), x + WIDE) + 1)
                            if KANJI.fullmatch(text[x:y]) and not said.isdisjoint(_ways(text[x:y]))}
        starts = [_loose(w)[:1] for w in words]
        # best[i][a]: the most that words[i:] over atoms[a:] can be worth, and the step taken
        best = [[(0.0, None)] * (len(atoms) + 1) for _ in range(len(words) + 1)]
        for i in range(len(words), -1, -1):
            for a in range(len(atoms), -1, -1):
                value, step = 0.0, None
                if i < len(words) and best[i + 1][a][0] > value:
                    value, step = best[i + 1][a][0], ("word",)
                if a < len(atoms) and best[i][a + 1][0] > value:
                    value, step = best[i][a + 1][0], ("atom",)
                # On an exact tie, do not skip a word on the current OCR2 line to steal a word from a later line.
                cross_line_skip = (step == ("word",) and i + 1 < len(line_of) and line_of[i] != line_of[i + 1])
                may_start = a < len(atoms) and (a in evidence or a in compound_starts or starts[i:i + 1] and
                                                starts[i] in _first_kana(text[atoms[a][0]]))
                for j in range(i + 1, min(len(words), i + SLICE) + 1) if may_start else ():
                    for b in range(a, min(len(atoms), a + WIDE)):
                        if atoms[b][2] != atoms[a][2]:
                            break
                        got = worth(i, j, a, b)
                        if got is None:
                            continue
                        total = got + best[j][b + 1][0]
                        if total > value or (cross_line_skip and total == value and j == i + 1):
                            value, step, cross_line_skip = total, ("take", j, b), False
                best[i][a] = value, step

        chosen, i, a, used = [], 0, 0, 0
        while best[i][a][1]:
            step = best[i][a][1]
            if step[0] == "word":
                i += 1
            elif step[0] == "atom":
                a += 1
            else:
                _, j, b = step
                chosen.append([atoms[a][0], atoms[b][1], "".join(words[i:j])])
                used, i, a = used + j - i, j, b + 1
        return chosen, used

    spread: set = set()                                       # words so covered: the print is the evidence

    def whole_words(chosen: list) -> list:
        """Kana listed one by one, a kanji each (か ぜ over 風邪), must not end up over one kanji only because it
        can sound like all of them alone. They cover the word when small print stands by it."""
        for item in chosen:
            start, end, reading = item
            run = next(((a, b) for a, b in runs if a <= start and end <= b), None)
            if not places or run is None or end - start == run[1] - run[0]:
                continue
            a, b = run
            apart = any("".join(words[i:i + b - a]) == reading for i in range(len(words) - (b - a) + 1))
            alone = sum(s < b and a < e for s, e, _ in chosen) == 1
            if apart and alone and any(p < b and a < q for p, q in places()):
                item[0], item[1] = a, b
                spread.add((a, b))
        return chosen

    def last_kanji(chosen: list) -> list:
        """One kana piece a kanji (おさな, な over 幼馴) with one kanji of the word left bare and the next listed
        piece unused: that piece is the bare kanji's (じみ, 染), when small print stands by it, or a strip there ends in it."""
        for a, b in runs:
            inside = sorted(c for c in chosen if a <= c[0] and c[1] <= b)
            k = len(inside)
            if not places or k == 0 or b - a != k + 1 or [(c[0], c[1]) for c in inside] != [(a + i, a + i + 1) for i in range(k)]:
                continue
            said = [c[2] for c in inside]
            at = next((i for i in range(len(words) - k) if words[i:i + k] == said), None)
            if at is None or any(c[2] == words[at + k] for c in chosen):
                continue
            # small print measured there, or a strip beside the word that was read and ends in the piece
            read = any(x < b and b - 1 < y and _loose(seen).endswith(_loose(words[at + k])) for (x, y), seen in marked)
            if read or any(p < b and b - 1 < q for p, q in places()):
                chosen = sorted(chosen + [[b - 1, b, words[at + k]]])
                spread.add((a, b))
        return chosen

    def first_kanji(chosen: list) -> list:
        """One kana piece a kanji from the second character on (て over 達) with the first kanji bare and the
        preceding listed piece unused (だ): that piece is the bare kanji's, when small print stands by it, or a
        strip there starts with it."""
        for a, b in runs:
            inside = sorted(c for c in chosen if a <= c[0] and c[1] <= b)
            k = len(inside)
            if not places or k == 0 or b - a != k + 1 or [(c[0], c[1]) for c in inside] != [(a + 1 + i, a + 2 + i) for i in range(k)]:
                continue
            said = [c[2] for c in inside]
            at = next((i for i in range(1, len(words) - k + 1) if words[i:i + k] == said), None)
            if at is None or any(c[2] == words[at - 1] for c in chosen):
                continue
            read = any(x < a + 1 and a < y and _loose(seen).startswith(_loose(words[at - 1])) for (x, y), seen in marked)
            if read or any(p < a + 1 and a < q for p, q in places()):
                chosen = sorted(chosen + [[a, a + 1, words[at - 1]]])
                spread.add((a, b))
        return chosen

    def finish(chosen: list, evidence: Callable[[], str]) -> str:
        # kanji read one by one stay a word
        joined = []
        for start, end, reading in first_kanji(last_kanji(whole_words(chosen))):
            if joined and end - start == 1 and joined[-1][1] == start and joined[-1][3] and KANJI.fullmatch(text[joined[-1][0]:end]):
                joined[-1][1], joined[-1][2] = end, joined[-1][2] + reading
            else:
                joined.append([start, end, reading, end - start == 1])
        whole = []
        for start, end, reading, _ in joined:
            before = whole[-1] if whole else None
            if (before and before[1] == start and KANJI.fullmatch(text[before[0]:end])
                    and (len(reading) == 1 or before[3])):
                before[1], before[2], before[3] = end, before[2] + reading, len(reading) == 1
            else:
                whole.append([start, end, reading, len(reading) == 1])
        for item in whole:                                    # クソビッチ is too long for 意 alone: it is over 生意気
            s, e, r, _ = item
            a, b = next(((a, b) for a, b in runs if a <= s and e <= b), (s, e))
            if KATAKANA.match(r) and len(r) > 3 * (e - s) and sum(x[0] < b and a < x[1] for x in whole) == 1:
                item[0], item[1] = min(((p, q) for p in range(a, s + 1) for q in range(e, b + 1)
                                        if q - p > e - s and _ways(text[p:q])), key=lambda w: w[0] - w[1], default=(s, e))
        found = [((s, e), k, r) for k, (s, e, r, _) in enumerate(whole)]
        # What the strips saw where nothing listed went. When the furigana model listed nothing at all, a strip's
        # word alone is not believed against the dictionary: edges and lines beside lettering get read as kana.
        for (x, y), seen in marked:
            if not words and _unusual(text, (x, y), seen):
                continue
            if KANJI.search(text[x:y]) and not any(s < y and x < e for (s, e), _, _ in found):
                found.append(((x, y), len(found), seen))
        for n, ((x, y), k, r) in enumerate(found):
            digits = len(text[:x]) - len(text[:x].rstrip("0123456789０１２３４５６７８９"))
            if digits and r in NUMBERED and not _can_read(text[x:y], _loose(r)):
                found[n] = ((x - digits, y), k, r)
                spread.add((x - digits, y))
        believed = _believable(text, found, evidence, again, spread, located)
        believed = _whole_name(text, believed)
        believed = [(span, k, _fix_small_tsu(text[span[0]:span[1]], r, text[span[1]:span[1] + 1])) for span, k, r in believed]
        return mark(text, believed)

    chosen, used = search()
    if (not words or used < len(words) or any(KATAKANA.match(r) for _, _, r in chosen)
            or not all(_can_read(text[s:e], _loose(r)) for s, e, r in chosen)
            or not all(any(s < b and a < e for s, e, _ in chosen) for a, b in runs)):      # a word left bare
        spots = set(places()) if places else set()               # where small print stands: no reading needed
        chosen, used = search()
    out = finish(chosen, lambda: text)
    # Reading the strips one by one is the slow part, and the furigana model usually reads better than that: it
    # is done only when a listed piece still has no place.
    shown = "".join(r for _, r in MARKED.findall(out))
    # With nothing listed at all, they are read only if small print is to be seen there.
    if any(word not in shown for word in words) if words else places is None or bool(places()):
        marked = _marks_in(located())
        atoms = _atoms(text, marked)
        chosen, used = search()
        out = finish(chosen, located)
    if again and words:
        closer_cache: list[str] | None = None

        def get_closer() -> list[str]:
            nonlocal closer_cache
            if closer_cache is None:
                closer_cache = _listed_words(again(), text)
            return closer_cache

        def _typo_for(base: str, piece: str) -> bool:
            bw = _bare(piece)
            return _can_read_bare(base, bw) or any(
                _can_read_bare(base, bw[:k] + "つ" + bw[k:]) for k in range(len(bw) + 1)
            )

        placed = _marks_in(out)
        shown = "".join(r for _, r in placed)
        bare_runs: list[tuple[int, int]] = []
        for a, b in runs:
            cur = a
            for s, e in sorted(sp for sp, _ in placed if sp[0] < b and a < sp[1]):
                if s > cur:
                    bare_runs.append((cur, s))
                cur = max(cur, e)
            if cur < b:
                bare_runs.append((cur, b))
        unused = [idx for idx, w in enumerate(words) if w not in shown]
        if bare_runs and unused:
            subs = [text[p:q] for a, b in bare_runs for p in range(a, b) for q in range(p + 1, b + 1)]
            if any(
                _typo_for(sub, words[idx])
                or (not KATAKANA.match(words[idx]) and _can_read_near(sub, _bare(words[idx])))
                for idx in unused for sub in subs
            ):
                closer = _closer_candidates(get_closer())
                changed = False
                for idx in unused:
                    w = words[idx]
                    better = next(
                        (c for c in closer if c != w and _near_typo(c, w)
                         and any(_can_read(sub, _loose(c)) for sub in subs)),
                        None,
                    ) or next(filter(None, (_word_marks(sub, w) for sub in subs)), None)   # 何処 seen as とこ, twice
                    if better:
                        words[idx] = better
                        changed = True
                if changed:
                    chosen, used = search()
                    out = finish(chosen, located)
                    placed = _marks_in(out)

        # Generalized 1-to-1 reading-order placement per gap between anchored marks: when spots missed a
        # gloss/ateji (e.g. a column bridged by background art), a single leftover reading confirmed by the
        # 2x closer look goes to the single bare kanji stretch in that gap.
        anchors: list[tuple[int, int, int, int]] = []
        wi = 0
        for (s, e), r in placed:
            lr, br = _loose(r), _bare(r)
            found_slice = None
            for i in range(wi, len(words)):
                for j in range(i + 1, min(len(words), i + SLICE) + 1):
                    joined = "".join(words[i:j])
                    if _loose(joined) == lr or _bare(joined) == br or _adds_tsu(r, joined):
                        found_slice = (i, j)
                        break
                if found_slice is not None:
                    break
            if found_slice is not None:
                anchors.append((found_slice[0], found_slice[1], s, e))
                wi = found_slice[1]
        bounds = [(0, 0, 0, 0)] + anchors + [(len(words), len(words), len(text), len(text))]
        loose_text = _loose(text)
        candidates: list[tuple[tuple[int, int], str]] = []
        for (_, w_lo, _, t_lo), (w_hi, _, t_hi, _) in zip(bounds, bounds[1:]):
            if w_hi - w_lo != 1 or t_hi <= t_lo:
                continue
            w = words[w_lo]
            sound = _loose(w)
            if len(sound) < 2 and w not in _SELF or w in text or sound in loose_text:
                continue
            bare_in_gap: list[tuple[int, int]] = []
            for m in KANJI.finditer(text, t_lo, t_hi):
                cur = m.start()
                for s, e in sorted(span for span, _ in placed if span[0] < m.end() and m.start() < span[1]):
                    if s > cur:
                        bare_in_gap.append((cur, s))
                    cur = max(cur, e)
                if cur < m.end():
                    bare_in_gap.append((cur, m.end()))
            if len(bare_in_gap) != 1:
                if not bare_in_gap and not KATAKANA.match(w):
                    bare_kanji = [text[a:b] for a, b in bare_runs]
                    if any(
                        _can_read(bk[i:j], sound)
                        for bk in bare_kanji
                        for i in range(len(bk))
                        for j in range(i + 1, len(bk) + 1)
                    ):
                        continue
                    bare_kata = [
                        m.span() for m in KATA_WORD.finditer(text, t_lo, t_hi)
                        if not any(s < m.end() and m.start() < e for (s, e), _ in placed)
                    ]
                    if len(bare_kata) == 1:
                        span = bare_kata[0]
                        if places is not None:
                            if not spots:
                                spots = set(places())
                            if not any(a < span[1] and span[0] < b for a, b in spots):
                                continue
                        base = text[span[0]:span[1]]
                        if sound != _loose(base) and len(sound) <= 4 * len(base) + 2:
                            candidates.append((span, w))
                continue
            span = bare_in_gap[0]
            if w in _SELF and (name := KANA_NAME.search(text[:span[1]])):
                span = name.span(1)                        # who a name is (せい子《私》) stands over all of it
            base = text[span[0]:span[1]]
            if len(sound) <= 4 * len(base) + 2 and not _typo_for(base, w) and (not KANJI.search(w) or w not in text):
                candidates.append((span, w))
        if candidates:
            closer_loose = {_loose(c) for c in get_closer()}
            added = [(span, len(placed) + k, w) for k, (span, w) in enumerate(candidates) if _loose(w) in closer_loose]
            if added:
                out = mark(text, [(span, k, r) for k, (span, r) in enumerate(placed)] + added)
        placed = _marks_in(out)
        if any(_marks_doubted(text[s:e], r) for (s, e), r in placed):
            closer = get_closer()
            looks = ["".join(closer[i:j]) for i in range(len(closer)) for j in range(i + 1, min(len(closer), i + SLICE) + 1)]
            out = mark(text, [((s, e), k, next((w for w in looks if _marks_doubted(text[s:e], r) and len(w) == len(r)
                                                and _bare(w) == _bare(r)), r)) for k, ((s, e), r) in enumerate(placed)])
    return out


def _over_two_words(piece: str, bases: list[str]) -> list[str]:
    """[piece], or its two halves when it runs on over two words that do not touch (憑依型声優「声本優奈」)."""
    sound = _loose(piece)
    if len(piece) > 6 and len(sound) == len(piece) and not any(_can_read(base, sound) for base in bases):
        for one, two in zip(bases, bases[1:]):
            for k in range(1, len(piece)):
                if _can_read(one, sound[:k]) and _can_read(two, sound[k:]):
                    return [piece[:k], piece[k:]]
    return [piece]


def _marks_doubted(base: str, reading: str) -> bool:
    """Whether ゛ and ゜ of reading may be slips: a word base starts with is said the same but for them (けいざつ
    over 警察), or it is katakana over Latin letters, which no dictionary can check."""
    if LATIN.fullmatch(base):
        return KATAKANA.match(reading) is not None
    sound = _loose(reading)
    for q in range(2, len(base) + 1):
        ways = _ways(base[:q])
        if any(_bare(sound[:len(w)]) == _bare(w) for w in ways) and not any(sound.startswith(w) for w in ways):
            return True
    return False


# Kanji outside the common table that manga writes verbs with. They only tell an odd reading (囁《さきゃ》) from a right one.
RARE_KANJI = (
    "囁:ささや しょう じょう; 呟:つぶや げん; 聳:そび しょう; 睨:にら げい; 呻:うめ しん; "
    "蹲:うずくま つくば そん; 蠢:うごめ しゅん; 齧:かじ げつ; 囓:かじ か ごう; 嚙:か; 舐:な ねぶ し; "
    "啜:すす てつ せつ; 掴:つか かく; 攫:さら つか かく; 跪:ひざまず き; 躓:つまず ち; "
    "騙:だま かた へん; 煽:あお おだ せん; 燻:くすぶ いぶ くゆ くん; 炙:あぶ しゃ; 痺:しび ひ; "
    "疼:うず とう; 瞠:みは どう; 覗:のぞ し; 縋:すが つい; 縺:もつ れん; 蕩:とろ とう; "
    "蝕:むしば しょく; 憑:つ ひょう; 怯:ひる おび きょう; 拗:す こじ ねじ よう; 捏:こ つく ねつ でつ; "
    "擽:くすぐ; 攣:つ ひきつ れん; 滲:にじ し しん; 漲:みなぎ ちょう; 爛:ただ らん; 竦:すく しょう; "
    "翳:かざ かげ かす えい; 茹:ゆ う; 躱:かわ た; 轢:ひ れき; 靡:なび び; 頷:うなず がん; "
    "驕:おご きょう; 齎:もたら せい; 蠱:こ まじ; 躊:ためら ちゅう; 躇:ためら ちょ; 嗤:わら し; "
    "哭:な こく; 啼:な てい; 屠:ほふ と; 斃:たお へい; 毟:むし; 眩:まぶ くら まばゆ めまい げん; "
    "罹:かか り; 膿:う うみ のう; 蹂:じゅう; 躙:にじ りん; "
    "肆:し よん よ; 捌:はち はつ さば; 佰:ひゃく; 仟:せん"           # old numbers, in titles of chapters (第肆話)
)


@lru_cache(maxsize=1)
def _dictionary() -> dict[str, list[str]]:
    """How common kanji are read: the table the window also uses (web/readings.js, from KANJIDIC2)."""
    script = (Path(__file__).resolve().parents[1] / "web" / "readings.js").read_text(encoding="utf-8")
    table = json.loads(script[script.index("const READINGS = ") + len("const READINGS = "):].rstrip().rstrip(";"))
    table = {**dict(entry.split(":") for entry in RARE_KANJI.split("; ")), **table}
    out = {kanji: [_loose(r) for r in readings.split()] for kanji, readings in table.items()}
    # some verbs are there as nouns only (昂: たかぶり), while the page has the stem: 昂《たかぶ》って
    return {kanji: list(dict.fromkeys([*ways, *(r[:-1] for r in ways if len(r) > 3 and r[-1] in "りみきし")])) for kanji, ways in out.items()}


@lru_cache(maxsize=4096)
def _shapes(kanji: str, inside: bool, before_more: bool) -> tuple[str, ...]:
    """The ways a kanji can sound: voiced inside a word (人々), the end clipped before the next kanji (学校)."""
    out = set()
    for base in _dictionary().get(kanji, []):
        for head in [base] + ([v + base[1:] for v in VOICED.get(base[0], "")] if inside else []):
            out.add(head)
            if before_more and len(head) > 1 and head[-1] in "つくちき":
                out.add(head[:-1] + "つ")
    return tuple(out)


@lru_cache(maxsize=4096)
def _first_kana(kanji: str) -> frozenset[str]:
    """The kana a reading of this kanji can start with (a necessary condition, so cheap to check)."""
    return frozenset(r[0] for r in _dictionary().get(kanji, []) if r)


KNOWN_COMPOUNDS = {
    "可愛": frozenset({"かわい"}),
    "能力": frozenset({"ちから"}),
    "何処": frozenset({"どこ"}),
    "今日": frozenset({"きょう"}),
    "今度": frozenset({"こんど"}),
    "昨日": frozenset({"きのう"}),
    "明日": frozenset({"あした", "あす"}),
    "一昨日": frozenset({"おととい"}),
    "明後日": frozenset({"あさって"}),
    "今年": frozenset({"ことし"}),
    "大人": frozenset({"おとな"}),
    "友達": frozenset({"ともだち"}),
    "田舎": frozenset({"いなか"}),
    "時計": frozenset({"とけい"}),
    "眼鏡": frozenset({"めがね"}),
    "土産": frozenset({"みやげ"}),
    "真面目": frozenset({"まじめ"}),
    "部屋": frozenset({"へや"}),
    "景色": frozenset({"けしき"}),
    "流石": frozenset({"さすが"}),
    "沢山": frozenset({"たくさん"}),
    "煙草": frozenset({"たばこ"}),
    "果物": frozenset({"くだもの"}),
    "二十歳": frozenset({"はたち"}),
    "梅雨": frozenset({"つゆ"}),
    "紅葉": frozenset({"もみじ"}),
    "吹雪": frozenset({"ふぶき"}),
    "雪崩": frozenset({"なだれ"}),
    "行方": frozenset({"ゆくえ"}),
    "名残": frozenset({"なごり"}),
    "雑魚": frozenset({"ざこ"}),
    "薔薇": frozenset({"ばら"}),
    "向日葵": frozenset({"ひまわり"}),
    "紫陽花": frozenset({"あじさい"}),
    "蒲公英": frozenset({"たんぽぽ"}),
    "従兄弟": frozenset({"いとこ"}),
    "従姉妹": frozenset({"いとこ"}),
    "相撲": frozenset({"すもう"}),
    "浴衣": frozenset({"ゆかた"}),
    "足袋": frozenset({"たび"}),
    "草履": frozenset({"ぞうり"}),
    "欠伸": frozenset({"あくび"}),
    "風邪": frozenset({"かぜ"}),
    "笑顔": frozenset({"えがお"}),
    "冗談": frozenset({"じょうだん"}),
    "素敵": frozenset({"すてき"}),
    "兄": frozenset({"にい"}),          # お兄さん, 兄様
    "姉": frozenset({"ねえ"}),
    "父": frozenset({"とう"}),
    "母": frozenset({"かあ"}),
}


@lru_cache(maxsize=65536)
def _can_read(word: str, reading: str) -> bool:
    """Whether the kanji of word, one after another, can sound like reading: voiced inside the word (人々), the
    end clipped before the next (学校)."""
    seen: set[tuple[int, int]] = set()

    def fits(i: int, j: int) -> bool:
        if i == len(word):
            return j == len(reading)
        if (i, j) in seen:                                       # already tried from here, and it failed
            return False
        seen.add((i, j))
        kanji = word[i - 1] if word[i] == "々" and i else word[i]
        return any(reading.startswith(shape, j) and fits(i + 1, j + len(shape))
                   for shape in _shapes(kanji, i > 0, i < len(word) - 1)) or any(
            reading.startswith(_loose(said), j) and fits(i + len(known), j + len(said))
            for known, ways in KNOWN_COMPOUNDS.items() if word.startswith(known, i) for said in ways) or any(
            reading.startswith(said, j) and fits(n, j + len(said))
            for n in range(i + 2, len(word) + 1) for said in _ways(word[i:n]))

    return fits(0, 0)


def settle_voicing(marked: str, second: Callable[[str], str], third: Callable[[str], str]) -> str:
    """marked, with the ゛ and ゜ of a reading (いんだい) changed where two other readers both print the same others
    (いんたい): marks this small are where one reader slips. The third is asked only where the second disagrees."""
    text = MARKED.sub(lambda m: m[1], marked)
    if text == marked or "\n" in text:
        return marked
    mine, theirs = _marks_in(marked), dict(_marks_in(second(text)))

    def slipped(span: tuple[int, int], reading: str) -> bool:
        other, base = _loose(theirs.get(span, "")), text[span[0]:span[1]]
        # the author's own katakana (パターン over 属性) is in no dictionary that could tell who slipped
        return not KATAKANA.match(reading) and other != _loose(reading) and _bare(other) == _bare(reading) and _loose(reading) not in {
            _loose(r) for r in KNOWN_COMPOUNDS.get(base, ())} and (
            _can_read(base, other) or not (_can_read(base, _loose(reading)) or _in_words(base, _loose(reading))))

    doubted = {span: r for span, r in mine if slipped(span, r)}
    if not doubted:
        return marked
    last = dict(_marks_in(third(text)))
    settled = []
    for span, reading in mine:
        if span in doubted and _loose(last.get(span, "")) == _loose(theirs[span]):
            reading = _marks_of(reading, theirs[span])
        settled.append(reading)
    readings = iter(settled)
    return MARKED.sub(lambda m: f"｜{m[1]}《{next(readings)}》", marked)


def _marks_of(reading: str, other: str) -> str:
    """reading with the ゛ and ゜ of other, which is the same but for them; its small ゃゅょっ stay as they were."""
    return "".join(unicodedata.normalize("NFC", unicodedata.normalize("NFD", c)[0] + unicodedata.normalize("NFD", v)[1:])
                   for c, v in zip(reading, other, strict=True))


@lru_cache(maxsize=1)
def _words() -> str:
    """Lines of "完璧 かんぺき", from JMdict: words of two kanji or more, without the kana that follow them."""
    return gzip.decompress((Path(__file__).resolve().parents[1] / "web" / "words.txt.gz").read_bytes()).decode("utf-8")


def warm_up() -> None:
    """Read the kanji table and the word list now, not in the middle of the first page."""
    _dictionary()
    _words()


@lru_cache(maxsize=16384)
def _ways(base: str) -> frozenset[str]:
    """How the word list says a word of two kanji or more (弥生: やよい), which its kanji alone may not tell."""
    found, words, at = set(), _words(), 0
    while len(base) > 1 and (at := words.find(f"\n{base} ", at)) >= 0:
        at += len(base) + 2
        found.add(_loose(words[at:words.index("\n", at)]))
    return frozenset(found)


@lru_cache(maxsize=4096)
def _in_words(kanji: str, reading: str) -> bool:
    """Whether a kanji too rare for the dictionary (咎) is said so at the start or end of a listed word (咎人, とがにん)."""
    return len(kanji) == 1 and kanji not in _dictionary() and any(
        _loose(way).startswith(reading) if word[0] == kanji else _loose(way).endswith(reading)
        for word, way in re.findall(f"\n({kanji}[^ \n]+|[^ \n]+{kanji}) (.+)", _words()))


@lru_cache(maxsize=4096)
def _word_marks(base: str, reading: str) -> str:
    """The one way the word is said that differs from reading in ゛ and ゜ alone (かんぺき for 完璧《かんべき》), or "".
    A word that starts voiced after another (メンバー不足《ぶそく》) and the author's own katakana are left alone."""
    if len(base) < 2 or not KANJI.fullmatch(base) or not re.fullmatch(r"[ぁ-ゖー]+", reading):
        return ""
    ways = {_loose(w): w for w in re.findall(f"\n{base} (.+)", _words())}
    near = [w for loose, w in ways.items() if _bare(loose) == _bare(reading)]
    if _loose(reading) in ways or len(near) != 1 or (_bare(reading[0]) != _loose(reading[0]) and _bare(near[0][0]) == _loose(near[0][0])):
        return ""
    return near[0]


def voiced_inside(marked: str) -> str:
    """marked, with the later part of a compound (馬鹿《ばか》力《ちから》, 練習《れんしゅう》試合《しあい》) voiced at its start where
    the word list says the whole word only so (ばかぢから): a reader who takes it for two words misses the tiny ゛."""
    def whole(run: re.Match) -> str:
        parts = MARKED.findall(run[0])
        for size in range(len(parts), 1, -1):
            for at in range(len(parts) - size + 1):
                word, said = ("".join(p[k] for p in parts[at:at + size]) for k in (0, 1))
                better, start = _word_marks(word, said), 0
                if len(better) != len(said):
                    continue
                pieces = []
                for _, reading in parts[at:at + size]:
                    pieces.append(better[start:start + len(reading)])
                    start += len(reading)
                if pieces[0] == parts[at][1] and all(new[1:] == old[1][1:] for new, old in zip(pieces, parts[at:at + size])):
                    parts[at:at + size] = [(base, new) for (base, _), new in zip(parts[at:at + size], pieces)]
                    return "".join(f"｜{base}《{reading}》" for base, reading in parts)
        return run[0]

    return re.sub(r"(?:｜[^《｜\n]+《[^》\n]+》){2,}", whole, marked)


def settle_marks(marked: str, strips: Callable[[], str]) -> str:
    """marked, with the ゛ and ゜ of a reading put as the word list says the word (完璧《かんべき》 is かんぺき): marks this
    small are where the furigana reader slips. The print stays as read where the strip reader sees the very same."""
    text = MARKED.sub(lambda m: m[1], marked)
    if text == marked or "\n" in text:
        return marked
    out = [(span, reading, _word_marks(text[span[0]:span[1]], reading)) for span, reading in _marks_in(marked)]
    if not any(better for _, _, better in out):
        return marked
    seen = _marks_in(strips())
    for (start, end), reading, better in sorted(out, reverse=True):
        if better:
            other = "".join(r for s, r in seen if start <= s[0] and s[1] <= end)
            wider = any(s[0] <= start and end <= s[1] and _loose(reading) in _loose(r) for s, r in seen)
            if _loose(other) != _loose(reading) and not wider:
                reading = _marks_of(reading, better)
        text = f"{text[:start]}｜{text[start:end]}《{reading}》{text[end:]}"
    return text


def place_left_over(marked: str, listed: list[str], larger: Callable[[], list[str]]) -> str:
    """marked, with a reading that was listed but fits no word (とこ) put where a larger look at the block has the same
    kana but for ゛ and ゜ (どこ) and it is how a bare word there (何処) is said."""
    text = MARKED.sub(lambda m: m[1], marked)
    marks = _marks_in(marked)
    placed = _bare("".join(reading for _, reading in marks))
    left = {_bare(r) for line in listed for r in line.split() if re.fullmatch("[ぁ-ゖー]{2,}", r) and _bare(r) not in placed}
    taken = {i for (start, end), _ in marks for i in range(start, end)}
    bare_words = [m.span() for m in re.finditer("[一-鿿々]{2,}", text) if not taken & set(range(*m.span()))]
    if not left or not bare_words or "\n" in text:
        return marked
    better = [r for line in larger() for r in line.split() if _bare(r) in left]
    for start, end in bare_words:
        ways = re.findall(f"\n{re.escape(text[start:end])} (.+)", _words())
        if said := next((r for r in better if r in ways), None):
            marks.append(((start, end), said))
    for (start, end), reading in sorted(marks, reverse=True):
        text = f"{text[:start]}｜{text[start:end]}《{reading}》{text[end:]}"
    return text


def settle(marked: str, second: Callable[[str], str], third: Callable[[str], str]) -> str:
    """marked, with what two other readers see in the strips (each writes it over the plain text) and the word
    list used on the places where the first reader slips. Nothing is written where the page was not read."""
    marked = settle_voicing(marked, second, third)
    text = MARKED.sub(lambda m: m[1], marked)
    if text == marked or "\n" in text:
        return marked
    mine, out = _marks_in(marked), []

    def beside(seen: list, span: tuple[int, int]) -> bool:
        return any(s[0] < span[1] and span[0] < s[1] for s, _ in seen)

    for span, reading in mine:
        base, loose = text[span[0]:span[1]], _loose(reading)
        two = _marks_in(second(text))
        better = _word_marks(base, reading)
        if better:
            # print clear enough for another reader to see the same, over the word or kanji by kanji, is the author's
            # (神道《しんどう》): it stays
            others = ["".join(r for s, r in seen if span[0] <= s[0] and s[1] <= span[1]) for seen in (two, _marks_in(third(text)))]
            # or as a part of what it laid over more than this word (ベゆうじ on 沢辺有司, for 有司《ゆうじ》)
            wider = any(s[0] <= span[0] and span[1] <= s[1] and loose in _loose(r) for seen in (two, _marks_in(third(text))) for s, r in seen)
            if loose not in map(_loose, others) and not wider:
                # the small っ of 一掃《いっそう》 too, where another reader saw that end of it as it is said
                reading = better if any(o and better.endswith(o) for o in others) else _marks_of(reading, better)
        elif not beside(two, span) and not _can_read(base, loose):
            # both see this very reading over another word that has none: it is that word's
            three = _marks_in(third(text))
            spot = next((s for s, r in two if _loose(r) == loose and (s, loose) in [(t, _loose(q)) for t, q in three]), None)
            if spot and not beside(three, span) and not beside(mine, spot):
                span = spot
        elif base[0] in "一二三四五六七八九十" and len(base) > 1 and not _can_read(base, loose):
            if any(_can_read(base, head + loose) for head in _shapes(base[0], False, True)):
                span = (span[0] + 1, span[1])                    # 一杯《ばい》: the number has no reading of its own
        elif KANJI.fullmatch(base) and not _can_read(base, loose):
            a = dict(two).get(span, "")
            if _can_read(base, _loose(a)):
                b = _loose(dict(_marks_in(third(text))).get(span, ""))
                if len(loose) <= len(a) == len(b) and sum(x != y for x, y in zip(_loose(a), b)) <= 1:
                    reading = a
        out.append((span, reading))
    for (start, end), reading in sorted(out, reverse=True):
        text = f"{text[:start]}｜{text[start:end]}《{reading}》{text[end:]}"
    return text


def right_kanji(marked: str, second: Callable[[], str], attached: Callable[[str], str] | None = None) -> str:
    """marked, with a kanji changed where its word (課殺) is never said the way the page prints beside it (ぼうさつ) while
    the word another reader sees in that very place (謀殺) is. That reader is asked only when a word does not fit.
    A wrong kanji may also have sent the furigana to its neighbour (橙屍結果《けんしけっか》): attached puts it on the text anew."""
    def said(word: str, reading: str) -> bool:
        def whole(w: str, r: str) -> bool:
            return _can_read(w, _loose(r)) or _loose(r) in map(_loose, re.findall(f"\n{re.escape(w)} (.+)", _words()))

        return whole(word, reading) or any(whole(word[:i], reading[:k]) and whole(word[i:], reading[k:])
                                           for i in range(1, len(word)) for k in range(1, len(reading)))

    text = MARKED.sub(lambda m: m[1], marked)
    odd = [(span, r) for span, r in _marks_in(marked) if len(r) > 1 and not KATAKANA.match(r)
           and KANJI.fullmatch(text[span[0]:span[1]]) and not said(text[span[0]:span[1]], r)]
    if not odd or "\n" in text:
        return marked
    seen, right = second(), list(text)
    same = [m for m in difflib.SequenceMatcher(None, text, seen, autojunk=False).get_matching_blocks() if m.size]
    shift = {i: m.b - m.a for m in same for i in (m.a - 1, *range(m.a, m.a + m.size), m.a + m.size)}
    for (start, end), reading in odd:
        for by in {shift[i] for i in range(start, end) if i in shift}:
            word = seen[max(0, start + by):max(0, end + by)]
            if len(word) == end - start and KANJI.fullmatch(word) and said(word, reading):
                right[start:end] = word
    fixed = "".join(right)
    if attached and fixed == text:
        for op, a, b, c, d in difflib.SequenceMatcher(None, text, seen, autojunk=False).get_opcodes():
            if op == "replace" and b - a == d - c and KANJI.fullmatch(text[a:b]) and KANJI.fullmatch(seen[c:d]):
                right[a:b] = seen[c:d]
        changed = {i for i, c in enumerate(right) if c != text[i]}
        anew = attached("".join(right)) if changed else marked
        fits = [span for span, r in _marks_in(anew) if said("".join(right[slice(*span)]), r)]
        if changed and all(any(a <= i < b for a, b in fits) for i in changed):
            return anew
    for (start, end), reading in sorted(_marks_in(marked), reverse=True):
        fixed = f"{fixed[:start]}｜{fixed[start:end]}《{reading}》{fixed[end:]}"
    return fixed


_SEAM = re.compile(r"｜([一-鿿々]+)《([ぁ-ゖー]+)》｜([一-鿿々]+)《([ぁ-ゖー]+)》")


_SMALL_KE = re.compile(r"(?:｜([一-鿿々]+)《([ぁ-ゖー]+)》|([一-鿿々]+))([ヶケ])(?:｜([一-鿿々]+)《([ぁ-ゖー]+)》|([一-鿿々]))")
_KE_NAME = re.compile(r"(?:｜([一-鿿々]+)《([ぁ-ゖー]+)》|(?<![一-鿿々])([一-鿿々]+))([ヶケ])(?:｜([一-鿿々]+)《([ぁ-ゖー]+)》|([一-鿿々]+)(?!《))")
_QUOTED = re.compile(r"([\"“〝〟「『])([一-鿿々]+の)｜([一-鿿々]+)《([ァ-ヺー]+)》(?=[\"”〟〝」』])")
_NAME_NO = re.compile(r"｜([一-鿿々]+)《([ぁ-ゖー]+)》ノ([一-鿿々]+)(?!《)")
_SHORT = re.compile(r"｜([一-鿿々]{2,})《([ぁ-ゖー]+)》([一-鿿々])")


def ones_not_dashes(marked: str) -> str:
    """marked, with the 一 of a name read as dashes: 金田――｜探偵《いちはじめ》 is 金田｜一一《いちはじめ》探偵. The furigana
    beside them shows it: it starts as 一 is said, and the word it was laid on is never said so."""
    def mended(m: re.Match) -> str:
        word, said = m[3], m[4]
        if _can_read(word, _loose(said)) or not said.startswith(("いち", "ひと")):
            return m[0]
        return f"{m[1]}｜{'一' if _can_read('一', _loose(said)) else '一一'}《{said}》{word}"

    return re.sub(r"([一-鿿々》])([―ー—一]*[―ー—][―ー—一]*)｜([一-鿿々]+)《([ぁ-ゖー]+)》", mended, marked)


_SELF = {"俺": ("おれ",), "僕": ("ぼく",), "私": ("わたし", "わたくし", "あたし"), "彼女": ("かのじょ",)}


def part_pronouns(marked: str) -> str:
    """marked, with 俺, 僕, 私 and 彼女 said as the person taken out of a mark that also covers the word beside them:
    日俺《ひおれ》 of あの日 俺の心に is two words."""
    def parted(m: re.Match) -> str:
        base, said = m[1], m[2]
        if len(base) < 2 or f"\n{base} {said}\n" in _words():
            return m[0]
        for who, ways in _SELF.items():
            for mine in ways if len(base) > len(who) else ():
                if base.endswith(who) and said.endswith(mine) and len(said) > len(mine):
                    return f"｜{base[:-len(who)]}《{said[:-len(mine)]}》｜{who}《{mine}》"
                if base.startswith(who) and said.startswith(mine) and len(said) > len(mine) and base[len(who)] != "達":
                    return f"｜{who}《{mine}》｜{base[len(who):]}《{said[len(mine):]}》"
        return m[0]

    return MARKED.sub(parted, marked)


def whole_places(marked: str) -> str:
    """marked, with a reading that runs on past its kanji laid on all it is said over: 鬼ヶ｜島《おにがしま》 becomes
    ｜鬼ヶ島《おにがしま》, and ｜吉備《きびつ》津 becomes ｜吉備津《きびつ》 (the word list says 吉備 きび).
    ｜木《きのしま》ノ嶋 is ｜木ノ嶋《きのしま》."""
    def over_ke(m: re.Match) -> str:
        left, right, said = m[1] or m[3], m[5] or m[7], m[2] or m[6]
        if bool(m[2]) == bool(m[6]) or not any(
                said[k] in "がかこ" and _can_read(left, _loose(said[:k])) and _can_read(right, _loose(said[k + 1:]))
                for k in range(1, len(said) - 1)):
            return m[0]
        return f"｜{left}{m[4]}{right}《{said}》"

    def on(m: re.Match) -> str:
        base, said, after = m.groups()
        ways = _ways(base)
        if _loose(said) in ways or not any(_loose(said).startswith(w) and _can_read(after, _loose(said)[len(w):]) for w in ways):
            return m[0]
        return f"｜{base}{after}《{said}》"

    def over_no(m: re.Match) -> str:
        left, said, right = m.groups()
        parted = any(said[k] == "の" and _can_read(left, _loose(said[:k])) and _can_read(right, _loose(said[k + 1:]))
                     for k in range(1, len(said) - 1))
        return f"｜{left}ノ{right}《{said}》" if parted else m[0]

    return _SHORT.sub(on, _NAME_NO.sub(over_no, _SMALL_KE.sub(over_ke, marked)))


def over_small_ke(marked: str, listed: list[str]) -> str:
    """marked, with a name written with ヶ under the one reading listed for it, が and all: 鬼ヶ島 bare, or 鬼《おに》ヶ島《しま》,
    is ｜鬼ヶ島《おにがしま》 when おにがしま or おに が しま is listed."""
    said = ["".join(words[a:b]) for words in (item.split() for item in listed)
            for a in range(len(words)) for b in range(a + 1, min(len(words), a + 3) + 1)]

    def on(m: re.Match) -> str:
        left, right = m[1] or m[3], m[5] or m[7]
        if bool(m[1]) != bool(m[5]):
            return m[0]
        whole = next((s for s in said for k in range(1, len(s) - 1) if s[k] in "がか"
                      and _can_read(left, _loose(s[:k])) and _can_read(right, _loose(s[k + 1:]))), "")
        if whole and not re.search(r"[一二三四五六七八九十百千数何]$", left):         # 三ヶ月 is さんかげつ, a name says が
            k = next(k for k in range(1, len(whole) - 1) if whole[k] in "がか" and _can_read(left, _loose(whole[:k]))
                     and _can_read(right, _loose(whole[k + 1:])))
            whole = f"{whole[:k]}が{whole[k + 1:]}"
        return f"｜{left}{m[4]}{right}《{whole}》" if whole else m[0]

    return _KE_NAME.sub(on, marked)


def quoted_whole(marked: str) -> str:
    """marked, with an author's own reading over the last word of a quoted name laid on all of the name:
    "塔の｜一派《チャンドラ》" is "｜塔の一派《チャンドラ》"."""
    return _QUOTED.sub(lambda m: f"{m[1]}｜{m[2]}{m[3]}《{m[4]}》" if not _can_read(m[3], _loose(m[4])) else m[0], marked)


_COUNTED = re.compile(r"(第(?:《だい》)?[0-9０-９]+)｜(話|章|回|幕|夜)([一-鿿々]+)《(わ|しょう|かい|まく|や)([ぁ-ゖ]+)》")


def counter_apart(marked: str) -> str:
    """marked, with the counter of a chapter's number apart from the title that follows it: "第2｜話暴力《わぼうりょく》" is
    "第2｜話《わ》｜暴力《ぼうりょく》"."""
    return _COUNTED.sub(lambda m: f"{m[1]}｜{m[2]}《{m[4]}》｜{m[3]}《{m[5]}》"
                        if _can_read(m[2], _loose(m[4])) and _can_read(m[3], _loose(m[5])) else m[0], marked)


def mend_seams(marked: str) -> str:
    """marked, with no word of the word list cut between two marks that touch: 人漫《ひとまん》画好《がず》 becomes
    人《ひと》漫画好《まんがず》, 小一《こいち》時間《じかん》 becomes one mark. Only the seam moves, never a reading."""
    def listed(base: str, reading: str) -> bool:
        return f"\n{base} {reading}\n" in _words()

    def mended(m: re.Match) -> str:
        left, said, right, then = m.groups()
        if listed(left, said) and listed(right, then):
            return m[0]
        for n in range(len(right), 0, -1):                  # the word goes on into the second mark
            for k in range(len(then), 0, -1):
                rest, sound = right[n:], then[k:]
                if bool(rest) == bool(sound) and listed(left + right[:n], said + then[:k]) and (
                        not rest or _can_read(rest, _loose(sound))):
                    return f"｜{left + right[:n]}《{said + then[:k]}》" + (f"｜{rest}《{sound}》" if rest else "")
        if len(left) < 2 or listed(left, said):
            return m[0]
        for k in range(1, len(said)):                       # or starts with the last kanji of the first
            if _can_read(left[:-1], _loose(said[:k])) and any(
                    listed(left[-1] + right[:n], said[k:] + then[:q])
                    for n in range(1, len(right) + 1) for q in range(1, len(then) + 1)):
                return f"｜{left[:-1]}《{said[:k]}》｜{left[-1] + right}《{said[k:] + then}》"
        return m[0]

    return _SEAM.sub(mended, marked)


def _starts_small(base: str, reading: str) -> bool:
    """Whether the kanji of base can only sound like reading with a small ゃ, ゅ or ょ first in one of them (部費予算, ぶひょさん)."""
    sound = _loose(reading)

    def fits(i: int, j: int) -> bool:
        if i == len(base) or reading[j:j + 1] in ("ゃ", "ゅ", "ょ"):
            return i == len(base) and j == len(reading)
        return any(sound.startswith(shape, j) and fits(i + 1, j + len(shape))
                   for shape in _shapes(base[i], i > 0, i < len(base) - 1)) or any(
            reading.startswith(way, j) and fits(n, j + len(way))
            for n in range(i + 2, len(base) + 1) for way in re.findall(f"\n{re.escape(base[i:n])} (.+)", _words()))

    return re.search("[ゃゅょ]", reading) is not None and len(base) > 1 and _can_read(base, sound) and not fits(0, 0)


def small_tsu(marked: str, larger: Callable[[], list[str]]) -> str:
    """marked, with a つ made small (達成《たつせい》) where the word is said that way and the furigana reader itself lists
    it small when shown the block larger. The word list only says where to look again: what is written was seen.
    The other way round, a っ no word list knows (六楔臣《ろくけっしん》) is made large where most of the larger looks have it so."""
    def seen(m: re.Match) -> str:
        base, reading = m[1], m[2]
        if _starts_small(base, reading):                    # ぶひょさん, where a larger look has ぶひよさん
            lines = [re.sub(r"\s", "", line) for line in larger()]
            for at in re.finditer("[ゃゅょ]", reading):
                large = reading[:at.start()] + _loose(at[0]) + reading[at.end():]
                if not _starts_small(base, large) and sum(large in t for t in lines) > sum(reading in t for t in lines):
                    return f"｜{base}《{large}》"
        if "っ" in reading and not any(reading.endswith(way) for start in range(len(base)) for way in re.findall(
                f"\n{re.escape(base[start:])} (.+)", _words()) if "っ" in way):
            large = reading.replace("っ", "つ")
            lines = [re.sub(r"\s", "", line) for line in larger()]
            if (large_seen := sum(large in line for line in lines)) >= 2 and large_seen > sum(reading in line for line in lines):
                return f"｜{base}《{large}》"
        for start in range(len(base) - 1):
            for way in re.findall(f"\n{re.escape(base[start:])} (.+)", _words()):
                if "っ" in way and reading.endswith(way.replace("っ", "つ")):
                    better = reading[:-len(way)] + way
                    if any(len(w) > 1 and "っ" in w and w in better for line in larger() for w in line.split()):
                        return f"｜{base}《{better}》"
        return m[0]

    return MARKED.sub(seen, marked)


def closed_up(page: Image.Image, gray: np.ndarray, box: tuple, text: str) -> Image.Image | None:
    """The page with the kana beside each kanji of a lone column drawn together, or None where none stand apart.
    Two kana spread along one tall kanji (つ   う over 痛) are read as others (っちう). Only clean paper is closed."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    size = (y2 - y1) / max(1, len(text))
    if len(text) < 2 or not KANJI.fullmatch(text) or not 0.7 * size <= x2 - x1 <= 1.7 * size:
        return None
    out = None
    for k in range(len(text)):
        top, bottom = int(y1 + k * size), int(y1 + (k + 1) * size)
        ink = gray[top:bottom, x1:int(x1 + 1.7 * size)] < 140
        # the kana start after the last nearly empty stretch right of the kanji (a stray line may cross it)
        clear = np.flatnonzero(ink.mean(axis=0) <= 0.1)
        clear = clear[(clear > 0.7 * size) & (clear < 1.2 * size)]
        left = next((int(c) + 1 for c in clear if c + 1 not in clear), None)
        if left is None:
            continue
        while left - 1 in clear:
            left -= 1
        a, b = x1 + left + 1, min(page.width, int(x1 + left + 0.4 * size))
        # a stroke that runs on out of the strip is art behind the kana
        near = gray[top:bottom + int(0.3 * size), a - 1:b + int(0.3 * size)]
        _, labels, stats, _ = cv2.connectedComponentsWithStats((near < 190).astype(np.uint8), 8)
        art = (stats[:, 1] + stats[:, 3] > bottom - top) | (stats[:, 0] + stats[:, 2] > b - a + 1)
        art[0] = False
        kana = (labels > 0) & ~art[labels]
        rows = np.flatnonzero(kana[:bottom - top, 1:b - a + 1].any(axis=1))
        if len(rows) < 2:
            continue
        gaps = np.diff(rows)
        i = int(gaps.argmax())
        start, end = top + int(rows[i]) + 1, top + int(rows[i + 1])
        if gaps[i] < 0.15 * size or np.median(gray[start:end, a:b]) < 230:
            continue
        out = out or page.copy()
        lines = cv2.dilate(art[labels].astype(np.uint8), np.ones((3, 3), np.uint8)) * 255
        out.paste("white", (a - 1, top), Image.fromarray(lines[:, :b - a + 1]))
        first = out.crop((a, max(top, top + int(rows[0]) - 2), b, start + 2))
        out.paste("white", (a, max(top, top + int(rows[0]) - 2), b, end - 1))
        out.paste(first, (a, end - 1 - first.height))
    return out


def half_read(marked: str) -> list[tuple[int, int]]:
    """The runs of kanji in the plain text of marked where some have a reading and some have none (依頼《いらい》料)."""
    on = {i for (a, b), _ in _marks_in(marked) for i in range(a, b)}
    return [m.span() for m in KANJI.finditer(MARKED.sub(r"\1", marked))
            if any(i in on for i in range(*m.span())) and not all(i in on for i in range(*m.span()))]


def fuller(marked: str, nearer: str) -> str:
    """marked, with each half-read word taken from nearer (another look at the same text) where that one reads all
    of it, in ways the dictionary knows. Everything else stays as it was."""
    text = MARKED.sub(r"\1", marked)
    marks, others = _marks_in(marked), _marks_in(nearer)
    for a, b in half_read(marked):
        word = [(s, r) for s, r in others if s[0] < b and a < s[1]]
        if (sum(y - x for (x, y), _ in word) == b - a and all(a <= x and y <= b for (x, y), _ in word)
                and all(_can_read(text[x:y], _loose(r)) for (x, y), r in word)):
            marks = [(s, r) for s, r in marks if not (s[0] < b and a < s[1])] + word
    for (x, y), reading in sorted(marks, reverse=True):
        text = f"{text[:x]}｜{text[x:y]}《{reading}》{text[y:]}"
    return text


def unread_words(marked: str) -> list[tuple[tuple[int, int], str]]:
    """The words whose reading the dictionary cannot account for (宮守《やもり》, 昂《たかぞ》). Katakana is meant."""
    text = MARKED.sub(r"\1", marked)
    return [(s, r) for s, r in _marks_in(marked)
            if not KATAKANA.match(r) and _unusual(text, s, r) and not _stem(text[slice(*s)], _bare(_loose(r)))]


def _stem(word: str, reading: str) -> bool:
    """A short verb the table has as a noun only (返り咲《ざ》く, from さき)."""
    return any(r[-1:] in "いきしちにひみり" and r[:-1] == reading for r in (_bare(_loose(r)) for r in _dictionary().get(word, [])))


def name_by_majority(marked: str, looks: list[list[str]]) -> str:
    """marked, with a long reading the dictionary cannot account for (役宮者也《やくみやーものいや》) as three of the looks list it
    one letter off (やくみやーものや) and none lists it as it was: strokes beside the print read as a letter once."""
    said = ["".join("".join(look).split()) for look in looks]
    for (a, b), reading in unread_words(marked):
        near = Counter(w for look in looks for w in {w for line in look for w in line.split()}
                       if len(w) >= 5 and w != reading and abs(len(w) - len(reading)) == 1
                       and SequenceMatcher(None, w, reading, False).ratio() >= 0.9)
        if near and near.most_common(1)[0][1] >= 3 and not any(reading in t for t in said):
            word = MARKED.sub(r"\1", marked)[a:b]
            marked = marked.replace(f"｜{word}《{reading}》", f"｜{word}《{near.most_common(1)[0][0]}》")
    return marked


def counted_marks(marked: str) -> str:
    """marked, with the ゛ or ゜ of a counter after a figure without furigana (一匹《びき》) as the word list has the two together
    (いっぴき): marks this small are where a reader slips."""
    def mended(m: re.Match) -> str:
        ways = re.findall(f"\n{m[1]}{re.escape(m[2])} (.+)", _words())
        ends = {way[-len(m[3]):] for way in ways}
        return f"{m[1]}｜{m[2]}《{ends.pop()}》" if len(ends) == 1 and _bare(min(ends)) == _bare(m[3]) != _loose(m[3]) else m[0]

    return re.sub("(?<![一-鿿》])([一二三四五六七八九十])｜([一-鿿])《([ぁ-ゖ]+)》", mended, marked)


def read_again(marked: str, nearer: str) -> str:
    """marked, with each unread word taken from nearer (another look at the same text) where that one reads all of
    it in ways the dictionary knows, and much like what was read first (やもり, みやもり): a slip, not another word."""
    text = MARKED.sub(r"\1", marked)
    marks, others = _marks_in(marked), _marks_in(nearer)

    for (a, b), reading in unread_words(marked):
        word = [(s, r) for s, r in others if s[0] < b and a < s[1]]
        whole = sum(y - x for (x, y), _ in word) == b - a
        if not whole and len(reading) < b - a and word and word[-1][0][1] == b and _loose(reading).endswith(_loose(word[-1][1])):
            if _can_read(text[slice(*word[-1][0])], _loose(word[-1][1])):
                # fewer kana than kanji, and only the end is sure (踏《ふ》 of 一歩踏《ぼふ》): the rest is better bare
                marks = [(s, r) for s, r in marks if s != (a, b)] + word[-1:]
        elif (whole and all(a <= x and y <= b for (x, y), _ in word)
                and all(_can_read(text[x:y], _loose(r)) for (x, y), r in word)
                and SequenceMatcher(None, _bare(_loose(reading)), _bare(_loose("".join(r for _, r in word)))).ratio() >= 0.5):
            marks = [(s, r) for s, r in marks if s != (a, b)] + word
    for (x, y), reading in sorted(marks, reverse=True):
        text = f"{text[:x]}｜{text[x:y]}《{reading}》{text[y:]}"
    return text


def not_said_twice(marked: str) -> str:
    """marked without a reading over Latin letters that is itself a line of the text (ヤングチャンピオン above COMICS)."""
    plain = MARKED.sub(r"\1", marked)
    return MARKED.sub(lambda m: m[1] if m[1].isascii() and len(m[2]) >= 4 and m[2] in plain else m[0], marked)


def bare_runs(marked: str) -> list[tuple[int, int]]:
    """The runs of kanji in the plain text of marked where no character has a reading."""
    on = {i for (a, b), _ in _marks_in(marked) for i in range(a, b)}
    return [m.span() for m in KANJI.finditer(MARKED.sub(r"\1", marked)) if not on & set(range(*m.span()))]


def as_beside(texts: list[str]) -> list[str]:
    """The marked texts of a page, where a word one block says in katakana (暮明《クラガリ》) is said one letter off on part
    of it in another (暮｜明《クワガリ》): a made-up reading is the same all over the page, and the whole one is right."""
    said = {word: reading for t in texts for word, reading in MARKED.findall(t)
            if len(word) >= 2 and KANJI.fullmatch(word) and len(reading) >= 3 and KATAKANA.fullmatch(reading)}

    def mended(text: str) -> str:
        for word, reading in said.items():
            for m in MARKED.finditer(text):
                before, after = word[:word.find(m[1])], word[word.find(m[1]) + len(m[1]):]
                if (m[1] != word and m[1] in word and len(m[2]) == len(reading) and sum(a != b for a, b in zip(m[2], reading)) <= 1
                        and text[:m.start()].endswith(before) and text[m.end():].startswith(after)):
                    text = f"{text[:m.start() - len(before)]}｜{word}《{reading}》{text[m.end() + len(after):]}"
                    break
        return text

    return [mended(t) for t in texts]


def name_between(marked: str, looks: Iterable[list[str]]) -> str:
    """marked, with the one name the dictionary cannot read, left bare or in part (梅《ばい》婕姉), read as what stands in the listed
    readings between those of the words before and after it, when two looks have the same there."""
    plain, marks = MARKED.sub(r"\1", marked), _marks_in(marked)
    on = {i for (a, b), _ in marks for i in range(a, b)}
    lacking = [m.span() for m in KANJI.finditer(plain) if not set(range(*m.span())) <= on]
    if len(lacking) != 1 or lacking[0][1] - lacking[0][0] < 2 or len(marks) < 3:
        return marked
    start, end = lacking[0]
    # a lone figure left bare (二面《めん》, 一匹《ぴき》残《のこ》) is printed so: no name, and its neighbours keep their own readings
    if sum(i not in on and plain[i] not in "一二三四五六七八九十百千万" for i in range(start, end)) < 2:
        return marked
    before, after = "".join(r for (_, b), r in marks if b <= start), "".join(r for (a, _), r in marks if a >= end)
    seen: set[str] = set()
    for look in looks:
        all_said = "".join("".join(look).split())
        said = all_said[len(before):len(all_said) - len(after)]
        if before + said + after != all_said or not re.fullmatch("[ぁ-ゖー]+", said) or not end - start < len(said) <= 4 * (end - start):
            continue
        if said in seen:
            for (a, b), reading in sorted([*(m for m in marks if m[0][1] <= start or m[0][0] >= end), ((start, end), said)], reverse=True):
                plain = f"{plain[:a]}｜{plain[a:b]}《{reading}》{plain[b:]}"
            return plain
        seen.add(said)
    return marked


def seen_twice(marked: str, first: list[str], second: list[str], elsewhere: set[str]) -> str:
    """marked, with the runs of kanji it left bare read as two more looks at the block both list them. A run is filled
    whole or not at all. A name the dictionary cannot read (董野《すみれの》) takes the one reading that is listed when
    it is the only run left, and no other block of the page (elsewhere) has that reading."""
    text, bare = MARKED.sub(r"\1", marked), bare_runs(marked)

    def voiced(reading: str) -> str:
        """さく over 探: no way to say it, and さぐ is the only one that differs in ゛ and ゜ alone."""
        words = [text[a:b] for a, b in bare]
        if len(reading) < 2 or any(_can_read(w, _loose(reading)) for w in words):
            return reading
        near = {said for w in words if len(w) == 1 for said in _dictionary().get(w, []) if _bare(said) == _bare(reading)}
        return near.pop() if len(near) == 1 else reading

    first, second = ([voiced(r) for r in listed] for listed in (first, second))
    looks = [_marks_in(attach(text, listed, lambda: text, None, lambda: [])) for listed in (first, second)]
    marks = _marks_in(marked)
    for a, b in bare:
        run = [(s, r) for s, r in looks[0] if s[0] < b and a < s[1]]
        if (run and all(m in looks[1] for m in run) and min(s[0] for s, _ in run) == a
                and max(s[1] for s, _ in run) >= b and sum(y - x for (x, y), _ in run) >= b - a):
            marks += run
    left = [r for r in first if r not in {r for _, r in marks}]

    def leftover(look: list[str]) -> str:
        said = "".join("".join(look).split())                           # set wide, ち か ら over 能力 is three pieces
        for piece in [r for _, r in marks] + KANJI.findall(text):
            said = said.replace(piece, "", 1)
        return said

    rest = leftover(first)
    same = first == second or rest == leftover(second)                  # the words already read may be listed or not
    if rest and same:                                        # きとういちろう is さとういちろう again, not for 超人
        left = [] if any(SequenceMatcher(None, rest, r).ratio() >= 0.7 for _, r in marks) else [rest]
    if (len(bare) == 1 and not any(s[0] < bare[0][1] and bare[0][0] < s[1] for s, _ in looks[0]) and bare[0][1] - bare[0][0] >= 2 and same
            and len(left) == 1 and left[0] not in elsewhere and len(left[0]) > bare[0][1] - bare[0][0]
            and all("ぁ" <= c <= "ゖ" for c in left[0])):
        marks.append((bare[0], left[0]))
    for (x, y), reading in sorted(marks, reverse=True):
        text = f"{text[:x]}｜{text[x:y]}《{reading}》{text[y:]}"
    return text


def accounted(text: str) -> int:
    """How many characters of marked text carry a reading the dictionary knows for them."""
    return sum(len(m[1]) for m in MARKED.finditer(text) if _can_read(m[1], _loose(m[2])))


@lru_cache(maxsize=65536)
def _can_read_bare(word: str, target: str) -> bool:
    """Whether the kanji of word can sound like target ignoring voicing marks (dakuten/handakuten)."""
    seen: set[tuple[int, int]] = set()

    def fits(i: int, j: int) -> bool:
        if i == len(word):
            return j == len(target)
        if (i, j) in seen:
            return False
        seen.add((i, j))
        kanji = word[i - 1] if word[i] == "々" and i else word[i]
        return any(target.startswith(_bare(shape), j) and fits(i + 1, j + len(_bare(shape)))
                   for shape in _shapes(kanji, i > 0, i < len(word) - 1))

    return fits(0, 0)


@lru_cache(maxsize=65536)
def _can_read_near(word: str, target: str) -> bool:
    """Whether word can read within one kana typo of target (modulo voicing marks)."""
    if len(target) < 2 or len(word) > 3:
        return False
    if any(_near_typo(r, target) for r in KNOWN_COMPOUNDS.get(word, ())):
        return True
    prefixes: set[str] = {""}
    for i, ch in enumerate(word):
        kanji = word[i - 1] if ch == "々" and i else ch
        bare_shapes = sorted({_bare(s) for s in _shapes(kanji, i > 0, i < len(word) - 1)})
        if not bare_shapes:
            return False
        rem = len(word) - 1 - i
        max_len = len(target) + 1 - rem
        prefixes = {p + s for p in prefixes for s in bare_shapes if len(p) + len(s) <= max_len}
        if not prefixes:
            return False
    return any(len(target) - 1 <= len(r) <= len(target) + 1 and _near_typo(r, target) for r in prefixes)


def _unusual(text: str, span: tuple[int, int], reading: str) -> bool:
    """Whether the dictionary knows every kanji there and none of them can be read this way."""
    base = text[span[0]:span[1]]
    return all(c == "々" or c in _dictionary() for c in base) and not _can_read(base, _loose(reading))


def _believable(text: str, found: list, located: Callable[[], str],
                again: Callable[[], list[str]] | None, trusted: set = frozenset(),
                strips: Callable[[], str] | None = None) -> list:
    """Drop the readings with nothing behind them: the dictionary does not know them for their kanji, the first
    method sees no small print there, and a closer look by the furigana model (again) reads something else. It
    now and then invents one, and an invented one rarely comes out the same twice. Where the closer look reads
    something the dictionary does know for those kanji, the first look had misread it: that is taken instead."""
    def unknown(span: tuple[int, int], reading: str) -> bool:
        return span not in trusted and _unusual(text, span, reading)

    if not any(unknown(span, reading) for span, _, reading in found):
        # small print stands by a trusted reading, so it stays, but a closer look may still correct it (かんき, かんべき)
        if again and any(_unusual(text, span, reading) for span, _, reading in found):
            return _settled(text, found, _listed_words(again(), text), partial(_unusual, text))
        return found
    seen = [span for span, _ in _marks_in(located())]
    doubted = [(span, reading) for span, _, reading in found
               if unknown(span, reading) and not any(a < span[1] and span[0] < b for a, b in seen)]
    odd = any(unknown(span, reading) and not KATAKANA.match(reading) for span, _, reading in found)
    closer = _listed_words(again(), text) if (doubted or odd) and again else []
    repeated = _loose("".join(closer))
    used = {_loose(reading) for _, _, reading in found}
    if closer:
        found = _settled(text, found, closer, partial(_unusual, text))
    if strips:
        found = _with_tsu(text, found, unknown, strips)
        found = _outvoted(text, found, _loose("".join(closer)), strips)
    kept = []
    for span, k, reading in found:
        # one kana for several kanji with no print to be seen (独裁化《な》) is invented, however often it is repeated
        alone = len(reading) == 1 and span[1] - span[0] > 1
        if (span, reading) not in doubted or (_loose(reading) in repeated and not alone):
            kept.append((span, k, reading))
            continue
        better = next((w for w in closer if _loose(w) not in used and _can_read(text[span[0]:span[1]], _loose(w))), None)
        if better:
            kept.append((span, k, better))
    return kept


def _bare(reading: str) -> str:
    """reading without its dakuten and handakuten: ぱ and ば as は."""
    plain = unicodedata.normalize("NFD", _loose(reading))
    return plain.replace("\u3099", "").replace("\u309a", "")


def _adds_tsu(better: str, reading: str) -> bool:
    """better is reading with a っ or つ it had dropped (くがえ, くつがえ): the voicing marks may differ too."""
    a, b = _bare(better), _bare(reading)
    return len(a) > len(b) and a.replace("つ", "") == b.replace("つ", "")


def _near_typo(a: str, b: str) -> bool:
    """Whether a and b agree modulo voicing marks, a dropped っ/つ, or a single-kana visual typo."""
    ba, bb = _bare(a), _bare(b)
    if ba == bb or _adds_tsu(a, b):
        return True
    if abs(len(ba) - len(bb)) > 1 or min(len(ba), len(bb)) < 2:
        return False
    ratio = difflib.SequenceMatcher(None, ba, bb, autojunk=False).ratio()
    return ratio >= 0.5 and (any(x == y for x, y in zip(ba, bb)) or ratio > 0.5)


def _closer_candidates(closer: list[str]) -> list[str]:
    """Single tokens plus adjacent 2-token joins (e.g. ['にゅう', 'しゅ'] -> 'にゅうしゅ')."""
    return list(closer) + [a + b for a, b in zip(closer, closer[1:])]


def _with_tsu(text: str, found: list, unknown: Callable, strips: Callable[[], str]) -> list:
    """A reading still unknown that a っ somewhere, or other voicing marks, would make known (おしゃ or おつじゃ over
    仰): the strips are read, and their reading of the same characters is taken if it differs by just that. Nothing is
    written that no look saw."""
    out = list(found)
    for span, k, reading in found:
        base, sound = text[span[0]:span[1]], _loose(reading)
        if not unknown(span, reading) or not (
                _can_read_bare(base, _bare(reading))
                or any(_can_read(base, sound[:i] + "つ" + sound[i:]) for i in range(len(sound) + 1))):
            continue
        seen = dict(_marks_in(strips())).get(span)
        if seen and (_adds_tsu(seen, reading) or _bare(seen) == _bare(reading)) and _can_read(base, _loose(seen)):
            out = [(s, j, seen if (s, j) == (span, k) else r) for s, j, r in out]
    return out


def _whole_name(text: str, found: list) -> list:
    """An author's own reading (マキア over 真姫亜) laid over all but one kanji of a word: it is the whole word's."""
    out = []
    for span, k, reading in found:
        a, b = next((m.span() for m in KANJI.finditer(text) if m.start() <= span[0] and span[1] <= m.end()), span)
        alone = not any(s != span and s[0] < b and a < s[1] for s, _, _ in found)
        listed = map(_loose, re.findall(f"\n{re.escape(text[span[0]:span[1]])} (.+)", _words()))   # 美味《うま》
        if alone and b - a == span[1] - span[0] + 1 >= 2 and _unusual(text, span, reading) and _loose(reading) not in listed:
            span = (a, b)
        out.append((span, k, reading))
    return out


def _outvoted(text: str, found: list, repeated: str, strips: Callable[[], str]) -> list:
    """Kana the dictionary does not know for their kanji (たんいん over 全員), where the strip over those very kanji reads
    about as many that it does know (ぜんいん), or the same but for voicing as the closer look: that is taken.
    Not when the strip only lost some of the kana (かな of 叶《かなえ》, a name)."""
    out = []
    for span, k, reading in found:
        base = text[span[0]:span[1]]
        if _unusual(text, span, reading) and not KATAKANA.match(reading):
            seen = dict(_marks_in(strips())).get(span, "")
            if _loose(seen) not in _loose(reading) and abs(len(seen) - len(reading)) <= 1 and (
                    _can_read(base, _loose(seen)) or _bare(seen) == _bare(reading) and _loose(seen) in repeated):
                reading = seen
        out.append((span, k, reading))
    return out


def _settled(text: str, found: list, closer: list[str], unknown: Callable) -> list:
    """Readings the dictionary does not know, where the closer look reads the same (modulo voicing/single-kana
    typo when not confirmed by the closer look) in a way the dictionary knows."""
    out = list(found)
    repeated = _loose("".join(closer))
    cands = _closer_candidates(closer)
    cand_counts = Counter(_loose(w) for w in cands)
    for span, k, reading in found:
        if not unknown(span, reading):
            continue
        word = next((m.span() for m in KANJI.finditer(text) if m.start() <= span[0] and span[1] <= m.end()), span)
        other_counts = Counter(_loose(r) for s, j, r in out if (s, j) != (span, k))
        same = next((w for w in cands if (_bare(w) == _bare(reading) or _adds_tsu(w, reading))
                     and _can_read(text[span[0]:span[1]], _loose(w))), None)
        if not same and _loose(reading) not in repeated and not KATAKANA.match(reading):
            same = next((w for w in cands if _near_typo(w, reading)
                         and cand_counts[_loose(w)] > other_counts[_loose(w)]
                         and _can_read(text[span[0]:span[1]], _loose(w))), None)
        if same:
            out = [(s, j, same if (s, j) == (span, k) else r) for s, j, r in out]
            continue
        size = word[1] - word[0]
        for i in range(len(closer) - size + 1):
            pieces = closer[i:i + size]
            if _bare("".join(pieces)) == _bare(reading) and all(
                    _can_read(text[word[0] + n], _loose(piece)) for n, piece in enumerate(pieces)):
                out = [f for f in out if not (word[0] < f[0][1] and f[0][0] < word[1])] + [(word, k, "".join(pieces))]
                break
    return sorted(out, key=lambda f: f[0])


def _loose(reading: str) -> str:
    """For comparing two readings: katakana as hiragana, small kana as large."""
    plain = "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in reading)
    return plain.translate(str.maketrans("ぁぃぅぇぉっゃゅょゎ", "あいうえおつやゆよわ"))


def spots(page: Image.Image, gray: np.ndarray, box: tuple, text: str,
          read: Callable[[Any], str]) -> list[tuple[int, int]]:
    """The stretches of kanji in text that have small print beside them, in reading order. The print is not
    read, so it may be far fainter than the reader could manage: ink is whatever stands out from the paper."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    inside = gray[y1:y2, x1:x2]
    if not inside.size:
        return []
    level = int(min(205, max(140, np.percentile(inside, 75) - 45)))       # under the paper, or its screentone
    flat = x2 - x1 > FLAT_LINE * (y2 - y1)
    height = gray.shape[0]
    raw_seen = np.rot90(gray, -1) if flat else gray
    seen = np.where(raw_seen < level, 0, 255).astype(np.uint8)
    target_box = (height - y2, x1, height - y1, x2) if flat else box
    columns, small = strips(seen, target_box, allow_half=not flat)
    if not flat and not small and level > 140:
        raw_cols, raw_small = _raw_single_strips(raw_seen, target_box)
        if raw_small:
            columns, small, seen = raw_cols, raw_small, raw_seen
    if not columns or not small or not units(text):
        return []

    def printed(r: tuple) -> tuple:
        return (r[1], height - r[2], r[3], height - r[0]) if flat else r

    def read_column(c: tuple) -> str:
        return read(page.crop(printed((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3))))

    read_column.gray = seen
    if getattr(read, "many", None) is not None:
        read_column.many = lambda cols: _read_all(read, [page.crop(printed((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3))) for c in cols])
    if len(columns) > 1:
        columns, parts, small = _regroup(columns, small, text, read_column)
    else:
        parts = [text]
    matched = difflib.SequenceMatcher(None, "".join(parts), text, autojunk=False).get_matching_blocks()

    def in_text(i: int) -> int | None:
        return next((b + i - a for a, b, size in matched if a <= i < a + size), None)

    covered: set[int] = set()
    for rect, number in small:
        part, column = parts[number], columns[number]
        cells = units(part)
        if not cells:
            continue
        pitch = max(1.0, (column[3] - column[1]) / len(cells))
        first = max(0, int((rect[1] - column[1]) / pitch + 0.4))
        last = min(len(cells), int((rect[3] - column[1]) / pitch + 0.6))
        for k in range(first, max(last, first + 1)):
            if k < len(cells) and (KANJI.match(part[cells[k][0]]) or KATA_WORD.match(part, cells[k][0])):
                at = in_text(sum(len(p) for p in parts[:number]) + cells[k][0])
                if at is not None:
                    covered.add(at)
    found: list[list[int]] = []
    for at in sorted(covered):
        # kana spread wide over a long word leave a character between them untouched
        if found and at - found[-1][1] <= 1 and KANJI.fullmatch(text[found[-1][0]:at + 1]):
            found[-1][1] = at + 1
        else:
            found.append([at, at + 1])
    for run in KANJI.finditer(text):                    # a two-kanji word is read as a whole
        if run.end() - run.start() == 2:
            for span in found:
                if span[0] < run.end() and run.start() < span[1]:
                    span[0], span[1] = min(span[0], run.start()), max(span[1], run.end())
    for run in KATA_WORD.finditer(text):
        hit = [span for span in found if span[0] < run.end() and run.start() < span[1]]
        if hit:
            found = [span for span in found if span not in hit]
            found.append([run.start(), run.end()])
    return sorted((a, b) for a, b in found)


def sizes_apart(gray: np.ndarray, box: tuple) -> int | None:
    """Where, on the page, to cut an upright block whose left columns are printed much smaller than the right one (the
    credits of a cover: 理央 beside 原案・監修), or None. Furigana does not count: it stands to the right of its text."""
    x1, y1, x2, y2 = (max(0, int(v)) for v in box[:4])
    patch = gray[y1:y2, x1:x2]
    if patch.shape[1] < 30 or patch.shape[1] >= 1.5 * patch.shape[0]:
        return None
    low, high = np.percentile(patch, 2), np.percentile(patch, 98)
    if high - low < 80:
        return None
    ink = patch < (low + high) / 2
    ink = ~ink if ink.mean() > 0.5 else ink
    columns: list[list[int]] = []
    for x in np.flatnonzero(ink.sum(0) >= max(1, 0.01 * len(ink))):
        if columns and x - columns[-1][1] <= 2:                       # the loose strokes of 川 are one column
            columns[-1][1] = int(x) + 1
        else:
            columns.append([int(x), int(x) + 1])
    tall = {a: np.ptp(np.flatnonzero(ink[:, a:b].any(1))) + 1 for a, b in columns}
    wide = max((b - a for a, b in columns), default=0)
    large = [(a, b) for a, b in columns if b - a >= 0.8 * wide]
    small = [b for a, b in columns if 0.3 * wide <= b - a <= 0.6 * wide and tall[a] >= 5 * (b - a) and b <= large[0][0]]
    if not small or max(tall[a] for a, _ in large) < 1.5 * wide:
        return None
    return x1 + (max(small) + large[0][0]) // 2


def by_columns(page: Image.Image, gray: np.ndarray, box: tuple, read: Callable[[Any], str]) -> str:
    """What a reader of single lines sees in an upright block, column by column from the right."""
    return "".join(read(page.crop((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3)))
                   for c in sorted(strips(gray, box)[0], key=lambda c: -c[0]))


def annotate(page: Image.Image, gray: np.ndarray, box: tuple, text: str, read: Callable[[Any], str]) -> str:
    """text of the block at box, with the readings printed beside it."""
    flat = box[2] - box[0] > FLAT_LINE * (box[3] - box[1])
    height = gray.shape[0]
    seen = np.rot90(gray, -1) if flat else gray                  # turned a quarter: above becomes right
    columns, small = strips(seen, (height - box[3], box[0], height - box[1], box[2]) if flat else box, allow_half=not flat)

    def printed(r: tuple) -> tuple:
        return (r[1], height - r[2], r[3], height - r[0]) if flat else r

    if not columns or not units(text):
        return text

    def read_column(c: tuple) -> str:
        return read(page.crop(printed((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3))))

    read_column.gray = seen
    if getattr(read, "many", None) is not None:
        read_column.many = lambda cols: _read_all(read, [page.crop(printed((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3))) for c in cols])
    if len(columns) > 1:
        columns, parts, small = _regroup(columns, small, text, read_column)
    else:
        parts = [text]
    if not small:
        return text
    # Each reading is placed within its own column's text, then carried over to the block's text: placed on the
    # whole block, a run of kanji going on into the next column would take it.
    matched = difflib.SequenceMatcher(None, "".join(parts), text, autojunk=False).get_matching_blocks()

    def in_text(i: int) -> int | None:
        return next((b + i - a for a, b, size in matched if a <= i < a + size), None)

    raw_readings = _read_all(read, [_enlarged(page, printed(rect), flat) for rect, _ in small])
    found = []
    for (rect, number), raw in zip(small, raw_readings):
        reading = clean(raw)
        if _doubtful(reading):
            reading = _second_looks(page, printed(rect), flat, reading, read)
        part = parts[number]
        # no reading, or a piece of the main text itself taken for a strip
        if not reading or not units(part) or (len(reading) >= 3 and reading in text):
            continue
        a, b = place(part, [columns[number]], [len(units(part))], rect, 0)
        if not any(c.isalpha() for c in part[a:b]):              # punctuation has no reading
            continue
        before = sum(len(p) for p in parts[:number])
        first, last = in_text(before + a), in_text(before + b - 1)
        if first is not None and last is not None and last >= first:
            found.append(((first, last + 1), rect[1], reading))
    return mark(text, found)


def box_with_furigana(gray: np.ndarray, box: tuple, text: str,
                      neighbours: list[tuple] | tuple[tuple, ...] = (), flat: bool | None = None) -> tuple:
    """Grow a box on its furigana side (right for vertical text, top for horizontal) so the drawn frame
    encloses the small readings too, whether or not they were read: only the small print measured beside the
    columns counts. Never crosses halfway into a neighbouring text box. Left untouched when text has neither a
    reading nor a kanji to carry one; a horizontal line is only grown when text does carry readings.
    flat says the writing is horizontal; left out, it is judged from the shape."""
    marked = MARKED.search(text) is not None
    if not marked and not HAS_RUBY_BASE.search(text):
        return box
    x1, y1, x2, y2 = (int(round(v)) for v in box[:4])
    height, width = gray.shape[:2]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(width, x2), min(height, y2)
    inside = gray[y1:y2, x1:x2]
    if not inside.size:
        return box
    level = int(min(205, max(140, np.percentile(inside, 75) - 45)))
    if flat is None:
        flat = x2 - x1 > FLAT_LINE * (y2 - y1)
    if flat and not marked:
        return box
    raw_seen = np.rot90(gray, -1) if flat else gray
    seen = np.where(raw_seen < level, 0, 255).astype(np.uint8)
    target_box = (height - y2, x1, height - y1, x2) if flat else (x1, y1, x2, y2)
    columns, small = strips(seen, target_box, allow_half=not flat)
    if not flat and not small and level > 140:
        raw_cols, raw_small = _raw_single_strips(raw_seen, target_box)
        if raw_small:
            columns, small = raw_cols, raw_small

    def printed(r: tuple) -> tuple:
        return (r[1], height - r[2], r[3], height - r[0]) if flat else r

    pad = 2
    if not flat:
        limit = width
        for other in neighbours:
            ox1, oy1, ox2, oy2 = other[:4]
            if ox1 >= x2 - 2 and min(y2, oy2) > max(y1, oy1):
                limit = min(limit, int((x2 + ox1) / 2))
        # some room past the measured edge: a kana's voicing marks can fall outside it
        reach = max((r[2] + max(pad, (r[2] - r[0]) // 4) for r, _ in small if r[2] <= limit + pad), default=x2)
        touching = False                               # furigana set so close that it was counted with its column
        first_mark = MARKED.search(text)
        col0_has_furi = False
        if first_mark and columns:
            plain = MARKED.sub(r"\1", text)
            m_pos = first_mark.start()
            heights = [max(1, o[3] - o[1]) for o in columns]
            col0_has_furi = m_pos + 0.5 <= len(plain) * heights[0] / sum(heights)
        for c in columns:
            others = sorted(o[2] - o[0] for o in columns if o != c)
            if not others:
                continue
            med = others[len(others) // 2]
            if not (c[2] - c[0] >= 1.25 * med and c[0] < x2 < c[2] <= limit + pad):
                continue
            # such a column is wider than the rest, and only a sliver of it lies outside: more is art or a screen
            if c[2] - x2 <= (c[2] - c[0]) // 6:
                reach, touching = max(reach, c[2] + pad), True
            elif col0_has_furi and c == columns[0] and c[2] - c[0] <= 2.3 * med and c[2] - x2 <= int(0.85 * med):
                # furigana stuck on the right side past x2 (e.g. merged at bright level): accept only when
                # _stuck() cuts a kana-width strip right outside x2
                split = _stuck(seen, c, med)
                if split:
                    for s in split[1]:
                        if s[0] >= x2 - max(4, 3 * (s[2] - s[0]) // 4) and s[2] > x2 and s[2] <= limit + pad:
                            reach, touching = max(reach, s[2] + max(pad, (s[2] - s[0]) // 4)), True
        if marked and not columns:
            # A tight 1-column box (e.g. two large kanji) has w ≈ x2 - x1, so strips() filters its own glyphs out.
            # Scan the narrow margin right of x2 for the separated furigana band.
            span = min(limit, x2 + max(12, int(0.65 * (x2 - x1))))
            if span > x2:
                band = gray[max(0, y1 - 2):min(height, y2 + 2), x2:span] < level
                if (gray[y1:y2, x1:x2] < 128).mean() > 0.55:
                    band = ~band
                ink_cols = band.any(axis=0)
                runs = _runs(ink_cols, 1)
                if runs:
                    # Skip strokes touching x2 (tail of main kanji) if separated from a small furigana band
                    pick = runs[1] if len(runs) > 1 and runs[0][0] == 0 and runs[0][1] <= 3 else runs[0]
                    if pick[1] < span - x2 or pick[1] - pick[0] <= int(0.55 * (x2 - x1)):
                        reach = max(reach, x2 + pick[1] + pad)
        new_x2 = min(limit, max(x2, reach)) if reach > x2 else x2
        if marked and new_x2 == x2 and x2 - x1 > y2 - y1:
            # readings, nothing beside it and wider than tall: horizontal lines with their kana above
            return box_with_furigana(gray, box, text, neighbours, flat=True)
        # its last kana may hang a little past the letters too
        new_y1, new_y2 = (max(0, y1 - 2 * pad), min(height, y2 + 2 * pad)) if touching else (y1, y2)
        for r, _ in small:
            pr = printed(r)
            if pr[2] <= limit + pad and pr[0] >= x1 - pad:
                new_y1 = max(0, min(new_y1, pr[1] - pad))
                new_y2 = min(height, max(new_y2, pr[3] + pad))
        return (x1, new_y1, new_x2, new_y2, *box[4:])
    else:
        limit = 0
        for other in neighbours:
            ox1, oy1, ox2, oy2 = other[:4]
            if oy2 <= y1 + 2 and min(x2, ox2) > max(x1, ox1):
                limit = max(limit, int((y1 + oy2) / 2))
        candidates = [printed(r) for r, _ in small] + [printed(c) for c in columns]
        reach = min((r[1] for r in candidates if r[1] >= limit - pad), default=y1)
        if reach < y1:
            new_y1 = max(limit, min(y1, reach - pad))
        elif candidates and reach > y1 + 2 * pad:
            strip = gray[y1:max(y1, reach - pad), x1:x2]
            dark_box = (inside < 128).mean() > 0.55
            ink_share = float((strip >= 180).mean() if dark_box else (strip < 140).mean()) if strip.size else 1.0
            new_y1 = min(y2 - 8, reach - pad) if ink_share < 0.01 else y1
        else:
            new_y1 = y1
        left_lim, right_lim = 0, width
        for other in neighbours:
            ox1, oy1, ox2, oy2 = other[:4]
            if min(y2, oy2) > max(new_y1, oy1):
                if ox2 <= x1 + 2:
                    left_lim = max(left_lim, int((ox2 + x1) / 2))
                if ox1 >= x2 - 2:
                    right_lim = min(right_lim, int((x2 + ox1) / 2))
        new_x1, new_x2 = x1, x2
        main_rows = gray[max(0, y1 + max(2, (y2 - y1) // 6)):min(height, y2), :]
        if main_rows.size:
            dark_box = (inside < 128).mean() > 0.55
            ink_line = (main_rows >= 180) if dark_box else (main_rows < level)
            cols_ink = ink_line.any(axis=0)
            if x1 > left_lim and x1 < width and cols_ink[min(width - 1, x1)] and cols_ink[x1 - 1]:
                cx = x1 - 1
                while cx > max(left_lim, x1 - 6) and cols_ink[cx - 1]:
                    cx -= 1
                new_x1 = max(left_lim, max(x1 - 6, cx - pad))
            if 0 < x2 < right_lim and cols_ink[x2 - 1] and cols_ink[x2]:
                cx = x2
                while cx + 1 < min(right_lim, x2 + 6) and cols_ink[cx + 1]:
                    cx += 1
                new_x2 = min(right_lim, min(x2 + 6, cx + 1 + pad))
        for r, _ in small:
            pr = printed(r)
            if pr[1] >= limit - pad and pr[3] <= y2 + pad:
                new_x1 = max(left_lim, min(new_x1, pr[0] - pad))
                new_x2 = min(right_lim, max(new_x2, pr[2] + pad))
        return (new_x1, new_y1, new_x2, y2, *box[4:])
