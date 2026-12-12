"""OCR with two models on this computer: a detector finds the text blocks, hayai-ocr reads each one.

Detector settings start from the user's notebook (manga_ocr.ipynb); crops use the "contact" padding the
detector's model card recommends.
Both run on ONNX Runtime without keeping memory pools: about 1.1 GB on the processor. The detectors move to a
graphics card (built-in ones too) when there is a gigabyte to spare for it: detection 2.0 s a page on the
processor, 0.5 s on built-in graphics, 0.2 s on an RTX 3070, the same boxes. The runtime is imported only when
the models are first loaded.
"""

from __future__ import annotations

import ctypes
import os
import queue
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image

from mofu.core import panels as layout
from mofu.core import ruby
from mofu.core.detectors import (ONNX_DETECTORS, DetectSettings, dot_line, recommended, split_dot_columns,
                                 tighten_to_ink)
from mofu.core.furi_model import COMMIT_NEEDED_GB as FURIGANA_NEEDS_GB, FuriganaModel
from mofu.core.images import load_rgb_image

DOTS = re.compile(r"[.…‥・]{2,}")
DETECT_IOU = 0.7
TEXT_CLASS = 0                 # class 1 is sound effects, which are left out
DEBUG_FLOOR = 0.01             # the debug view also shows what the model hardly believes in
BLOCKER_CONF = 0.05            # even a doubtful box stops its neighbours' crops from growing into it
NESTED_SHARE = 0.8             # a box lying this much inside a larger one is the same text again
WEAK_SHARE = 0.5               # an outer box this much less certain than the inner one is the stray
WIDE_VIEW = 640                # page size of the second look for big sound effects
WIDE_EFFECT = 1.5              # a sound effect this much wider than tall is read without a margin
SAME_EFFECT = 0.5              # two sound-effect boxes sharing this much of the smaller are one effect
CLIPPED = 0.2                  # sharing this much with a surer one ...
WEAK_CLIP = 0.6                # ... while this much less certain: a stray
LONE_EFFECT_CONF = 0.55        # a sound effect read as one letter needs the detector to be this sure
LUMP_CONF = 0.55               # a text box less sure than this ...
LUMP_PARTS = 3                 # ... over this many separate boxes of the second detector is several blocks
DETECTOR_FILE = "manga-text.onnx"   # exported from the detector's best.pt; accepts any size
STRIDE = 32                    # the detector wants both sides in steps of this
OCR_FOLDER = "hayai-onnx"
READER_PRECISION = "int8"      # what the model's author ships for processors
REGION_MIN_SIDE = 320          # a marked area is shown to the detector no smaller than this
FURIGANA_IDLE_SECONDS = 180    # without reading for this long, the furigana model gives its 2 GB back
COMMIT_NEEDED_GB = 2.0         # measured: 1.1 GB while reading, a short rise to 1.8 while loading
CARD_NEEDS_GB = 1.0            # measured: what the detectors take on top of that when on a graphics card
MAX_NEW_TOKENS = 128
WORKER_STACK_BYTES = 32 * 1024 * 1024


class MissingModelError(RuntimeError):
    """The model files are not where the app expects them."""


class NotEnoughMemoryError(RuntimeError):
    """Loading now would leave Windows unable to give memory to anything else."""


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
    japanese = re.compile(r"[぀-ヿ一-鿿]")
    if len(m) <= 1 or (m.isascii() and not japanese.search(m) and japanese.search(t)):
        return theirs
    if t.startswith(m) and len(t) - len(m) <= 2:
        return theirs
    return mine


def gibberish(text: str) -> bool:
    """A long run of Latin letters with hardly a space in it: what the reader invents when it cannot read small
    print (real English has gaps between its words)."""
    if len(text) < 30:
        return False
    latin = sum(c.isascii() and c.isalpha() for c in text)
    return latin >= 0.75 * len(text) and text.count(" ") < 0.08 * len(text)


def free_commit_gb() -> float | None:
    """How much more memory Windows can still promise to programs (RAM plus page files)."""
    if sys.platform != "win32":
        return None

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total_phys", "free_phys", "total_page", "free_page", "total_virtual", "free_virtual", "extended")]

    status = Status()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.free_page / 2**30


def check_memory() -> None:
    free = free_commit_gb()
    if free is not None and free < COMMIT_NEEDED_GB:
        raise NotEnoughMemoryError(                    # rounded down, so it never reads "2.5 of 2.5"
            f"Máy chỉ còn {int(free * 10) / 10:.1f} GB bộ nhớ ảo, cần khoảng {COMMIT_NEEDED_GB:.1f} GB. Hãy đóng bớt chương trình.")


