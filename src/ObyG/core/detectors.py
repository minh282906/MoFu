"""The text detectors the app can use, behind one shape of answer: (x1, y1, x2, y2, confidence, kind).

kind is "text" (to be read), "sfx" (sound effect, left out) or "bubble" (a speech balloon, not text).
The YOLO manga detector lives in local_ocr; the other ones are here.
"""

from __future__ import annotations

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
    conf: float = 0.35        # threshold of the (first) detector
    conf2: float = 0.45       # threshold of the second detector in "yolo+ogkalu"
    iou: float = 0.7          # overlap above which one of two candidates is dropped
    imgsz: int = 1536         # size the page is shrunk to; fixed by some models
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
    if detector == "ctd":
        return DetectSettings(detector, conf=0.25, iou=0.6, imgsz=1024)
    return DetectSettings(detector, conf=0.35, imgsz=1536)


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


class CtdDetector:
    """dmMaze/comic-text-detector (ONNX export): text blocks of Japanese and western comics."""

    SIZE = 1024
    fixed_size = SIZE

    def __init__(self, session: Any) -> None:
        self.session = session

    def candidates(self, image: Image.Image, floor: float, iou: float, imgsz: int) -> list[tuple]:
        width, height = image.size
        scale = self.SIZE / max(width, height)
        new_w, new_h = round(width * scale), round(height * scale)
        canvas = np.zeros((self.SIZE, self.SIZE, 3), np.uint8)          # padded on the right and bottom only
        canvas[:new_h, :new_w] = cv2.resize(np.asarray(image.convert("RGB")), (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        blocks = self.session.run(["blk"], {"images": canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0})[0][0]
        confidence = blocks[:, 4] * blocks[:, 5:].max(axis=1)
        found = []
        for (cx, cy, w, h), score in zip(blocks[confidence > floor, :4], confidence[confidence > floor]):
            found.append((max(0.0, float(cx - w / 2) / scale), max(0.0, float(cy - h / 2) / scale),
                          min(float(width), float(cx + w / 2) / scale), min(float(height), float(cy + h / 2) / scale),
                          float(score), "text"))
        return _nms(found, iou)


ONNX_DETECTORS = {
    "ogkalu": (RtDetrDetector, Path("ogkalu") / "detector.onnx"),
    "ogkalu-nho": (RtDetrDetector, Path("ogkalu") / "detector-v4-s_int8.onnx"),
    "ctd": (CtdDetector, Path("ctd") / "comictextdetector.pt.onnx"),
}


TIGHTEN_MARGIN = 0.25          # of the box's short side: how far outside it a character may poke


def tighten_to_ink(gray: Any, box: tuple) -> tuple:
    """Shrink a loose box onto the lettering inside it. Lettering is ink lying mostly in the box, even when
    a character pokes a little out of it; strokes that run well past it (a balloon outline, a panel frame)
    are not. White lettering on a dark ground is handled by inverting."""
    x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
    if gray[y1:y2, x1:x2].shape[0] < 4 or gray[y1:y2, x1:x2].shape[1] < 4:
        return box
    margin = max(4, int(TIGHTEN_MARGIN * min(x2 - x1, y2 - y1)))
    left_edge, top_edge = max(0, x1 - margin), max(0, y1 - margin)
    window = gray[top_edge:y2 + margin, left_edge:x2 + margin]
    ink = (window < 128).astype(np.uint8)
    if (gray[y1:y2, x1:x2] < 128).mean() > 0.55:
        ink = 1 - ink
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    height, width = ink.shape
    inside = (x1 - left_edge, y1 - top_edge, x2 - left_edge, y2 - top_edge)
    keep = [
        (x, y, x + w, y + h) for x, y, w, h, area in stats[1:count]
        if area >= 4 and x > 0 and y > 0 and x + w < width and y + h < height
        and 2 * max(0, min(x + w, inside[2]) - max(x, inside[0])) * max(0, min(y + h, inside[3]) - max(y, inside[1])) >= w * h
    ]
    if not keep:
        return box
    left, top = min(k[0] for k in keep), min(k[1] for k in keep)
    right, bottom = max(k[2] for k in keep), max(k[3] for k in keep)
    if (right - left) * (bottom - top) < 0.08 * (x2 - x1) * (y2 - y1):      # only specks left: trust the model
        return box
    return (int(left_edge + left), int(top_edge + top), int(left_edge + right), int(top_edge + bottom), *box[4:])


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
