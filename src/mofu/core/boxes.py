"""Which of the detector's boxes are text blocks, how they are cropped and in what order they are
read. Plain geometry on (x1, y1, x2, y2, ...) tuples: no models needed."""

from __future__ import annotations

from difflib import SequenceMatcher

import numpy as np

from mofu.core import panels as layout

NESTED_SHARE = 0.8             # a box lying this much inside a larger one is the same text again
DOUBTED_SHARE = 0.65           # up to this it may still be two passages, one of which has its own box
WEAK_SHARE = 0.5               # an outer box this much less certain than the inner one is the stray
SAME_EFFECT = 0.5              # two sound-effect boxes sharing this much of the smaller are one effect
CLIPPED = 0.2                  # sharing this much with a surer one ...
WEAK_CLIP = 0.6                # ... while this much less certain: a stray
WEAK_GROW = 1.8                # deep weak overlaps (>= SAME_EFFECT) still merge when union area grows modestly
WEAK_PART = 0.7                # only merge a weak tail smaller than 70% of the main box (ignores sloppy duplicates)
LUMP_CONF = 0.55               # a text box less sure than this ...
LUMP_PARTS = 3                 # ... over this many separate boxes of the second detector is several blocks
TEXT_CLASS = 0                 # class 1 is sound effects, which are left out
CONTACT_MAX_PAD = 40.0         # cap crop padding in pixels so large text blocks do not pull in wide margins


def area(box: tuple) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def overlap_area(a: tuple, b: tuple) -> float:
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def drop_nested(found: list[tuple]) -> list[tuple]:
    """From [(x1, y1, x2, y2, confidence)], one box per block. When one box lies inside another, the larger
    stays (the smaller is part of the same text), unless the model hardly believes in the larger one: then it
    is a stray box around good text and goes instead."""
    boxes = sorted(found, key=area, reverse=True)
    gone: set[int] = set()
    for i, big in enumerate(boxes):
        if i in gone:
            continue
        if big[4] < 0.70:
            vchildren = [
                boxes[j] for j in range(i + 1, len(boxes))
                if j not in gone
                and overlap_area(big, boxes[j]) >= NESTED_SHARE * area(boxes[j])
                and boxes[j][4] >= 0.80 * big[4]
                and (boxes[j][3] - boxes[j][1]) > 3.0 * max(1.0, boxes[j][2] - boxes[j][0])
            ]
            sep: list[tuple] = []
            for vc in sorted(vchildren, key=lambda b: b[0]):
                if all(overlap_area(vc, s) == 0 for s in sep):
                    sep.append(vc)
            if len(sep) >= 2 and all(
                curr[0] - prev[2] >= 0.5 * min(prev[2] - prev[0], curr[2] - curr[0])
                for prev, curr in zip(sep, sep[1:])
            ):
                gone.add(i)
                continue
        for j in range(i + 1, len(boxes)):
            small = boxes[j]
            if i in gone or j in gone or overlap_area(big, small) < NESTED_SHARE * area(small):
                continue
            if (rest := _rest_beside(big, small)) and big[4] < DOUBTED_SHARE * small[4] and big[4] >= WEAK_SHARE * small[4]:
                boxes[i] = big = rest                  # two passages in one box, one of them also has its own
                continue
            gone.add(i if big[4] < WEAK_SHARE * small[4] else j)
    return parted_columns([box[:4] for k, box in enumerate(boxes) if k not in gone])


def _rest_beside(big: tuple, small: tuple) -> tuple | None:
    """What is left of big beside small, an upright block as high as it along one of its sides."""
    x1, y1, x2, y2 = big[:4]
    wide = x2 - x1
    if small[3] - small[1] < 1.5 * (small[2] - small[0]) or min(y2, small[3]) - max(y1, small[1]) < 0.85 * (y2 - y1):
        return None
    left, right = small[0] - x1, x2 - small[2]
    if max(left, right) < 0.35 * wide or min(left, right) > 0.1 * wide:
        return None
    return (x1, y1, small[0], *big[3:]) if left > right else (small[2], *big[1:])


