"""Panels of a manga page from its white or black gutters, in reading order."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

GUTTER_CLEAN = 0.998          # share of a row/column that must be pure white (or black) to be a gutter
FRAME_SHARE = 0.5             # share of the line next to a gutter that a panel edge covers
SHEARED_SLOPES = (-0.08, -0.05, -0.025, 0.0, 0.025, 0.05, 0.08)
SHEARED_CLEAN = 0.84          # allows slight bleed/dialogue intrusion across a bordered gutter
SHEARED_EDGE = 0.42           # minimum dark border share on each side of a sheared gutter
SHEARED_EDGE_SUM = 0.95
SHEARED_MIN_STROKE = 0.24     # minimum longest contiguous dark stroke share along each flanking border
SHEARED_MIN_INK = 0.025       # minimum non-white share in each half so empty margin slivers are skipped


def _longest_run(mask_1d: np.ndarray, max_gap: int = 4) -> int:
    idx = np.flatnonzero(mask_1d)
    if len(idx) == 0:
        return 0
    breaks = np.flatnonzero(np.diff(idx) > max_gap)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [len(idx) - 1]))
    return int(np.max(idx[ends] - idx[starts] + 1))


def _gutter_runs(clean: Any, other: Any, min_len: int) -> list[tuple[int, int]]:
    """Interior runs of clean lines (start, end) at least min_len long that border a frame edge: just
    outside the run, on one side at least, half of the line has the opposite tone. Blank space between
    two text columns has no such edge. `other` is that opposite-tone share for every line."""
    runs, start = [], None
    for i, value in enumerate(clean.tolist() + [False]):
        if value and start is None:
            start = i
        elif not value and start is not None:
            if start > 0 and i < len(clean) and i - start >= min_len:
                outside = list(range(max(0, start - 4), start)) + list(range(i, min(len(clean), i + 4)))
                if max(float(other[k]) for k in outside) >= FRAME_SHARE:
                    runs.append((start, i))
            start = None
    return runs


def panels_in_reading_order(gray: Any) -> list[tuple[int, int, int, int]]:
    """Recursive XY-cut along clean gutters, with a sheared-gutter fallback bordered on both sides."""
    H, W = gray.shape
    min_side = int(0.05 * W)
    min_row_side = max(min_side, int(0.08 * H))
    sheared_min_side = int(0.10 * W)
    min_gutter = max(4, int(0.004 * min(H, 1.45 * W)))

    def _run_xy(white_mask: np.ndarray, black_mask: np.ndarray) -> list[tuple[int, int, int, int]]:
        leaves: list[tuple[int, int, int, int]] = []
        ws_cache: list[tuple[float, np.ndarray]] = []

        def _small_white() -> tuple[float, np.ndarray]:
            if not ws_cache:
                scale = min(1.0, 320.0 / max(1, H, W))
                sh, sw = max(1, int(round(H * scale))), max(1, int(round(W * scale)))
                if scale < 1.0:
                    ws = cv2.resize(white_mask.astype(np.uint8) * 255, (sw, sh), interpolation=cv2.INTER_AREA) > 200
                else:
                    ws = np.asarray(white_mask, dtype=bool)
                ws_cache.append((scale, ws))
            return ws_cache[0]

        def _sheared_pieces(x1: int, y1: int, x2: int, y2: int, axis: int) -> list[tuple[int, int]]:
            h, w = (y2 - y1, x2 - x1) if axis == 1 else (x2 - x1, y2 - y1)
            min_span = int(0.28 * H) if axis == 1 else int(0.45 * W)
            if h < max(2 * sheared_min_side, min_span) or w < int(0.30 * W):
                return []
            scale, ws_full = _small_white()
            sx1, sy1 = int(round(x1 * scale)), int(round(y1 * scale))
            sx2 = max(sx1 + 1, min(ws_full.shape[1], int(round(x2 * scale))))
            sy2 = max(sy1 + 1, min(ws_full.shape[0], int(round(y2 * scale))))
            ws = ws_full[sy1:sy2, sx1:sx2]
            if axis == 0:
                ws = ws.T
            sh, sw = ws.shape
            min_g = max(2, int(round(max(10, 0.006 * min(H, W)) * scale)))
            max_g = max(min_g + 2, int(round(0.06 * min(H, W) * scale)))
            min_s = max(4, int(round(sheared_min_side * scale)))
            xs = np.arange(sw)
            dx = xs - sw / 2.0
            raw_cands: list[tuple[float, int, int, float]] = []
            for slope in SHEARED_SLOPES:
                shift = np.round(slope * dx).astype(int)
                pad = int(np.max(np.abs(shift))) if sw else 0
                if sh <= 2 * pad + min_g + 4:
                    continue
                ys = np.arange(pad, sh - pad)[:, None] + shift[None, :]
                w_line = ws[ys, xs[None, :]].mean(axis=1)
                clean = w_line >= SHEARED_CLEAN
                start = None
                for i, val in enumerate(clean.tolist() + [False]):
                    if val and start is None:
                        start = i
                    elif not val and start is not None:
                        run_len = i - start
                        if min_g <= run_len <= max_g:
                            mid = pad + (start + i) // 2
                            if min_s <= mid <= sh - min_s:
                                raw_cands.append((float(w_line[start:i].mean()), pad + start, pad + i, slope))
                        start = None
            if not raw_cands:
                return []
            sub = gray[y1:y2, x1:x2] if axis == 1 else gray[y1:y2, x1:x2].T
            strong_perp = np.flatnonzero((sub < 80).mean(axis=0) >= 0.55)
            fxs = np.arange(w)
            fdx = fxs - w / 2.0
            band_px = max(14, int(round(4.0 / scale)))
            margin = max(12, int(0.015 * min(H, W)))
            min_stroke = int(SHEARED_MIN_STROKE * w)

            def _border_score(r0: int, r1: int, fshift: np.ndarray) -> tuple[float, int]:
                if r1 <= r0:
                    return 0.0, 0
                ys_grid = np.arange(r0, r1)[:, None] + fshift[None, :]
                valid = (ys_grid >= 0) & (ys_grid < h)
                ys_clip = np.clip(ys_grid, 0, h - 1)
                dark_hit = (sub[ys_clip, fxs[None, :]] < 80) & valid
                shares = dark_hit.mean(axis=1)
                best_i = int(np.argmax(shares))
                best_share = float(shares[best_i])
                if best_share < SHEARED_EDGE:
                    return best_share, 0
                lo_i, hi_i = max(0, best_i - 1), min(dark_hit.shape[0], best_i + 2)
                return best_share, _longest_run(dark_hit[lo_i:hi_i].any(axis=0), max_gap=4)

            cands: list[tuple[float, int]] = []
            for mw, s_lo, s_hi, slope in raw_cands:
                y_lo = max(0, int(round(s_lo / scale)))
                y_hi = min(h, int(round(s_hi / scale)))
                mid_y = (y_lo + y_hi) // 2
                if not (sheared_min_side <= mid_y <= h - sheared_min_side):
                    continue
                if len(strong_perp):
                    band = sub[max(0, mid_y - 4):min(h, mid_y + 5), strong_perp]
                    if ((band < 120).mean(axis=0) >= 0.5).any():
                        continue
                fshift = np.round(slope * fdx).astype(int)
                pre_lo, pre_hi = max(0, y_lo - band_px), min(h, y_lo + 4)
                post_lo, post_hi = max(0, y_hi - 4), min(h, y_hi + band_px)
                d1, run1 = _border_score(pre_lo, pre_hi, fshift)
                d2, run2 = _border_score(post_lo, post_hi, fshift)
                if (
                    d1 < SHEARED_EDGE
                    or d2 < SHEARED_EDGE
                    or d1 + d2 < SHEARED_EDGE_SUM
                    or run1 < min_stroke
                    or run2 < min_stroke
                ):
                    continue
                top_end = max(0, pre_lo - margin)
                bot_start = min(h, post_hi + margin)
                if top_end < max(1, sheared_min_side // 2) or h - bot_start < max(1, sheared_min_side // 2):
                    continue
                if float((sub[:top_end] < 215).mean()) < SHEARED_MIN_INK or float((sub[bot_start:] < 215).mean()) < SHEARED_MIN_INK:
                    continue
                cands.append((mw + 0.5 * min(d1, d2), mid_y))
            if not cands:
                return []
            cands.sort(key=lambda c: -c[0])
            kept: list[int] = []
            for _, pos in cands:
                if all(abs(pos - k) >= sheared_min_side for k in kept):
                    kept.append(pos)
            if not kept:
                return []
            cuts = [0] + sorted(kept) + [h]
            return list(zip(cuts[:-1], cuts[1:]))

        def pieces(x1: int, y1: int, x2: int, y2: int, axis: int) -> list[tuple[int, int]]:
            w = white_mask[y1:y2, x1:x2].mean(axis=axis)
            b = black_mask[y1:y2, x1:x2].mean(axis=axis)
            white_runs = _gutter_runs(w >= GUTTER_CLEAN, 1.0 - w, min_gutter)
            black_runs = _gutter_runs(b >= GUTTER_CLEAN, 1.0 - b, min_gutter)
            runs = sorted(white_runs + black_runs)
            size = len(w)
            edge_min = min_row_side if axis == 1 else min_side
            cuts = [0] + [(s + e) // 2 for s, e in runs] + [size]
            merged = [cuts[0]]
            for c in cuts[1:-1]:
                if c - merged[-1] >= edge_min and size - c >= edge_min:
                    merged.append(c)
            merged.append(size)
            return list(zip(merged[:-1], merged[1:]))

        def cut(x1: int, y1: int, x2: int, y2: int, depth: int) -> None:
            if depth < 6:
                rows = pieces(x1, y1, x2, y2, axis=1)
                if len(rows) > 1:
                    for a, b in rows:
                        cut(x1, y1 + a, x2, y1 + b, depth + 1)
                    return
                cols = pieces(x1, y1, x2, y2, axis=0)
                if len(cols) > 1:
                    for a, b in reversed(cols):
                        cut(x1 + a, y1, x1 + b, y2, depth + 1)
                    return
                rows = _sheared_pieces(x1, y1, x2, y2, axis=1)
                if len(rows) > 1:
                    for a, b in rows:
                        cut(x1, y1 + a, x2, y1 + b, depth + 1)
                    return
                cols = _sheared_pieces(x1, y1, x2, y2, axis=0)
                if len(cols) > 1:
                    for a, b in reversed(cols):
                        cut(x1 + a, y1, x1 + b, y2, depth + 1)
                    return
            leaves.append((x1, y1, x2, y2))

        cut(0, 0, W, H, 0)
        return leaves

    leaves = _run_xy(gray > 215, gray < 45)
    if min(H, W) >= 16 and any((x2 - x1) >= 0.80 * W and (y2 - y1) >= 0.85 * H for x1, y1, x2, y2 in leaves):
        framed = _framed_panels(gray, min_side, min_row_side)
        if len(framed) >= 2:
            return framed
    return leaves


def _framed_panels(gray: np.ndarray, min_side: int, min_row_side: int) -> list[tuple[int, int, int, int]]:
    """Fallback for framed pages (e.g. dark-brown watercolor borders on cream paper) whose internal panel
    dividers are thin solid dark lines rather than wide white/black gutters."""
    H, W = gray.shape
    dark = gray < 105
    row_share = dark.mean(axis=1)
    col_share = dark.mean(axis=0)
    top_hits = np.flatnonzero(row_share[:int(0.20 * H)] >= 0.55)
    bot_hits = np.flatnonzero(row_share[int(0.80 * H):] >= 0.55)
    left_hits = np.flatnonzero(col_share[:int(0.25 * W)] >= 0.55)
    right_hits = np.flatnonzero(col_share[int(0.75 * W):] >= 0.55)
    if not (len(top_hits) and len(bot_hits) and len(left_hits) and len(right_hits)):
        return []
    fy1 = int(top_hits[-1])
    fy2 = int(0.80 * H) + int(bot_hits[0])
    fx1 = int(left_hits[-1])
    fx2 = int(0.75 * W) + int(right_hits[0])
    if fx2 - fx1 < 0.55 * W or fy2 - fy1 < 0.60 * H:
        return []
    # Only activate for non-black framed styles (e.g. dark-brown watercolor borders); pure B&W ink borders
    # are already handled by the primary white/black gutter XY-cut above.
    outer_vals = np.concatenate([
        gray[fy1, fx1:fx2], gray[fy2, fx1:fx2], gray[fy1:fy2, fx1], gray[fy1:fy2, fx2],
    ])
    outer_dark = outer_vals[outer_vals < 105]
    if not len(outer_dark) or float(np.median(outer_dark)) < 40.0:
        return []
    inset = 6
    ix1, iy1, ix2, iy2 = fx1 + inset, fy1 + inset, fx2 - inset, fy2 - inset
    if ix2 - ix1 <= 2 * min_side or iy2 - iy1 <= 2 * min_row_side:
        return []
    merge_gap = max(16, int(0.015 * min(H, W)))
    leaves: list[tuple[int, int, int, int]] = []

    def dark_pieces(x1: int, y1: int, x2: int, y2: int, axis: int) -> list[tuple[int, int]]:
        sub = dark[y1:y2, x1:x2]
        share = sub.mean(axis=axis)
        span = sub.shape[axis]
        size = len(share)
        raw_runs: list[list[int]] = []
        for idx in np.flatnonzero(share >= 0.80):
            i = int(idx)
            if raw_runs and i - raw_runs[-1][1] <= merge_gap:
                raw_runs[-1][1] = i + 1
            else:
                raw_runs.append([i, i + 1])
        mids: list[int] = []
        for s, e in raw_runs:
            lines = sub[s:e, :] if axis == 1 else sub[:, s:e].T
            best_stroke = max((_longest_run(lines[k], max_gap=4) for k in range(len(lines))), default=0)
            if best_stroke >= 0.45 * span:
                mids.append((s + e) // 2)
        edge_min = min_row_side if axis == 1 else min_side
        cuts = [0] + mids + [size]
        merged = [cuts[0]]
        for c in cuts[1:-1]:
            if c - merged[-1] >= edge_min and size - c >= edge_min:
                merged.append(c)
        merged.append(size)
        return list(zip(merged[:-1], merged[1:]))

    def cut(x1: int, y1: int, x2: int, y2: int, depth: int) -> None:
        if depth < 6:
            rows = dark_pieces(x1, y1, x2, y2, axis=1)
            if len(rows) > 1:
                for a, b in rows:
                    cut(x1, y1 + a, x2, y1 + b, depth + 1)
                return
            cols = dark_pieces(x1, y1, x2, y2, axis=0)
            if len(cols) > 1:
                for a, b in reversed(cols):
                    cut(x1 + a, y1, x1 + b, y2, depth + 1)
                return
        leaves.append((
            0 if x1 == ix1 else x1,
            0 if y1 == iy1 else y1,
            W if x2 == ix2 else x2,
            H if y2 == iy2 else y2,
        ))

    cut(ix1, iy1, ix2, iy2, 0)
    return leaves


def _rect_area(r: tuple) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _rect_overlap(a: tuple, b: tuple) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def panel_index(panels: list, rect: tuple) -> int:
    """Reading-order index of the panel holding >= 30% of rect (preferring a nested inset panel, else max overlap)."""
    box_area = _rect_area(rect)
    if box_area > 0:
        hits: list[tuple[int, float]] = []
        for i, p in enumerate(panels):
            ov = _rect_overlap(p, rect)
            if ov >= 0.30 * box_area:
                hits.append((i, ov))
        if len(hits) == 1:
            return hits[0][0]
        if len(hits) > 1:
            small_i, _ = min(hits, key=lambda h: (_rect_area(panels[h[0]]), h[0]))
            small_p = panels[small_i]
            small_a = max(1.0, _rect_area(small_p))
            if any(
                j != small_i and _rect_area(panels[j]) > 1.8 * small_a and _rect_overlap(small_p, panels[j]) >= 0.80 * small_a
                for j, _ in hits
            ):
                return small_i
            # A bubble lying wholly in two panels that overlap goes to the smaller one
            return max(hits, key=lambda h: (round(h[1] / box_area, 2), -_rect_area(panels[h[0]]), -h[0]))[0]
    if not any(_rect_overlap(p, rect) > 0 for p in panels):
        # Clear of every panel and right under one that nothing else stands under: that one was seen too short, unless
        # panels to the right, level with the text, are read after it (the magazine's line down the left margin)
        def across(p: tuple) -> float:
            return min(p[2], rect[2]) - max(p[0], rect[0])

        near = 0.1 * max(p[3] for p in panels)
        over = [i for i, p in enumerate(panels) if across(p) >= 0.8 * (rect[2] - rect[0]) and 0 <= rect[1] - p[3] <= near]
        host = max(over, key=lambda i: panels[i][3], default=-1)
        if over and not any(across(p) > 0 and p[1] >= rect[3] for p in panels) and not any(
                p[0] >= rect[2] and min(p[3], rect[3]) > max(p[1], rect[1]) for p in panels[host + 1:]):
            return host
    cx, cy = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0
    if cy > max(p[3] for p in panels):
        return len(panels) - 1                                 # below them all: read last

    def distance(p: tuple) -> float:
        return max(p[0] - cx, 0.0, cx - p[2]) + max(p[1] - cy, 0.0, cy - p[3])

    return min(range(len(panels)), key=lambda i: distance(panels[i]))


def dedup_detected_panels(raw_boxes: list[tuple], conf_floor: float = 0.45) -> list[tuple[int, int, int, int]]:
    """Deduplicate class-3 (panel) boxes while preserving inset panels over large backdrop panels."""
    cands = sorted(
        [(int(round(c[0])), int(round(c[1])), int(round(c[2])), int(round(c[3])), c[4])
         for c in raw_boxes if len(c) >= 6 and c[5] == 3 and c[4] >= conf_floor and c[2] - c[0] > 10 and c[3] - c[1] > 10],
        key=lambda b: -b[4],
    )
    kept: list[tuple] = []
    for b in cands:
        ab = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
        dup = False
        for k in kept:
            ov = max(0, min(b[2], k[2]) - max(b[0], k[0])) * max(0, min(b[3], k[3]) - max(b[1], k[1]))
            ak = max(0, k[2] - k[0]) * max(0, k[3] - k[1])
            un = ab + ak - ov
            if un > 0 and (ov / un >= 0.60 or (ab >= 0.70 * ak and ov >= 0.85 * ab)):
                dup = True
                break
        if not dup:
            kept.append(b)
    return [b[:4] for b in kept]


def join_doubled(panels: list[tuple]) -> list[tuple]:
    """Two detections of one panel, each short of it at the other side, made one. A panel inside another stays."""
    for i, a in enumerate(panels):
        for j, b in enumerate(panels[:i]):
            level = abs(a[1] - b[1]) + abs(a[3] - b[3]) <= 0.1 * min(a[3] - a[1], b[3] - b[1])
            if level and (a[0] < b[0]) == (a[2] < b[2]) and _rect_overlap(a, b) >= 0.6 * min(_rect_area(a), _rect_area(b)):
                both = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                return join_doubled([*panels[:j], both, *panels[j + 1:i], *panels[i + 1:]])
    return panels


def outside_all(boxes: list[tuple], panels: list[tuple]) -> list[tuple]:
    return [b for b in boxes if all(_rect_overlap(b, p) < 0.30 * _rect_area(b) for p in panels)]


def mend_cut_short(panels: list[tuple], small: list[tuple], boxes: list[tuple]) -> list[tuple]:
    """A tall panel may be seen too short on the large page and whole on the small one (small): where a text box lies
    outside every panel, the panel of the small page that holds it takes the place of the one it covers."""
    panels = list(panels)
    for box in boxes:
        if not outside_all([box], panels):
            continue
        size = _rect_area(box)
        for whole in small:
            if _rect_overlap(box, whole) < 0.85 * size:
                continue
            met = [p for p in panels if _rect_overlap(whole, p) > 0.10 * min(_rect_area(whole), _rect_area(p))]
            if len(met) == 1 and _rect_overlap(whole, met[0]) >= 0.60 * _rect_area(met[0]):
                panels[panels.index(met[0])] = whole
                break
    return panels


def inset_hosts(panels: list[tuple]) -> dict[int, int]:
    """Index of each panel drawn inside another (a full-page backdrop does not count) -> the panel it sits in."""
    areas = [_rect_area(b) for b in panels]
    return {
        i: min(hosts, key=lambda j: areas[j])
        for i, s in enumerate(panels)
        if areas[i] > 0 and (hosts := [
            j for j, h in enumerate(panels)
            if j != i and areas[i] <= 0.70 * areas[j] and _rect_overlap(s, h) >= 0.85 * areas[i]
        ])
    }


def inside_of(part: tuple, detected: list[tuple]) -> list[tuple]:
    return [d for d in detected if _rect_overlap(d, part) >= 0.80 * _rect_area(d)]


def fill_cut_with_detected(cut: list[tuple], detected: list[tuple], boxes: list[tuple], height: int, width: int) -> list[tuple]:
    """The panels the page was cut into, each one replaced by the detected panels inside it when those hold its text."""
    out: list[tuple] = []
    for i, part in enumerate(cut):
        inside = inside_of(part, detected)
        texts = [b for b in boxes if panel_index(cut, b) == i]
        held = sum(any(_rect_overlap(b, d) >= 0.30 * _rect_area(b) for d in inside) for b in texts)
        good = len(inside) >= 2 and held >= 0.85 * len(texts)
        out += sort_detected_panels(inside, height, width) if good else [part]
    return out


ROW_SLANT = 0.14     # of the height of two rows: how far the gutter between them may climb from panel to panel


def sort_detected_panels(panels: list[tuple[int, int, int, int]], height: int, width: int) -> list[tuple[int, int, int, int]]:
    """Sort detected panel boxes in manga order (top to bottom, right to left):
    1) peel full-page backdrops and strictly nested insets,
    2) recursive best-cut with symmetric tolerance,
    3) eroded-box DAG + topological sort for staggered layouts."""
    if len(panels) <= 1:
        return list(panels)

    page_area = max(1.0, float(width) * float(height))

    def best_cut(items: list[tuple[int, int, int, int]], axis: int) -> tuple[list, list] | None:
        lo_i, hi_i = axis, axis + 2
        ordered = sorted(items, key=lambda b: (b[lo_i], b[hi_i]))
        n = len(ordered)
        best: tuple[float, int] | None = None
        for k in range(1, n):
            left, right = ordered[:k], ordered[k:]
            pre_hi = max(b[hi_i] for b in left)
            suf_lo = min(b[lo_i] for b in right)
            pre_span = min(max(1, b[hi_i] - b[lo_i]) for b in left if b[hi_i] >= pre_hi - 0.15 * max(1, b[hi_i] - b[lo_i]))
            suf_span = min(max(1, b[hi_i] - b[lo_i]) for b in right if b[lo_i] <= suf_lo + 0.15 * max(1, b[hi_i] - b[lo_i]))
            tol = 0.12 * min(pre_span, suf_span)
            gap = suf_lo - pre_hi
            if gap >= -tol and (best is None or gap > best[0]):
                best = (float(gap), k)
        if best is None:
            return None
        k = best[1]
        return ordered[:k], ordered[k:]

    def strips(items: list[tuple[int, int, int, int]]) -> tuple[list, list] | None:
        """The left and the right column of a page of two four-panel strips: eight panels of one size (one may be
        missing), read down the right column first."""
        columns = best_cut(items, axis=0) if len(items) in (7, 8) else None
        if columns is None or min(map(len, columns)) < 3 or max(map(len, columns)) > 4:
            return None
        wide, tall = sorted(b[2] - b[0] for b in items), sorted(b[3] - b[1] for b in items)
        return columns if wide[0] >= 0.75 * wide[-1] and tall[0] >= 0.75 * tall[-1] else None

    def slanted_rows(items: list[tuple[int, int, int, int]]) -> tuple[list, list] | None:
        """An upper and a lower row of panels whose gutter slants, so their rectangles overlap: under every upper
        panel stands a lower one, and the gutters between them lie at about the same height all along the row."""
        ordered = sorted(items, key=lambda b: b[1] + b[3])
        tall = max(b[3] for b in items) - min(b[1] for b in items)
        for k in range(2, len(ordered) - 1):
            upper, lower = ordered[:k], ordered[k:]
            pairs = [(u, v) for u in upper for v in lower
                     if min(u[2], v[2]) - max(u[0], v[0]) >= 0.5 * min(u[2] - u[0], v[2] - v[0])]
            if {u for u, _ in pairs} != set(upper) or {v for _, v in pairs} != set(lower):
                continue
            gutters = [(u[3] + v[1]) / 2 for u, v in pairs]
            if (all(u[3] - v[1] <= 0.25 * min(u[3] - u[1], v[3] - v[1]) for u, v in pairs)
                    and max(gutters) - min(gutters) <= ROW_SLANT * tall):
                return upper, lower
        return None

    def dag_sort(items: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
        n = len(items)
        eroded = []
        for x1, y1, x2, y2 in items:
            ex = 0.05 * (x2 - x1)
            ey = 0.05 * (y2 - y1)
            eroded.append((x1 + ex, y1 + ey, x2 - ex, y2 - ey))
        after: list[set[int]] = [set() for _ in range(n)]
        indeg = [0] * n
        for i in range(n):
            a = eroded[i]
            for j in range(n):
                if i == j:
                    continue
                b = eroded[j]
                ov_x = min(a[2], b[2]) > max(a[0], b[0])
                ov_y = min(a[3], b[3]) > max(a[1], b[1])
                # Slanted gutter: the rectangles of side-by-side panels overlap a little, so the right one still goes first
                p, q = items[i], items[j]
                ox = min(p[2], q[2]) - max(p[0], q[0])
                oy = min(p[3], q[3]) - max(p[1], q[1])
                beside = (0 < ox <= 0.5 * min(p[2] - p[0], q[2] - q[0]) and oy >= 0.5 * min(p[3] - p[1], q[3] - q[1])
                          and p[0] + p[2] > q[0] + q[2])
                if (a[3] <= b[1] and ov_x) or (a[0] >= b[2] and ov_y) or beside:
                    after[i].add(j)
                    indeg[j] += 1
        remaining = set(range(n))
        result: list[tuple[int, int, int, int]] = []
        while remaining:
            ready = [i for i in remaining if indeg[i] == 0]
            pool = ready if ready else list(remaining)
            pick = min(pool, key=lambda i: (indeg[i], items[i][1], -items[i][2]))
            remaining.remove(pick)
            result.append(items[pick])
            for nxt in after[pick]:
                if nxt in remaining:
                    indeg[nxt] -= 1
        return result

    def rec(items: list[tuple[int, int, int, int]], depth: int) -> list[tuple[int, int, int, int]]:
        if len(items) <= 1:
            return list(items)
        if depth == 0 and (columns := strips(items)) is not None:
            return rec(columns[1], 1) + rec(columns[0], 1)
        if depth < 12:
            y_split = best_cut(items, axis=1)
            if y_split is not None:
                return rec(y_split[0], depth + 1) + rec(y_split[1], depth + 1)
            rows = slanted_rows(items)
            if rows is not None:
                return rec(rows[0], depth + 1) + rec(rows[1], depth + 1)
            x_split = best_cut(items, axis=0)
            if x_split is not None:
                return rec(x_split[1], depth + 1) + rec(x_split[0], depth + 1)
        return dag_sort(items)

    # Stage 0: separate full-page backdrops and strictly nested insets
    items = list(panels)
    areas = [_rect_area(b) for b in items]
    backdrops: list[int] = []
    for i, b in enumerate(items):
        if areas[i] >= 0.72 * page_area:
            inside = sum(1 for j, o in enumerate(items) if j != i and areas[j] > 0 and _rect_overlap(b, o) >= 0.80 * areas[j])
            if inside >= 2:
                backdrops.append(i)
    backdrop_set = set(backdrops)
    front = [i for i in range(len(items)) if i not in backdrop_set]
    host_of = {front[i]: front[j] for i, j in inset_hosts([items[i] for i in front]).items()}

    children: dict[int, list[int]] = {}
    for child, host in host_of.items():
        children.setdefault(host, []).append(child)

    top_idx = [i for i in range(len(items)) if i not in backdrop_set and i not in host_of]

    def expand(indices: list[int]) -> list[tuple[int, int, int, int]]:
        if not indices:
            return []
        ordered_boxes = rec([items[i] for i in indices], 0)
        pool = list(indices)
        out: list[tuple[int, int, int, int]] = []
        for box in ordered_boxes:
            idx = next(i for i in pool if items[i] == box)
            pool.remove(idx)
            out.append(box)
            if idx in children:
                out.extend(expand(children[idx]))
        return out

    result = expand(top_idx)
    if backdrops:
        result.extend(sorted((items[i] for i in backdrops), key=lambda b: (b[1], -b[2])))
    return result
