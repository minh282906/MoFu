"""OCR with two models on this computer: a detector finds the text blocks, hayai-ocr reads each one.

Detector settings start from the user's notebook (manga_ocr.ipynb); crops use the "contact" padding the
detector's model card recommends.
Both run on ONNX Runtime without keeping memory pools: about 1.1 GB on the processor. The detectors move to a
graphics card (built-in ones too) when there is a gigabyte to spare for it: detection 2.0 s a page on the
processor, 0.5 s on built-in graphics, 0.2 s on an RTX 3070, the same boxes. The runtime is imported only when
the models are first loaded.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageOps

from mofu.core import panels as layout
from mofu.core import ruby
from mofu.core.boxes import (
    NESTED_SHARE,
    SAME_EFFECT,
    TEXT_CLASS,
    area,
    contact_padded,
    drop_nested,
    label_candidates,
    merge_effects,
    next_to,
    overlap_area,
    reading_order,
    split_lumps,
    to_box_2d,
)
from mofu.core.detectors import (
    DARK_BORDER,
    ONNX_DETECTORS,
    DetectSettings,
    border_dark_share,
    decode_detections,
    dot_line,
    is_dark_ground,
    letterbox,
    recommended,
    split_dot_columns,
    tighten_to_ink,
)
from mofu.core.furi_model import COMMIT_NEEDED_GB as FURIGANA_NEEDS_GB
from mofu.core.furi_model import FuriganaModel
from mofu.core.hardware import ModelThread, free_commit_gb, main_graphics_card
from mofu.core.images import load_rgb_image
from mofu.core.messages import Bilingual
from mofu.core.reading_checks import (
    _MARKS,
    REGION_VLM_MIN_PROB,
    agreed,
    effect_choice,
    gibberish,
    looped,
    region_choice,
    weak_effect,
)

DOTS = re.compile(r"[.…‥・]{2,}")
DEBUG_FLOOR = 0.01             # the debug view also shows what the model hardly believes in
BLOCKER_CONF = 0.05            # even a doubtful box stops its neighbours' crops from growing into it
WIDE_VIEW = 640                # page size of the second look for big sound effects
WIDE_EFFECT = 1.5              # a sound effect this much wider than tall is read without a margin
INTRUDING_SPEECH_AREA = 0.35   # a smaller speech box inside a larger one's crop (L-shaped wrap) is masked out when reading the larger
DARK_OGKALU_FLOOR = 0.30       # sub-threshold dark-ground ogkalu candidates re-checked on an inverted patch
DARK_OGKALU_CONFIRM = 0.50     # inverted patch ogkalu confidence required to rescue a dark-ground text box
DARK_OGKALU_PAD = 40
LIGHT_OGKALU_FLOOR = 0.35      # sub-threshold light-ground ogkalu candidates re-checked on a local patch
LIGHT_OGKALU_MEAN_PROB = 0.65  # hayai mean token probability floor to keep a rescued light-ground box
LIGHT_OGKALU_READ_PAD = 8      # tight margin so light-ground boxes do not pull surrounding artwork/chibi into hayai
_JP_CHAR = re.compile(r"[ぁ-ゟァ-ヿ一-鿿々]")
DETECTOR_FILE = "manga-text.onnx"   # exported from the detector's best.pt; accepts any size
OCR_FOLDER = "hayai-onnx"
READER_PRECISION = "int8"      # what the model's author ships for processors
REGION_MIN_SIDE = 320          # a marked area is shown to the detector no smaller than this
FURIGANA_IDLE_SECONDS = 180    # without reading for this long, the furigana model gives its 2 GB back
COMMIT_NEEDED_GB = 2.0         # measured: 1.1 GB while reading, a short rise to 1.8 while loading
CARD_NEEDS_GB = 1.0            # measured: what the detectors take on top of that when on a graphics card
READING_SPARE_GB = 0.9         # once loaded: what reading may still take of COMMIT_NEEDED_GB
MAX_NEW_TOKENS = 128


class MissingModelError(Bilingual):
    """The model files are not where the app expects them."""


class NotEnoughMemoryError(Bilingual):
    """Loading now would leave Windows unable to give memory to anything else."""


def check_memory() -> None:
    free = free_commit_gb()
    if free is not None and free < COMMIT_NEEDED_GB:
        have, need = int(free * 10) / 10, COMMIT_NEEDED_GB  # rounded down, so it never reads "2.5 of 2.5"
        raise NotEnoughMemoryError(
            f"Máy chỉ còn {have:.1f} GB bộ nhớ ảo, cần khoảng {need:.1f} GB. Hãy đóng bớt chương trình.",
            f"Only {have:.1f} GB of memory is free, about {need:.1f} GB is needed. Close some programs.")


def models_dir() -> Path:
    """Next to the .exe when packaged, the project's models folder otherwise (OBYG_MODELS overrides)."""
    override = os.environ.get("OBYG_MODELS")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models"
    return Path(__file__).resolve().parents[3] / "models"


