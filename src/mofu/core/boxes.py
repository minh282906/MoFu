"""Which of the detector's boxes are text blocks, how they are cropped and in what order they are
read. Plain geometry on (x1, y1, x2, y2, ...) tuples: no models needed."""

from __future__ import annotations

from mofu.core import panels as layout

NESTED_SHARE = 0.8             # a box lying this much inside a larger one is the same text again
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
            gone.add(i if big[4] < WEAK_SHARE * small[4] else j)
    return [box[:4] for k, box in enumerate(boxes) if k not in gone]


def merge_effects(found: list[tuple]) -> list[tuple]:
    """From [(x1, y1, x2, y2, confidence)] of sound effects, one box per effect. A big drawn word often comes
    as several boxes each holding part of it: boxes mostly over one another are joined. A much weaker box on
    a sure one adds nothing, and must not stretch it into the next panel."""
    kept: list[tuple] = []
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


def reading_order(boxes: list[tuple], panels: list[tuple]) -> list[tuple]:
    """Manga order: panels as the page is cut (top to bottom, right to left), then inside a panel top to
    bottom, except that a block standing wholly to the right of one before it is read first (by at least a
    character when it starts below that one)."""
    if not boxes:
        return []
    if not panels:
        panels = [(0, 0, 10**9, 10**9)]
    sides = sorted(min(b[2] - b[0], b[3] - b[1]) for b in boxes)
    ch = max(8.0, sides[len(sides) // 2] / 3)          # rough character size
    by_panel: dict[int, list[tuple]] = {}
    for b in boxes:
        by_panel.setdefault(layout.panel_index(panels, b), []).append(b)

    result: list[tuple] = []
    for p_idx in sorted(by_panel):
        group = sorted(by_panel[p_idx], key=lambda b: (b[1], -b[0]))
        n = len(group)
        if n <= 1:
            result.extend(group)
            continue
        panel = panels[p_idx]
        max_lower = min(9.5 * ch, 0.45 * (panel[3] - panel[1]))
        after: list[set[int]] = [set() for _ in range(n)]
        indeg = [0] * n
        for i in range(n):
            a = group[i]
            for j in range(i + 1, n):
                b = group[j]
                lower = b[1] - a[3]
                # One bubble almost straight under another: a shift of under a character does not make it a new column
                shift = ch if lower > -ch else -0.2 * ch
                if b[0] >= a[2] + shift and lower < max_lower:
                    after[j].add(i)
                    indeg[i] += 1
                else:
                    after[i].add(j)
                    indeg[j] += 1
        remaining = set(range(n))
        while remaining:
            ready = [i for i in remaining if indeg[i] == 0]
            pool = ready if ready else list(remaining)
            pick = min(pool, key=lambda i: (indeg[i], group[i][1], -group[i][0]))
            remaining.remove(pick)
            result.append(group[pick])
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