def parted_columns(boxes: list[tuple]) -> list[tuple]:
    """boxes, where two that share a column have it once: two pieces of one column become one box, and a box that
    reaches over half of the upright block beside it, which has its own box, stops short of that."""
    out = list(boxes)
    for i in range(len(out)):
        for j in range(len(out)):
            a, b = out[i], out[j]
            if i == j or not a or not b or overlap_area(a, b) < 0.5 * area(b):
                continue
            wide, tall = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
            if all(c[3] - c[1] >= 2.5 * (c[2] - c[0]) and wide >= 0.75 * (c[2] - c[0]) for c in (a, b)):
                out[i], out[j] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])), ()
            elif b[3] - b[1] >= 1.5 * (b[2] - b[0]) and tall >= 0.9 * (b[3] - b[1]) and wide <= 0.4 * (a[2] - a[0]):
                if b[0] < a[0]:
                    out[i] = (b[2], *a[1:])
                elif b[2] > a[2]:
                    out[i] = (*a[:2], b[0], a[3])
    return [b for b in out if b]


def even_columns(gray: np.ndarray, box: tuple) -> list[tuple[int, int]]:
    """[(left, right)] of the columns in box, left to right, when they are of one size, start level and stand evenly
    apart, as in one printed passage; [] otherwise (furigana, an outline or a wider gap between two speeches)."""
    x1, y1, x2, y2 = (int(max(0, v)) for v in box[:4])
    ink = gray[y1:y2, x1:x2] < 140
    if not ink.size or ink.mean() > 0.4:
        return []
    edges = np.flatnonzero(np.diff(np.r_[0, ink.any(axis=0).astype(np.int8), 0]))
    columns = [(int(s), int(e)) for s, e in zip(edges[::2], edges[1::2])]
    if len(columns) < 4:
        return []
    size = float(np.median([e - s for s, e in columns]))
    steps = np.diff([(s + e) / 2 for s, e in columns])
    tops = [int(np.argmax(ink[:, s:e].any(axis=1))) for s, e in columns]
    if (size < 6 or any(not 0.7 * size <= e - s <= 1.4 * size for s, e in columns)
            or np.ptp(steps) > 0.2 * np.median(steps) or np.ptp(tops) > 1.2 * size):
        return []
    return [(x1 + s, x1 + e) for s, e in columns]


def level_line_apart(box: tuple, lines: list[tuple]) -> list[tuple]:
    """[upper, lower] of an upright box that holds one upright line and one level line (a publisher under the author on
    a spine) more than a letter apart; [] otherwise. The lines are seen even where a drawing fills the gap."""
    if box[3] - box[1] < 2.5 * (box[2] - box[0]):
        return []
    held = [q for q in lines if overlap_area(box, q) >= 0.7 * area(q)]
    if len(held) != 2:
        return []
    upper, lower = sorted(held, key=lambda q: q[1])
    level, upright = sorted(held, key=lambda q: (q[3] - q[1]) / max(1, q[2] - q[0]))
    letter = max(upright[2] - upright[0], level[3] - level[1])
    if (level[2] - level[0] < 1.4 * (level[3] - level[1]) or upright[3] - upright[1] < 2.5 * (upright[2] - upright[0])
            or lower[1] - upper[3] < 0.8 * letter):            # each line is seen with a margin: 1.1 letters of print
        return []
    cut = (upper[3] + lower[1]) / 2
    return [(*box[:3], int(min(cut, upper[3] + 0.4 * letter))), (box[0], int(max(cut, lower[1] - 0.4 * letter)), *box[2:4])]