# ---------------------------------------------------------------- the models


class LocalOcr:
    """Both models, loaded once; every call is served by the same thread, one at a time."""

    def __init__(self, folder: Path | None = None, use_gpu: bool | None = None) -> None:
        self.folder = Path(folder) if folder else models_dir()
        self.use_gpu = use_gpu            # None: use a graphics card when there is memory enough
        self._on_card = False
        self._why_cpu = ""                # why the detector is not on the card: "", "memory", "no_card", "failed"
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
        self._thread = ModelThread()
        self._tight_boxes: list[tuple] = []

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

        def close() -> None:
            with self._read_lock:
                if not self.furigana:
                    self._furi.close()

        if self._thread._thread is not None and self._furi.running:
            self._thread.run(close)
        else:
            with self._read_lock:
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
            raise MissingModelError(f"Thiếu file model: {missing}", f"Model file missing: {missing}")
        free = free_commit_gb()
        if free is not None and free < FURIGANA_NEEDS_GB:
            have = int(free * 10) / 10
            raise NotEnoughMemoryError(
                f"Máy chỉ còn {have:.1f} GB bộ nhớ ảo, model furigana cần khoảng {FURIGANA_NEEDS_GB:.1f} GB. "
                "Hãy đóng bớt chương trình, hoặc tắt đọc furigana trong Cài đặt.",
                f"Only {have:.1f} GB of memory is free, the furigana model needs about {FURIGANA_NEEDS_GB:.1f} GB. "
                "Close some programs, or turn furigana reading off in Settings.")
        self._furi.start(main_graphics_card()[1])
        self._furigana_used()

    def _furigana(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
        """text with the furigana printed beside the block."""
        if not any("ぁ" <= c <= "ヿ" or "一" <= c <= "鿿" for c in text):
            return text                                            # no Japanese in it: dots, digits, Latin
        self._start_furigana()
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        pad = max(6, min(x2 - x1, y2 - y1) // 12)
        dark = is_dark_ground(gray, box)
        right_pad = 4 if (x2 - x1) > ruby.FLAT_LINE * (y2 - y1) else 2 * pad + 8

        def shown(above: int, invert: bool = False) -> Image.Image:
            crop = image.crop((max(0, x1 - pad), max(0, y1 - above), min(image.width, x2 + right_pad),
                               min(image.height, y2 + pad)))
            return ImageOps.invert(crop.convert("RGB")) if invert else crop

        def list_readings(invert: bool) -> list[str]:
            found = self._furi.readings(shown(pad, invert))
            if not found and ruby.KANJI.search(text):
                # Small pieces are sometimes passed over: show it twice the size. Horizontal writing, one line or
                # several, may have its kana just above the box, where the small margin cuts them off.
                crop = shown(pad, invert)
                found = self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))
                if not found and x2 - x1 > y2 - y1:
                    found = self._furi.readings(shown(int(0.6 * (y2 - y1)), invert))
            return found

        def attach_for(listed: list[str], invert: bool) -> str:
            def closer() -> list[str]:
                crop = shown(pad, invert)
                return self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))

            reader = self._strip_reader()
            return ruby.attach(text, listed, lambda: ruby.annotate(image, gray, box, text, reader), closer,
                               lambda: ruby.spots(image, gray, box, text, reader))

        listed = list_readings(invert=False)
        self._furigana_used()
        attached = attach_for(listed, invert=False)
        # Note: if orig attaches furigana to only a subset of kanji on a dark-ground block and misses another,
        # the inverted fallback is skipped ("｜" in attached); avoided comparing counts to prevent hallucinated ruby.
        if dark and ruby.KANJI.search(text) and "｜" not in attached:
            inv_listed = list_readings(invert=True)
            self._furigana_used()
            if inv_listed:
                attached = attach_for(inv_listed, invert=True)
        return attached

    def _load_now(self) -> str:
        if self.ready:
            return self.device_name
        check_memory()
        detector_file = self.folder / "detector" / DETECTOR_FILE
        reader_folder = self.folder / OCR_FOLDER
        for needed in (detector_file, reader_folder / f"hayai_prefill_{READER_PRECISION}.onnx"):
            if not needed.is_file():
                raise MissingModelError(f"Thiếu file model: {needed}", f"Model file missing: {needed}")

        import onnxruntime as ort

        from mofu.core.hayai_onnx import HayaiOnnx

        options = self._lean_options(ort)
        options.intra_op_num_threads = max(1, (os.cpu_count() or 4) // 2)  # leave the rest of the computer usable
        self._on_card = self._card_wanted()
        self._why_cpu = "" if self._on_card or self.use_gpu is not None else "memory"
        self._detector, card_name, why = self._open_detector()
        self._why_cpu = why or self._why_cpu
        self._reader = HayaiOnnx(reader_folder, READER_PRECISION, ["CPUExecutionProvider"], options)
        self.device_name = card_name or "CPU"
        return self.device_name

    def _open_detector(self) -> tuple[Any, str, str]:
        """(the first detector, its card's name or "", what went wrong with the card it was meant for)."""
        path = self.folder / "detector" / DETECTOR_FILE
        session, name = self._onnx_session(path)
        if name and not self._works(session):                   # an old driver may load and then fail
            self._on_card = False
            return self._onnx_session(path)[0], "", "failed"
        if self._on_card and not name:
            why = "no_card" if main_graphics_card(built_in=True)[0] < 0 else "failed"
            self._on_card = False
            return session, "", why
        return session, name, ""

    def _card_wanted(self, loaded: bool = False) -> bool:
        """Three times faster detection costs a gigabyte; taken only when it leaves room for everything else."""
        if self.use_gpu is not None:
            return self.use_gpu
        free = free_commit_gb()
        needed = CARD_NEEDS_GB + (READING_SPARE_GB if loaded else COMMIT_NEEDED_GB)
        if self.furigana and not self._furi.running:
            needed += FURIGANA_NEEDS_GB
        return free is not None and free >= needed

    def _retake_card(self) -> None:
        """A detector left on the processor for lack of memory moves to the card once there is room, so that
        closing other programs or turning furigana off does not take a restart. It never moves back."""
        if self._why_cpu != "memory" or not self._card_wanted(loaded=True):
            return
        self._on_card = True
        session, name, self._why_cpu = self._open_detector()
        if name:
            self._detector, self.device_name = session, name
            self._extra.clear()                                 # loaded again, on the card, when next used

    def devices(self) -> dict | None:
        """What each part runs on, for the window to show. None until the models are in."""
        if not self.ready:
            return None
        furigana = None
        if self.furigana:
            name = self._furi.device                            # "" until its server has started once
            furigana = {"state": "idle" if not name else "cpu" if name == "CPU" else "gpu",
                        "card": "" if name == "CPU" else name,
                        "why": getattr(self._furi, "why_cpu", "") if name == "CPU" else ""}
        on_card = self.device_name != "CPU"
        return {"detector": {"gpu": on_card, "card": self.device_name if on_card else "", "why": self._why_cpu},
                "furigana": furigana}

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

    def _read_scored(self, image: Image.Image) -> tuple[str, list[float]]:
        """Read one block and its greedy token probabilities when supported by the loaded ONNX reader."""
        if hasattr(self._reader, "read_scored") and "_read_text" not in self.__dict__:
            text, probs = self._reader.read_scored(image.convert("RGB"), MAX_NEW_TOKENS)
            return str(text).strip(), list(probs)
        return self._read_text(image), []

    @staticmethod
    def _prefer_inverted_text(text_o: str, probs_o: list[float], text_i: str, probs_i: list[float]) -> bool:
        """Accept the inverted read when original failed, stammers into 3+ identical chars cleanly avoided by
        inverted, inverted is strictly more confident across tokens, or extends the sentence with trailing dashes."""
        if not text_i or looped(text_i) or gibberish(text_i):
            return False
        if looped(text_o) or gibberish(text_o):
            return True
        if not probs_o or not probs_i:
            return False
        mean_o, min_o = float(np.mean(probs_o)), float(np.min(probs_o))
        mean_i, min_i = float(np.mean(probs_i)), float(np.min(probs_i))
        if mean_i >= mean_o and min_i >= min_o + 0.04:
            return True
        if re.search(r"(.)\1{2,}", text_o) and not re.search(r"(.)\1{2,}", text_i) and min_i >= min_o + 0.04:
            return True
        return (
            text_i.startswith(text_o)
            and len(text_i) > len(text_o)
            and set(text_i[len(text_o):]) <= set("—―")
            and min(probs_i[:-1] or [0.0]) >= 0.85
        )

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

    def _read_split_columns(self, image: Image.Image, min_cols: int = 6) -> str:
        """When a dense multi-column vertical block makes hayai loop (exceeding 384 visual patches),
        split its columns into right and left halves and read each half tightly cropped."""
        cgray = np.asarray(image.convert("L"), dtype=np.uint8)
        cols, _ = ruby.strips(cgray, (0, 0, image.width, image.height))
        if len(cols) < min_cols:
            return ""
        widths = sorted(c[2] - c[0] for c in cols)
        med_w = widths[len(widths) // 2]
        normal = [c for c in cols if c[2] - c[0] <= 1.6 * med_w] or cols
        y_top = max(0, min(c[1] for c in normal) - 10)
        y_bot = min(image.height, max(c[3] for c in normal) + 10)
        x_lo = max(0, min(c[0] for c in normal))
        x_hi = min(image.width, max(c[2] for c in normal))
        patch = cgray[y_top:y_bot, x_lo:x_hi]
        ink = patch < 140
        if (patch < 128).mean() > 0.55:
            ink = ~ink
        row_runs = ruby._runs(ink.any(axis=1), 0)
        if len(row_runs) >= 2:
            gaps = sorted(row_runs[k + 1][0] - row_runs[k][1] for k in range(len(row_runs) - 1))
            if gaps[len(gaps) // 2] >= 0.6 * med_w:
                return ""
        mid = len(cols) // 2
        right_cols, left_cols = cols[:mid], cols[mid:]       # ruby.strips returns columns right-to-left
        pad = max(8, int(med_w * 0.4))
        rx_min, rx_max = min(c[0] for c in right_cols), max(c[2] for c in right_cols)
        lx_min, lx_max = min(c[0] for c in left_cols), max(c[2] for c in left_cols)
        seam = (rx_min + lx_max) // 2
        rbox = (max(0, max(seam, rx_min - pad)), y_top, min(image.width, rx_max + pad), y_bot)
        lbox = (max(0, lx_min - pad), y_top, min(image.width, min(seam, lx_max + pad)), y_bot)
        if rbox[2] - rbox[0] < 8 or lbox[2] - lbox[0] < 8 or y_bot - y_top < 8:
            return ""
        right_text = self._read_text(image.crop(rbox))
        left_text = self._read_text(image.crop(lbox))
        if (
            right_text
            and left_text
            and not (looped(right_text) or gibberish(right_text) or looped(left_text) or gibberish(left_text))
        ):
            return right_text + left_text
        return ""

    def _read_checked_fallback(self, image: Image.Image) -> str:
        """Fallback recovery after _read_text returned a looping or gibberish string."""
        border, _, p95 = border_dark_share(np.asarray(image.convert("L"), dtype=np.uint8))
        if border >= 0.45 and p95 >= 200:
            inv_text = self._read_text(ImageOps.invert(image.convert("RGB")))
            if inv_text and not looped(inv_text) and not gibberish(inv_text):
                return inv_text
        other = self._vlm_text(image)
        if other and not looped(other) and not gibberish(other):
            return other
        split_text = self._read_split_columns(image)
        if split_text:
            return split_text
        for factor in (0.7, 1.4):
            again = self._read_text(image.resize((max(8, int(image.width * factor)), max(8, int(image.height * factor))),
                                                 Image.Resampling.LANCZOS))
            if again and not looped(again) and not gibberish(again):
                return again
        return ""

    def _read_checked(self, image: Image.Image) -> str:
        """_read_text, except that a reading stuck in a loop is tried again, on inverted/VLM/rescaled views,
        and given up if it loops still: nothing in it can be trusted."""
        text = self._read_text(image)
        if not looped(text) and not gibberish(text):
            return text
        return self._read_checked_fallback(image)

    def _region_vlm_check(self, image: Image.Image, text: str, probs: list[float]) -> str:
        """For manual regions when furigana VLM is enabled: verify with VLM on GPU, or on CPU when hayai is uncertain."""
        if not self.furigana or (text and set(text) <= set(".…‥・ ")):
            return text
        dev = self._furi.device
        on_gpu = (dev not in ("", "CPU")) or (dev == "" and main_graphics_card()[0] >= 0)
        low_conf = (not text) or (bool(probs) and min(probs) < REGION_VLM_MIN_PROB)
        if not (on_gpu or low_conf):
            return text
        return region_choice(text, probs, self._vlm_text(image))

    def _read_speech(self, crop: Image.Image, gray: np.ndarray, box: tuple,
                     require_dark_patch: bool = True, region_check: bool = False) -> str:
        """Read a speech block; on bright white-on-dark blocks compare inverted vs original confidence."""
        if "_read_checked" in self.__dict__:
            return self._read_checked(crop)
        border, _, p95 = border_dark_share(gray, box)
        dark = is_dark_ground(gray, box) if require_dark_patch else border >= DARK_BORDER
        if dark and p95 >= 200:
            text_o, probs_o = self._read_scored(crop)
            has_words = any("\u3040" <= c <= "\u9fff" or c.isalnum() for c in text_o)
            if has_words or looped(text_o) or gibberish(text_o):
                inv = ImageOps.invert(crop.convert("RGB"))
                text_i, probs_i = self._read_scored(inv)
                if self._prefer_inverted_text(text_o, probs_o, text_i, probs_i):
                    return self._region_vlm_check(inv, text_i, probs_i) if region_check else text_i
            if looped(text_o) or gibberish(text_o):
                return self._read_checked_fallback(crop)
            return self._region_vlm_check(crop, text_o, probs_o) if region_check else text_o
        if box[2] - box[0] >= 0.8 * (box[3] - box[1]):
            split_text = self._read_split_columns(crop, min_cols=8)
            if split_text:
                return split_text
        if region_check and self.furigana:
            text, probs = self._read_scored(crop)
            if looped(text) or gibberish(text):
                return self._read_checked_fallback(crop)
            return self._region_vlm_check(crop, text, probs)
        return self._read_checked(crop)

    def _detect_with(self, image: Image.Image, used: DetectSettings) -> tuple[list[tuple], list[tuple], list[tuple]]:
        """([(x1, y1, x2, y2, confidence)] of the text the app reads, every box that limits a crop, the sound
        effects as [(x1, y1, x2, y2, confidence)])."""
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

    def _detect(self, image: Image.Image) -> tuple[list[tuple], list[tuple], list[tuple]]:
        return self._detect_with(image, self.settings)

    def inspect(self, path: Path) -> list[dict]:
        """Every candidate on a page with its confidence and fate, for the debug view."""
        return self._thread.run(lambda: self._inspect_now(path))

    def _inspect_now(self, path: Path) -> list[dict]:
        self._load_now()
        self._retake_card()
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

    def _rescue_ogkalu(self, image: Image.Image, og_all: list[tuple], taken: list[tuple],
                       used: DetectSettings, *, dark: bool, floor: float,
                       min_mean_prob: float | None = None) -> list[tuple]:
        """Re-check sub-threshold ogkalu text candidates on a local patch (inverted when dark) before accepting."""
        subs = [b for b in og_all if floor <= b[4] < used.conf2 and b[5] == TEXT_CLASS]
        if not subs:
            return []
        gray = np.asarray(image.convert("L"), dtype=np.uint8)
        w, h = image.size
        seen = list(taken)
        rescued: list[tuple] = []
        confirm_floor = max(used.conf2, DARK_OGKALU_CONFIRM)
        for box in subs:
            if any(overlap_area(box, t) >= 0.3 * min(area(box), area(t)) for t in seen):
                continue
            if is_dark_ground(gray, box[:4]) != dark:
                continue
            rx1 = max(0, int(box[0]) - DARK_OGKALU_PAD)
            ry1 = max(0, int(box[1]) - DARK_OGKALU_PAD)
            rx2 = min(w, int(box[2]) + DARK_OGKALU_PAD)
            ry2 = min(h, int(box[3]) + DARK_OGKALU_PAD)
            patch = image.crop((rx1, ry1, rx2, ry2))
            if dark:
                patch = ImageOps.invert(patch)
            hits = self._other("ogkalu", patch, confirm_floor, used)
            cand = (box[0] - rx1, box[1] - ry1, box[2] - rx1, box[3] - ry1)
            best = max(
                (b for b in hits if b[5] == TEXT_CLASS and overlap_area(b, cand) >= 0.4 * max(area(b), area(cand))),
                key=lambda b: b[4],
                default=None,
            )
            if best is None:
                continue
            mapped = (best[0] + rx1, best[1] + ry1, best[2] + rx1, best[3] + ry1)
            if any(overlap_area(mapped, t) >= 0.3 * min(area(mapped), area(t)) for t in seen):
                continue
            if self._reader is not None:
                crop_box = image.crop((
                    max(0, int(mapped[0]) - LIGHT_OGKALU_READ_PAD),
                    max(0, int(mapped[1]) - LIGHT_OGKALU_READ_PAD),
                    min(w, int(mapped[2]) + LIGHT_OGKALU_READ_PAD),
                    min(h, int(mapped[3]) + LIGHT_OGKALU_READ_PAD),
                ))
                if dark:
                    crop_box = ImageOps.invert(crop_box)
                if min_mean_prob is not None:
                    txt, probs = self._read_scored(crop_box)
                    if (looped(txt) or gibberish(txt) or len(_JP_CHAR.findall(txt)) < 2
                            or (probs and (sum(probs) / len(probs)) < min_mean_prob)):
                        continue
                else:
                    txt = self._read_text(crop_box)
                    if looped(txt) or gibberish(txt) or len(_JP_CHAR.findall(txt)) < 2:
                        continue
            item = (*mapped, max(best[4], used.conf + 0.001), TEXT_CLASS)
            rescued.append(item)
            seen.append(item)
        return rescued

    def _rescue_dark_ogkalu(self, image: Image.Image, og_all: list[tuple],
                            taken: list[tuple], used: DetectSettings) -> list[tuple]:
        """Re-check sub-threshold ogkalu text candidates on dark backgrounds using a local inverted patch."""
        return self._rescue_ogkalu(image, og_all, taken, used, dark=True, floor=DARK_OGKALU_FLOOR)

    def _rescue_light_ogkalu(self, image: Image.Image, og_all: list[tuple],
                             taken: list[tuple], used: DetectSettings) -> list[tuple]:
        """Re-check sub-threshold ogkalu text candidates on light backgrounds when local patch and hayai agree."""
        return self._rescue_ogkalu(
            image, og_all, taken, used, dark=False, floor=LIGHT_OGKALU_FLOOR, min_mean_prob=LIGHT_OGKALU_MEAN_PROB,
        )

    def _candidates(self, image: Image.Image, floor: float, used: DetectSettings) -> list[tuple]:
        """[(x1, y1, x2, y2, confidence, class)] above floor, from the detector(s) chosen in used."""
        self._tight_boxes = []
        if used.detector == "yolo":
            return self._yolo(image, floor, used)
        if used.detector != "yolo+ogkalu":
            return self._other(used.detector, image, floor, used)
        # the first detector's boxes, plus the second's where the first one found nothing
        first = self._yolo(image, floor, used)
        og_all = self._other("ogkalu", image, min(used.conf2, DARK_OGKALU_FLOOR), used)
        second = [b for b in og_all if b[4] >= used.conf2]
        first = split_lumps(first, second, used.conf)
        taken = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
        for box in second:
            if all(overlap_area(box, t) < 0.3 * min(area(box), area(t)) for t in taken):
                # its own threshold has been applied; make sure the first detector's does not drop it again
                first.append((*box[:4], max(box[4], used.conf + 0.001), box[5]))
        all_taken = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
        dark_rescued = self._rescue_dark_ogkalu(image, og_all, all_taken, used)
        first.extend(dark_rescued)
        light_taken = all_taken + dark_rescued + [b for b in first if b[5] != TEXT_CLASS and b[4] > used.sfx_conf]
        light_rescued = self._rescue_light_ogkalu(image, og_all, light_taken, used)
        self._tight_boxes = [b[:4] for b in light_rescued]
        first.extend(light_rescued)
        return first

    def _other(self, name: str, image: Image.Image, floor: float, used: DetectSettings) -> list[tuple]:
        """An ONNX-only detector, loaded the first time it is chosen."""
        detector = self._extra.get(name)
        if detector is None:
            klass, relative = ONNX_DETECTORS[name]
            path = self.folder / relative
            if not path.is_file():
                raise MissingModelError(f"Thiếu file model: {path}", f"Model file missing: {path}")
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

    def _read_blocks(self, image: Image.Image, settings: DetectSettings | None = None,
                     region_check: bool = False) -> list[tuple[str, tuple, bool]]:
        """[(text, box in image pixels, is a sound effect)]: the text in reading order, then the effects."""
        used = settings or self.settings
        self._tight_boxes = []
        confident, blockers, effects = self._detect(image) if settings is None else self._detect_with(image, used)
        tight_boxes, self._tight_boxes = self._tight_boxes, []
        boxes = drop_nested(confident)
        raw = effects
        effects = merge_effects(raw) if self.sfx else []
        if not boxes and not effects:
            return []
        gray = np.asarray(image.convert("L"), dtype=np.uint8)

        def is_tight(b: tuple) -> bool:
            return any(overlap_area(b, tb) >= 0.5 * min(area(b), area(tb)) for tb in tight_boxes)

        if used.tighten:
            refined = []
            for box in boxes:
                if is_tight(box):
                    refined.append(box)
                else:
                    refined += split_dot_columns(gray, tighten_to_ink(gray, box)[:4])
            boxes = refined
            blockers += boxes                      # so that a split column's crop stops short of the next
        panels = layout.panels_in_reading_order(gray)
        pool = self._furi_worker() if self.furigana else None
        pending: list = []
        found = []
        for box in reading_order(boxes, panels):
            if is_tight(box):
                crop_box = (
                    max(0, int(box[0]) - LIGHT_OGKALU_READ_PAD),
                    max(0, int(box[1]) - LIGHT_OGKALU_READ_PAD),
                    min(image.width, int(box[2]) + LIGHT_OGKALU_READ_PAD),
                    min(image.height, int(box[3]) + LIGHT_OGKALU_READ_PAD),
                )
            else:
                crop_box = contact_padded(box, blockers, *image.size, used.pad_cap)
            intruding = [b for b in boxes if b != box and area(b) <= INTRUDING_SPEECH_AREA * area(box)
                         and overlap_area(box, b) > 0 and overlap_area(crop_box, b) >= NESTED_SHARE * area(b)]
            shown, shown_gray = image, gray
            if intruding:                              # smaller inset speech box (e.g. map label): blank it out
                shown = image.copy()
                fill = (0, 0, 0) if is_dark_ground(gray, box) else (255, 255, 255)
                for b in intruding:
                    shown.paste(fill, tuple(int(v) for v in b[:4]))
                shown_gray = np.asarray(shown.convert("L"), dtype=np.uint8)
            crop = shown.crop(crop_box)
            text = self._read_speech(crop, gray, box, region_check=True) if region_check else self._read_speech(crop, gray, box)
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
                    pending.append((len(found) - 1, pool.submit(self._furigana, shown, shown_gray, box, text)))
        # An effect already read as text is not listed twice: one that speech covers half of. A word drawn
        # large may well have a speech block inside its box and is still an effect.
        effects = [tuple(int(v) for v in e) for e in effects
                   if sum(overlap_area(e, b) for b in boxes) < 0.5 * area(e)]
        sure = {box: max((r[4] for r in raw if overlap_area(r, box) >= SAME_EFFECT * min(area(r), area(box))),
                         default=1.0) for box in effects}
        for box in reading_order(effects, panels):
            # A word drawn across the page is read from its own box: the margin that helps speech brings in so
            # much art around big lettering that the reader gives up after the first letter.
            wide = box[2] - box[0] >= WIDE_EFFECT * (box[3] - box[1])
            crop = box if wide else contact_padded(box, blockers + effects, *image.size, used.pad_cap)
            shown, inside = image, [b for b in boxes if overlap_area(box, b) >= NESTED_SHARE * area(b)]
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
                text = agreed(text, [self._read_text(picture.resize((max(1, picture.width // 2), picture.height))),
                                     self._read_text(picture.convert("L").point(lambda v: 0 if v < 100 else 255))])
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
        self._retake_card()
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
        self._retake_card()
        page = load_rgb_image(path)
        crop = page.crop(region)
        crop_gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        used = self.settings
        # The detector sees a marked area at the scale it sees the whole page at. Blown up to the full size,
        # lettering is far larger than any it knows, and only scraps of a block are found.
        scaled = used.imgsz * max(crop.size) / max(page.size)
        size = min(used.imgsz, max(REGION_MIN_SIDE, -(-int(scaled) // 32) * 32))
        region_settings = replace(used, imgsz=size)
        found_raw = self._read_blocks(crop, settings=region_settings, region_check=True)
        found: list[tuple[str, tuple, bool]] = []
        for text, box, sfx in found_raw:
            kept = self._region_text_ok(crop, crop_gray, box, text, from_detector=True)
            if kept:
                found.append((kept, box, sfx))
        manual_fallback = False
        if not found:
            raw_text = self._read_speech(crop, crop_gray, (0, 0, *crop.size), require_dark_patch=False, region_check=True)
            text = self._region_text_ok(crop, crop_gray, (0, 0, *crop.size), raw_text, from_detector=False)
            if text:
                found = [(text, (0, 0, *crop.size), False)]
                manual_fallback = True
        if not found:
            return []
        crop_confs: list[float | None] = [None] * len(found)
        floor = 0.01 if used.detector.startswith("yolo") else 0.05
        crop_cands = [c for c in self._candidates(crop, floor, region_settings) if c[4] > floor]
        for i, (_, box, _) in enumerate(found):
            best_conf = max(
                (c[4] for c in crop_cands if overlap_area(c, box) >= 0.4 * min(area(c), area(box))),
                default=0.0 if manual_fallback else None,
            )
            crop_confs[i] = round(float(best_conf), 2) if best_conf is not None else None
        # A crop seen on its own looks like plain text to the detector. What kind of lettering it is, is
        # judged as when the whole page is read.
        seen = self._candidates(page, used.sfx_conf, used) if self.sfx else []
        effects = [e for e in seen if e[5] != TEXT_CLASS]
        speech = [t for t in seen if t[5] == TEXT_CLASS and t[4] > used.conf]
        for i, (text, box, _) in enumerate(found):
            there = (box[0] + region[0], box[1] + region[1], box[2] + region[0], box[3] + region[1])
            if any(overlap_area(e, there) >= 0.5 * min(area(e), area(there)) for e in effects) and not any(
                    overlap_area(t, there) >= 0.5 * area(there) for t in speech):
                found[i] = (text, box, True)
        left, top = region[0], region[1]
        return [
            {"id": number, "text": text, "sfx": sfx, "manual": True, "conf": crop_confs[number - 1],
             "box_2d": to_box_2d((box[0] + left, box[1] + top, box[2] + left, box[3] + top), *page.size)}
            for number, (text, box, sfx) in enumerate(found, 1)
        ]