def models_dir() -> Path:
    """Next to the .exe when packaged, the project's models folder otherwise (OBYG_MODELS overrides)."""
    override = os.environ.get("OBYG_MODELS")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models"
    return Path(__file__).resolve().parents[3] / "models"


# ---------------------------------------------------------------- geometry (no models needed)
def _area(box: tuple) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def drop_nested(found: list[tuple]) -> list[tuple]:
    """From [(x1, y1, x2, y2, confidence)], one box per block. When one box lies inside another, the larger
    stays (the smaller is part of the same text), unless the model hardly believes in the larger one: then it
    is a stray box around good text and goes instead."""
    boxes = sorted(found, key=_area, reverse=True)
    gone: set[int] = set()
    for i, big in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            small = boxes[j]
            overlap = (max(big[0], small[0]), max(big[1], small[1]), min(big[2], small[2]), min(big[3], small[3]))
            if i in gone or j in gone or _area(overlap) < NESTED_SHARE * _area(small):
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
                shared = _area((max(box[0], other[0]), max(box[1], other[1]), min(box[2], other[2]), min(box[3], other[3])))
                share = shared / max(1.0, min(_area(box), _area(other)))
                if share >= SAME_EFFECT or (share >= CLIPPED and box[4] < WEAK_CLIP * other[4]):
                    break
            else:
                kept.append(box)
                break
            if box[4] < WEAK_CLIP * other[4]:
                break
            kept.remove(other)                              # join, and see what the larger box now meets
            box = (min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3]),
                   max(box[4], other[4]))
    return [box[:4] for box in kept]


def weak_effect(text: str, confidence: float) -> bool:
    """A drawing mistaken for a sound effect: the detector hardly believes in it and the reader sees one letter."""
    return confidence < LONE_EFFECT_CONF and sum(c.isalpha() for c in text) < 2


def split_lumps(first: list[tuple], second: list[tuple], threshold: float) -> list[tuple]:
    """first without the doubtful text boxes that swallow several blocks (a column of comments on a screen),
    where the second detector sees those blocks one by one. Boxes are (x1, y1, x2, y2, confidence, class)."""
    def shared(a: tuple, b: tuple) -> float:
        return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))

    def lump(box: tuple) -> bool:
        if box[5] != TEXT_CLASS or not threshold < box[4] < LUMP_CONF:
            return False
        parts: list[tuple] = []
        for other in sorted(second, key=_area):
            if shared(box, other) >= 0.6 * _area(other) and all(shared(other, p) < 0.3 * _area(p) for p in parts):
                parts.append(other)
        return len(parts) >= LUMP_PARTS

    return [box for box in first if not lump(box)]