def join_passages(gray: np.ndarray, first: list[tuple], second: list[tuple]) -> list[tuple]:
    """first, with a passage it cut in two between or through its columns made one box again, where the second
    detector is sure of one box round both."""
    for whole in second:
        held = [b for b in first if b[5] == TEXT_CLASS and overlap_area(whole, b) >= 0.85 * area(b)]
        for a in held:
            for b in held:
                if (a not in first or b not in first or not a[0] < b[0]
                        or min(a[3], b[3]) - max(a[1], b[1]) < 0.7 * (max(a[3], b[3]) - min(a[1], b[1]))):
                    continue
                both = (a[0], min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                if not any(c is not a and c is not b and overlap_area(both, c) > 0 for c in first) and even_columns(gray, both):
                    first = [c for c in first if c is not a and c is not b] + [(*both, max(a[4], b[4]), TEXT_CLASS)]
    return first


def to_the_end(gray: np.ndarray, first: list[tuple], second: list[tuple]) -> list[tuple]:
    """first, with an upright box beside another one taken down to where its last column ends (……と。 in smaller
    letters), when the second detector is sure of a box round both that reaches so far."""
    for whole in second:
        held = [b for b in first if b[5] == TEXT_CLASS and overlap_area(whole, b) >= 0.85 * area(b)]
        for box in held if len(held) > 1 else []:
            x1, y1, x2, y2 = (int(max(0, v)) for v in box[:4])
            far = int(min(whole[3], y2 + 0.25 * (y2 - y1), gray.shape[0]))
            ink = gray[y1:y2, x1:x2] < 140
            edges = np.flatnonzero(np.diff(np.r_[0, ink.any(axis=0).astype(np.int8), 0]))
            if y2 - y1 < 1.5 * (x2 - x1) or len(edges) < 4 or ink.mean() > 0.4:
                continue
            letter = float(np.median(edges[1::2] - edges[::2]))
            end = y2
            for y in np.flatnonzero((gray[y2:far, x1:x2] < 140).any(axis=1)):
                if y2 + y - end > 0.6 * letter:
                    break
                end = y2 + int(y) + 1
            longer = (*box[:3], float(end), *box[4:])
            if end - y2 >= 0.6 * letter and not any(c is not box and overlap_area(longer, c) > overlap_area(box, c) for c in first):
                first = [longer if c is box else c for c in first]
    return first


def same_row(box: tuple, text: str, other: tuple, seen: str) -> bool:
    """One row of a table read twice: level with it, inside it and mostly the same letters."""
    level = min(box[3], other[3]) - max(box[1], other[1]) >= 0.8 * max(box[3] - box[1], other[3] - other[1])
    shared = sum(m.size for m in SequenceMatcher(None, text, seen, False).get_matching_blocks())
    return (level and overlap_area(box, other) >= NESTED_SHARE * min(area(box), area(other))
            and shared >= 0.7 * min(len(text), len(seen)))


def seen_twice(pieces: list[tuple], whole: tuple) -> tuple | None:
    """The surest of the first detector's boxes in the second one's box whole, when they are not pieces of a passage
    but one passage seen more than once, and whole is only a loose margin round that box: a wider side may hold a
    heading or the end of the passage."""
    best = max(pieces, key=lambda b: b[4])
    margin = 0.25 * min(best[2] - best[0], best[3] - best[1])
    if (max(best[0] - whole[0], best[1] - whole[1], whole[2] - best[2], whole[3] - best[3]) > margin
            or any(overlap_area(best, p) < 0.5 * min(area(best), area(p)) for p in pieces)):
        return None
    return best


def drop_lumps(first: list[tuple], second: list[tuple]) -> list[tuple]:
    """first [(x1, y1, x2, y2, confidence, class)] without the text boxes thrown round a whole list or table: the
    second detector is surer of three or more separate boxes inside."""
    def lump(big: tuple) -> bool:
        apart: list[tuple] = []
        for b in sorted(second, key=lambda b: -b[4]):
            if (b[5] == big[5] == 0 and b[4] > big[4] and overlap_area(big, b) >= 0.6 * area(b)
                    and all(overlap_area(b, o) == 0 for o in apart)):
                apart.append(b)
        return len(apart) >= 3

    return [b for b in first if not lump(b)]


LUMP_DOUBT = 0.6               # of 727 pages 5 had two passages in one such box, all rightly parted


def part_lumps(first: list[tuple], second: list[tuple]) -> list[tuple]:
    """first, with a doubted text box round two passages parted: the second detector is sure of a box for each, they
    fill the doubted one, and the first detector has a box of its own for one of them. A part takes the edge of the
    whole box where that lies a little further out."""
    for big in [b for b in first if b[5] == 0 and b[4] < LUMP_DOUBT]:
        pair = [b for b in second if b[5] == 0 and b[4] > big[4] and overlap_area(big, b) >= 0.75 * area(b)]
        if (len(pair) != 2 or min(b[4] for b in pair) < LUMP_DOUBT
                or overlap_area(*pair) > 0.1 * min(area(b) for b in pair)
                or max(area(b) for b in pair) > 0.85 * area(big)
                or sum(overlap_area(big, b) for b in pair) < 0.6 * area(big)
                or not any(a is not big and a[5] == 0 and overlap_area(a, b) >= 0.7 * max(area(a), area(b))
                           for a in first for b in pair)):
            continue
        parts = []
        for b, other in (pair, pair[::-1]):
            edges = list(b[:4])
            for k in range(4):
                grown = list(b[:4])
                grown[k] = min(b[k], big[k]) if k < 2 else max(b[k], big[k])
                if (abs(grown[k] - b[k]) <= 0.25 * (b[k % 2 + 2] - b[k % 2])
                        and overlap_area(tuple(grown), other) <= overlap_area(b, other)):
                    edges[k] = grown[k]
            parts.append((*edges, *b[4:]))
        first = [a for a in first if a is not big and (a[5] != 0 or all(
            overlap_area(a, p) < 0.5 * min(area(a), area(p)) for p in parts))] + parts
    return first


def merge_effects(found: list[tuple]) -> list[tuple]:
    """From [(x1, y1, x2, y2, confidence)] of sound effects, one box per effect. A big drawn word often comes
    as several boxes each holding part of it: boxes mostly over one another are joined. A much weaker box on
    a sure one adds nothing, and must not stretch it into the next panel."""
    kept: list[tuple] = []
    found = [b for b in found if not _spans_two(b, found)]
    for box in sorted(found, key=lambda b: -b[4]):
        while True:
            for other in kept:
                shared = overlap_area(box, other)
                a_box, a_other = area(box), area(other)
                small_a = max(1.0, min(a_box, a_other))
                big_a = max(a_box, a_other)
                share = shared / small_a
                if (big_a >= 8.0 * small_a and min(box[4], other[4]) >= 0.45
                        and box[4] >= WEAK_CLIP * other[4]):
                    continue
                partial_pair = (
                    box[4] >= WEAK_CLIP * other[4]
                    and big_a <= 4.0 * small_a
                    and share >= 0.30
                    and area((min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3])))
                    <= 2.0 * (a_box + a_other - shared)
                )
                if share >= SAME_EFFECT or partial_pair or (share >= CLIPPED and box[4] < WEAK_CLIP * other[4]):
                    break
            else:
                kept.append(box)
                break
            merged = (
                min(box[0], other[0]), min(box[1], other[1]),
                max(box[2], other[2]), max(box[3], other[3]),
                max(box[4], other[4]),
            )
            if box[4] < WEAK_CLIP * other[4] and (
                share < SAME_EFFECT or area(box) >= WEAK_PART * area(other) or area(merged) > WEAK_GROW * area(other)
            ):
                break
            kept.remove(other)                              # join, and see what the larger box now meets
            box = merged
    return [box[:4] for box in kept]


