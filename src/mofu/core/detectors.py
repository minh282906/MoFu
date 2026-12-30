"""The text detectors the app can use, behind one shape of answer: (x1, y1, x2, y2, confidence, kind).

kind is "text" (to be read), "sfx" (sound effect, left out) or "bubble" (a speech balloon, not text).
The YOLO manga detector lives in local_ocr; the other ones are here.
"""

from __future__ import annotations

import math
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

DETECTOR_LABELS = {
    "yolo": "YOLO manga",
    "ogkalu": "ogkalu (trong/ngoài bóng)",
    "yolo+ogkalu": "YOLO + ogkalu bổ sung",
}   # comic-text-detector ("ctd") is left out for now: it merges neighbouring balloons


@dataclass(frozen=True)
class DetectSettings:
    """How boxes are found. Every field can be changed while the app runs."""

    detector: str = "yolo+ogkalu"   # the second one finds names, handwritten asides and the like
    conf: float = 0.25        # threshold of the (first) detector
    conf2: float = 0.45       # threshold of the second detector in "yolo+ogkalu"
    sfx_conf: float = 0.25    # sound effects score lower than text; on 18 pages this adds 2 real ones
    iou: float = 0.65         # overlap above which one of two candidates is dropped
    imgsz: int = 1280         # size the page is shrunk to; fixed by some models
    pad_cap: float = 0.35     # most a crop grows on each side, as a share of the box's short side
    tighten: bool = True      # shrink each box onto the lettering inside it

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> "DetectSettings":
        """Saved values on top of the recommended ones; anything unreadable is ignored."""
        data = data if isinstance(data, dict) else {}
        if data.get("detector", DetectSettings.detector) not in DETECTOR_LABELS:     # values meant for another model
            data = {}
        base = recommended(data.get("detector", DetectSettings.detector)).as_dict()
        for item in fields(cls):
            value = data.get(item.name)
            if value is not None and item.name != "detector" and isinstance(value, (int, float)):
                base[item.name] = type(base[item.name])(value)
        return cls(**base)


def recommended(detector: str) -> DetectSettings:
    """The best values measured on the 18 reference pages."""
    detector = detector if detector in DETECTOR_LABELS else DetectSettings.detector
    if detector == "ogkalu":
        return DetectSettings(detector, conf=0.45, iou=0.6, imgsz=640)
    return DetectSettings(detector, conf=0.25, iou=0.65, imgsz=1280)


def _nms(found: list[tuple], iou: float) -> list[tuple]:
    if not found:
        return []
    corners = [[b[0], b[1], b[2] - b[0], b[3] - b[1]] for b in found]
    chosen = cv2.dnn.NMSBoxes(corners, [b[4] for b in found], 0.0, iou)
    return [found[i] for i in np.asarray(chosen).reshape(-1)]


class RtDetrDetector:
    """ogkalu/comic-text-and-bubble-detector: speech balloons, text inside them and text outside them."""

    KINDS = {0: "bubble", 1: "text", 2: "text"}

    def __init__(self, session: Any) -> None:
        self.session = session
        side = session.get_inputs()[0].shape[2]
        self.fixed_size = side if isinstance(side, int) else None   # the small export accepts one size only

    def candidates(self, image: Image.Image, floor: float, iou: float, imgsz: int) -> list[tuple]:
        size = self.fixed_size or imgsz
        width, height = image.size
        pixels = np.asarray(image.convert("RGB").resize((size, size), Image.Resampling.BILINEAR), np.float32) / 255.0
        labels, boxes, scores = self.session.run(None, {
            "images": pixels.transpose(2, 0, 1)[None],
            "orig_target_sizes": np.array([[width, height]], np.int64),
        })
        found = [
            (max(0.0, float(x1)), max(0.0, float(y1)), min(float(width), float(x2)), min(float(height), float(y2)),
             float(score), self.KINDS[int(label)])
            for label, (x1, y1, x2, y2), score in zip(labels[0], boxes[0], scores[0]) if score > floor
        ]
        return [b for kind in ("text", "bubble") for b in _nms([f for f in found if f[5] == kind], iou)]


STRIDE = 32                    # the detector wants both sides in steps of this
DETECT_IOU = 0.65
HAYAI_SEG_CLASSES = 4          # output0 rows: 4 box + 4 classes (text, sfx, bubble, panel) [+ mask coeffs]