def agreed(first: str, others: list[str]) -> str:
    """The reading of a long sound effect, given two more looks at it. The reader miscounts a repeated letter
    ("ドドドン" for two ド), so a majority decides how often it repeats; other differences are not trusted."""
    for other in others:
        if others.count(other) == len(others) and re.sub(r"(.)\1+", r"\1", other) == re.sub(r"(.)\1+", r"\1", first):
            return other
    return first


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
    bottom, except that a block standing wholly to the right of the one before it is read first."""
    if not boxes:
        return []
    if not panels:
        panels = [(0, 0, 10**9, 10**9)]
    sides = sorted(min(b[2] - b[0], b[3] - b[1]) for b in boxes)
    ch = max(8.0, sides[len(sides) // 2] / 3)          # rough character size
    order = sorted(boxes, key=lambda b: (layout.panel_index(panels, b), b[1], -b[0]))

    def comes_first(a: tuple, b: tuple) -> bool:
        index = layout.panel_index(panels, a)
        if index != layout.panel_index(panels, b):
            return False
        panel = panels[index]
        lower = b[1] - a[3]                            # how far b starts below the end of a
        return b[0] >= a[2] - 0.2 * ch and lower < min(9.5 * ch, 0.45 * (panel[3] - panel[1]))

    for _ in range(len(order)):
        swapped = False
        for k in range(len(order) - 1):
            if comes_first(order[k], order[k + 1]):
                order[k], order[k + 1] = order[k + 1], order[k]
                swapped = True
        if not swapped:
            break
    return order


def contact_padded(box: tuple, others: list[tuple], width: int, height: int,
                   cap_share: float) -> tuple[int, int, int, int]:
    """The crop to hand the reader: each side grows by cap_share of the box's short side, but no further
    than halfway to a neighbouring box. others may include this box's own candidate; a box lying mostly
    inside the other is the same text again and does not block."""
    cap = min(box[2] - box[0], box[3] - box[1]) * cap_share
    grow = [cap, cap, cap, cap]                                    # left, top, right, bottom
    for other in others:
        shared = (max(box[0], other[0]), max(box[1], other[1]), min(box[2], other[2]), min(box[3], other[3]))
        if _area(shared) >= NESTED_SHARE * min(_area(box), _area(other)):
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


# ---------------------------------------------------------------- the models
class _ModelThread:
    """The one thread that touches the models: they are loaded and run in the same place every time."""

    def __init__(self) -> None:
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._start = threading.Lock()

    def run(self, job: Callable[[], Any]) -> Any:
        """Run job on the model thread and hand back its result (or its exception) to the caller."""
        with self._start:
            if self._thread is None:
                previous = threading.stack_size()
                threading.stack_size(WORKER_STACK_BYTES)  # kernel compilers recurse deeply
                try:
                    self._thread = threading.Thread(target=self._loop, name="obyg-models", daemon=True)
                    self._thread.start()
                finally:
                    threading.stack_size(previous)
        if threading.current_thread() is self._thread:
            return job()
        done: Future = Future()
        self._jobs.put((job, done))
        return done.result()

    def _loop(self) -> None:
        while True:
            job, done = self._jobs.get()
            try:
                done.set_result(job())
            except BaseException as exc:  # the caller decides what to do with it
                done.set_exception(exc)


def main_graphics_card(built_in: bool = False) -> tuple[int, str]:
    """(DirectML device number, name) of the card with the most memory of its own, or (-1, "") when there
    is none. On laptops device 0 is often the processor's built-in graphics, not the NVIDIA card. A card
    needs a gigabyte of its own to count, unless built_in: then the processor's graphics will do."""
    if sys.platform != "win32":
        return -1, ""

    class Description(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar * 128), ("ids", ctypes.c_uint * 4), ("video", ctypes.c_size_t),
                    ("system", ctypes.c_size_t), ("shared", ctypes.c_size_t), ("luid", ctypes.c_byte * 8),
                    ("flags", ctypes.c_uint)]

    def call(obj, slot, *types_and_args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        types, args = types_and_args[::2], types_and_args[1::2]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[slot])(obj, *args)

    try:
        factory = ctypes.c_void_p()
        iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
        if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) != 0:
            return -1, ""
        best, index = (-1, "", -1 if built_in else 1 << 30), 0
        while True:
            adapter = ctypes.c_void_p()
            if call(factory, 12, ctypes.c_uint, index, ctypes.c_void_p, ctypes.byref(adapter)) != 0:  # EnumAdapters1
                break
            info = Description()
            call(adapter, 10, ctypes.c_void_p, ctypes.byref(info))                                   # GetDesc1
            if not info.flags & 2 and info.video > best[2]:                                         # not software
                best = (index, info.name, info.video)
            index += 1
        return best[0], best[1]
    except (OSError, ValueError, AttributeError):
        return -1, ""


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