def _spans_two(box: tuple, found: list[tuple]) -> bool:
    """Whether box only runs from one effect to another like it further on (バタ, a stride away バタ): they stand most of
    their own length apart, and each was seen by two detectors, or is as sure as box itself."""
    groups: list[list[tuple]] = []
    for b in found:
        if b is not box and overlap_area(b, box) >= 0.7 * area(b) and area(b) <= 0.6 * area(box) and b[4] >= 0.3:
            near = next((g for g in groups if overlap_area(g[0], b) >= 0.5 * min(area(g[0]), area(b))), None)
            if near is None:
                groups.append([b])
            else:
                near.append(b)
    if len(groups) != 2 or any(len(g) < 2 and g[0][4] < 0.95 * box[4] for g in groups):
        return False
    a, b = (max(g, key=lambda x: x[4]) for g in groups)
    # ピ and タ... down a slant are one word: two words of their own fill a good part of the box
    return area(a) + area(b) >= 0.3 * area(box) and max(area(a), area(b)) <= 2 * min(area(a), area(b)) and any(
        max(a[i], b[i]) - min(a[i + 2], b[i + 2]) >= 0.7 * min(a[i + 2] - a[i], b[i + 2] - b[i]) for i in (0, 1))


def split_lumps(first: list[tuple], second: list[tuple], threshold: float) -> list[tuple]:
    """first without the doubtful text boxes that swallow several blocks (a column of comments on a screen),
    where the second detector sees those blocks one by one. Boxes are (x1, y1, x2, y2, confidence, class)."""
    def lump(box: tuple) -> bool:
        if box[5] != TEXT_CLASS or not threshold < box[4] < LUMP_CONF:
            return False
        parts: list[tuple] = []
        for other in sorted(second, key=area):
            if overlap_area(box, other) >= 0.6 * area(other) and all(overlap_area(other, p) < 0.3 * area(p) for p in parts):
                parts.append(other)
        return len(parts) >= LUMP_PARTS

    return [box for box in first if not lump(box)]