def letterbox(pixels: np.ndarray, side: int) -> tuple[np.ndarray, float, tuple[int, int]]:
    """(canvas, scale, (left, top)): the page's long side becomes side, and grey fills up to the next step of
    STRIDE only, the way the detector was run when its settings were measured."""
    height, width = pixels.shape[:2]
    scale = side / max(width, height)
    new_w, new_h = round(width * scale), round(height * scale)
    full_w, full_h = (-(-length // STRIDE) * STRIDE for length in (new_w, new_h))
    left, top = (full_w - new_w) // 2, (full_h - new_h) // 2
    canvas = np.full((full_h, full_w, 3), 114, dtype=np.uint8)
    canvas[top:top + new_h, left:left + new_w] = cv2.resize(pixels, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    return canvas, scale, (left, top)


def decode_detections(output: np.ndarray, scale: float, pad: tuple[int, int], size: tuple[int, int],
                      floor: float, iou: float = DETECT_IOU) -> list[tuple]:
    """[(x1, y1, x2, y2, confidence, class)] in image pixels from the raw output [1, 4 + classes, candidates].
    Also slices off trailing segmentation mask coefficients when output has > 8 rows.
    Overlapping candidates are suppressed within each class."""
    head = output[0, :4 + HAYAI_SEG_CLASSES, :] if output.shape[1] > 4 + HAYAI_SEG_CLASSES else output[0]
    rows = head.T
    scores = rows[:, 4:]
    best = scores.argmax(axis=1)
    boxes = []
    for cls in range(scores.shape[1]):
        keep = (best == cls) & (scores[:, cls] > floor)
        if not keep.any():
            continue
        cx, cy, w, h = rows[keep, :4].T
        confidence = scores[keep, cls]
        corners = np.stack([cx - w / 2, cy - h / 2, w, h], axis=1)
        chosen = cv2.dnn.NMSBoxes(corners.tolist(), confidence.tolist(), floor, iou)
        for i in np.asarray(chosen).reshape(-1):
            x, y, bw, bh = corners[i]
            box = ((x - pad[0]) / scale, (y - pad[1]) / scale, (x + bw - pad[0]) / scale, (y + bh - pad[1]) / scale)
            boxes.append((max(0.0, float(box[0])), max(0.0, float(box[1])),
                          min(float(size[0]), float(box[2])), min(float(size[1]), float(box[3])),
                          float(confidence[i]), cls))
    return boxes


PPOCR_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
PPOCR_STD = np.array([0.229, 0.224, 0.225], np.float32)
LARGE_AREA = 500_000            # pixels; a whole page takes three gigabytes of a card, the crops next to nothing


class PpOcrV5Detector:
    """PaddlePaddle PP-OCRv5_server_det: rotated quad text detector for local crops and colorful SFX."""

    def __init__(self, session: Any, large: Any = None) -> None:
        self.session = session
        self.large = large              # reads whole pages instead, where the card has no memory to spare for them
        self._card = threading.Lock()   # the card takes one look at a time: two at once crash it
        self._last: tuple[Image.Image, tuple[int, int], Any] | None = None     # the last whole page, and what was seen there

    def _look(self, rgb: np.ndarray, rw: int, rh: int) -> np.ndarray:
        resized = cv2.resize(rgb, (rw, rh), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255.0
        inp = ((resized[:, :, ::-1] - PPOCR_MEAN) / PPOCR_STD).transpose(2, 0, 1)[None]
        if self.large is not None and rw * rh >= LARGE_AREA:
            return self.large.run(None, {"x": inp})[0][0, 0]
        with self._card:
            return self.session.run(None, {"x": inp})[0][0, 0]

    def begin(self, image: Image.Image, pool: ThreadPoolExecutor) -> None:
        """Look at the whole page on the processor while the card is busy with the other detectors."""
        if self.large is not None:
            rgb, (rw, rh) = np.asarray(image.convert("RGB")), self._size(*image.size, 1280)
            if rw * rh >= LARGE_AREA:
                self._last = (image, (rw, rh), pool.submit(self._look, rgb, rw, rh))

    @staticmethod
    def _size(w0: int, h0: int, max_side: int) -> tuple[int, int]:
        scale = min(1.0, max_side / max(w0, h0))
        return max(STRIDE, int(round(w0 * scale / STRIDE) * STRIDE)), max(STRIDE, int(round(h0 * scale / STRIDE) * STRIDE))

    def detect_quads(self, image: Image.Image, max_side: int = 1280, thresh: float = 0.3,
                     box_thresh: float = 0.55, unclip_ratio: float = 1.5) -> list[tuple[list[list[float]], float, float]]:
        rgb = np.asarray(image.convert("RGB"))
        h0, w0 = rgb.shape[:2]
        if h0 < 8 or w0 < 8:
            return []
        rw, rh = self._size(w0, h0, max_side)
        sx, sy = w0 / rw, h0 / rh
        # several steps ask about the same page with other limits: what the network sees is the same
        if self._last is None or self._last[0] is not image or self._last[1] != (rw, rh):
            seen = self._look(rgb, rw, rh)
            if rw * rh >= LARGE_AREA:
                self._last = (image, (rw, rh), seen)
        else:
            seen = self._last[2]
        pred = seen.result() if isinstance(seen, Future) else seen
        bitmap = (pred > thresh).astype(np.uint8)
        contours, _ = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        quads: list[tuple[list[list[float]], float, float]] = []
        for cnt in contours:
            if cnt.shape[0] < 3:
                continue
            (cx, cy), (rw_box, rh_box), angle = cv2.minAreaRect(cnt)
            if min(rw_box, rh_box) < 3:
                continue
            x1 = max(0, int(np.floor(cnt[:, 0, 0].min())))
            x2 = min(rw - 1, int(np.ceil(cnt[:, 0, 0].max())))
            y1 = max(0, int(np.floor(cnt[:, 0, 1].min())))
            y2 = min(rh - 1, int(np.ceil(cnt[:, 0, 1].max())))
            mask = np.zeros((y2 - y1 + 1, x2 - x1 + 1), dtype=np.uint8)
            shifted = cnt.copy()
            shifted[:, 0, 0] -= x1
            shifted[:, 0, 1] -= y1
            cv2.fillPoly(mask, [shifted], 1)
            score = float(cv2.mean(pred[y1:y2 + 1, x1:x2 + 1], mask)[0])
            if score < box_thresh:
                continue
            c_area = cv2.contourArea(cnt)
            c_peri = cv2.arcLength(cnt, True)
            if c_peri <= 0:
                continue
            dist = c_area * unclip_ratio / c_peri
            expanded = ((cx, cy), (rw_box + 2.0 * dist, rh_box + 2.0 * dist), angle)
            if min(expanded[1]) * min(sx, sy) < 6:
                continue
            pts = cv2.boxPoints(expanded)
            pts[:, 0] = np.clip(pts[:, 0] * sx, 0, w0)
            pts[:, 1] = np.clip(pts[:, 1] * sy, 0, h0)
            quads.append((pts.tolist(), round(score, 3), round(float(angle), 1)))
        return quads


class MojiDetector:
    """ImSakushi/typer-text-detect (Moji v5): lettering outside balloons, sound effects and writing on things."""

    NAMES = ("bubble", "free", "sfx", "object")

    def __init__(self, session: Any) -> None:
        self.session = session

    def detect(self, image: Image.Image, floor: float, size: int = 1280) -> list[tuple]:
        """[(x1, y1, x2, y2, confidence, one of NAMES)] in image pixels."""
        scale = size / max(image.size)
        w, h = max(1, round(image.width * scale)), max(1, round(image.height * scale))
        canvas = np.full((-(-h // STRIDE) * STRIDE, -(-w // STRIDE) * STRIDE, 3), 114, np.uint8)
        canvas[:h, :w] = cv2.resize(np.asarray(image.convert("RGB")), (w, h), interpolation=cv2.INTER_AREA)
        tensor = (canvas.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        rows = self.session.run(["output0"], {"images": tensor})[0][0].T
        rows = rows[rows[:, 4:8].max(axis=1) >= floor]
        if not len(rows):
            return []
        conf = rows[:, 4:8].max(axis=1)
        boxes = np.stack([rows[:, 0] - rows[:, 2] / 2, rows[:, 1] - rows[:, 3] / 2, rows[:, 2], rows[:, 3]], axis=1) / scale
        keep = np.array(cv2.dnn.NMSBoxes(boxes.tolist(), conf.tolist(), floor, 0.7)).flatten()
        return [(float(boxes[i][0]), float(boxes[i][1]), float(boxes[i][0] + boxes[i][2]), float(boxes[i][1] + boxes[i][3]),
                 float(conf[i]), self.NAMES[int(rows[i, 4:8].argmax())]) for i in keep]


class LineReader:
    """Kellenok/PP-OCRv6_manga: reads one line of lettering, upright or level. Small and quick, a referee only."""

    HEIGHT = 48

    def __init__(self, session: Any, letters: Path) -> None:
        self.session = session
        self._input = session.get_inputs()[0].name
        self._letters = ["", *letters.read_text(encoding="utf-8").removesuffix("\n").split("\n"), " "]

    def read(self, image: Image.Image) -> str:
        image = image.convert("RGB")
        if image.height >= 1.5 * image.width:
            image = image.rotate(90, expand=True)
        width = max(self.HEIGHT, math.ceil(image.width * self.HEIGHT / image.height / STRIDE) * STRIDE)
        pixels = cv2.resize(np.asarray(image)[:, :, ::-1], (width, self.HEIGHT), interpolation=cv2.INTER_CUBIC)
        tensor = (pixels.astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)[None]
        ids = self.session.run(None, {self._input: tensor})[0][0].argmax(axis=-1)
        return "".join(self._letters[i] for k, i in enumerate(ids) if i and (k == 0 or i != ids[k - 1])).strip()


def upright_quad(pts: list[list[float]]) -> list[tuple[float, float]] | None:
    """Corners of a line drawn on a slanted wall or sign: it runs along the slope while its strokes stay upright.
    None when the line is level or steep."""
    p = cv2.boxPoints(cv2.minAreaRect(np.array(pts, dtype=np.float32)))
    along, across = p[1] - p[0], p[2] - p[1]
    if np.hypot(*along) < np.hypot(*across):
        along, across = across, along
    slope = float(np.degrees(np.arctan(along[1] / along[0]))) if abs(along[0]) > 1e-3 else 90.0
    if not 8 < abs(slope) < 60:
        return None
    cx, cy = (float(v) for v in p.mean(axis=0))
    half_w = float(abs(along[0]) + abs(across[0])) / 2
    rise = half_w * float(along[1] / along[0])
    half_h = float(np.hypot(*across)) / 2 / float(np.cos(np.radians(slope)))
    return [(cx - half_w, cy - rise - half_h), (cx + half_w, cy + rise - half_h),
            (cx + half_w, cy + rise + half_h), (cx - half_w, cy - rise + half_h)]


def leaning_column(pts: list[list[float]]) -> list[tuple[float, float]] | None:
    """Corners, from the top left clockwise, of a column of text that leans 5 to 35 degrees; None for any other line."""
    by_y = sorted((float(x), float(y)) for x, y in pts)
    by_y.sort(key=lambda p: p[1])
    (tl, tr), (bl, br) = sorted(by_y[:2]), sorted(by_y[2:])
    dx, dy = (bl[0] + br[0] - tl[0] - tr[0]) / 2, (bl[1] + br[1] - tl[1] - tr[1]) / 2
    wide = np.hypot(tr[0] - tl[0], tr[1] - tl[1])
    if np.hypot(dx, dy) < 2.5 * wide or not 5 <= np.degrees(np.arctan2(abs(dx), dy)) <= 35:
        return None
    return [tl, tr, br, bl]


ONNX_DETECTORS = {
    "ogkalu": (RtDetrDetector, Path("ogkalu") / "detector.onnx"),
}


SOLID_DEPTH = 0.18            # refused when this many lines of the cut part (share of the short side) ...
SOLID_INK = 0.3               # ... are each this full of ink
TIGHTEN_MARGIN = 0.25          # of the box's short side: how far outside it a character may poke
RUN_ON = 0.6                   # ink going on past a cut end for this much of the line's thickness is lettering
DARK_BORDER = 0.55             # border pixels darker than 128 needed to treat a block as white-on-dark
DARK_PATCH = 0.45              # minimum overall dark fraction so white frames with thick black borders stay light
INTERIOR_DARK_MAX = 0.08       # black letters inside white halos/ribbons form isolated dark interior blobs >= 10%
WIDE_GAP = 1.15                 # of a letter: a gap between columns that parts two passages
WIDE_SPACE = 1.1                # of a letter: the same inside one upright column
LEADER_DOTS = 8                # fewer dots in a row are an ellipsis
BLANK_RANGE = 40               # paper and the noise of a JPEG stay within so many levels of grey
FAINT_INK_SHARE = 0.035        # below this fraction of <128 pixels, leave detector box untouched


def border_dark_share(gray: Any, box: tuple | None = None) -> tuple[float, float, int]:
    """(dark fraction on 3px perimeter, dark fraction overall, 95th percentile brightness) of box/crop."""
    if box is None:
        patch = gray
    else:
        x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
        patch = gray[y1:y2, x1:x2]
    if patch.size == 0:
        return 0.0, 0.0, 0
    ph, pw = patch.shape[:2]
    overall = float((patch < 128).mean())
    p95 = int(np.percentile(patch, 95))
    if ph < 4 or pw < 4:
        return overall, overall, p95
    b = min(3, ph // 2, pw // 2)
    border = np.concatenate([patch[:b, :].ravel(), patch[-b:, :].ravel(),
                             patch[b:-b, :b].ravel(), patch[b:-b, -b:].ravel()])
    return float((border < 128).mean()), overall, p95


def is_dark_ground(gray: Any, box: tuple | None = None) -> bool:
    """Whether a box (or crop) sits on a dark background, measured along its perimeter, interior share,
    and lack of isolated dark interior blobs (which indicate black letters inside white halos/ribbons)."""
    border, overall, _ = border_dark_share(gray, box)
    if border < DARK_BORDER or overall < DARK_PATCH:
        return False
    if box is None:
        patch = gray
    else:
        x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
        patch = gray[y1:y2, x1:x2]
    ph, pw = patch.shape[:2]
    if ph < 4 or pw < 4:
        return True
    count, _, stats, _ = cv2.connectedComponentsWithStats((patch < 128).astype(np.uint8), 8)
    interior = sum(int(area) for x, y, w, h, area in stats[1:count]
                   if area >= 8 and x > 0 and y > 0 and x + w < pw and y + h < ph)
    return interior / (ph * pw) < INTERIOR_DARK_MAX


def leader_end(gray: Any, box: tuple) -> tuple | None:
    """Where the page number stands that a row of dots leads to from a line of a table of contents (第壱話 ……… 3)."""
    height, width = gray.shape
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    tall = y2 - y1
    if tall < 10 or x2 - x1 < 1.5 * tall:
        return None
    top, middle = max(0, y1 - tall // 4), (x1 + x2) // 2
    ink = (gray[top:min(height, y2 + tall // 4), middle:] < 160).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    marks = sorted((x, y, x + w, y + h) for x, y, w, h, size in stats[1:] if size >= 2)
    dots: list[tuple] = []
    for m in (m for m in marks if max(m[2] - m[0], m[3] - m[1]) <= max(4, 0.2 * tall)):
        level = dots and abs(m[1] + m[3] - dots[-1][1] - dots[-1][3]) <= max(2, 0.1 * tall)
        if level and 0 < m[0] - dots[-1][0] <= max(8, 0.5 * tall):
            dots.append(m)
        elif len(dots) < LEADER_DOTS:
            dots = [m]
    if len(dots) < LEADER_DOTS or middle + dots[0][0] > x2 + tall:
        return None
    end, row = dots[-1], []
    for m in marks:                                             # the digits after them, close together
        if m[0] > end[2] and m[3] - m[1] >= 0.25 * tall and m[1] < end[3] < m[3] + 0.3 * tall:
            if m[0] - (row[-1][2] if row else end[2]) > (0.4 if row else 1.0) * tall:
                break
            row.append(m)
    if not row or row[-1][2] - row[0][0] > 2.5 * tall:
        return None
    return (middle + row[0][0], top + min(m[1] for m in row), middle + row[-1][2], top + max(m[3] for m in row))


def is_blank(image: Any, box: tuple) -> bool:
    """Whether a box holds nothing but one even tone, with no stroke in it, however faint."""
    low, high = image.crop(tuple(int(v) for v in box[:4])).convert("L").getextrema()
    return high - low < BLANK_RANGE


def ink_of(gray: Any, across: slice, down: slice, thr: int = 128, dark: bool | None = None) -> Any:
    """Where the dark pixels of a part of the page are (light ones when the part is mostly dark)."""
    part = gray[down, across] < thr
    is_dark = bool(part.size and part.mean() > 0.55) if dark is None else dark
    return ~part if is_dark else part


def whole_letters(gray: Any, box: tuple, others: list[tuple]) -> tuple:
    """box moved out where its edge runs through a letter: ink that starts inside and ends a little past it, never
    into another box. What goes on further is a balloon, a frame or a drawing."""
    height, width = gray.shape
    x1, y1, x2, y2 = (int(round(v)) for v in box[:4])
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
    if min(x2 - x1, y2 - y1) < 8:
        return box
    reach = max(4, int(0.2 * min(x2 - x1, y2 - y1, 100)))
    left, top = max(0, x1 - reach), max(0, y1 - reach)
    window = gray[top:y2 + reach, left:x2 + reach]
    ink = (window >= 128) if is_dark_ground(gray, (x1, y1, x2, y2)) else (window < 128)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    grown = [x1, y1, x2, y2]
    for x, y, w, h, size in stats[1:count]:
        a = (left + x, top + y, left + x + w, top + y + h)
        if size < 12 or x == 0 or y == 0 or x + w >= window.shape[1] or y + h >= window.shape[0] or max(w, h) > 5 * reach:
            continue
        within = max(0, min(a[2], x2) - max(a[0], x1)) * max(0, min(a[3], y2) - max(a[1], y1))
        if 0.5 * w * h <= within < w * h:
            grown = [min(grown[0], a[0] - 1), min(grown[1], a[1] - 1), max(grown[2], a[2] + 1), max(grown[3], a[3] + 1)]
    for o in others:
        if min(x2, o[2]) > max(x1, o[0]) and min(y2, o[3]) > max(y1, o[1]):
            continue                                                   # they lay over each other before
        if min(grown[2], o[2]) > max(grown[0], o[0]) and min(grown[3], o[3]) > max(grown[1], o[1]):
            if o[0] >= x2:
                grown[2] = max(x2, int(o[0]))
            elif o[2] <= x1:
                grown[0] = min(x1, int(o[2]))
            elif o[1] >= y2:
                grown[3] = max(y2, int(o[1]))
            else:
                grown[1] = min(y1, int(o[3]))
    return tuple(grown)


def tighten_to_ink(gray: Any, box: tuple) -> tuple:
    """Shrink a loose box onto the lettering inside it. Lettering is ink lying mostly in the box, even when
    a character pokes a little out of it; strokes that run well past it (a balloon outline, a panel frame)
    are not. White lettering on a dark ground is handled by inverting."""
    x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
    patch = gray[y1:y2, x1:x2]
    if patch.shape[0] < 4 or patch.shape[1] < 4:
        return box
    margin = max(4, int(TIGHTEN_MARGIN * min(x2 - x1, y2 - y1)))
    left_edge, top_edge = max(0, x1 - margin), max(0, y1 - margin)
    window = gray[top_edge:y2 + margin, left_edge:x2 + margin]
    dark = is_dark_ground(gray, (x1, y1, x2, y2))
    if not dark and (patch < 128).mean() < FAINT_INK_SHARE:
        return box
    ink = (window >= 128).astype(np.uint8) if dark else (window < 128).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    height, width = ink.shape
    inside = (x1 - left_edge, y1 - top_edge, x2 - left_edge, y2 - top_edge)
    keep = [
        (x, y, x + w, y + h) for x, y, w, h, area in stats[1:count]
        if area >= 4 and x > 0 and y > 0 and x + w < width and y + h < height
        and not (x < inside[0] and y < inside[1] and x + w > inside[2] and y + h > inside[3])
        and 2 * max(0, min(x + w, inside[2]) - max(x, inside[0])) * max(0, min(y + h, inside[3]) - max(y, inside[1])) >= w * h
    ]
    if not keep:
        return box
    left, top = min(k[0] for k in keep), min(k[1] for k in keep)
    right, bottom = max(k[2] for k in keep), max(k[3] for k in keep)
    if (right - left) * (bottom - top) < 0.08 * (x2 - x1) * (y2 - y1):      # only specks left: trust the model
        return box
    tight = [int(left_edge + left), int(top_edge + top), int(left_edge + right), int(top_edge + bottom)]
    # A letter touching a drawing counts as part of the drawing and was left out. If the part about to be cut
    # off one side is still thick with ink, keep the detector's edge there.
    solid = (patch >= 128) if dark else (patch < 128)
    deep = SOLID_DEPTH * min(x2 - x1, y2 - y1)
    for side, edge, cut in ((0, x1, solid[:, :max(0, tight[0] - x1)]), (1, y1, solid[:max(0, tight[1] - y1)]),
                            (2, x2, solid[:, max(0, tight[2] - x1):]), (3, y2, solid[max(0, tight[3] - y1):])):
        if cut.size and (cut.mean(axis=0 if side in (0, 2) else 1) >= SOLID_INK).sum() > deep:
            tight[side] = edge                       # a mass, not a thin frame or balloon line
    # The same happens to the last characters of a line running into a balloon: they are thin, but the ink
    # goes on, within the line's own band, far further than a crossing outline would.
    band_x, band_y = slice(tight[0], tight[2]), slice(tight[1], tight[3])
    ends = ((0, x1, ink_of(gray, slice(x1, tight[0]), band_y, dark=dark), 0, tight[3] - tight[1]),
            (1, y1, ink_of(gray, band_x, slice(y1, tight[1]), dark=dark), 1, tight[2] - tight[0]),
            (2, x2, ink_of(gray, slice(tight[2], x2), band_y, dark=dark), 0, tight[3] - tight[1]),
            (3, y2, ink_of(gray, band_x, slice(tight[3], y2), dark=dark), 1, tight[2] - tight[0]))
    for side, edge, cut, axis, thickness in ends:
        if cut.size and cut.any(axis=axis).sum() >= max(8, RUN_ON * thickness):
            tight[side] = edge
    return (*tight, *box[4:])


def dot_line(gray: Any, box: tuple) -> tuple[int, tuple] | None:
    """(how many dots, their own box) of the "……" line inside box, or None. For a box the reader found only
    dots in: the reader writes "..." however many there are, and the detector's box often takes in the drawing
    beside them."""
    left, top = max(0, int(box[0]) - 2), max(0, int(box[1]) - 2)
    ink = (gray[top:int(box[3]) + 2, left:int(box[2]) + 2] < 128).astype(np.uint8)
    if ink.size == 0:
        return None
    if ink.mean() > 0.55:
        ink = 1 - ink
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    dots = [(x + w / 2, y + h / 2, max(w, h), area, (x, y, x + w, y + h)) for x, y, w, h, area in stats[1:count]
            if area >= 6 and max(w, h) <= 1.6 * min(w, h) and area >= 0.55 * w * h]
    best: list = []
    for dot in dots:                       # the dots of like size standing in one column, or one row
        for axis in (0, 1):
            line = sorted((d for d in dots if abs(d[axis] - dot[axis]) <= 0.6 * dot[2] and 0.65 <= d[2] / dot[2] <= 1.55),
                          key=lambda d: d[1 - axis])
            runs = [line[:1]]
            for before, after in zip(line, line[1:]):
                if after[1 - axis] - before[1 - axis] > 4 * dot[2]:
                    runs.append([])
                runs[-1].append(after)
            for run in runs:
                if len(run) >= 3 and sum(d[3] for d in run) > sum(d[3] for d in best):    # ink, so that fine screentone loses
                    best = run
    if len(best) < 3:
        return None
    return len(best), (int(left + min(d[4][0] for d in best)), int(top + min(d[4][1] for d in best)),
                       int(left + max(d[4][2] for d in best)), int(top + max(d[4][3] for d in best)))


def split_wide_gap(gray: Any, box: tuple) -> list[tuple]:
    """Two passages of upright columns side by side in one box, right one first; [box] unless one gap between the
    columns is wider than a letter and at least twice as wide as any other."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    patch = gray[y1:y2, x1:x2]
    if min(patch.shape) < 24 or patch.shape[1] > 1.6 * patch.shape[0]:
        return [box]
    ink = (patch >= 128) if is_dark_ground(gray, (x1, y1, x2, y2)) else (patch < 128)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    marks = [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h, size in stats[1:]
             if size >= 4 and w <= 0.45 * patch.shape[1]]              # not the outline round them
    columns: list[list[int]] = []
    for left, _, right, _ in sorted(marks):
        if columns and left <= columns[-1][1]:
            columns[-1][1] = max(columns[-1][1], right)
        else:
            columns.append([left, right])
    if len(columns) < 4:
        return [box]
    gaps = [b[0] - a[1] for a, b in zip(columns, columns[1:], strict=False)]
    widest = max(b - a for a, b in columns)
    letter = float(np.median([b - a for a, b in columns if b - a >= 0.5 * widest]))
    at = int(np.argmax(gaps))
    if min(sum(b - a >= 0.5 * widest for a, b in side) for side in (columns[:at + 1], columns[at + 1:])) < 2:
        return [box]                                                   # two columns each: no furigana, no loose stroke
    others = gaps[:at] + gaps[at + 1:]
    if min(others) < 0.3 * letter or gaps[at] < max(WIDE_GAP * letter, 2 * max(others)):
        return [box]                                                   # letters of a level line stand closer than columns
    parts = []
    for side in ([m for m in marks if m[0] >= columns[at + 1][0]], [m for m in marks if m[2] <= columns[at][1]]):
        parts.append((x1 + min(m[0] for m in side), y1 + min(m[1] for m in side),
                      x1 + max(m[2] for m in side), y1 + max(m[3] for m in side)))
    return parts if all(p[3] - p[1] >= 2 * letter for p in parts) else [box]


def split_spaced_column(gray: Any, box: tuple) -> list[tuple]:
    """Two passages one under the other in a lone upright column, upper one first; [box] unless one gap in it is
    wider than a letter and twice as wide as any other. A plain space between words is narrower."""
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    patch = gray[y1:y2, x1:x2]
    if min(patch.shape) < 12 or patch.shape[0] < 2.5 * patch.shape[1]:
        return [box]
    ink = (patch >= 128) if is_dark_ground(gray, (x1, y1, x2, y2)) else (patch < 128)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    marks = sorted((int(y), int(x), int(y + h), int(x + w)) for x, y, w, h, size in stats[1:] if size >= 4)
    columns: list[list[int]] = []
    for _, left, _, right in sorted(marks, key=lambda m: m[1]):
        if columns and left <= columns[-1][1]:
            columns[-1][1] = max(columns[-1][1], right)
        else:
            columns.append([left, right])
    if not columns:
        return [box]
    main = max(columns, key=lambda c: c[1] - c[0])
    letter = main[1] - main[0]
    if sum(b - a >= 0.6 * letter for a, b in columns) > 1:
        return [box]
    gaps, end = [], None                                               # (height, top of the gap)
    for top, left, bottom, _ in marks:
        if main[0] <= left < main[1]:                                  # not its furigana
            if end is not None and top > end:
                gaps.append((top - end, end))
            end = bottom if end is None else max(end, bottom)
    gaps.sort(reverse=True)
    if not gaps or gaps[0][0] < WIDE_SPACE * letter or len(gaps) > 1 and gaps[0][0] < 2 * gaps[1][0]:
        return [box]
    cut = gaps[0][1] + gaps[0][0] / 2
    parts = []
    for side in ([m for m in marks if m[0] + m[2] < 2 * cut], [m for m in marks if m[0] + m[2] >= 2 * cut]):
        parts.append((x1 + min(m[1] for m in side), y1 + min(m[0] for m in side),
                      x1 + max(m[3] for m in side), y1 + max(m[2] for m in side)))
    if parts[0][3] > parts[1][1] or min(p[3] - p[1] for p in parts) < 1.6 * letter:
        return [box]                                                   # other columns run past the gap
    return parts


def split_dot_columns(gray: Any, box: tuple) -> list[tuple]:
    """A box holding nothing but several columns of dots ("……" side by side) is that many lines, which the
    detectors report as one. Any other box comes back unchanged."""
    left, top = (max(0, int(v) - 2) for v in box[:2])
    ink = (gray[top:int(box[3]) + 2, left:int(box[2]) + 2] < 128).astype(np.uint8)
    if ink.size == 0:
        return [box]
    if ink.mean() > 0.55:
        ink = 1 - ink
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    dots = [(x, y, w, h, area) for x, y, w, h, area in stats[1:count] if area >= 4]
    if len(dots) < 6:
        return [box]
    size = float(np.median([max(w, h) for _, _, w, h, _ in dots]))
    if any(max(w, h) > 2 * min(w, h) or max(w, h) > 1.6 * size or area < 0.55 * w * h for _, _, w, h, area in dots):
        return [box]
    dots.sort(key=lambda d: d[0])
    columns = [[dots[0]]]
    for dot in dots[1:]:
        if dot[0] - columns[-1][-1][0] > 1.5 * size:
            columns.append([dot])
        else:
            columns[-1].append(dot)
    if len(columns) < 2 or any(len(column) < 3 for column in columns):
        return [box]
    return [(int(left + min(d[0] for d in c)), int(top + min(d[1] for d in c)),
             int(left + max(d[0] + d[2] for d in c)), int(top + max(d[1] + d[3] for d in c))) for c in columns]


def is_blush_hatching(gray: np.ndarray, box: tuple) -> bool:
    """Whether box holds parallel diagonal blush hatching strokes (/// or \\\\\\) that mimic ハ/ノ/ミ."""
    x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
    patch = gray[y1:y2, x1:x2]
    ph, pw = patch.shape[:2]
    if ph < 6 or pw < 6:
        return False
    dark = is_dark_ground(gray, (x1, y1, x2, y2))
    ink = (patch >= 128).astype(np.uint8) if dark else (patch < 140).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    total_ink = sum(int(stats[k, cv2.CC_STAT_AREA]) for k in range(1, count) if stats[k, cv2.CC_STAT_AREA] >= 6)
    if total_ink < 16:
        return False
    slash_angles: list[float] = []
    slash_area = 0
    max_other = 0
    for k in range(1, count):
        bw = int(stats[k, cv2.CC_STAT_WIDTH])
        bh = int(stats[k, cv2.CC_STAT_HEIGHT])
        c_area = int(stats[k, cv2.CC_STAT_AREA])
        if c_area < 6:
            continue
        pts = np.column_stack(np.where(labels == k))[:, ::-1].astype(np.float32)
        (_, _), (rw, rh), angle = cv2.minAreaRect(pts)
        long_s, short_s = max(rw, rh), max(1.0, min(rw, rh))
        theta = angle if rw >= rh else angle + 90.0
        while theta <= -90.0:
            theta += 180.0
        while theta > 90.0:
            theta -= 180.0
        aa_fill = c_area / max(1.0, float(bw * bh))
        if long_s >= 8.0 and (long_s / short_s) >= 2.8 and 20.0 <= abs(theta) <= 75.0 and aa_fill < 0.60:
            slash_angles.append(theta)
            slash_area += c_area
        else:
            max_other = max(max_other, c_area)
    if len(slash_angles) < 2 or max_other > 0.35 * total_ink or slash_area < 0.60 * total_ink:
        return False
    spread = max(slash_angles) - min(slash_angles)
    return spread <= 14.0