class LocalOcr:
    """Both models, loaded once; every call is served by the same thread, one at a time."""

    def __init__(self, folder: Path | None = None, use_gpu: bool | None = None) -> None:
        self.folder = Path(folder) if folder else models_dir()
        self.use_gpu = use_gpu            # None: use a graphics card when there is memory enough
        self._on_card = False
        self.furigana = True              # also read the small kana beside the columns
        self.sfx = True                   # also read sound effects, listed apart
        self.device_name = ""
        self._detector: Any = None
        self._reader: Any = None
        self._extra: dict[str, Any] = {}                  # other detectors, loaded when first chosen
        self._furi = FuriganaModel(self.folder)
        self._furi_last = 0.0
        self._furi_timer: threading.Timer | None = None
        self._read_lock = threading.RLock()
        self._pool: ThreadPoolExecutor | None = None
        self._strip_pool: ThreadPoolExecutor | None = None
        self.settings: DetectSettings = recommended(DetectSettings.detector)
        self._thread = _ModelThread()

    @property
    def ready(self) -> bool:
        return self._reader is not None

    def load(self) -> str:
        """Load the models if needed and return the name of the device they run on."""
        def everything() -> str:
            name = self._load_now()
            if self.furigana:
                self._start_furigana()
            return name

        return self._thread.run(everything)

    def release_furigana(self) -> None:
        """Give the memory back when furigana reading is turned off."""
        if self._furi_timer:
            self._furi_timer.cancel()
        self._furi.close()

    def _furigana_used(self) -> None:
        """Count the quiet time from now. It is started again by the next block that needs it."""
        self._furi_last = time.monotonic()
        if self._furi_timer:
            self._furi_timer.cancel()
        wait = FURIGANA_IDLE_SECONDS

        def idle() -> None:                    # on the model thread, so never in the middle of a page
            def close() -> None:
                if time.monotonic() - self._furi_last >= 0.9 * wait:
                    self._furi.close()

            self._thread.run(close)

        self._furi_timer = threading.Timer(wait, idle)
        self._furi_timer.daemon = True
        self._furi_timer.start()

    def _start_furigana(self) -> None:
        with self._read_lock:                  # the worker and the reader may both ask for it at the same moment
            self._start_furigana_now()

    def _start_furigana_now(self) -> None:
        if self._furi.running:
            return
        missing = self._furi.missing()
        if missing:
            raise MissingModelError(f"Thiếu file model: {missing}")
        free = free_commit_gb()
        if free is not None and free < FURIGANA_NEEDS_GB:
            raise NotEnoughMemoryError(
                f"Máy chỉ còn {int(free * 10) / 10:.1f} GB bộ nhớ ảo, model furigana cần khoảng "
                f"{FURIGANA_NEEDS_GB:.1f} GB. Hãy đóng bớt chương trình, hoặc tắt đọc furigana trong Cài đặt.")
        self._furi.start(main_graphics_card()[1])
        self._furigana_used()

    def _furigana(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
        """text with the furigana printed beside the block."""
        if not any("ぁ" <= c <= "ヿ" or "一" <= c <= "鿿" for c in text):
            return text                                            # no Japanese in it: dots, digits, Latin
        self._start_furigana()
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        pad = max(6, min(x2 - x1, y2 - y1) // 12)

        def shown(above: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - above), min(image.width, x2 + 2 * pad + 8),
                               min(image.height, y2 + pad)))

        listed = self._furi.readings(shown(pad))
        if not listed and ruby.KANJI.search(text):
            # Small pieces are sometimes passed over: show it twice the size. A horizontal line may have its
            # kana just above the box.
            crop = shown(pad)
            listed = self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))
            if not listed and x2 - x1 > ruby.FLAT_LINE * (y2 - y1):
                listed = self._furi.readings(shown(int(0.6 * (y2 - y1))))
        self._furigana_used()

        def closer() -> list[str]:
            crop = shown(pad)
            return self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))

        reader = self._strip_reader()
        return ruby.attach(text, listed, lambda: ruby.annotate(image, gray, box, text, reader), closer,
                           lambda: ruby.spots(image, gray, box, text, reader))

    def _load_now(self) -> str:
        if self.ready:
            return self.device_name
        check_memory()
        detector_file = self.folder / "detector" / DETECTOR_FILE
        reader_folder = self.folder / OCR_FOLDER
        for needed in (detector_file, reader_folder / f"hayai_prefill_{READER_PRECISION}.onnx"):
            if not needed.is_file():
                raise MissingModelError(f"Thiếu file model: {needed}")

        import onnxruntime as ort

        from mofu.core.hayai_onnx import HayaiOnnx

        options = self._lean_options(ort)
        options.intra_op_num_threads = max(1, (os.cpu_count() or 4) // 2)  # leave the rest of the computer usable
        self._on_card = self._card_wanted()
        self._detector, card_name = self._onnx_session(detector_file)
        if card_name and not self._works(self._detector):       # an old driver may load and then fail
            self._on_card = False
            self._detector, card_name = self._onnx_session(detector_file)
        self._reader = HayaiOnnx(reader_folder, READER_PRECISION, ["CPUExecutionProvider"], options)
        self.device_name = card_name or "CPU"
        return self.device_name

    def _card_wanted(self) -> bool:
        """Three times faster detection costs a gigabyte; taken only when it leaves room for everything else."""
        if self.use_gpu is not None:
            return self.use_gpu
        free = free_commit_gb()
        needed = COMMIT_NEEDED_GB + CARD_NEEDS_GB + (FURIGANA_NEEDS_GB if self.furigana else 0)
        return free is not None and free >= needed

    @staticmethod
    def _works(session: Any) -> bool:
        try:
            wanted = session.get_inputs()[0]
            kind = np.float16 if "float16" in wanted.type else np.float32
            session.run(None, {wanted.name: np.zeros((1, 3, 640, 640), dtype=kind)})
            return True
        except Exception:
            return False

    def _onnx_session(self, path: Path) -> tuple[Any, str]:
        """(session, card name or "") on the graphics card through DirectML when possible."""
        import onnxruntime as ort

        card, name = main_graphics_card(built_in=True) if self._on_card else (-1, "")
        if card >= 0 and "DmlExecutionProvider" in ort.get_available_providers():
            options = ort.SessionOptions()
            options.log_severity_level = 3
            options.enable_mem_pattern = False                    # both required by DirectML
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            try:
                return ort.InferenceSession(
                    str(path), options,
                    providers=[("DmlExecutionProvider", {"device_id": card}), "CPUExecutionProvider"]), name
            except Exception:
                pass
        return ort.InferenceSession(str(path), self._lean_options(ort), providers=["CPUExecutionProvider"]), ""

    @staticmethod
    def _lean_options(ort: Any) -> Any:
        """Give memory back after each run instead of keeping it for the next: half the footprint."""
        options = ort.SessionOptions()
        options.log_severity_level = 3
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        return options

    def _read_text(self, image: Image.Image) -> str:
        # ONNX Runtime InferenceSession.run() is thread-safe and shares the weights across threads without extra RAM.
        return str(self._reader.read(image.convert("RGB"), MAX_NEW_TOKENS)).strip()

    def _strip_worker(self) -> ThreadPoolExecutor:
        """Small CPU worker pool so furigana strips and multi-view checks run concurrently on one shared session."""
        if self._strip_pool is None:
            self._strip_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="mofu-strips")
        return self._strip_pool

    def _strip_reader(self) -> Callable[[Image.Image], str]:
        """Callable passed to ruby.annotate / ruby.spots: carries .many for parallel strip reads on real sessions."""
        read = self._read_text
        if self._reader is None:
            return read

        def call(image: Image.Image) -> str:
            return read(image)

        call.many = lambda images: list(self._strip_worker().map(read, images))
        return call

    def _furi_worker(self) -> ThreadPoolExecutor:
        """One thread that asks the furigana model for blocks while the main thread reads the next ones."""
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mofu-furigana")
        return self._pool

    def _vlm_text(self, image: Image.Image) -> str:
        """The manga VLM's reading of a crop, or "" when it is not running or fails: it is only ever a second opinion.
        It writes … where the reader writes three dots."""
        if not self.furigana:
            return ""
        try:
            self._start_furigana()
            text = self._furi.text(image)
            self._furigana_used()
        except Exception:
            return ""
        return text.replace("…", "...")

    def _read_checked(self, image: Image.Image) -> str:
        """_read_text, except that a reading stuck in a loop is tried again, by the VLM and then at other sizes, and
        given up if it loops still: nothing in it can be trusted."""
        text = self._read_text(image)
        if not looped(text) and not gibberish(text):
            return text
        other = self._vlm_text(image)
        if other and not looped(other) and not gibberish(other):
            return other
        for factor in (0.7, 1.4):
            again = self._read_text(image.resize((max(8, int(image.width * factor)), max(8, int(image.height * factor))),
                                                 Image.Resampling.LANCZOS))
            if again and not looped(again) and not gibberish(again):
                return again
        return ""

    def _detect(self, image: Image.Image) -> tuple[list[tuple], list[tuple], list[tuple]]:
        """([(x1, y1, x2, y2, confidence)] of the text the app reads, every box that limits a crop, the sound
        effects as [(x1, y1, x2, y2, confidence)])."""
        used = self.settings
        # the transformer detectors' doubtful guesses are mostly noise, so only the YOLO ones are looked at
        floor = min(used.conf, used.sfx_conf, BLOCKER_CONF) if used.detector.startswith("yolo") else used.conf
        found = self._candidates(image, floor, used)
        text = [box[:5] for box in found if box[5] == TEXT_CLASS]
        effects = [box[:5] for box in found if box[5] != TEXT_CLASS and box[4] > used.sfx_conf]
        if self.sfx and used.detector.startswith("yolo") and used.imgsz > WIDE_VIEW:
            # a word drawn across the page is too large to be seen whole: look once more at a smaller page
            effects += [box[:5] for box in self._yolo(image, used.sfx_conf, replace(used, imgsz=WIDE_VIEW))
                        if box[5] != TEXT_CLASS]
        return [box for box in text if box[4] > used.conf], [box[:4] for box in text], effects

    def inspect(self, path: Path) -> list[dict]:
        """Every candidate on a page with its confidence and fate, for the debug view."""
        return self._thread.run(lambda: self._inspect_now(path))

    def _inspect_now(self, path: Path) -> list[dict]:
        self._load_now()
        used = self.settings
        image = load_rgb_image(path)
        # the transformer detectors always propose hundreds of near-zero guesses: showing them hides the page
        floor = DEBUG_FLOOR if used.detector.startswith("yolo") else 0.1
        items = label_candidates(self._candidates(image, floor, used), used.conf, used.sfx_conf)
        if used.tighten:
            gray = np.asarray(image.convert("L"), dtype=np.uint8)
            split = []
            for item in items:
                if item["state"] != "keep" or item.get("sfx"):
                    split.append(item)
                    continue
                tight = tighten_to_ink(gray, item["box"])[:4]
                split += [{**item, "box": part} for part in split_dot_columns(gray, tight)]
            items = split
        return items

    def _candidates(self, image: Image.Image, floor: float, used: DetectSettings) -> list[tuple]:
        """[(x1, y1, x2, y2, confidence, class)] above floor, from the detector(s) chosen in used."""
        if used.detector == "yolo":
            return self._yolo(image, floor, used)
        if used.detector != "yolo+ogkalu":
            return self._other(used.detector, image, floor, used.conf, used)
        # the first detector's boxes, plus the second's where the first one found nothing
        first = self._yolo(image, floor, used)
        second = self._other("ogkalu", image, used.conf2, used.conf2, used)
        first = split_lumps(first, second, used.conf)
        taken = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
        for box in second:
            if all(_area((max(box[0], t[0]), max(box[1], t[1]), min(box[2], t[2]), min(box[3], t[3])))
                   < 0.3 * min(_area(box), _area(t)) for t in taken):
                # its own threshold has been applied; make sure the first detector's does not drop it again
                first.append((*box[:4], max(box[4], used.conf + 0.001), box[5]))
        return first

    def _other(self, name: str, image: Image.Image, floor: float, conf: float, used: DetectSettings) -> list[tuple]:
        """An ONNX-only detector, loaded the first time it is chosen."""
        detector = self._extra.get(name)
        if detector is None:
            klass, relative = ONNX_DETECTORS[name]
            path = self.folder / relative
            if not path.is_file():
                raise MissingModelError(f"Thiếu file model: {path}")
            detector = self._extra[name] = klass(self._onnx_session(path)[0])
        iou = used.iou if used.detector == name else 0.6
        size = used.imgsz if used.detector == name else 640
        return [(*box[:5], 1 if box[5] == "sfx" else TEXT_CLASS)
                for box in detector.candidates(image, floor, iou, size) if box[5] != "bubble"]

    def _yolo(self, image: Image.Image, floor: float, used: DetectSettings) -> list[tuple]:
        canvas, scale, pad = letterbox(np.asarray(image.convert("RGB")), used.imgsz)
        tensor = canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        output = self._detector.run(None, {self._detector.get_inputs()[0].name: tensor})[0]
        return decode_detections(output, scale, pad, image.size, floor, used.iou)

    def _read_blocks(self, image: Image.Image) -> list[tuple[str, tuple, bool]]:
        """[(text, box in image pixels, is a sound effect)]: the text in reading order, then the effects."""
        used = self.settings
        confident, blockers, effects = self._detect(image)
        boxes = drop_nested(confident)
        raw = effects
        effects = merge_effects(raw) if self.sfx else []
        if not boxes and not effects:
            return []
        gray = np.asarray(image.convert("L"), dtype=np.uint8)
        if used.tighten:
            boxes = [part for box in boxes for part in split_dot_columns(gray, tighten_to_ink(gray, box)[:4])]
            blockers += boxes                      # so that a split column's crop stops short of the next
        panels = layout.panels_in_reading_order(gray)
        pool = self._furi_worker() if self.furigana else None
        pending: list = []
        found = []
        for box in reading_order(boxes, panels):
            text = self._read_checked(image.crop(contact_padded(box, blockers, *image.size, used.pad_cap)))
            if text and set(text) <= set(".…‥・ "):
                dots = dot_line(gray, box)
                if dots:
                    text, box = "..." * max(1, round(dots[0] / 3)), dots[1]
            elif text:
                # the reader writes "..." however many dots follow a word: count them on the page
                runs = list(DOTS.finditer(text))
                dots = dot_line(gray, box) if len(runs) == 1 else None
                if dots and dots[0] >= 5 and 3 * round(dots[0] / 3) > len(runs[0].group()):
                    text = text[:runs[0].start()] + "..." * round(dots[0] / 3) + text[runs[0].end():]
            if text:
                found.append([text, box, False])
                if pool:                       # the model answers while the next block is read
                    pending.append((len(found) - 1, pool.submit(self._furigana, image, gray, box, text)))
        # An effect already read as text is not listed twice: one that speech covers half of. A word drawn
        # large may well have a speech block inside its box and is still an effect.
        effects = [tuple(int(v) for v in e) for e in effects
                   if sum(_area((max(e[0], b[0]), max(e[1], b[1]), min(e[2], b[2]), min(e[3], b[3])))
                          for b in boxes) < 0.5 * _area(e)]
        sure = {box: max((r[4] for r in raw if _area((max(r[0], box[0]), max(r[1], box[1]), min(r[2], box[2]),
                                                      min(r[3], box[3]))) >= SAME_EFFECT * min(_area(r), _area(box))),
                         default=1.0) for box in effects}
        for box in reading_order(effects, panels):
            # A word drawn across the page is read from its own box: the margin that helps speech brings in so
            # much art around big lettering that the reader gives up after the first letter.
            wide = box[2] - box[0] >= WIDE_EFFECT * (box[3] - box[1])
            crop = box if wide else contact_padded(box, blockers + effects, *image.size, used.pad_cap)
            shown, inside = image, [b for b in boxes if _area((max(box[0], b[0]), max(box[1], b[1]),
                                    min(box[2], b[2]), min(box[3], b[3]))) >= NESTED_SHARE * _area(b)]
            if inside:                                  # blank out the speech, or the reader reads that
                shown = image.copy()
                for b in inside:
                    shown.paste((255, 255, 255), tuple(int(v) for v in b[:4]))
            picture = shown.crop(crop)
            # the VLM is asked at once, on the furigana thread, while the reader reads this very crop
            opinion = pool.submit(self._vlm_text, picture) if pool else None
            text = self._read_checked(picture)
            if opinion:
                text = effect_choice(text, opinion.result())
            if wide and re.search(r"(.)\1", text):
                bare = shown.crop(crop)
                text = agreed(text, [self._read_text(bare.resize((max(1, bare.width // 2), bare.height))),
                                     self._read_text(bare.convert("L").point(lambda v: 0 if v < 100 else 255))])
            # a drawn cross or sparkle reads as a bare symbol, a doubted drawing as one stray letter
            if any(c.isalpha() for c in text) and not weak_effect(text, sure[box]):
                found.append((text, box, True))
        for index, future in pending:           # the furigana of each block, in the order they were asked for
            found[index][0] = future.result()
        for entry in found:                     # speech boxes take in the small print beside them, read or not
            if isinstance(entry, list):
                entry[1] = ruby.box_with_furigana(gray, entry[1], entry[0], [b for b in boxes if b != entry[1]])
        return self._join_letters(image, [tuple(entry) for entry in found])

    def _join_letters(self, image: Image.Image, found: list[tuple]) -> list[tuple]:
        """Letters of one word drawn far apart come as separate effects ("ド" ... "ン"). Two of them are one
        when reading their common area gives just those two letters."""
        def letters(text: str) -> str:
            return "".join(sorted(c for c in text if c.isalpha()))

        i = 0
        while i < len(found):
            text, box, sfx = found[i]
            for j in range(i + 1, len(found)):
                other, there, too = found[j]
                if not (sfx and too and len(letters(text)) == 1 and len(letters(other)) == 1 and next_to(box, there)):
                    continue
                both = (min(box[0], there[0]), min(box[1], there[1]), max(box[2], there[2]), max(box[3], there[3]))
                word = self._read_text(image.crop(both))
                if letters(word) == letters(text + other):
                    found[i] = (word, both, True)
                    del found[j]
                    break
            i += 1
        return found

    def read_page(self, path: Path) -> list[dict]:
        return self._thread.run(lambda: self._read_page_now(path))

    def _read_page_now(self, path: Path) -> list[dict]:
        self._load_now()
        image = load_rgb_image(path)
        return [
            {"id": number, "text": text, "box_2d": to_box_2d(box, *image.size), "sfx": sfx}
            for number, (text, box, sfx) in enumerate(self._read_blocks(image), 1)
        ]

    def read_region(self, path: Path, region: tuple[int, int, int, int]) -> list[dict]:
        """Every block inside a hand-drawn region, each with its own box in page coordinates. When the
        detector finds nothing there, the whole region is read as one block."""
        return self._thread.run(lambda: self._read_region_now(path, region))

    def _region_text_ok(self, crop: Image.Image, gray: np.ndarray, box: tuple,
                        text: str, from_detector: bool) -> str:
        """Drop hallucinated dots or stray single strokes when a hand-drawn region holds only artwork."""
        if not text or looped(text) or gibberish(text):
            return ""
        if set(text) <= set(".…‥・ "):
            dots = dot_line(gray, box)
            return "..." * max(1, round(dots[0] / 3)) if dots else ""
        stripped = _MARKS.sub("", text)
        if not stripped:
            return ""
        if len(stripped) <= 1:
            part = crop if not from_detector else crop.crop(tuple(int(v) for v in box[:4]))
            if self.furigana:
                vlm = _MARKS.sub("", self._vlm_text(part))
                if not vlm or (stripped not in vlm and vlm not in stripped):
                    return ""
            elif not from_detector:
                smaller = part.resize(
                    (max(8, int(part.width * 0.8)), max(8, int(part.height * 0.8))),
                    Image.Resampling.LANCZOS,
                )
                if _MARKS.sub("", self._read_text(smaller)) != stripped:
                    return ""
        return text

    def _read_region_now(self, path: Path, region: tuple[int, int, int, int]) -> list[dict]:
        self._load_now()
        page = load_rgb_image(path)
        crop = page.crop(region)
        crop_gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        used = self.settings
        # The detector sees a marked area at the scale it sees the whole page at. Blown up to the full size,
        # lettering is far larger than any it knows, and only scraps of a block are found.
        scaled = used.imgsz * max(crop.size) / max(page.size)
        size = min(used.imgsz, max(REGION_MIN_SIDE, -(-int(scaled) // 32) * 32))
        self.settings = replace(used, imgsz=size)
        try:
            found_raw = self._read_blocks(crop)
        finally:
            self.settings = used
        found: list[tuple[str, tuple, bool]] = []
        for text, box, sfx in found_raw:
            kept = self._region_text_ok(crop, crop_gray, box, text, from_detector=True)
            if kept:
                found.append((kept, box, sfx))
        manual_fallback = False
        if not found:
            raw_text = self._read_checked(crop)
            text = self._region_text_ok(crop, crop_gray, (0, 0, *crop.size), raw_text, from_detector=False)
            if text:
                found = [(text, (0, 0, *crop.size), False)]
                manual_fallback = True
        if not found:
            return []
        crop_confs: list[float | None] = [None] * len(found)
        floor = 0.01 if used.detector.startswith("yolo") else 0.05
        crop_cands = [c for c in self._candidates(crop, floor, replace(used, imgsz=size)) if c[4] > floor]
        for i, (_, box, _) in enumerate(found):
            best_conf = max(
                (c[4] for c in crop_cands
                 if _area((max(c[0], box[0]), max(c[1], box[1]), min(c[2], box[2]), min(c[3], box[3])))
                 >= 0.4 * min(_area(c), _area(box))),
                default=0.0 if manual_fallback else None,
            )
            crop_confs[i] = round(float(best_conf), 2) if best_conf is not None else None
        # A crop seen on its own looks like plain text to the detector. What kind of lettering it is, is
        # judged as when the whole page is read.
        seen = self._candidates(page, used.sfx_conf, used) if self.sfx else []
        effects = [e for e in seen if e[5] != TEXT_CLASS]
        speech = [t for t in seen if t[5] == TEXT_CLASS and t[4] > used.conf]
        for i, (text, box, sfx) in enumerate(found):
            there = (box[0] + region[0], box[1] + region[1], box[2] + region[0], box[3] + region[1])
            if any(_area((max(e[0], there[0]), max(e[1], there[1]), min(e[2], there[2]), min(e[3], there[3])))
                   >= 0.5 * min(_area(e), _area(there)) for e in effects) and not any(
                    _area((max(t[0], there[0]), max(t[1], there[1]), min(t[2], there[2]), min(t[3], there[3])))
                    >= 0.5 * _area(there) for t in speech):
                found[i] = (text, box, True)
        left, top = region[0], region[1]
        return [
            {"id": number, "text": text, "sfx": sfx, "manual": True, "conf": crop_confs[number - 1],
             "box_2d": to_box_2d((box[0] + left, box[1] + top, box[2] + left, box[3] + top), *page.size)}
            for number, (text, box, sfx) in enumerate(found, 1)
        ]