def next_to(a: tuple, b: tuple) -> bool:
    """Whether two effect boxes of like size stand side by side (or one over the other) close enough to be
    letters of one word."""
    size = [max(box[2] - box[0], box[3] - box[1]) for box in (a, b)]
    if max(size) > 1.8 * min(size):
        return False
    for along in (0, 1):
        across = 1 - along
        shared = min(a[across + 2], b[across + 2]) - max(a[across], b[across])
        apart = max(a[along], b[along]) - min(a[along + 2], b[along + 2])
        if shared >= 0.5 * min(a[across + 2] - a[across], b[across + 2] - b[across]) and apart <= 1.2 * max(size):
            return True
    return False


def label_candidates(found: list[tuple], threshold: float, sfx_threshold: float | None = None) -> list[dict]:
    """What the app does with each [(x1, y1, x2, y2, confidence, class)]: "keep", "filtered" (nested),
    "below" the confidence threshold, or "sfx"."""
    passing = [box[:5] for box in found if box[5] == TEXT_CLASS and box[4] > threshold]
    kept = set(drop_nested(passing))
    items = []
    for box in found:
        if box[5] != TEXT_CLASS:
            bar = threshold if sfx_threshold is None else sfx_threshold
            items.append({"box": box[:4], "conf": box[4], "state": "keep" if box[4] > bar else "below", "sfx": True})
            continue
        elif box[4] <= threshold:
            state = "below"
        else:
            state = "keep" if box[:4] in kept else "filtered"
        items.append({"box": box[:4], "conf": box[4], "state": state})
    return items


def page_order(boxes: list[tuple], detected: list[tuple], cut: list[tuple], height: int, width: int,
               doubtful: list[tuple] = ()) -> tuple[list[tuple], list[tuple]]:
    """(boxes in reading order, the panels they were ordered by), from the panels a model detected and the ones the
    page was cut into along its gutters. The doubtful detections, likeliest first, only fill in
    where the sure ones left text out."""
    def held(texts: list[tuple], frames: list[tuple]) -> int:
        return sum(any(overlap_area(b, p) >= 0.30 * area(b) for p in frames) for b in texts)

    # a doubtful panel counts where it stands clear of the others and holds text that no other does
    for panel in doubtful:
        if (all(overlap_area(panel, p) <= 0.25 * min(area(panel), area(p)) for p in detected)
                and held(boxes, [*detected, panel]) > held(boxes, detected)):
            detected = [*detected, panel]
    detected = layout.join_doubled(list(detected))
    whole = len(cut) <= 1 or (len(detected) >= max(2, len(cut)) and held(boxes, detected) >= 0.85 * len(boxes))
    frames = layout.sort_detected_panels(detected, height, width) if whole else [
        f for part in cut for f in layout.sort_detected_panels(layout.inside_of(part, detected), height, width)]
    titles = _titles_above(boxes, frames, 0.05 * height) if len(frames) >= 2 else {}
    # the same upside down: the magazine's name, the page number or a caption under the lowest panels
    over = {_flipped(b): b for b in boxes if b not in titles}
    feet = {over[b]: i for b, i in _titles_above(list(over), [_flipped(p) for p in frames], 0.05 * height).items()
            } if len(frames) >= 2 else {}
    texts = [b for b in boxes if b not in titles and b not in feet]
    if whole:
        panels = frames or cut
    elif len(detected) >= 2:
        panels = layout.fill_cut_with_detected(cut, detected, texts, height, width)
    else:
        panels = cut
    beside = _beside_strip(texts, frames)
    upright = [b[1] for b in beside if b[2] - b[0] < 1.5 * (b[3] - b[1])]
    names = [b for b in beside if b[2] - b[0] >= 1.5 * (b[3] - b[1]) and b[3] <= min(upright, default=0)]   # the strip's title
    ordered = (sorted(names, key=lambda b: b[1]) + reading_order([b for b in texts if b not in beside], panels)
               + reading_order([b for b in beside if b not in names], []))
    for title in sorted(titles, key=lambda b: (b[1], -b[0])):
        first = titles[title]
        # before the row of panels it stands over; a column of its own (four-panel strips) is a row of one
        while first and _same_row(frames[first - 1], frames[titles[title]]):
            first -= 1
        at = next((k for k, b in enumerate(ordered)
                   if b not in titles and layout.panel_index(frames, b) >= first), len(ordered))
        ordered.insert(at, title)
    for foot in sorted(feet, key=lambda b: (b[1], -b[0])):
        last = feet[foot]
        # after that row of panels; but beside a panel that reaches further down it is the caption of its own one
        while (last + 1 < len(frames) and _same_row(frames[last + 1], frames[feet[foot]])
               and frames[last + 1][3] < (foot[1] + foot[3]) / 2):
            last += 1
        at = next((k for k, b in enumerate(ordered)
                   if b not in titles and b not in feet and layout.panel_index(frames, b) > last), len(ordered))
        while at and titles.get(ordered[at - 1], -1) > last:        # the name of the next strip comes after it
            at -= 1
        ordered.insert(at, foot)
    return ordered, panels


