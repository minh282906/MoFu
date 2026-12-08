"""Printed furigana: find the small strips beside the columns of a text block, read each with the same
reader as the main text, and write it over the characters it stands beside, as ｜base《reading》.

Only vertical text. A strip belongs to the column on its left; its height says which characters."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image

KANJI = re.compile(r"[一-鿿㐀-䶿々]+")
KANA = re.compile(r"^[ぁ-ゟ゠-ヿー・]+$")
UNIT = re.compile(r"[.…・]{2,}|[!?！？]{2,}|.", re.S)   # pieces that each take about one character cell


def _runs(filled: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """[(start, end)] of the True stretches, joining those no further apart than gap."""
    found: list[list[int]] = []
    for i in np.flatnonzero(filled):
        if found and i - found[-1][1] <= gap:
            found[-1][1] = i + 1
        else:
            found.append([i, i + 1])
    return [(int(a), int(b)) for a, b in found]


def strips(gray: np.ndarray, box: tuple) -> tuple[list[tuple], list[tuple]]:
    """(columns right to left, [(rect of small text, number of its column)]) of a block of vertical text."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    if x2 - x1 > 2.5 * (y2 - y1) or gray[y1:y2, x1:x2].size == 0:
        return [], []                                            # a horizontal line

    def inked(extra: int):
        left, top = max(0, x1 - 2), max(0, y1 - 2)
        ink = (gray[top:min(gray.shape[0], y2 + 2), left:min(gray.shape[1], x2 + extra)] < 140).astype(np.uint8)
        if (gray[y1:y2, x1:x2] < 128).mean() > 0.55:
            ink = 1 - ink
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
    for match in KANJI.finditer(text):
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
        joined[span] = joined.get(span, "") + reading
    limit = len(text)
    for (a, b), reading in sorted(joined.items(), reverse=True):
        if b <= limit:
            text = f"{text[:a]}｜{text[a:b]}《{reading}》{text[b:]}"
            limit = a
    return text


def _enlarged(page: Image.Image, rect: tuple) -> Image.Image:
    pad = max(3, (rect[2] - rect[0]) // 5)
    crop = page.crop((rect[0] - 1, rect[1] - pad, rect[2] + 1, rect[3] + pad))
    scale = max(1.0, 96 / max(1, crop.width))
    crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (crop.width + 32, crop.height + 32), "white")
    canvas.paste(crop, (16, 16))
    return canvas


def annotate(page: Image.Image, gray: np.ndarray, box: tuple, text: str, read: Callable[[Any], str]) -> str:
    """text of the block at box, with the readings printed beside it."""
    columns, small = strips(gray, box)
    if not small or not units(text):
        return text
    if len(columns) > 1:                                         # how the text splits over the columns
        lengths = [max(1, len(units(read(page.crop((c[0] - 3, c[1] - 3, c[2] + 1, c[3] + 3)))))) for c in columns]
    else:
        lengths = [len(units(text))]
    found = []
    for rect, number in small:
        reading = unicodedata.normalize("NFC", read(_enlarged(page, rect))).replace("゙", "").replace("゚", "")
        # not kana, or a piece of the main text itself taken for a strip
        if KANA.match(reading) and not (len(reading) >= 3 and reading in text):
            found.append((place(text, columns, lengths, rect, number), rect[1], reading))
    return mark(text, found)
