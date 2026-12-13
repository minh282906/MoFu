"""A page into the YOLO detector's input, and its raw output into boxes."""

from __future__ import annotations

import cv2
import numpy as np

STRIDE = 32                    # the detector wants both sides in steps of this


DETECT_IOU = 0.7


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
    Overlapping candidates are suppressed within each class."""
    rows = output[0].T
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