def _beside_strip(texts: list[tuple], frames: list[tuple]) -> list[tuple]:
    """What stands left of the only four-panel strip of a page (four or more frames of one size, one under another):
    a drawing in the margin, which is read after the whole strip."""
    if len(frames) < 4:
        return []
    wide, tall = frames[0][2] - frames[0][0], frames[0][3] - frames[0][1]
    if any(abs(f[0] - frames[0][0]) > 0.06 * wide or abs(f[2] - frames[0][2]) > 0.06 * wide
           or abs(f[3] - f[1] - tall) > 0.12 * tall for f in frames):
        return []
    edge = min(f[0] for f in frames) + 0.06 * wide
    return [b for b in texts if b[2] <= edge]


def _flipped(box: tuple) -> tuple:
    return (box[0], -box[3], box[2], -box[1], *box[4:])


def _same_row(a: tuple, b: tuple) -> bool:
    return min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * min(a[3] - a[1], b[3] - b[1])


def _titles_above(boxes: list[tuple], frames: list[tuple], near: float) -> dict[tuple, int]:
    """The flat lines printed close over the topmost panels, outside all of them (the name of the book or of a strip) ->
    the index, in reading order, of the panel below."""
    out = {}
    outside = [b for b in boxes if not any(overlap_area(b, p) >= 0.30 * area(b) for p in frames)]
    upright = [b for b in outside if b[2] - b[0] < 1.1 * (b[3] - b[1])]
    for b in outside:
        if b in upright or any(u[1] < b[1] for u in upright):      # upright text higher up: a panel nobody saw
            continue
        # a panel wholly above (the art of a title page over its credits) does not count
        under = [i for i, p in enumerate(frames) if min(b[2], p[2]) > max(b[0], p[0]) and p[3] > (b[1] + b[3]) / 2]
        if under and all((b[1] + b[3]) / 2 <= frames[i][1] for i in under) and min(frames[i][1] for i in under) - b[3] <= near:
            out[b] = min(under, key=lambda i: (frames[i][1], -(min(b[2], frames[i][2]) - max(b[0], frames[i][0]))))
    return out


