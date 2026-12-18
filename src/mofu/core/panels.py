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
    white, black = gray > 215, gray < 45
    min_gutter = max(4, int(0.004 * min(H, 1.45 * W)))
    min_side = int(0.05 * W)
    sheared_min_side = int(0.10 * W)
    leaves: list[tuple[int, int, int, int]] = []
    ws_cache: list[tuple[float, np.ndarray]] = []

    def _small_white() -> tuple[float, np.ndarray]:
        if not ws_cache:
            scale = min(1.0, 320.0 / max(1, H, W))
            sh, sw = max(1, int(round(H * scale))), max(1, int(round(W * scale)))
            if scale < 1.0:
                ws = cv2.resize(white.astype(np.uint8) * 255, (sw, sh), interpolation=cv2.INTER_AREA) > 200
            else:
                ws = np.asarray(white, dtype=bool)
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
        w = white[y1:y2, x1:x2].mean(axis=axis)
        b = black[y1:y2, x1:x2].mean(axis=axis)
        white_runs = _gutter_runs(w >= GUTTER_CLEAN, 1.0 - w, min_gutter)
        black_runs = _gutter_runs(b >= GUTTER_CLEAN, 1.0 - b, min_gutter)
        runs = sorted(white_runs + black_runs)
        size = len(w)
        cuts = [0] + [(s + e) // 2 for s, e in runs] + [size]
        merged = [cuts[0]]
        for c in cuts[1:-1]:
            if c - merged[-1] >= min_side and size - c >= min_side:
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


def panel_index(panels: list, rect: tuple) -> int:
    """Reading-order index of the panel holding >= 30% of rect (preferring a nested inset panel), else nearest."""
    box_area = max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])
    if box_area > 0:
        hits = []
        for i, p in enumerate(panels):
            ow = max(0.0, min(p[2], rect[2]) - max(p[0], rect[0]))
            oh = max(0.0, min(p[3], rect[3]) - max(p[1], rect[1]))
            if ow * oh >= 0.30 * box_area:
                hits.append(i)
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            areas = [max(1.0, (panels[i][2] - panels[i][0]) * (panels[i][3] - panels[i][1])) for i in hits]
            if max(areas) > 1.8 * min(areas):
                return hits[areas.index(min(areas))]
            return hits[0]
    cx, cy = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0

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
            if un > 0 and (ov / un >= 0.65 or (ab >= 0.70 * ak and ov >= 0.85 * ab)):
                dup = True
                break
        if not dup:
            kept.append(b)
    return [b[:4] for b in kept]


def sort_detected_panels(panels: list[tuple[int, int, int, int]], height: int, width: int) -> list[tuple[int, int, int, int]]:
    """Sort detected panel boxes in manga order (top to bottom, right to left) via recursive XY clustering."""
    del width
    if len(panels) <= 1:
        return list(panels)

    def cluster_axis(items: list[tuple[int, int, int, int]], axis: int, tol_frac: float) -> list[list[tuple[int, int, int, int]]]:
        lo_i, hi_i = axis, axis + 2
        ordered = sorted(items, key=lambda b: (b[lo_i], b[hi_i]))
        groups: list[list[tuple[int, int, int, int]]] = []
        cur_group: list[tuple[int, int, int, int]] = []
        cur_end = -10**9
        for b in ordered:
            span = b[hi_i] - b[lo_i]
            tol = tol_frac * max(1, span)
            if not cur_group or b[lo_i] < cur_end - tol:
                cur_group.append(b)
                cur_end = max(cur_end, b[hi_i])
            else:
                groups.append(cur_group)
                cur_group = [b]
                cur_end = b[hi_i]
        if cur_group:
            groups.append(cur_group)
        return groups

    def rec(items: list[tuple[int, int, int, int]], depth: int) -> list[tuple[int, int, int, int]]:
        if len(items) <= 1:
            return items
        if depth < 8:
            rows = cluster_axis(items, axis=1, tol_frac=0.12)
            if len(rows) > 1:
                out: list[tuple[int, int, int, int]] = []
                for g in rows:
                    out.extend(rec(g, depth + 1))
                return out
            cols = cluster_axis(items, axis=0, tol_frac=0.12)
            if len(cols) > 1:
                out = []
                for g in reversed(cols):
                    out.extend(rec(g, depth + 1))
                return out
        row_band = max(40, int(0.08 * height))
        return sorted(items, key=lambda b: (((b[1] + b[3]) // 2) // row_band, -((b[0] + b[2]) // 2)))

    return rec(list(panels), 0)