def reading_order(boxes: list[tuple], panels: list[tuple]) -> list[tuple]:
    """Manga order: panels as the page is cut (top to bottom, right to left), then the blocks inside each one. A small
    panel drawn inside another takes its turn among the blocks of that one, by where it sits."""
    if not boxes:
        return []
    if not panels:
        panels = [(0, 0, 10**9, 10**9)]
    sides = sorted(min(b[2] - b[0], b[3] - b[1]) for b in boxes)
    ch = max(8.0, sides[len(sides) // 2] / 3)          # rough character size
    by_panel: dict[int, list[tuple]] = {}
    for b in boxes:
        by_panel.setdefault(layout.panel_index(panels, b), []).append(b)
    for p in sorted(by_panel):
        for b in list(by_panel[p]):
            # A bubble across the gutter, level with one of the panel above and to the right of it, is read up there
            for q in range(p):
                if (overlap_area(b, panels[q]) >= 0.30 * area(b) and panels[q][1] < panels[p][1] and any(
                        b[0] >= a[2] and _same_row(a, b) for a in by_panel.get(q, []))):
                    by_panel[p].remove(b)
                    by_panel[q].append(b)
                    break

    # A panel listed before the ones inside it holds them; a full-page backdrop is listed after them and does not
    hosts = {i: h for i, h in layout.inset_hosts(panels).items() if h < i}

    def read(p: int) -> list[tuple]:
        blocks = [(b, [b]) for b in by_panel.get(p, [])]
        blocks += [(panels[i], inside) for i, h in hosts.items() if h == p and (inside := read(i))]
        order = _block_order([rect for rect, _ in blocks], panels[p][3] - panels[p][1], ch)
        return [b for k in order for b in blocks[k][1]]

    return [b for p in range(len(panels)) if p not in hosts for b in read(p)]


def _block_order(blocks: list[tuple], height: float, ch: float) -> list[int]:
    """Indices of the blocks of one panel (height tall) in manga order: top to bottom, except that a block standing
    wholly to the right of one before it is read first (by at least a character ch when it starts below that one)."""
    ids = sorted(range(len(blocks)), key=lambda i: (blocks[i][1], -blocks[i][0]))
    group = [blocks[i] for i in ids]
    n = len(group)
    max_lower = min(9.5 * ch, 0.45 * height)

    def in_row(a: tuple) -> bool:
        """Another block starts level with it, to the side."""
        return any(abs(c[1] - a[1]) < 0.5 * ch and (c[0] >= a[2] or c[2] <= a[0]) for c in group)

    def right_first(a: tuple, b: tuple, lower: float) -> bool:
        """b stands to the right of a and starts lower below the end of a: whether it is still read first."""
        gap = b[0] - a[2]
        if (lower >= max(8 * ch, a[3] - a[1]) and b[3] - b[1] >= 0.5 * (a[3] - a[1])
                and in_row(a) and in_row(b)):
            return False                                # two rows further apart than the first is tall (names under portraits)
        if lower < 4 * ch or (lower < 5 * ch and gap < 1.2 * ch):
            return True                                 # beside it, or bubbles stepping down to the left
        if lower < max_lower and gap >= 0.8 * lower:
            return True
        if lower < 0.45 * height and gap >= 2 * lower:  # far across the panel
            return True
        # hanging right under a bubble that is itself read before a
        return lower < max_lower and any(
            c[0] >= a[2] and c[1] - a[3] < 4 * ch and -ch <= b[1] - c[3] <= 3 * ch
            and min(c[2], b[2]) - max(c[0], b[0]) >= 0.5 * min(c[2] - c[0], b[2] - b[0]) for c in group)

    def next_row(a: tuple, b: tuple) -> bool:
        """b opens or continues a second row: a clear gap across the whole panel parts it from a row of blocks standing
        side by side, one of them (not a) straight above b. The whole upper row is read first."""
        over = [c for c in group if c[3] <= b[1]]
        under = [c for c in group if c[3] > b[1]]
        return (a in over and len(under) >= 2 and min(c[1] for c in under) - max(c[3] for c in over) >= 2.5 * ch
                and any(min(c[2], b[2]) - max(c[0], b[0]) >= 0.5 * min(c[2] - c[0], b[2] - b[0]) for c in over)
                and any(c[2] <= d[0] and abs(c[1] - d[1]) < 2 * ch for c in over for d in over))

    def pair_below(a: tuple, b: tuple) -> bool:
        """a hangs close at the lower left of one bubble (c), and b opens a like pair with a block (d) on its own left, both wholly
        below, with nothing across the line between: the upper two are read before the lower two."""
        return all(e[3] <= b[1] or e[1] >= b[1] for e in group) and any(
            0 <= c[0] - a[2] <= 1.5 * ch and c[1] + c[3] <= 2 * a[1] and a[1] < c[3] <= b[1] for c in group) and any(
            a[2] <= d[0] and d[2] <= b[0] and b[1] <= d[1] < b[3] for d in group)

    def beside_an_earlier(a: tuple, b: tuple) -> bool:
        """b stands level with a block on its left that is itself read before a."""
        return any(c is not a and c is not b and b[0] >= c[2] and b[1] < c[3] and b[3] > c[1]
                   and c[0] >= a[2] + ch and right_first(a, c, c[1] - a[3]) for c in group)

    def right_column(a: tuple, b: tuple) -> bool:
        """b goes on below c, to the right of a, and close under a hangs d, which b is read before: two columns of bubbles
        side by side. The right one is read first, however short a is (ん)."""
        return any(c[0] >= a[2] and c[1] <= a[3] and -ch <= b[1] - c[3] <= 8 * ch and min(c[2], b[2]) > max(c[0], b[0])
                   for c in group) and any(
            d is not b and -ch <= d[1] - a[3] <= 3 * ch and max(a[0], d[0]) - min(a[2], d[2]) <= 3 * ch
            and b[0] >= d[2] + ch and right_first(d, b, b[1] - d[3]) for d in group)

    after: list[set[int]] = [set() for _ in range(n)]
    indeg = [0] * n
    unsure: set[tuple[int, int]] = set()             # read first although it starts below the other's end
    for i in range(n):
        a = group[i]
        for j in range(i + 1, n):
            b = group[j]
            lower = b[1] - a[3]
            # One bubble almost straight under another: a shift of under a character does not make it a new column
            shift = ch if lower > -ch else -0.2 * ch
            if (0 < lower < 2.5 * ch and (lower >= 0.6 * ch or b[0] - a[2] >= 0.5 * ch)
                    and b[3] - b[1] >= max(1.3 * (b[2] - b[0]), 0.9 * (a[3] - a[1]))):
                shift = 0                               # an upright column as tall as its neighbour is no aside to it
            if -ch < lower < ch and a[2] - a[0] >= 2 * (a[3] - a[1]) and b[3] - b[1] > b[2] - b[0]:
                shift = 0                               # a flat label close beside the column it belongs to
            if (b[0] >= a[2] + shift and not next_row(a, b) and not (lower > 0 and pair_below(a, b))
                    and (right_first(a, b, lower) or beside_an_earlier(a, b) or right_column(a, b))):
                after[j].add(i)
                indeg[i] += 1
                if lower > 0:
                    unsure.add((j, i))
            else:
                after[i].add(j)
                indeg[j] += 1
    result: list[int] = []
    remaining = set(range(n))
    while remaining:
        ready = [i for i in remaining if indeg[i] == 0]
        pool = ready if ready else list(remaining)
        waits = {i: sum(i in after[j] and (j, i) not in unsure for j in remaining) for i in pool}
        pick = min(pool, key=lambda i: (waits[i], indeg[i], group[i][1], -group[i][0]))
        remaining.remove(pick)
        result.append(ids[pick])
        for nxt in after[pick]:
            if nxt in remaining:
                indeg[nxt] -= 1
    return result


def contact_padded(box: tuple, others: list[tuple], width: int, height: int,
                   cap_share: float, max_pad: float = CONTACT_MAX_PAD) -> tuple[int, int, int, int]:
    """The crop to hand the reader: each side grows by cap_share of the box's short side (capped at max_pad px),
    but no further than halfway to a neighbouring box. others may include this box's own candidate; a box lying
    mostly inside the other is the same text again and does not block."""
    cap = min(min(box[2] - box[0], box[3] - box[1]) * cap_share, max_pad)
    grow = [cap, cap, cap, cap]                                    # left, top, right, bottom
    for other in others:
        if overlap_area(box, other) >= NESTED_SHARE * min(area(box), area(other)):
            continue
        gaps = [max(other[a] - box[a + 2], box[a] - other[a + 2]) for a in (0, 1)]   # negative: overlapping
        axis = 0 if gaps[0] >= gaps[1] else 1                      # the axis that keeps the two apart
        after = other[axis] + other[axis + 2] > box[axis] + box[axis + 2]
        side = axis + (2 if after else 0)
        grow[side] = min(grow[side], max(0.0, gaps[axis]) / 2)
    return (max(0, int(box[0] - grow[0])), max(0, int(box[1] - grow[1])),
            min(width, int(box[2] + grow[2])), min(height, int(box[3] + grow[3])))


def to_box_2d(box: tuple, width: int, height: int) -> list[int]:
    """[ymin, xmin, ymax, xmax] on a 0..1000 scale, the form the editor draws."""
    return [round(box[1] / height * 1000), round(box[0] / width * 1000),
            round(box[3] / height * 1000), round(box[2] / width * 1000)]
