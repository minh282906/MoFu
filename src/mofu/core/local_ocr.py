"""OCR with two models on this computer: a detector finds the text blocks, hayai-ocr reads each one.

Detector settings start from the user's notebook (manga_ocr.ipynb); crops use the "contact" padding the
detector's model card recommends.
Both run on ONNX Runtime without keeping memory pools: about 1.1 GB on the processor. The detectors move to a
graphics card (built-in ones too) when there is a gigabyte to spare for it: detection 2.0 s a page on the
processor, 0.5 s on built-in graphics, 0.2 s on an RTX 3070, the same boxes. The runtime is imported only when
the models are first loaded.
"""

from __future__ import annotations

import difflib
import gc
import math
import os
import re
import sys
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache, partial
from itertools import groupby, permutations
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from mofu.core import model_packs, ruby
from mofu.core import panels as layout
from mofu.core.boxes import (
    NESTED_SHARE,
    SAME_EFFECT,
    TEXT_CLASS,
    area,
    contact_padded,
    drop_lumps,
    drop_nested,
    even_columns,
    join_passages,
    label_candidates,
    level_line_apart,
    merge_effects,
    next_to,
    overlap_area,
    page_order,
    part_lumps,
    reading_order,
    same_row,
    seen_twice,
    to_box_2d,
    to_the_end,
)
from mofu.core.detectors import (
    DARK_BORDER,
    ONNX_DETECTORS,
    DetectSettings,
    LineReader,
    MojiDetector,
    PpOcrV5Detector,
    border_dark_share,
    decode_detections,
    dot_line,
    is_blank,
    is_blush_hatching,
    is_dark_ground,
    leader_end,
    leaning_column,
    letterbox,
    recommended,
    split_dot_columns,
    split_spaced_column,
    split_wide_gap,
    tighten_to_ink,
    upright_quad,
    whole_letters,
)
from mofu.core.furi_model import COMMIT_NEEDED_GB as FURIGANA_NEEDS_GB
from mofu.core.furi_model import FuriganaModel
from mofu.core.hardware import ModelThread, free_commit_gb, main_graphics_card
from mofu.core.images import load_rgb_image
from mofu.core.library import data_dir
from mofu.core.messages import Bilingual
from mofu.core.reading_checks import (
    _MARKS,
    PLUSES,
    REGION_VLM_MIN_PROB,
    agreed,
    agreed_kanji,
    alone,
    balanced,
    counted,
    cry_vowels_small,
    effect_choice,
    end_put_back,
    gibberish,
    latin_choice,
    letter_put_back,
    line_agreed,
    looped,
    made_level,
    net_word,
    new_reading,
    no_sound,
    outvoted,
    referee,
    region_choice,
    reread_kanji,
    same_but_code,
    same_letter,
    same_reading,
    second_thoughts,
    seen_closer,
    shared,
    sign_before,
    swaps,
    unshared_choice,
    vowels_kept_small,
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
LINES_AREA = 0.008     # of the page: a wide block this large, and read less surely than LINES_DOUBT, is looked at as
LINES_DOUBT = 0.72     # tilted lines (a page of notes seen at a slant), of which three at least and most must be
LINES_SURE = 0.7       # read this surely one by one
TABLE_AREA = 0.05      # of the page: only a block this large is looked at as a table
TABLE_CELLS = 6        # lines of lettering before it can be one
TABLE_ROWS = 3         # rows with two cells or more that make it one
TABLE_LONG = 8         # cells this many times wider than high, on the whole, are lines of prose
RUBY_HEIGHT = 0.7      # a line this much lower than the one under it is its furigana
TABLE_SURE = 0.6       # mean confidence a cell's reading needs
LOOK_AGAIN = 0.6       # a hand-drawn frame read with less mean confidence than this is looked at again
LOOK_SURE = 0.7        # what the second look needs to be believed, and by how much it must be surer
LOOK_SURE_DOTTED = 0.55
LOOK_GAP = 0.3
DOTTED = 0.65          # how well a picture must match itself one dot further on to be a ground of printed dots
_LETTER = re.compile(r"[ぁ-ヺ一-鿿A-Za-z0-9]")
_DIGIT = re.compile(r"[0-9]")
_REPEATED = re.compile(r"(.{1,3})\1+")
_SHOUT = re.compile(r"!+\?+|\?+!+")     # a balloon with nothing else in it
_QUOTED = re.compile(r'["“][×○△◎]["”]')  # a mark named in the text: the answer was "×"
_QUOTE_READ = re.compile(r'["“”][^"“”]?["“”]?|[^"“”]["“”]')  # what the reader makes of one standing alone ("メ)
_CROSS = re.compile(r'["“”]?[Xx]["“”]')
_CHAPTER = re.compile(r"第[0-9０-９一二三四五六七八九十百壱弐参肆伍]+[話章回幕夜]")
SURE_ALREADY = 0.7             # a block read once with every letter this sure is not looked at for leaning ones
UNSURE_LEANING = 0.6           # below this a letter may be one that leans, and its line is read again made level
SLANTS = {True: (0.0, 0.3, 0.45, 0.6), False: (0.0, -0.25, 0.25)}    # of the letters of an upright and of a level line
UNSURE_KANJI = 0.9              # below this the first reader may be writing a commoner kanji for a rare one
REPEATED = 4                    # times one word stands in a block before its columns are read alone
_CRY = re.compile(r"[ぁ-ゖァ-ヺー〜~…]{3,}?[^\w\s]*[♥♡♪!?！？]")
_LATIN = re.compile(r"(?=(?:.*[A-Za-z]){4})[\x20-\x7e]+")
GUESSED_LINES, LINES_LETTERS = 0.35, 10  # so are this many letters read less surely than this on the whole (tiny notes)
GUESSED_MARKS = 0.2                    # marks alone (...) read less surely than this are a guess at lettering it cannot read
_JP_CHAR = re.compile(r"[ぁ-ゟァ-ヿ一-鿿々]")
_LIST_LEAD = frozenset("・•●○■□◆◇▼▶★☆※①②③④⑤⑥⑦⑧⑨⑩")
BLUSH_CHARS = set("ハノミシソツン/\\|｜一二三ー")
DETECTOR_FILE = "hayai-yolo26l-seg.onnx"
PPOCR_SUBPATH = Path("ppocrv5") / "det.onnx"
MOJI_SUBPATH = Path("moji") / "v5.onnx"
REFEREE_SUBPATH = Path("ppmanga") / "rec.onnx"
MOJI_FLOOR = 0.2               # low: whatever it adds must then be read alike by both readers
SPREAD_GAP = 2.5               # letters of one heading stand no further apart than this many of their heights
LONE_MARK = "\u3099"
VOICED = "がぎぐげござじずぜぞだぢづでどばびぶべぼガギグゲゴザジズゼゾダヂヅデドバビブベボヴ"
LATIN_SURE = 0.75              # Latin lettering read less surely than this on the mean is shown to the other reader
DOUBTFUL_READ = 0.6            # a block with a character less sure than this is read again closer to the text
SURE_LEANING = 0.8            # a slanted hand-drawn line read less surely than this is read at other angles too
SURE_PASSAGE, LONG_PASSAGE = 0.9, 5      # so many even columns read less surely than this are read one by one
DOUBTFUL_LETTER = 0.5         # a letter the reader is less sure of than this is looked at again in its own column
LEANING_SURE = 0.9             # mean probability every column of a leaning block must be read with
WEAK_EFFECT_FLOOR = 0.1        # the first detector's own doubtful effects (ばーん in white on a dark tone, seen at 0.20)
WEAK_EFFECT_SURE = 0.85        # and how surely they must be read: marks of movement pass for フフフ at 0.80
PART_FLOOR = 0.2                 # the first detector's two boxes side by side in a block: this sure of both, and
PART_SHARE = 0.4                 # at least so much of what it is of the block whole
REST_FLOOR = 0.05                # its boxes of what is left beside a passage, see _rest_seen
PART_AGAIN = (0.15, 0.2)         # the same two inside a passage already parted so, where a third is likelier
OTHER_LETTERING = 1.2            # letters this much larger than those beside them are another passage
MOJI_SURE_EFFECT = 0.5         # Moji surer than this of an effect, against those who see writing there
SURE_LETTERING = 0.8           # Moji this sure of an effect, it is lettering if another reader agrees: two drawings of 41 came to 0.84
WHOLE_EFFECT = 0.1             # a box round the pieces of an effect counts from here: the three readers have to agree on it
OUTVOTE_FLOOR = 0.5            # Moji this sure of a block, two other readers may overrule the first (われ, わわ, わわ)
WORDS_FLOOR = 0.7              # Moji this sure of one block over several pieces of writing filed as effects
JOIN_FLOOR = 0.4               # a detector this sure that speech and the effect beside it are one block
HALF_EFFECT_FLOOR = 0.05       # next to a ッ on its own, whose first letters must be somewhere (ト...ッ, seen at 0.08)
MOJI_FIT_FLOOR = 0.3           # of a box that only has to agree with one already found
OCR_FOLDER = "hayai-onnx"
READER_PRECISION = "int8"      # what the model's author ships for processors
REGION_MIN_SIDE = 320          # a marked area is shown to the detector no smaller than this
FURIGANA_IDLE_SECONDS = 180    # without reading for this long, the furigana model gives its 2 GB back
COMMIT_NEEDED_GB = 2.0         # measured: 1.1 GB while reading, a short rise to 1.8 while loading
CARD_NEEDS_GB = 1.3            # measured: what the detectors take on top of that on a graphics card, when lean
CARD_KEEPS_GB = 4.2            # and when the line finder too keeps what it took for the next page, which is faster
READING_SPARE_GB = 0.9         # once loaded: what reading may still take of COMMIT_NEEDED_GB
MAX_NEW_TOKENS = 128


_OUT_OF_MEMORY = re.compile(r"not enough memory|bad allocation|out of memory|8007000E", re.I)     # as ONNX Runtime says it
_CARD_RESET = re.compile(r"887A00(?:05|06|07|20)")      # Windows restarted the card's driver: every model on it is dead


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


def _can_write_dir(folder: Path) -> bool:
    probe = folder / ".write_probe.tmp"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def models_dir() -> Path:
    """OBYG_MODELS overrides; source checkout uses repo/models; packaged app uses models/ beside MoFu.exe when it
    already holds the base pack (or has older models and is writable), otherwise %LOCALAPPDATA%/MoFu/models."""
    override = os.environ.get("OBYG_MODELS")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        beside = Path(sys.executable).resolve().parent / "models"
        if model_packs.pack_installed(beside, "base"):
            return beside
        if model_packs.has_any_model(beside) and _can_write_dir(beside):
            return beside
        return data_dir() / "models"
    return Path(__file__).resolve().parents[3] / "models"


# ---------------------------------------------------------------- the models


def is_folio(text: str, box: tuple, panels: list[tuple], gray: np.ndarray) -> bool:
    """The number of the page itself: a bare number at the top or foot of the page, outside every panel or alone on
    bare paper from one side to the other."""
    x, y, height = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, gray.shape[0]
    return (bool(re.fullmatch(r"[(（ー\-–—]?\s?[0-9]{1,3}\s?[)）ー\-–—]?", text)) and not 0.07 * height < y < 0.93 * height
            and bool(panels) and (not any(p[0] < x < p[2] and p[1] < y < p[3] for p in panels)
                                  or _alone_across(gray, box)))


def _alone_across(gray: np.ndarray, box: tuple) -> bool:
    x1, y1, x2, y2 = (int(v) for v in box[:4])
    band = gray[max(0, y1 - 4):y2 + 4]
    return not (np.hstack((band[:, :max(0, x1 - 6)], band[:, x2 + 6:])) < 200).any()


_LARGE = str.maketrans("ぁぃぅぇぉっゃゅょゎゕゖ", "あいうえおつやゆよわかけ")


def as_large_hiragana(letter: str) -> str:
    return (chr(ord(letter) - 0x60) if "ァ" <= letter <= "ヶ" else letter).translate(_LARGE)


def one_letter_mended(text: str, column: str, second: str) -> str:
    """text, with the one letter changed in which a column of it, as two readers both see it, differs. Kana that differ
    in size or kind alone (り, リ) are left: a column by itself says less about those."""
    column, second = (re.sub(r"[―—]", "ー", t) for t in (column, second))
    if column != second or len(column) < 2 or column in text:
        return text
    places = [(i, off[0]) for i in range(len(text) - len(column) + 1)
              if len(off := [n for n, letter in enumerate(column) if letter != text[i + n]]) == 1]
    if len(places) != 1:
        return text
    at, n = places[0]
    old, letter = text[at + n], column[n]
    if not _LETTER.match(old) or not _LETTER.match(letter) or as_large_hiragana(old) == as_large_hiragana(letter):
        return text
    return text[:at + n] + letter + text[at + n + 1:]


def _alone(text: str) -> bool:
    """Whether text is one of the marks that make a line by themselves: !? or "×"."""
    return bool(_SHOUT.fullmatch(text) or _QUOTED.fullmatch(text))


def without_edges(crop: Image.Image) -> Image.Image:
    """crop with whatever runs off its edges painted over: what is left is print, not the drawing behind it."""
    page = np.array(crop.convert("RGB"))
    gray = page.mean(axis=2)
    ground = int(np.median(gray))
    count, labels = cv2.connectedComponents((np.abs(gray - ground) > 40).astype(np.uint8), connectivity=8)
    edge = set(labels[0]) | set(labels[-1]) | set(labels[:, 0]) | set(labels[:, -1])
    over = np.isin(labels, [n for n in range(1, count) if n in edge]).astype(np.uint8)
    page[cv2.dilate(over, np.ones((3, 3), np.uint8)) > 0] = ground
    return Image.fromarray(page)


class LocalOcr:
    """Both models, loaded once; every call is served by the same thread, one at a time."""

    def __init__(self, folder: Path | None = None, use_gpu: bool | None = None) -> None:
        self.folder = Path(folder) if folder else models_dir()
        self.use_gpu = use_gpu            # None: use a graphics card when there is memory enough
        self._on_card = False
        self._lean = False                # on the card, but the line finder hands its memory back after every look
        self._starved = False             # memory ran out once: every detector does, which is much slower
        self._why_cpu = ""                # why the detector is not on the card: "", "memory", "no_card", "failed"
        self.furigana = True              # also read the small kana beside the columns
        self.sfx = True                   # also read sound effects, listed apart
        self.device_name = ""
        self._detector: Any = None
        self._reader: Any = None
        self._extra: dict[str, Any] = {}                  # other detectors, loaded when first chosen
        self._warm = False                               # whether what the first page needs is open
        self._ppocr: PpOcrV5Detector | None = None
        self._ppocr_missing: bool = False
        self._moji: MojiDetector | None = None
        self._seen_first: list[tuple] = []               # every guess of the first detector on that page
        self._moji_boxes: list[tuple] | None = None      # what it sees on the page being read
        self._parted: list[tuple] = []                   # boxes cut out of a doubted one round two passages
        self._parts_seen: list[tuple] = []               # its boxes of lettering at every size it looked, for _two_letterings
        self._moji_seen: list[tuple] = []                # the same with its names, for _file_effects
        self._sure_of: dict[str, float] = {}             # what was read on that page -> its least sure letter, at best
        self._seen_in: dict[str, Image.Image] = {}       # and the picture it was read so surely from
        self._page_lines: list[tuple] = []               # what PP-OCRv5 saw on that whole page
        self._agreed: set[str] = set()                   # texts of that page the line reader sees letter for letter the same
        self._line_reader: LineReader | None = None
        self._furi = FuriganaModel(self.folder)
        self._furi_last = 0.0
        self._furi_timer: threading.Timer | None = None
        self._read_lock = threading.RLock()
        self._pool: ThreadPoolExecutor | None = None
        self._strip_pool: ThreadPoolExecutor | None = None
        self._ahead_pool: ThreadPoolExecutor | None = None
        self.settings: DetectSettings = recommended(DetectSettings.detector)
        self._thread = ModelThread()
        self._tight_boxes: list[tuple] = []
        self._skip_tighten: list[tuple] = []
        self._detected_panels: list[tuple[int, int, int, int]] = []
        self._doubtful_panels: list[tuple[int, int, int, int]] = []
        self._small_panels: list[tuple[int, int, int, int]] = []       # as seen on the smaller page

    @property
    def ready(self) -> bool:
        return self._reader is not None

    @property
    def needs_load(self) -> bool:
        """Whether a page asked for now would first wait for models: not loaded yet, or put away after a quiet time."""
        return not self._warm or (self.furigana and not self._furi.running and not self._furi.missing())

    def _warm_up(self) -> None:
        """Do once what the first page would otherwise wait for: open the other detectors and unpack the
        word lists. Anything wrong here is left for the page itself to meet and report."""
        if self._warm:
            return
        self._warm = True
        blank = Image.new("RGB", (960, 1360), "white")
        try:
            ruby.warm_up()
            self._yolo(blank, 0.5, self.settings)
            self._other("ogkalu", blank, 0.5, self.settings)
            self._ppocr_detector()
        except Exception:
            pass

    def packs_status(self) -> dict:
        return model_packs.status(self.folder)

    def load(self, allow_missing_furi: bool = False) -> str:
        """Load the models if needed and return the name of the device they run on."""
        def everything() -> str:
            name = self._load_now()
            if self.furigana and not (allow_missing_furi and self._furi.missing()):
                self._start_furigana()
            self._warm_up()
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

    def _furigana(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str,
                  left_limit: int | None = None, right_limit: int | None = None,
                  top_limit: int | None = None, settled: bool = False) -> str:
        """text with the furigana printed beside the block; settled: no reader is asked about the text again."""
        if not any("ぁ" <= c <= "ヿ" or "一" <= c <= "鿿" for c in text):
            return text                                            # no Japanese in it: dots, digits, Latin
        self._start_furigana()
        if not settled:
            text = self._by_vote(image, gray, box, text)
            helper = self._line_helper()
            if helper is not None and "\n" not in text and re.search(r"([ぁ-ゖァ-ヺ])\1\1", text):
                near = image.crop((max(0, int(box[0]) - 8), max(0, int(box[1]) - 8), int(box[2]) + 8, int(box[3]) + 8))
                level = box[2] - box[0] >= 1.5 * (box[3] - box[1])
                text = counted(text, helper.read(near) if level else ruby.by_columns(image, gray, tuple(int(v) for v in box[:4]), helper.read),
                               lru_cache(maxsize=1)(lambda: self._furi.text(near)))
            if self._reader is not None:
                text = self._without_false_mark(image, box, text)
                text = self._one_opening(image, box, text)
                text = self._not_made_up(image, box, text)
                if not text:
                    return text
                text = self._level_on_dots(image, box, text)
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        bw, bh = max(1, x2 - x1), max(1, y2 - y1)
        dark = is_dark_ground(gray, box)
        horiz = bw >= 1.5 * bh
        eff_x2 = x2
        if not horiz:
            furi_box = ruby.box_with_furigana(gray, box, text)
            furi_x2 = int(furi_box[2])
            if right_limit is not None:
                furi_x2 = min(furi_x2, right_limit)
            eff_x2 = max(x2, furi_x2)
        eff_box = (x1, y1, eff_x2, y2)
        eff_bw = max(1, eff_x2 - x1)
        pad = max(6, min(eff_bw, bh) // 12)
        top_pad = int(0.6 * bh) if bw >= ruby.FLAT_LINE * bh else pad
        if not horiz and text[0] in "一二":        # flat, low in its square: its furigana starts above it (一歩《いっぽ》)
            top_pad = max(top_pad, int(0.8 * (eff_bw * bh / len(text)) ** 0.5))
        if top_limit is not None:
            top_pad = max(0, min(top_pad, y1 - top_limit))
        right_pad = 4 if bw > ruby.FLAT_LINE * bh else 2 * pad + 8
        crop_x1 = max(0, min(x1, x1 - pad if left_limit is None else max(left_limit, x1 - pad)))
        target_x2 = eff_x2 + right_pad
        crop_x2 = min(image.width, max(eff_x2, target_x2 if right_limit is None else min(right_limit, target_x2)))
        if crop_x2 <= crop_x1:
            crop_x1, crop_x2 = max(0, x1 - pad), min(image.width, target_x2)

        def shown(above: int, invert: bool = False) -> Image.Image:
            crop = image.crop((crop_x1, max(0, y1 - above), crop_x2, min(image.height, y2 + pad)))
            return ImageOps.invert(crop.convert("RGB")) if invert else crop

        def list_readings(invert: bool) -> list[str]:
            found = self._furi.readings(shown(top_pad, invert))
            if not found and ruby.HAS_RUBY_BASE.search(text):
                # Small pieces are sometimes passed over: show it twice the size (skip huge crops to avoid OOM/500).
                # Horizontal writing, one line or several, may have its kana just above the box.
                crop = shown(top_pad, invert)
                if max(crop.width, crop.height) < 500:
                    found = self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))
                    # nothing at first, then katakana alone (ズーボーシュズル, by a line of handwriting): a guess, unless seen again
                    if found and all(ruby.KATAKANA.match(w) and len(w) >= 3 for line in found for w in line.split()):
                        crop = shown(top_pad + 6, invert)
                        again = self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))
                        found = found if "".join("".join(again).split()) == "".join("".join(found).split()) else []
                elif eff_x2 > x2:                                  # big lettering: without the wide margin on the right
                    near = image.crop((crop_x1, max(0, y1 - top_pad), min(crop_x2, x2 + 2 * pad), min(image.height, y2 + pad)))
                    found = self._furi.readings(ImageOps.invert(near.convert("RGB")) if invert else near)
                if not found and bw > bh and top_pad == pad:
                    wide_above = int(0.6 * bh)
                    if top_limit is not None:
                        wide_above = max(0, min(wide_above, y1 - top_limit))
                    found = self._furi.readings(shown(wide_above, invert))
            return found

        @lru_cache(maxsize=None)
        def by_strips(plain: str, helped: bool) -> str:
            """plain with what a reader sees in each strip; one look per reader serves every question below."""
            return ruby.annotate(image, gray, eff_box, plain, self._line_helper().read if helped else self._strip_reader())

        def attach_for(listed: list[str], invert: bool) -> str:
            @lru_cache(maxsize=1)
            def closer() -> list[str]:
                crop = shown(top_pad, invert)
                long_side = max(1, crop.width, crop.height)
                wanted = 3.0 if min(crop.width, crop.height) < 120 and long_side < 350 else 2.0
                scale = min(wanted, 720.0 / long_side)
                if scale <= 1.05:
                    return self._furi.readings(crop)
                return self._furi.readings(
                    crop.resize((max(1, round(crop.width * scale)), max(1, round(crop.height * scale))),
                                Image.Resampling.LANCZOS)
                )

            looked = []

            def laid(reader: Callable[[Image.Image], str], helped: bool) -> str:
                def located() -> str:
                    looked.append(True)
                    return by_strips(text, helped)
                return ruby.attach(text, listed, located, closer, lambda: ruby.spots(image, gray, eff_box, text, reader))

            first = laid(self._strip_reader(), False)
            helper = self._line_helper() if looked else None
            if helper is None:
                return first
            # The strips had to be looked at: the line reader looks too, and is believed only when the dictionary
            # accounts for more of the text its way (夢村《ゆめむら》叶《かなえ》, not 夢 bare and 村叶《ゆめむらかなえ》).
            second = laid(helper.read, True)
            return second if ruby.accounted(second) > ruby.accounted(first) else first

        listed = list_readings(invert=False)
        self._furigana_used()
        attached = attach_for(listed, invert=False)
        # Note: if orig attaches furigana to only a subset of kanji on a dark-ground block and misses another,
        # the inverted fallback is skipped ("｜" in attached); avoided comparing counts to prevent hallucinated ruby.
        if dark and ruby.HAS_RUBY_BASE.search(text) and "｜" not in attached:
            inv_listed = list_readings(invert=True)
            self._furigana_used()
            if inv_listed:
                attached = attach_for(inv_listed, invert=True)
        if listed and ruby.accounted(attached) < len(text):
            closed = ruby.closed_up(image, gray, box, text)
            for edge in (crop_x2, x2 + pad, x2 + 4 * pad) if closed is not None else ():
                look = closed.crop((crop_x1, max(0, y1 - top_pad), min(image.width, edge), min(image.height, y2 + pad)))
                nearer = ruby.attach(text, self._furi.readings(look), lambda: text, None, lambda: [])
                if ruby.accounted(nearer) == len(text):
                    attached = nearer
                    break
        # A word read only in part (依頼《いらい》料): a few pixels more or less around the block change what is read.
        for wide, tall in ((3, 3), (5, 5), (9, 3), (3, 9), (7, 8)):
            if not ruby.half_read(attached):
                break
            look = image.crop((max(0, crop_x1 - wide), max(0, y1 - top_pad - tall),
                               min(image.width, crop_x2 + wide), min(image.height, y2 + pad + tall)))
            attached = ruby.fuller(attached, ruby.attach(text, self._furi.readings(look), lambda: text, None, lambda: []))
        # A word read in a way it cannot sound (宮守《やもり》): the same, with more around it and twice the size.
        seen: list[list[str]] = []
        for margin, size in ((3, 1), (8, 1), (0, 2), (8, 2)):
            if not ruby.unread_words(attached):
                break
            look = image.crop((max(0, crop_x1 - margin), max(0, y1 - top_pad - margin),
                               min(image.width, crop_x2 + margin), min(image.height, y2 + pad + margin)))
            if size > 1:
                look = look.resize((size * look.width, size * look.height), Image.Resampling.LANCZOS)
            seen.append(self._furi.readings(look))
            attached = ruby.read_again(attached, ruby.attach(text, seen[-1], lambda: text, None, lambda: []))
        attached = ruby.name_by_majority(attached, seen)
        # or its column alone (囁《さきゃ》 in the block, ささや by itself)
        columns = ruby.strips(gray, box)[0] if bh > bw and ruby.unread_words(attached) else []
        for n, column in enumerate(columns if len(columns) > 1 else ()):
            if not ruby.unread_words(attached):
                break
            edge = columns[n - 1][0] if n else crop_x2
            look = image.crop((max(0, int(column[0]) - 2), max(0, y1 - top_pad), min(image.width, int(edge)), min(image.height, y2 + pad)))
            attached = ruby.read_again(attached, ruby.attach(text, self._furi.readings(look), lambda: text, None, lambda: []))
        attached = ruby.not_said_twice(attached)
        if self._line_helper() is not None:
            attached = ruby.settle(attached, lambda t: by_strips(t, True), lambda t: by_strips(t, False))
        else:                                                   # the word list alone still tells かんぺき from かんべき
            attached = ruby.settle_marks(attached, lambda: by_strips(text, False))

        def over_line() -> list[str]:
            """What the two other readers see in the small print over a level line, cut out by its height."""
            part = gray[max(0, y1 - top_pad):y2, x1:x2].astype(int)
            runs = ruby.ink_rows(part) if horiz and part.size else []
            tall = max((b - a for a, b in runs), default=0)
            over = next(((a, b) for (a, b), (c, d) in zip(runs, runs[1:]) if d - c == tall and 0.2 * tall <= b - a <= 0.7 * tall), None)
            if over is None or self._line_helper() is None:
                return []
            at = max(0, y1 - top_pad)
            strip = image.crop((max(0, x1 - 3), max(0, at + over[0] - 2), min(image.width, x2 + 3), at + over[1] + 2))
            return [self._line_helper().read(strip), self._read_text(strip)]

        @lru_cache(maxsize=1)
        def larger() -> list[str]:
            return [line for crop, size in ((shown(top_pad), 2), (shown(top_pad), 3), (shown(top_pad // 2), 2))
                    for line in self._furi.readings(crop.resize((size * crop.width, size * crop.height), Image.Resampling.LANCZOS))
                    ] + over_line()

        attached = ruby.place_left_over(attached, listed, larger)
        attached = ruby.right_kanji(attached, lambda: self._furi.text(shown(pad)),
                                    lambda t: ruby.attach(t, listed, lambda: t, None, lambda: []))
        attached = self._kanji_by_line_reader(image, gray, box, attached)
        return ruby.counted_marks(ruby.voiced_inside(ruby.small_tsu(self._beside_one(image, gray, box, attached), larger)))

    def _beside_one(self, image: Image.Image, gray: np.ndarray, box: tuple, marked: str) -> str:
        """marked, with a reading the dictionary cannot lay over a run of kanji (愛想悪《わり》) moved to the one kanji
        it is printed beside: the block has a single stretch of small print, no taller than one character, and the
        reader sees that one kanji of the run at its height."""
        odd = [m for m in ruby.MARKED.finditer(marked)
               if len(m[1]) > 1 and len(m[2]) <= 3 and all(ruby.KANJI.fullmatch(c) for c in m[1])
               and not ruby.can_read(m[1], m[2])]
        if len(odd) != 1:
            return marked
        columns, small = ruby.strips(gray, box)
        if len(small) != 1:
            return marked
        (left, top, right, bottom), number = small[0]
        column = columns[number]
        wide = column[2] - column[0]
        if bottom - top > 1.3 * wide:
            return marked
        middle = (top + bottom) // 2
        row = image.crop((max(0, int(column[0]) - 2), max(0, int(middle - 0.55 * wide)),
                          min(image.width, int(column[2]) + 2), min(image.height, int(middle + 0.55 * wide))))
        seen = [c for c in self._read_scored(row)[0] if ruby.KANJI.fullmatch(c)]
        base, reading = odd[0][1], odd[0][2]
        if len(seen) != 1 or base.count(seen[0]) != 1:
            return marked
        at = base.index(seen[0])
        return (marked[:odd[0].start()] + f"{base[:at]}｜{base[at]}《{reading}》{base[at + 1:]}" + marked[odd[0].end():])

    def _by_vote(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
        """text, read from an upright block, with single characters put right by the two other readers together."""
        helper = self._line_helper()
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        if helper is None or "\n" in text:
            return text

        def cut(pad: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad)))

        def rows() -> str:
            """What the line reader sees through a slot as high as a letter, moved down a level block. No detector: this
            runs beside the page's own thread, and two threads on one graphics card end the program."""
            high = max(8, round(math.sqrt((x2 - x1) * (y2 - y1) / len(text))))
            return "".join(helper.read(image.crop((max(0, x1 - 4), y, min(image.width, x2 + 4), min(image.height, y + high))))
                           for y in range(max(0, y1 - high // 4), max(y1 + 1, y2 - high // 2), max(2, high // 3)))

        second = lru_cache(maxsize=1)(lambda: self._furi.text(cut(8)))
        line = None
        if x2 - x1 < 1.5 * (y2 - y1):
            line = ruby.by_columns(image, gray, (x1, y1, x2, y2), helper.read)
            voted = outvoted(text, line, second)
            if voted != text:
                voted = agreed_kanji(voted, second, lambda: helper.read(cut(0)))
            if voted != text and self._reader is not None:
                voted = vowels_kept_small(text, voted, (self._read_scored(cut(pad))[0] for pad in (0, 20)))
            # beside a passage it was one box with, a cut line may end early for two readers at once (すみません)
            parted = any(overlap_area(b, box) >= 0.7 * max(area(b), area(box)) for b in self._parted)
            if voted != text or same_reading(text, line) and not parted:
                if same_reading(voted, line):
                    self._agreed.add(voted)
                return voted
        if self._reader is None:
            return text
        if x2 - x1 >= 6 * (y2 - y1) and x2 - x1 >= 0.4 * len(text) * (y2 - y1):
            text = line_agreed(text, helper.read(cut(4)), second)
        look = lru_cache(maxsize=None)(lambda pad: self._read_scored(cut(pad))[0])
        ones = re.sub("(?<=[一-鿿])[―—ー─]{2}(?=[一-鿿])", "一一", text)                # 金田一一, a name
        if ones != text and sum(same_reading(look(pad), ones) for pad in (4, 10, 20)) >= 2:
            return ones
        seen = seen_closer(text, (look(pad) for pad in (8, 20)), second, rows if line is None else lambda: line)
        if line is None:
            return letter_put_back(seen, second(), (partial(look, pad) for pad in (0, 6))) if len(seen) >= 10 else seen
        seen = second_thoughts(seen, [partial(look, pad) for pad in (8, 0, 20)], lambda: [line, second()],
                               parted or shared(seen, line) <= 0.6)
        return end_put_back(letter_put_back(seen, second(), (partial(look, pad) for pad in (6, 10, 14))), second(),
                            (partial(look, pad) for pad in (0, 4)))

    def _code_by_vlm(self, image: Image.Image, box: tuple, text: str, pool: ThreadPoolExecutor) -> str:
        """text with Latin letters or digits in it (DI-01出ろ) as the manga VLM reads them (D-01) at two sizes alike, the
        Japanese around them being the same to both. A clock, all digits, is left to the line reader: of the reader's
        own looks, the one with the digits it sees."""
        plain = unicodedata.normalize("NFKC", text)
        if not re.search("[A-Za-z]", plain) or "\n" in text or len(plain) > 40:
            return text
        x1, y1, x2, y2 = (int(v) for v in box[:4])

        def near(pad: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad)))
        if ":" in plain and re.fullmatch("[A-Z0-9: .'!]+", plain) and self._line_helper() is not None:
            digits = "".join(_DIGIT.findall(self._line_helper().read(near(3))))
            looks = [self._read_scored(near(pad))[0] for pad in (0, 3, 6)] if len(digits) >= 3 else []
            return next((t for t in looks if re.fullmatch("[0-9: ]+", t) and "".join(_DIGIT.findall(t)) == digits), text)
        first, second = (pool.submit(self._vlm_text, near(pad)).result() for pad in (4, 10))
        return same_but_code(text, first) if same_reading(first, second) else text

    def _kanji_by_line_reader(self, image: Image.Image, gray: np.ndarray, box: tuple, marked: str) -> str:
        """marked, with a kanji that cannot be said the way it is printed (董野《すみれの》) as the line reader sees it,
        if that one can (菫野)."""
        helper = self._line_helper()
        if helper is None or box[2] - box[0] >= 1.5 * (box[3] - box[1]):
            return marked
        return ruby.right_kanji(marked, lambda: ruby.by_columns(image, gray, box, helper.read))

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
        # four read as fast as eight, and HayaiOnnx has room for another read or more beside it
        options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 4) // 2))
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
        free = free_commit_gb()
        needed = READING_SPARE_GB if loaded else COMMIT_NEEDED_GB
        if self.furigana and not self._furi.running:
            needed += FURIGANA_NEEDS_GB
        self._lean = free is not None and free < needed + CARD_KEEPS_GB
        if self.use_gpu is not None:
            return self.use_gpu
        return free is not None and free >= needed + CARD_NEEDS_GB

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
            self._ppocr = None
            self._moji = None

    def _with_less_memory(self, read: Callable[[], Any]) -> Any:
        """read(), once more when memory ran out halfway (another program took it): first lean, then without the card.
        When the card was restarted under it, the same again with the models loaded anew, then without the card."""
        reset = False
        while True:
            try:
                return read()
            except Exception as error:
                lost = bool(_CARD_RESET.search(str(error)))
                if not self._on_card or not (lost or _OUT_OF_MEMORY.search(str(error))):
                    raise
            if reset if lost else self._starved:
                self._on_card, self._why_cpu = False, "failed" if lost else "memory"
            reset, self._starved = reset or lost, self._starved or not lost
            self._lean = self._lean or self._starved
            self._detector = None
            self._extra.clear()
            self._ppocr = self._moji = None
            gc.collect()                                        # a dead device lives on while anything holds it
            self._detector, name, why = self._open_detector()
            self.device_name, self._why_cpu = name or "CPU", why or self._why_cpu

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

    def _onnx_session(self, path: Path, lean: bool = False) -> tuple[Any, str]:
        """(session, card name or "") on the graphics card through DirectML when possible; lean: it hands its memory back."""
        import onnxruntime as ort

        card, name = main_graphics_card(built_in=True) if self._on_card else (-1, "")
        if card >= 0 and "DmlExecutionProvider" in ort.get_available_providers():
            options = ort.SessionOptions()
            options.log_severity_level = 3
            options.enable_mem_pattern = False                    # both required by DirectML
            if self._starved or lean:
                options.add_session_config_entry("ep.dml.disable_memory_arena", "1")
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
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")   # threads that wait do not burn the CPU
        return options

    def _read_text(self, image: Image.Image) -> str:
        # ONNX Runtime InferenceSession.run() is thread-safe and shares the weights across threads without extra RAM.
        return str(self._reader.read(image.convert("RGB"), MAX_NEW_TOKENS)).strip()

    def _read_scored(self, image: Image.Image) -> tuple[str, list[float]]:
        """Read one block and its greedy token probabilities when supported by the loaded ONNX reader."""
        if hasattr(self._reader, "read_scored") and "_read_text" not in self.__dict__:
            picture = image.convert("RGB")
            text, probs = self._reader.read_scored(picture, MAX_NEW_TOKENS)
            text = str(text).strip()
            if probs and min(probs) > self._sure_of.get(text, -1.0):
                self._sure_of[text], self._seen_in[text] = min(probs), picture
            return text, list(probs)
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

    def _read_ahead(self, pictures: Iterable[Image.Image]) -> None:
        """Has the reader look at pictures that will be asked for anyway, beside whatever else is going on: the answers wait
        in its memory. Only the waiting is saved, no reading changes."""
        if not hasattr(self._reader, "read_scored") or "_read_text" in self.__dict__:
            return
        if self._ahead_pool is None:
            self._ahead_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mofu-ahead")
        for picture in pictures:
            self._ahead_pool.submit(self._reader.read_scored, picture.convert("RGB"), MAX_NEW_TOKENS)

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
        """Two threads that see to the furigana of blocks while the main thread reads the next ones: the furigana model takes
        one question at a time, and while it answers for one block the other readers look at another."""
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mofu-furigana")
        return self._pool

    def _line_looks(self, image: Image.Image, box: tuple) -> Iterator[str]:
        """What the line reader sees in an effect at three sizes."""
        helper = self._line_helper()
        return (helper.read(self._near(image, box, pad)) for pad in (3, 5, 8)) if helper is not None else iter(())

    def _whole_effects(self, image: Image.Image, found: list, pool: ThreadPoolExecutor) -> list:
        """found, with an effect that was boxed in pieces (だ, だ of だだだ; ぽ, わぁ of ぽちゃん) put back whole: a detector
        has a box round them all, and in it the three readers see the same word, longer than the pieces together."""
        for c in sorted((c for c in [*self._seen_first, *self._moji_seen] if c[5] in ("sfx", 1) and c[4] >= WHOLE_EFFECT), key=area):
            box = tuple(int(v) for v in c[:4])
            inside = [e for e in found if overlap_area(e[1], box) >= 0.3 * area(e[1])]
            pieces = "".join("".join(_LETTER.findall(e[0])) for e in inside)
            if not inside or any(not e[2] or e[1] in self._row_quads or overlap_area(e[1], box) < 0.8 * area(e[1]) for e in inside):
                continue
            if area(box) < 1.2 * sum(area(e[1]) for e in inside):
                continue
            short = min(box[2] - box[0], box[3] - box[1])
            sure = c[5] == "sfx" and c[4] >= SURE_LETTERING           # キ of キラッ drawn as a spark: the line reader has no say
            line = self._read_scored(self._near(image, box, round(0.06 * short) if sure else 3))[0]
            if not re.fullmatch("[ぁ-ゖァ-ヺー]{3,}", line) or len(line) <= len(pieces):
                continue
            if sure:
                same = line.endswith(pieces) and self._read_scored(self._near(image, box, round(0.03 * short)))[0] == line and all(
                    self._seen_by_vlm(image, box, pool, round(by * short)) == line for by in (0.03, 0.06, 0.1))
            else:
                same = False
            if same or next(self._line_looks(image, box), "") == line == self._seen_by_vlm(image, box, pool, 3):
                at = found.index(inside[0])
                found = [e for e in found[:at] if e not in inside] + [(line, box, True)] + [e for e in found[at:] if e not in inside]
        return found

    def _letter_and_rest(self, image: Image.Image, found: list, pool: ThreadPoolExecutor) -> list:
        """found, with a lone large letter Moji is sure of as the manga VLM reads it at three sizes where the reader never
        sees what it is held for (ゲ, not グ); and made one with the rest of its word across a face (ゲ, ブッ), where the line
        reader sees just that word in a strip over both."""
        def sure(entry: Any) -> bool:
            return entry[2] and entry[1] not in self._row_quads and self._kind_there(entry[1], ("sfx",), ()) >= SURE_LETTERING

        helper = self._line_helper()
        for first in [e for e in found if re.fullmatch("[ァ-ヺ]", e[0]) and sure(e)]:
            box, entry = first[1], first
            short = min(box[2] - box[0], box[3] - box[1])
            looks = {self._seen_by_vlm(image, box, pool, round(by * short)) for by in (0, 0.06, 0.1)}
            if (len(looks) == 1 and re.fullmatch("[ァ-ヺ]", said := next(iter(looks))) and said != first[0]
                    and all(self._read_scored(self._near(image, box, round(by * short)))[0] != first[0] for by in (0, 0.06, 0.1))):
                entry = (said, *first[1:])
            rest = [e for e in found if re.fullmatch("[ァ-ヺ][っッ]", e[0]) and sure(e) and 0 < e[1][0] - box[2] < 3 * (box[2] - box[0])
                    and min(box[3], e[1][3]) - max(box[1], e[1][1]) >= 0.4 * min(box[3] - box[1], e[1][3] - e[1][1])]
            if len(rest) == 1 and helper is not None:
                b = rest[0][1]
                both = (box[0], min(box[1], b[1]), b[2], max(box[3], b[3]))
                strip = min(both[2] - both[0], both[3] - both[1])
                if any(helper.read(self._near(image, both, round(by * strip))) == entry[0] + rest[0][0] for by in (0, 0.03, 0.06, 0.1)):
                    entry = (entry[0] + rest[0][0], both, True)
                    found = [e for e in found if e is not rest[0]]
            found = [entry if e is first else e for e in found]
        return found

    def _closer_looks(self, image: Image.Image, box: tuple) -> list[Callable[[], str]]:
        """The line reader's look at a box with a little room round it, and the reader's with three widths of room."""
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        helper = self._line_helper()

        def near(pad: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad))).convert("RGB")

        return [*([lambda: helper.read(near(8))] if helper is not None else []),
                *(lambda pad=pad: self._read_scored(near(pad))[0] for pad in (8, 12, 20))]

    def _small_tsu_effect(self, image: Image.Image, entry: tuple, text: str) -> str:
        """text of a sound effect, a voicing mark in it put right where it is a small っ. Other marks stay: real ones
        (あ゙ッ) are too often missed at other sizes there."""
        if not entry[2] or LONE_MARK not in text:
            return text
        again = self._without_false_mark(image, entry[1], text)
        return again if len(re.findall("[っッ]", again)) > len(re.findall("[っッ]", text)) else text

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
        sorted_x = sorted(normal, key=lambda c: c[0])
        col_gaps = sorted(max(0, sorted_x[k + 1][0] - sorted_x[k][2]) for k in range(len(sorted_x) - 1))
        med_col_gap = col_gaps[len(col_gaps) // 2] if col_gaps else 0
        if len(row_runs) >= 2:
            gaps = sorted(row_runs[k + 1][0] - row_runs[k][1] for k in range(len(row_runs) - 1))
            med_row_gap = gaps[len(gaps) // 2]
            if med_row_gap >= 0.6 * med_w or (len(row_runs) >= 3 and med_row_gap > med_col_gap):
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

    def _read_horizontal_lines(self, image: Image.Image, *, dark: bool = False) -> str:
        """Read a dense multi-line horizontal block line-by-line via PP-OCRv5 quads, skipping furigana blocks."""
        pp = self._ppocr_detector()
        if pp is None:
            return ""
        quads = pp.detect_quads(image, max_side=min(1280, max(image.size)), box_thresh=0.5)
        raw_items: list[tuple[tuple[float, float, float, float], list[list[float]]]] = []
        for pts, _, _ in quads:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            bx = (float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
            if bx[2] - bx[0] >= 14 and bx[3] - bx[1] >= 10:
                raw_items.append((bx, pts))
        items = [
            item for item in raw_items
            if not any(
                area(other[0]) > area(item[0]) and overlap_area(item[0], other[0]) >= 0.6 * area(item[0])
                for other in raw_items
            )
        ]
        if len(items) < 4:
            return ""
        if sum((b[2] - b[0]) > (b[3] - b[1]) for b, _ in items) < 0.8 * len(items):
            return ""
        bboxes = [b for b, _ in items]
        ruby_like = sum(
            any(
                c[3] - c[1] < RUBY_HEIGHT * (d[3] - d[1])
                and abs(d[1] - c[3]) <= 0.5 * (d[3] - d[1])
                and min(c[2], d[2]) - max(c[0], d[0]) >= 0.5 * (c[2] - c[0])
                for d in bboxes
            )
            for c in bboxes
        )
        if ruby_like >= 2:
            return ""
        rows: list[list[tuple[tuple[float, float, float, float], list[list[float]]]]] = []
        for item in sorted(items, key=lambda it: ((it[0][1] + it[0][3]) / 2.0, it[0][0])):
            b = item[0]
            yc = (b[1] + b[3]) / 2.0
            bh = b[3] - b[1]
            for row in rows:
                rb = row[0][0]
                row_yc = (rb[1] + rb[3]) / 2.0
                row_h = rb[3] - rb[1]
                if abs(yc - row_yc) < 0.5 * min(bh, row_h):
                    row.append(item)
                    break
            else:
                rows.append([item])
        if len(rows) < 4:
            return ""
        rows.sort(key=lambda r: min(it[0][1] for it in r))
        read_rows: list[tuple[float, float, float, str]] = []
        used_quads = 0
        for row in rows:
            if used_quads >= 32:
                break
            row_y1 = min(it[0][1] for it in row)
            row_y2 = max(it[0][3] for it in row)
            row_h = row_y2 - row_y1
            row_parts: list[str] = []
            for _, pts in sorted(row, key=lambda it: it[0][0]):
                if used_quads >= 32:
                    break
                used_quads += 1
                line_img = self._deskew_quad(image, pts)
                txt = self._read_text(line_img)
                if dark and (not txt or looped(txt) or gibberish(txt)):
                    txt = self._read_text(ImageOps.invert(line_img.convert("RGB")))
                if txt and not looped(txt) and not gibberish(txt):
                    row_parts.append(txt)
            row_text = "".join(row_parts)
            if row_text:
                read_rows.append((row_y1, row_y2, row_h, row_text))
        if not read_rows:
            return ""
        body_heights = sorted(r[2] for r in read_rows[1:])
        body_h = body_heights[len(body_heights) // 2] if body_heights else read_rows[0][2]
        body_gaps = sorted(
            read_rows[k + 1][0] - read_rows[k][1]
            for k in range(1, len(read_rows) - 1)
        )
        body_gap = body_gaps[len(body_gaps) // 2] if body_gaps else 0.0
        out: list[str] = [read_rows[0][3]]
        for k in range(1, len(read_rows)):
            row_text = read_rows[k][3]
            head_break = (
                k == 1
                and (
                    read_rows[0][2] >= 1.25 * body_h
                    or (body_gap > 0 and (read_rows[1][0] - read_rows[0][1]) >= 1.75 * max(body_gap, 4.0))
                )
            )
            sep = "\n" if (head_break or row_text[0] in _LIST_LEAD) else ""
            out.append(sep + row_text)
        return "".join(out)

    def _tilted_lines(self, crop: Image.Image) -> list[tuple[str, list[tuple[int, int]]]]:
        """The lines of a tilted sheet of writing, as _read_table gives rows; [] when the block reads well whole."""
        probs = self._read_scored(crop)[1] if self._reader is not None else []
        return self._read_table(crop, lines=True) if probs and sum(probs) / len(probs) < LINES_DOUBT else []

    def _read_table(self, image: Image.Image, lines: bool = False) -> list[tuple[str, list[tuple[int, int]]]]:
        """[(text, its four corners on the image)], one per row, of a table or name list (rows of horizontal cells,
        maybe tilted), or with lines of whole tilted lines; [] for anything else.
        The reader is made for one speech bubble: given a whole table it answers with rubbish."""
        detector = self._ppocr_detector()
        if detector is None:
            return []
        def tilt(picture: Image.Image) -> tuple[float, int]:
            """(median slope in degrees of the lines on the picture, how many lines)"""
            slopes = []
            for quad, *_ in detector.detect_quads(picture):
                corners = cv2.boxPoints(cv2.minAreaRect(np.array(quad, dtype=np.float32)))
                long = max(corners[1] - corners[0], corners[3] - corners[0], key=np.linalg.norm)
                long = -long if long[0] < 0 else long
                slopes.append(math.degrees(math.atan2(float(long[1]), float(long[0]))))
            return (float(np.median(slopes)) if slopes else 90.0), len(slopes)

        def turned(degrees: float) -> Image.Image:
            return image.rotate(degrees, Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0))

        if not lines and (column := self._numbered_lines(image)):
            return column
        angle, seen = tilt(image)
        if lines and (seen < 3 or abs(angle) < 4):
            return []
        if not lines and seen < TABLE_CELLS or abs(angle) > 45:               # vertical lettering: ordinary manga text
            return []
        upright = image
        if abs(angle) >= 3:
            angle += tilt(turned(angle))[0]                      # measured again on the nearly level block
            upright = turned(angle)
        cells = []
        for quad, *_ in detector.detect_quads(upright):
            xs, ys = [p[0] for p in quad], [p[1] for p in quad]
            cells.append((int(min(xs)), int(min(ys)), int(max(xs)) + 1, int(max(ys)) + 1))
        # Short entries set close together under each other ("1位", "2位") are found as one tall box: cut it back.
        usual = float(np.median([c[3] - c[1] for c in cells])) if cells else 0.0
        for cell in list(cells):
            x1, y1, x2, y2 = cell
            stacked = round((y2 - y1) / usual) if usual and y2 - y1 > x2 - x1 else 1
            if stacked >= 2:
                cells.remove(cell)
                edges = [y1 + (y2 - y1) * i // stacked for i in range(stacked + 1)]
                cells += [(x1, top, x2, bottom) for top, bottom in zip(edges, edges[1:])]
        # A stray box lying mostly on another one is a second look at the same letters: read once ("1位 1").
        cells = [c for c in cells if not any(area(d) > area(c) and overlap_area(c, d) >= 0.6 * area(c) for d in cells)]
        if sum(c[2] - c[0] >= c[3] - c[1] for c in cells) < 0.8 * len(cells):
            return []
        # Prose with furigana also lines up in "rows of cells": small print sitting right on top of larger
        # lettering. That is left to the ordinary reading and its furigana pass.
        ruby_like = sum(
            any(c[3] - c[1] < RUBY_HEIGHT * (d[3] - d[1]) and abs(d[1] - c[3]) <= 0.5 * (d[3] - d[1])
                and min(c[2], d[2]) - max(c[0], d[0]) >= 0.5 * (c[2] - c[0]) for d in cells)
            for c in cells)
        if ruby_like >= max(2, len(cells) // 5):              # a couple are specks of the pattern behind
            return []
        if not lines and np.median([(c[2] - c[0]) / (c[3] - c[1]) for c in cells]) >= TABLE_LONG:
            return []                        # whole lines of prose side by side, not the cells of a table
        rows: list[list[tuple]] = []         # built left to right, so that a row still sloping a little holds
        for cell in sorted(cells):
            near = [(abs(row[-1][1] + row[-1][3] - cell[1] - cell[3]) / 2, row) for row in rows]
            gap, row = min(near, key=lambda n: n[0], default=(0.0, None))
            if row is None or gap >= 0.5 * min(cell[3] - cell[1], row[-1][3] - row[-1][1]):
                rows.append([cell])
            else:
                row.append(cell)
        if not lines and sum(len(row) >= 2 for row in rows) < TABLE_ROWS:
            return []

        turn = math.radians(angle if upright is not image else 0.0)
        def back(x: float, y: float) -> tuple[float, float]:     # a point of the levelled picture, on the block
            dx, dy = x - upright.width / 2, y - upright.height / 2
            return (round(image.width / 2 + dx * math.cos(turn) - dy * math.sin(turn)),
                    round(image.height / 2 + dx * math.sin(turn) + dy * math.cos(turn)))

        read = []
        for row in sorted(rows, key=lambda r: sum(c[1] + c[3] for c in r) / len(r)):
            texts, cells_read = [], []
            for cell in row:
                text, probs = self._read_scored(upright.crop(cell))
                sure = not probs or sum(probs) / len(probs) >= (LINES_SURE if lines else TABLE_SURE)    # the pattern behind reads as words
                if sure and any(c.isalnum() for c in text) and not looped(text) and not gibberish(text):
                    texts.append(text)
                    cells_read.append(cell)
            if texts:
                left, top = min(c[0] for c in cells_read), min(c[1] for c in cells_read)
                right, bottom = max(c[2] for c in cells_read), max(c[3] for c in cells_read)
                read.append((" ".join(texts), [back(left, top), back(right, top), back(right, bottom), back(left, bottom)]))
        return read if not lines or len(read) >= max(3, 0.6 * len(rows)) else []

    def _numbered_lines(self, image: Image.Image) -> list[tuple[str, list[tuple[int, int]]]]:
        """The rows of a column of short numbered lines (第1話, 第2話, 番外編) under each other, as _read_table gives them,
        or []. Read in one go such a column is taken for upright text."""
        if image.height < 2 * image.width:
            return []
        gray = np.asarray(image.convert("L"))
        low, high = np.percentile(gray, 1), np.percentile(gray, 99)
        ink = gray < (low + high) / 2

        def runs(filled: np.ndarray, gap: float) -> list[list[int]]:
            out: list[list[int]] = []
            for k in np.flatnonzero(filled):
                if out and k - out[-1][1] < gap:
                    out[-1][1] = int(k) + 1
                else:
                    out.append([int(k), int(k) + 1])
            return out

        lines = [r for r in runs(ink.any(1), 3) if r[1] - r[0] >= 8]
        if len(lines) < 2 * TABLE_ROWS or high - low < 80:
            return []
        usual = float(np.median([y2 - y1 for y1, y2 in lines]))
        # a gap as wide as a letter ends the line: what follows is a piece of the column beside it
        rows = [(*max(runs(ink[y1:y2].any(0), usual), key=lambda r: r[1] - r[0]), y1, y2) for y1, y2 in lines]
        starts = [r[0] for r in rows]
        if max(starts) - min(starts) > 0.5 * usual or any(
                not 2 * usual <= x2 - x1 <= 6 * usual or not 0.6 * usual <= y2 - y1 <= 1.5 * usual for x1, x2, y1, y2 in rows):
            return []
        def numbered(texts: list[str]) -> bool:
            return 2 * sum(bool(re.match(r"第?\s*\d", text)) for text in texts) >= len(texts)

        helper = self._line_helper()                # names and prices under each other are told apart in no time
        if helper is not None and not numbered([helper.read(image.crop((max(0, x1 - 6), max(0, y1 - 6), x2 + 6, y2 + 6)))
                                                for x1, x2, y1, y2 in rows]):
            return []
        read = [(self._read_text(image.crop((max(0, x1 - 6), max(0, y1 - 6), x2 + 6, y2 + 6))), [(x1, y1), (x2, y1), (x2, y2), (x1, y2)])
                for x1, x2, y1, y2 in rows]
        return read if numbered([text for text, _ in read]) and all(text for text, _ in read) else []

    @staticmethod
    def _row(corners: list[tuple[int, int]], left: int, top: int) -> tuple[tuple, list]:
        """(upright box, corners) of a table row, moved to where its block sits."""
        moved = [(x + left, y + top) for x, y in corners]
        xs, ys = [p[0] for p in moved], [p[1] for p in moved]
        return (max(0, min(xs)), max(0, min(ys)), max(xs), max(ys)), moved

    def _ppocr_detector(self) -> PpOcrV5Detector | None:
        if self._ppocr_missing:
            return None
        if self._ppocr is None:
            path = self.folder / PPOCR_SUBPATH
            if not path.is_file():
                self._ppocr_missing = True
                return None
            large = None
            if self._lean and self._on_card:
                import onnxruntime as ort

                options = self._lean_options(ort)
                options.intra_op_num_threads = max(1, min(8, (os.cpu_count() or 4) // 2))
                large = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
            self._ppocr = PpOcrV5Detector(self._onnx_session(path, self._lean)[0], large)
        return self._ppocr

    @staticmethod
    def _deskew_quad(image: Image.Image, pts: list[list[float]]) -> Image.Image:
        """Crop and straighten a rotated PP-OCRv5 quad along its dominant axis."""
        bp = cv2.boxPoints(cv2.minAreaRect(np.array(pts, dtype=np.float32)))
        cx, cy = float(bp[:, 0].mean()), float(bp[:, 1].mean())
        v1, v2 = bp[1] - bp[0], bp[3] - bp[0]
        vh, vv = (v1, v2) if abs(v1[0]) >= abs(v2[0]) else (v2, v1)
        if vh[0] < 0:
            vh = -vh
        angle = math.degrees(math.atan2(float(vh[1]), float(vh[0])))
        out_w = max(8, int(round(math.hypot(float(vh[0]), float(vh[1])))) + 8)
        out_h = max(8, int(round(math.hypot(float(vv[0]), float(vv[1])))) + 8)
        mat = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
        mat[0, 2] += out_w / 2.0 - cx
        mat[1, 2] += out_h / 2.0 - cy
        rgb = np.asarray(image.convert("RGB"))
        warped = cv2.warpAffine(rgb, mat, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return Image.fromarray(warped)

    @staticmethod
    def _is_ultra_tall(box: tuple) -> bool:
        bw, bh = box[2] - box[0], box[3] - box[1]
        return bh >= 8 * max(bw, 1) and bh > 450 and bw < 180

    def _real_columns(self, image: Image.Image, columns: list[tuple]) -> list[tuple]:
        """columns without those that read as far too few letters for their height: furigana beside a long line."""
        return [c for c in columns
                if len(self._read_text(image.crop(c))) >= (c[3] - c[1]) / max(90, 1.5 * (c[2] - c[0]))]

    def _read_in_parts(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
        """text, read from one very long column, or what its parts say when they hold a little more: letters get
        lost when a long column is made small enough for the reader (一言一句 read as 一言向)."""
        parts = self._split_tall_strip(image, gray, box, allow_single_chunk=True)
        if len(parts) < 2 or max(p[0] for p in parts) >= min(p[2] for p in parts):      # columns side by side
            return text
        joined = "".join(self._read_text(image.crop(p)) for p in sorted(parts, key=lambda p: p[1]))
        alike = difflib.SequenceMatcher(None, text, joined, autojunk=False).ratio()
        return joined if len(text) < len(joined) <= len(text) + 4 and alike >= 0.8 else text

    def _line_among_effects(self, image: Image.Image, box: tuple, text: str,
                            effects: list[tuple]) -> tuple[str, tuple, Image.Image] | None:
        """A speech box round a whole panel is read as the effect drawn all over it (ドキ), and the line in the
        middle is lost. With those effects covered: (the line, its box, the picture it was read from)."""
        inside = [e for e in effects if overlap_area(box, e) >= NESTED_SHARE * area(e)]
        if len(inside) < 2 or not 0 < len(_LETTER.findall(text)) <= 4:
            return None
        same = [e for e in inside if self._read_text(image.crop(e)) == text]
        if len(same) < 2:
            return None
        shown = image.copy()
        for e in same:
            shown.paste((255, 255, 255), tuple(int(v) for v in e))
        line = self._read_text(shown.crop(box))
        clear = [b for b in self._line_boxes(image) if overlap_area(box, b) >= NESTED_SHARE * area(b)
                 and all(overlap_area(b, e) < 0.3 * min(area(b), area(e)) for e in same)]
        if not clear or line == text or len(_LETTER.findall(line)) < 2 or looped(line) or gibberish(line):
            return None
        there = (min(b[0] for b in clear), min(b[1] for b in clear), max(b[2] for b in clear), max(b[3] for b in clear))
        return line, tuple(int(v) for v in there), shown

    def _split_tall_strip(self, image: Image.Image, gray: np.ndarray, box: tuple,
                          *, allow_single_chunk: bool = False) -> list[tuple]:
        """Split an ultra-tall vertical block by main column first, then into clean ~550px chunks at blank rows."""
        x1, y1, x2, y2 = (max(0, int(round(v))) for v in box[:4])
        bw, bh = x2 - x1, y2 - y1
        if not self._is_ultra_tall((x1, y1, x2, y2)) or (not allow_single_chunk and bh <= 800):
            return [box]
        width, height = image.size
        col_boxes: list[tuple[int, int, int, int]] = []
        pp = self._ppocr_detector()
        if pp is not None:
            px1, py1 = max(0, x1 - 24), max(0, y1 - 24)
            px2, py2 = min(width, x2 + 24), min(height, y2 + 24)
            raw_q: list[tuple[int, int, int, int]] = []
            for pts, _, _ in pp.detect_quads(image.crop((px1, py1, px2, py2)), max_side=max(px2 - px1, py2 - py1),
                                              thresh=0.3, box_thresh=0.5, unclip_ratio=1.4):
                xs = [p[0] + px1 for p in pts]
                ys = [p[1] + py1 for p in pts]
                qx1, qy1 = max(max(0, x1 - 4), int(round(min(xs)))), max(max(0, y1 - 4), int(round(min(ys))))
                qx2, qy2 = min(min(width, x2 + 4), int(round(max(xs)))), min(min(height, y2 + 4), int(round(max(ys))))
                if qy2 - qy1 >= 120 and qx2 - qx1 > 10:
                    raw_q.append((qx1, qy1, qx2, qy2))
            max_qw = max((q[2] - q[0] for q in raw_q), default=0)
            main_q = sorted((q for q in raw_q if q[2] - q[0] >= 0.65 * max_qw), key=lambda q: -(q[0] + q[2]))
            for q in main_q:
                for k, m in enumerate(col_boxes):
                    ix = min(m[2], q[2]) - max(m[0], q[0])
                    if ix >= 0.5 * min(m[2] - m[0], q[2] - q[0]):
                        col_boxes[k] = (min(m[0], q[0]), min(m[1], q[1]), max(m[2], q[2]), max(m[3], q[3]))
                        break
                else:
                    col_boxes.append(q)
        if len(col_boxes) < 2:
            cols, _ = ruby.strips(gray, (x1, y1, x2, y2), allow_half=False)
            med_w = sorted(c[2] - c[0] for c in cols)[len(cols) // 2] if cols else bw
            real_cols = [c for c in cols if (c[2] - c[0]) >= 0.55 * med_w and (c[3] - c[1]) > 120]
            if len(real_cols) >= 2:
                col_boxes = real_cols
            elif allow_single_chunk:
                col_boxes = col_boxes or [(x1, y1, x2, y2)]
        if len(col_boxes) > 1:
            col_boxes = self._real_columns(image, col_boxes)
        if not col_boxes or (len(col_boxes) == 1 and not allow_single_chunk):
            return [box]
        col_boxes.sort(key=lambda b: -(b[0] + b[2]))
        pieces: list[tuple] = []
        for idx, (sx1, sy1, sx2, sy2) in enumerate(col_boxes):
            if idx > 0:
                sx2 = min(sx2, col_boxes[idx - 1][0] - 1)
            if sx2 - sx1 < 8:
                continue
            if sy2 - sy1 <= 650:
                pieces.append((sx1, sy1, sx2, sy2))
                continue
            col_gray = gray[sy1:sy2, sx1:sx2]
            ink_rows = (col_gray < 180).sum(axis=1) if col_gray.size else np.array([])
            y_cur = sy1
            while sy2 - y_cur > 650:
                lo = max(380, min(460, sy2 - y_cur - 160))
                hi = min(640, sy2 - y_cur - 100)
                seg = ink_rows[(y_cur - sy1 + lo):(y_cur - sy1 + hi)]
                if len(seg):
                    zeros = np.flatnonzero(seg == 0)
                    mid_off = (hi - lo) // 2
                    off = lo + (int(zeros[np.argmin(np.abs(zeros - mid_off))]) if len(zeros) else int(np.argmin(seg)))
                else:
                    off = 550
                split_y = y_cur + off
                pieces.append((sx1, y_cur, sx2, split_y))
                y_cur = split_y
            if sy2 - y_cur > 20:
                pieces.append((sx1, y_cur, sx2, sy2))
        return pieces or [box]

    def _read_checked_fallback(self, image: Image.Image, read: Callable[[Image.Image], str] | None = None) -> str:
        """Fallback recovery after _read_text returned a looping or gibberish string. read: what reads each line."""
        border, _, p95 = border_dark_share(np.asarray(image.convert("L"), dtype=np.uint8))
        if border >= 0.45 and p95 >= 200:
            inv_text = self._read_text(ImageOps.invert(image.convert("RGB")))
            if inv_text and not looped(inv_text) and not gibberish(inv_text):
                return inv_text
        if image.width >= 60 and image.height >= 60:
            pp = self._ppocr_detector()
            if pp is not None:
                quads = pp.detect_quads(image, max_side=min(1280, max(image.size)), box_thresh=0.5)
                if len(quads) == 1:
                    bp = cv2.boxPoints(cv2.minAreaRect(np.array(quads[0][0], dtype=np.float32)))
                    v1 = bp[1] - bp[0]
                    ang = abs(math.degrees(math.atan2(float(v1[1]), float(v1[0])))) % 90.0
                    if 10.0 <= min(ang, 90.0 - ang):
                        txt = self._read_text(self._deskew_quad(image, quads[0][0]))
                        if txt and not looped(txt) and not gibberish(txt):
                            return txt
                elif len(quads) >= 2:
                    bboxes = [((min(p[0] for p in pts), min(p[1] for p in pts),
                                max(p[0] for p in pts), max(p[1] for p in pts)), pts) for pts, _, _ in quads]
                    vert = sum((b[3] - b[1]) > (b[2] - b[0]) for b, _ in bboxes) >= len(bboxes) / 2
                    # level lines side by side with no overlap (a name beside its note) are read one block after the other
                    starts, reach = [], -1.0
                    for left, right in sorted((b[0], b[2]) for b, _ in bboxes):
                        if left >= reach:
                            starts.append(left)
                        reach = max(reach, right)
                    bboxes.sort(key=lambda item: (-(item[0][0] + item[0][2]), item[0][1]) if vert else
                                (sum(s <= item[0][0] for s in starts), item[0][1], item[0][0]))
                    def furigana(box: tuple, text: str) -> bool:
                        """Small kana printed right over a taller line."""
                        return not vert and not re.search(r"[^ぁ-ゖー]", text) and any(
                            box[3] - box[1] < 0.85 * (b[3] - b[1]) and abs(b[1] - box[3]) <= 0.5 * (b[3] - b[1])
                            and min(b[2], box[2]) - max(b[0], box[0]) >= 0.5 * (box[2] - box[0]) for b, _ in bboxes)

                    if read and not vert:       # a letter or two of the lettering next to it, cut off by the edge
                        bboxes = [(b, pts) for b, pts in bboxes if b[2] - b[0] >= 2 * (b[3] - b[1]) or 1 < b[0] and b[2] < image.width - 1]
                    parts = [(box, (read or self._read_text)(self._deskew_quad(image, pts))) for box, pts in bboxes[:36]]
                    joined = "".join(p for box, p in parts if p and not looped(p) and not gibberish(p) and not furigana(box, p))
                    if joined:
                        return joined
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

    def _read_sure(self, crop: Image.Image, inner: tuple, first: tuple[str, list[float]] | None = None) -> str:
        """_read_checked, except that a reading with a doubtful character is taken again closer to the text (inner, in
        the crop): drawing let in by the wide margin costs letters. It changes only when two closer reads agree on
        another text, each surer than the first (on the whole or at its least sure character, which may be another
        one each time), and with no fewer letters."""
        text, probs = first or self._read_scored(crop)
        if by_column := self._read_long_passage(crop, inner, text, probs):
            return by_column
        if looped(text) or gibberish(text):
            return self._read_checked_fallback(crop)
        if probs and not _LETTER.search(text) and sum(probs) / len(probs) < GUESSED_MARKS:
            return self._read_unseen(crop)
        if probs and len(_JP_CHAR.findall(text)) >= LINES_LETTERS and sum(probs) / len(probs) < GUESSED_LINES:
            return self._read_unseen(crop) or text

        def within(pad: int) -> tuple[str, list[float]]:
            return self._read_scored(crop.crop((max(0, int(inner[0]) - pad), max(0, int(inner[1]) - pad),
                                                min(crop.width, int(inner[2]) + pad), min(crop.height, int(inner[3]) + pad))))

        # a voicing mark on a letter that takes none (近い゙!!) may be a stroke beside it: seen from close by it is gone
        if LONE_MARK in text and all(within(pad)[0] == text.replace(LONE_MARK, "") for pad in (0, -4)):
            return text.replace(LONE_MARK, "")
        if not self.furigana:                   # with it on, this is done after the other readers' vote
            text = self._without_false_mark(crop, inner, text)
        if not probs or min(probs) >= DOUBTFUL_READ:
            return text
        closer = None
        for pad in (8, 14):
            again, sure = within(pad)
            if (again == text or closer not in (None, again) or not sure
                    or (min(sure) <= min(probs) and sum(sure) / len(sure) <= sum(probs) / len(probs)) or gibberish(again)
                    or looped(again) or again.count("...") < text.count("...")  # dots at the edge, cut off up close
                    or len(_LETTER.findall(again)) < len(_LETTER.findall(text))
                    or len(_DIGIT.findall(again)) < len(_DIGIT.findall(text))):
                closer = text
                break
            closer = again
        if closer != text and self._line_helper() is None and self.furigana:
            # no vote of the line reader to follow: where the manga VLM sees what was read first (空き枠), that stays (空き梓)
            theirs = self._vlm_text(crop.crop((max(0, int(inner[0]) - 8), max(0, int(inner[1]) - 8),
                                               min(crop.width, int(inner[2]) + 8), min(crop.height, int(inner[3]) + 8))))
            letters, before, after = (re.sub("[―—ー─]", "", t) for t in (theirs, text, closer))     # it writes ー for a dash (――)
            if same_reading(letters, before) and not same_reading(letters, after):
                closer = text
        return self._columns_alone(crop, inner, closer) if min(probs) < DOUBTFUL_LETTER else closer

    def _not_made_up(self, image: Image.Image, box: tuple, text: str) -> str:
        """text, or nothing where it has letters only Chinese writes (个, 这) and the manga VLM sees mostly drawn shapes: the
        reader makes such a sentence up over a code of squares and triangles."""
        if not re.search("[个这们为说划]", text):
            return text
        theirs = self._vlm_text(image.crop(tuple(int(v) for v in box[:4])))
        shapes = len(re.findall("[□△○×◇◯☆★✡▽◎]", theirs))
        return "" if shapes >= 5 and shapes >= 0.6 * len(theirs) else text

    def _level_on_dots(self, image: Image.Image, box: tuple, text: str) -> str:
        """text with a kanji mended that was read wrong on a tilted line over a dotted ground (昔 as 音): the line is
        cut level with the dots blurred away, and a kanji changes only where the VLM and the reader both see the
        same other one before the same two letters, and no look (nor the line as printed) still sees the old one."""
        crop = image.crop(tuple(int(v) for v in box[:4])).convert("RGB")
        lines = self._ppocr_detector()
        ink = (np.asarray(crop.convert("L")) < 128).astype(np.uint8)
        sizes = cv2.connectedComponentsWithStats(ink, 8)[2][1:, cv2.CC_STAT_AREA]
        specks = int((sizes <= 16).sum())                  # a fine dot screen: hundreds of them, far more than letters
        dotted = specks >= 200 and specks >= 0.8 * len(sizes)
        for quad, *_ in lines.detect_quads(crop) if lines is not None and dotted else ():
            corners = cv2.boxPoints(cv2.minAreaRect(np.array(quad, dtype=np.float32)))
            side = max(corners[1] - corners[0], corners[3] - corners[0], key=np.linalg.norm)
            if not 8 <= math.degrees(math.atan2(abs(float(side[1])), abs(float(side[0])))) <= 40:
                continue
            line = self._deskew_quad(crop, quad)
            seen = {"vlm": set(), "reader": set()}
            looks = [self._vlm_text(line), self._read_scored(line)[0]]
            for blur, scale in ((0.8, 3), (1.2, 2), (1.2, 3)):
                view = line.filter(ImageFilter.GaussianBlur(blur))
                view = view.resize((view.width * scale, view.height * scale), Image.Resampling.BICUBIC)
                view = ImageOps.expand(view, border=20, fill=(255, 255, 255))
                looks += [self._vlm_text(view), self._read_scored(view)[0]]
                seen["vlm"] |= reread_kanji(text, looks[-2])
                seen["reader"] |= reread_kanji(text, looks[-1])
                if not seen["vlm"] and not seen["reader"]:       # nothing else to be seen there
                    break
            both = seen["vlm"] & seen["reader"]
            for at, letter in both:
                if sum(at == other for other, _ in both) == 1 and not any(text[at:at + 3] in look for look in looks):
                    text = text[:at] + letter + text[at + 1:]
        return text

    def _one_opening(self, image: Image.Image, box: tuple, text: str) -> str:
        """text with a bracket opened twice and closed once (「「解らせる」) given the brackets the manga VLM sees, if it
        reads the same letters between them."""
        twice = re.search("「「|『『", text)
        if not twice or text.count(twice[0][0]) <= text.count({"「": "」", "『": "』"}[twice[0][0]]):
            return text
        theirs = self._vlm_text(image.crop(tuple(int(v) for v in box[:4])))
        pair = re.match("([「『])[^「」『』]+([」』])", theirs)
        if not pair or theirs.count(pair[1]) != 1 or _LETTER.findall(theirs) != _LETTER.findall(text):
            return text
        return text.replace(twice[0], pair[1], 1).replace({"「": "」", "『": "』"}[twice[0][0]], pair[2], 1)

    def _without_false_mark(self, image: Image.Image, box: tuple, text: str) -> str:
        """text without a voicing mark on a letter that takes none (お゙う, ライ゙ブ for a plain おう, ライブ) when the same
        reader misses it at nearly every other size. The other readers pass over real ones too, so they have a say only
        where one sees a small っ there (はいッ!! for はい゙!!) and the same reader does as well, at one of the sizes."""
        if LONE_MARK not in text:
            return text
        plain_marks = str.maketrans("！？", "!?", " \u3000")
        theirs = self._vlm_text(image.crop(tuple(int(v) for v in box))).translate(plain_marks) if self.furigana else ""
        small = {text[:m.start()] + c + text[m.end():] for m in re.finditer(LONE_MARK, text) for c in "っッ"} & {theirs}
        # beside a letter that has its own (ライ゙ブ, おば゙け) it is most likely that one, given twice
        allowed = 3 if re.search(f"[{VOICED}]{LONE_MARK}|{LONE_MARK}[{VOICED}]", text) else 1
        seen, plain = 0, []
        for pad in (0, 8):
            near = image.crop((max(0, int(box[0]) - pad), max(0, int(box[1]) - pad),
                               min(image.width, int(box[2]) + pad), min(image.height, int(box[3]) + pad)))
            for size in (0.6, 1, 1.5):
                look = near.resize((max(8, round(near.width * size)), max(8, round(near.height * size))), Image.Resampling.LANCZOS)
                again = self._read_scored(look)[0]
                if again.translate(plain_marks) in small:
                    return again
                seen += LONE_MARK in again
                if seen > allowed and not small:
                    return text
                if LONE_MARK not in again:
                    plain.append(again)
        if seen > allowed:
            return text
        bare = text.replace(LONE_MARK, "")
        # the mark may be all it saw of a letter (あ゙ひ for あ ぜひ): the other looks have that one whole
        fuller = [t for t in plain if len(t) == len(text) and plain.count(t) > 1 and any(
            t == text[:m.start()] + t[m.start()] + text[m.end():] for m in re.finditer(LONE_MARK, text))]
        return bare if bare in plain or not fuller else fuller[0]

    def _read_long_passage(self, crop: Image.Image, inner: tuple, text: str, probs: list[float]) -> str:
        """The columns of a long passage in small print read one by one, where the whole is read with doubt: made small
        enough to be seen at once, its letters are guessed at. "" when it is no such passage or a column is unsure too."""
        if probs and sum(probs) / len(probs) >= SURE_PASSAGE and not looped(text) and not gibberish(text):
            return ""
        gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        columns, dark = even_columns(gray, inner), gray < 140
        if len(columns) < LONG_PASSAGE:
            return ""
        room = max(2, min(b[0] - a[1] for a, b in zip(columns, columns[1:])) // 2)
        top, bottom = max(0, int(inner[1]) - 8), min(crop.height, int(inner[3]) + 8)
        lines = []
        for left, right in reversed(columns):
            line, sure = self._read_scored(crop.crop((max(0, left - room), top, min(crop.width, right + room), bottom)))
            if not sure or sum(sure) / len(sure) < SURE_PASSAGE or looped(line) or gibberish(line):
                return ""
            # one stroke well longer than a letter is a dash (――), which reads as the ー of a drawn-out vowel
            thin = [0 < n <= 0.3 * (right - left) for n in dark[top:bottom, left:right].sum(axis=1)]
            dashes = sum(len(list(run)) >= 1.3 * (right - left) for there, run in groupby(thin) if there)
            lines.append(line.replace("ー", "――") if dashes and dashes == line.count("ー") else line)
        return "".join(lines)

    def _last_column(self, crop: Image.Image, inner: tuple, text: str) -> str:
        """text with the small letters that end its last column (……と。), when the column read alone goes on after
        what text ends with."""
        dark = np.asarray(crop.convert("L"), dtype=np.uint8)[int(inner[1]):int(inner[3]), int(inner[0]):int(inner[2])] < 140
        edges = np.flatnonzero(np.diff(np.r_[0, dark.any(axis=0).astype(np.int8), 0]))
        if len(edges) < 4:
            return text
        left, right = int(inner[0]) + int(edges[0]), int(inner[0]) + int(edges[1])
        room, start = max(2, int(edges[2] - edges[1]) // 4), text.rstrip("。")
        ends = set()
        for pad in (8, 14):
            line, sure = self._read_scored(crop.crop((max(0, left - room), max(0, int(inner[1]) - pad),
                                                      right + room, min(crop.height, int(inner[3]) + pad))))
            at = line.rfind(start[-6:]) if len(start) >= 6 and sum(sure) >= SURE_PASSAGE * len(sure) else -1
            ends.add(line[at + 6:] if at >= 0 else "")
        rest = ends.pop()
        return start + rest if not ends and len(text) - len(start) < len(rest) <= 4 else text

    def _columns_alone(self, crop: Image.Image, inner: tuple, text: str) -> str:
        """text, with a letter mended that both readers see otherwise when its column is all they are shown: a も leaning
        away from the columns beside it was ど in the whole balloon, and も (0.99) in its own column."""
        helper, lines = self._line_helper(), self._ppocr_detector()
        if helper is None or lines is None or not hasattr(self._reader, "read_lettered"):
            return text
        near = crop.crop((max(0, int(inner[0]) - 6), max(0, int(inner[1]) - 6),
                          min(crop.width, int(inner[2]) + 6), min(crop.height, int(inner[3]) + 6)))
        doubted = None
        page = np.asarray(near.convert("RGB"))
        quads = [np.array(q[0], dtype=np.float32) for q in lines.detect_quads(near)]
        quads = [q for q in quads if np.ptp(q[:, 1]) > 1.3 * np.ptp(q[:, 0])]
        for quad in quads if len(quads) > 1 else []:
            away = quad - quad.mean(axis=0)
            quad = quad + 3 * np.sign(away)
            mask = np.zeros(page.shape[:2], np.uint8)
            cv2.fillPoly(mask, [quad.astype(np.int32)], 1)
            shown = np.where(mask[..., None] == 1, page, np.median(page.reshape(-1, 3), axis=0)).astype(np.uint8)
            (x1, y1), (x2, y2) = np.maximum(quad.min(axis=0), 0).astype(int), quad.max(axis=0).astype(int) + 1
            column = Image.fromarray(shown[y1:y2, x1:x2])
            theirs = helper.read(column)                    # it takes a hundredth of the time, and both must see the letter
            if one_letter_mended(text, theirs, theirs) == text:
                continue
            if doubted is None:
                whole, sure = self._reader.read_lettered(near.convert("RGB"), MAX_NEW_TOKENS)
                if len(sure) != len(whole):
                    return text
                doubted = {a + n for kind, a, b, c, d in difflib.SequenceMatcher(None, text, whole, autojunk=False).get_opcodes()
                           if b - a == d - c for n in range(b - a) if sure[c + n] < DOUBTFUL_LETTER}
            mended = one_letter_mended(text, self._read_text(column), theirs)
            if any(mended[n] != text[n] for n in doubted):
                text = mended
        return text

    def _read_unseen(self, crop: Image.Image) -> str:
        """Lettering that read whole is only guessed at (small print, a slanted note): its lines one by one, or
        "" when they are no words either (a dotted rule, an ornament)."""
        lines = self._read_checked_fallback(crop, self._read_line_by_three)
        return lines if len(_JP_CHAR.findall(lines)) >= 4 else ""

    def _read_line_by_three(self, line: Image.Image) -> str:
        """One line as every reader sees it: the reading most like the other two, however many dots each gives an ellipsis."""
        helper = self._line_helper()
        seen = [t for t in (self._read_text(line), self._vlm_text(line), helper.read(line).replace("…", "...") if helper else "")
                if t and not looped(t) and not gibberish(t)]
        bare = [re.sub(r"\.+", ".", t) for t in seen]
        alike = [sum(difflib.SequenceMatcher(None, t, u, autojunk=False).ratio() for u in bare) for t in bare]
        return seen[alike.index(max(alike))] if seen else ""

    def _read_two_sizes(self, crop: Image.Image, inner: tuple, cut: int) -> str:
        """The large column right of cut (from the left of inner) and the small ones left of it, read each on its own;
        "" unless the block read whole is doubtful and neither part is: next to small print the reader slips on large."""
        whole, probs = self._read_scored(crop)
        if not probs or min(probs) >= DOUBTFUL_READ:
            return ""
        x, top, bottom = int(inner[0]) + cut, max(0, int(inner[1]) - 8), min(crop.height, int(inner[3]) + 8)
        text = ""
        for left, right in ((x, min(crop.width, int(inner[2]) + 14)), (max(0, int(inner[0]) - 8), x)):
            part, sure = self._read_scored(crop.crop((left, top, right, bottom)))
            if not sure or looped(part) or gibberish(part) or min(sure) < DOUBTFUL_READ and not same_reading(
                    part, self._read_text(crop.crop((left + 6, top, right, bottom)))):         # unsure, but twice the same
                return ""
            text += part
        bare = [re.sub("[ー―]+", "ー", t) for t in (text, whole)]         # a long dash is no other reading for its length
        return "" if same_reading(*bare) else text

    def _line_boxes(self, image: Image.Image) -> list[tuple]:
        """The upright box of every line of print the line finder sees on the page."""
        pp = self._ppocr_detector()
        return [tuple(int(f(q[k] for q in pts)) for f in (min, max) for k in (0, 1))
                for pts, _, _ in (pp.detect_quads(image) if pp else [])]

    @staticmethod
    def _scattered_labels(quads: list[tuple], box: tuple) -> list[tuple]:
        """The labels of a map or a diagram, right to left and top to bottom, when one box holds several of them:
        level pieces with wide gaps in more than one row, not set under each other's starts as rows of a table are."""
        x1, y1, x2, y2 = box[:4]
        if x2 - x1 < 1.2 * (y2 - y1) or y2 - y1 < 60:
            return []
        labels: list[tuple] = []
        for quad in sorted((b for b in quads if overlap_area(b, box) >= 0.7 * area(b)), key=lambda b: b[0]):
            near = next((b for b in labels if quad[0] <= b[2] and min(quad[3], b[3]) - max(quad[1], b[1])
                         >= 0.6 * min(quad[3] - quad[1], b[3] - b[1])), None)
            if near:                                               # one word found in two pieces
                labels.remove(near)
                quad = (near[0], min(near[1], quad[1]), max(near[2], quad[2]), max(near[3], quad[3]))
            labels.append(quad)
        tall = sorted(b[3] - b[1] for b in labels)[len(labels) // 2] if labels else 0
        labels = [b for b in labels if b[3] - b[1] >= 0.5 * tall and b[2] - b[0] >= 0.8 * tall]
        gaps = 0
        for a in labels:
            after = [b[0] - a[2] for b in labels if b[0] >= a[2] and min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * tall]
            gaps += bool(after) and min(after) >= 0.6 * tall
        starts = sorted(b[0] for b in labels)
        if (len(labels) < 4 or gaps < 2 or tall > 0.25 * (x2 - x1)
                or max(b[1] for b in labels) - min(b[1] for b in labels) < tall
                or any(b[2] - b[0] < 1.5 * (b[3] - b[1]) for b in labels)
                or sum(q - p < 0.5 * tall for p, q in zip(starts, starts[1:])) > 1):
            return []
        return sorted(labels, key=lambda b: (round((b[1] + b[3]) / 2 / (1.2 * tall)), -b[0]))

    def _steady_read(self, page: Image.Image, region: tuple, text: str) -> str:
        """A drawn frame's text, unless a character is doubtful and the same frame drawn a little smaller and a little
        larger both give another text, more surely: a hand never draws the frame twice the same."""
        if self._reader is None:
            return text
        plain, probs = self._read_scored(page.crop(tuple(int(v) for v in region)))
        if plain != text or not probs or min(probs) >= DOUBTFUL_READ:     # another reader already had its say
            return text
        step, other = max(3, round(min(region[2] - region[0], region[3] - region[1]) / 12)), None
        for d in (-step, step):
            again, sure = self._read_scored(page.crop((max(0, int(region[0]) - d), max(0, int(region[1]) - d),
                                                       min(page.width, int(region[2]) + d), min(page.height, int(region[3]) + d))))
            if (again == text or other not in (None, again) or not sure or sum(sure) / len(sure) <= sum(probs) / len(probs)
                    or looped(again) or gibberish(again) or len(_LETTER.findall(again)) != len(_LETTER.findall(text))):
                return text
            other = again
        return other

    def _latin_read(self, image: Image.Image, box: tuple, crop_box: tuple, text: str, pool: ThreadPoolExecutor) -> str:
        """text, all in Latin letters, or what the manga VLM makes of the block when the reader is not sure of it."""
        if self._reader is None:
            return text
        crop = image.crop(crop_box)
        _, probs = self._read_scored(crop)
        if not probs or sum(probs) / len(probs) >= LATIN_SURE:
            return text

        def looks() -> tuple[str, str]:
            self._start_furigana()
            return self._furi.text(image.crop(tuple(int(v) for v in box[:4]))), self._furi.text(crop)

        try:
            return latin_choice(text, *pool.submit(looks).result())
        except Exception:                          # only ever a second opinion
            return text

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
                     require_dark_patch: bool = True, region_check: bool = False,
                     heading_split_y: int | None = None, inner: tuple | None = None) -> str:
        """Read a speech block (inner: where the box itself lies in the crop); handles white-on-dark and mixed-polarity badges via invert/VLM checks."""
        if "_read_checked" in self.__dict__:
            return self._read_checked(crop)
        border, overall, p95 = border_dark_share(gray, box)
        dark = is_dark_ground(gray, box) if require_dark_patch else border >= DARK_BORDER
        bw, bh = box[2] - box[0], box[3] - box[1]
        if bw >= 350 and bh >= 200 and bw >= 0.9 * bh:
            horiz_text = self._read_horizontal_lines(crop, dark=dark)
            if horiz_text:
                return horiz_text
        if heading_split_y is not None and 16 <= heading_split_y <= crop.height - 16:
            def read_part(part: Image.Image) -> str:
                if dark and p95 >= 200:
                    text_o, probs_o = self._read_scored(part)
                    inv = ImageOps.invert(part.convert("RGB"))
                    text_i, probs_i = self._read_scored(inv)
                    chosen = text_i if self._prefer_inverted_text(text_o, probs_o, text_i, probs_i) else text_o
                    if looped(chosen) or gibberish(chosen):
                        return self._read_checked_fallback(part)
                    return chosen
                return self._read_checked(part)

            head_img = crop.crop((0, 0, crop.width, min(crop.height, heading_split_y + 4)))
            body_img = crop.crop((0, max(0, heading_split_y - 4), crop.width, crop.height))
            head_t = read_part(head_img)
            body_t = read_part(body_img)
            if len(_LETTER.findall(head_t)) >= 2 and body_t:         # less is hair over the text (ド), and no heading
                return f"{head_t}\n{body_t}"
        if inner is not None and (cut := ruby.sizes_apart(gray, box)) and (apart := self._read_two_sizes(crop, inner, cut - int(box[0]))):
            return apart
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
        if border >= 0.35 or overall >= 0.35:
            text_o, probs_o = self._read_scored(crop)
            uncertain = (
                not text_o
                or looped(text_o)
                or gibberish(text_o)
                or bool(probs_o and min(probs_o) < 0.50)
                or bool(re.search(r"(.)\1{2,}", text_o))
            )
            if uncertain:
                inv = ImageOps.invert(crop.convert("RGB"))
                text_i, probs_i = self._read_scored(inv)
                prefer_inv = self._prefer_inverted_text(text_o, probs_o, text_i, probs_i) or (
                    not text_o and bool(_JP_CHAR.search(text_i)) and not looped(text_i) and not gibberish(text_i)
                    and (not probs_i or (sum(probs_i) / len(probs_i)) >= 0.60)
                )
                best_t, best_p, best_im = (text_i, probs_i, inv) if prefer_inv else (text_o, probs_o, crop)
                if region_check:
                    return self._region_vlm_check(best_im, best_t, best_p)
                if looped(best_t) or gibberish(best_t):
                    return self._read_checked_fallback(crop)
                if self.furigana and (not best_t or (best_p and min(best_p) < 0.45)):
                    return region_choice(best_t, best_p, self._vlm_text(crop))
                return best_t
            if region_check:
                return self._region_vlm_check(crop, text_o, probs_o)
            return text_o if inner is None else self._read_sure(crop, inner, (text_o, probs_o))
        bw, bh = box[2] - box[0], box[3] - box[1]
        if 0.8 * bh <= bw < 2.0 * bh:
            split_text = self._read_split_columns(crop, min_cols=8)
            if split_text:
                return split_text
        if region_check and self.furigana:
            text, probs = self._read_scored(crop)
            if looped(text) or gibberish(text):
                return self._read_checked_fallback(crop)
            return self._region_vlm_check(crop, text, probs)
        return self._read_checked(crop) if inner is None else self._read_sure(crop, inner)

    def _detect_with(self, image: Image.Image, used: DetectSettings) -> tuple[list[tuple], list[tuple], list[tuple]]:
        """([(x1, y1, x2, y2, confidence)] of the text the app reads, every box that limits a crop, the sound
        effects as [(x1, y1, x2, y2, confidence)])."""
        # the transformer detectors' doubtful guesses are mostly noise, so only the YOLO ones are looked at
        floor = min(used.conf, used.sfx_conf, BLOCKER_CONF) if used.detector.startswith("yolo") else used.conf
        found = self._candidates(image, floor, used)
        self._seen_first = found
        text = [box[:5] for box in found if box[5] == TEXT_CLASS]
        effects = [box[:5] for box in found if box[5] != TEXT_CLASS and box[4] > used.sfx_conf]
        if self.sfx and used.detector.startswith("yolo") and used.imgsz > WIDE_VIEW:
            # a word drawn across the page is too large to be seen whole: look once more at a smaller page
            saved_panels = self._detected_panels, self._doubtful_panels
            try:
                effects += [box[:5] for box in self._yolo(image, used.sfx_conf, replace(used, imgsz=WIDE_VIEW))
                            if box[5] != TEXT_CLASS]
                self._small_panels = self._detected_panels
            finally:
                self._detected_panels, self._doubtful_panels = saved_panels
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
                if item["state"] != "keep" or item.get("sfx") or any(
                    overlap_area(item["box"], sb) >= 0.85 * max(area(item["box"]), area(sb))
                    for sb in self._skip_tighten
                ):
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
            pw, ph = patch.size
            elongated = max(pw, ph) >= 2.5 * max(1, min(pw, ph))
            if elongated:
                side = max(pw, ph)
                ox, oy = (side - pw) // 2, (side - ph) // 2
                sq = Image.new("RGB", (side, side), (255, 255, 255))
                sq.paste(patch.convert("RGB"), (ox, oy))
                detect_patch = sq
            else:
                ox = oy = 0
                detect_patch = patch
            hits = self._other("ogkalu", detect_patch, confirm_floor, used)
            cand = (box[0] - rx1 + ox, box[1] - ry1 + oy, box[2] - rx1 + ox, box[3] - ry1 + oy)
            best = max(
                (b for b in hits if b[5] == TEXT_CLASS and overlap_area(b, cand) >= 0.4 * max(area(b), area(cand))),
                key=lambda b: b[4],
                default=None,
            )
            if best is None:
                continue
            mapped = box[:4] if elongated else (best[0] - ox + rx1, best[1] - oy + ry1, best[2] - ox + rx1, best[3] - oy + ry1)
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
                mapped = self._fitted(image, mapped, box[:4], txt, seen, dark)
            item = (*mapped, max(best[4], used.conf + 0.001), TEXT_CLASS)
            rescued.append(item)
            seen.append(item)
        return rescued

    def _surest_read(self, image: Image.Image, box: tuple, dark: bool) -> tuple[float, str, tuple]:
        """(mean probability, text, crop) of the margin a rescued box is read with most surely: a few pixels
        more or less change small slanted print."""
        best = None
        for pad in (LIGHT_OGKALU_READ_PAD, LIGHT_OGKALU_READ_PAD // 2, 0):
            crop = (max(0, int(box[0]) - pad), max(0, int(box[1]) - pad),
                    min(image.width, int(box[2]) + pad), min(image.height, int(box[3]) + pad))
            picture = image.crop(crop)
            text, probs = self._read_scored(ImageOps.invert(picture) if dark else picture)
            mean = sum(probs) / len(probs) if probs else 0.0
            if best is None or mean > best[0]:
                best = (mean, text, crop)
        return best

    def _fitted(self, image: Image.Image, box: tuple, on_page: tuple, text: str, taken: list[tuple], dark: bool) -> tuple:
        """A tighter box round the same lettering: Moji's, or the one first seen on the whole page, whichever is
        read most surely among those holding all of text. A rescued box is often loose (a sign and the hand by it)."""
        moji = self._moji_detector()
        if moji is None:
            return box
        if self._moji_boxes is None:
            self._moji_boxes = [tuple(float(v) for v in b[:5]) for b in moji.detect(image, MOJI_FIT_FLOOR)]
        best, surest = box, -1.0
        for fit in [*(b[:4] for b in self._moji_boxes), on_page]:
            if (overlap_area(fit, box) < 0.5 * area(fit) or area(fit) > area(box)
                    or any(overlap_area(fit, t) >= 0.3 * min(area(fit), area(t)) for t in taken)):
                continue
            mean, seen, _ = self._surest_read(image, fit, dark)
            same = sum(m.size for m in difflib.SequenceMatcher(None, text, seen, autojunk=False).get_matching_blocks())
            if same >= 0.85 * len(text) and len(seen) <= 1.5 * len(text) and mean > surest:
                best, surest = fit, mean
        return best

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

    @staticmethod
    def _cut_line(image: Image.Image, box: tuple, taken: list[tuple]) -> tuple | None:
        """The first detector's box of the beginning of one upright line, where the second (box) saw all of it: letters
        go on below its end no further apart than inside it, and as wide."""
        over = [t for t in taken if overlap_area(box, t) >= 0.3 * min(area(box), area(t))]
        if box[4] < 0.70 or len(over) != 1:
            return None
        x1, y1, x2, y2 = (int(v) for v in over[0][:4])
        wide, bottom = x2 - x1, min(int(box[3]), image.height)
        if wide < 0.5 * (box[2] - box[0]) or min(y2 - y1, bottom - y2) < 4 * wide:
            return None
        ink = np.asarray(image.crop((x1, y1, x2, bottom)).convert("L")) < 128
        rows, cut = np.flatnonzero(ink.any(axis=1)), y2 - y1
        near = rows[(rows > cut - 3 * wide) & (rows < cut + 3 * wide)]
        if len(near) < 2 or near[-1] < cut + 2 * wide or np.diff(near).max() > 0.4 * wide:
            return None
        across = [np.ptp(np.flatnonzero(part.any(axis=0))) if part.any() else 0 for part in (ink[:cut], ink[cut:])]
        return over[0] if min(across) >= 0.7 * max(across) else None

    @staticmethod
    def _trim_ogkalu_box(box: tuple, taken: list[tuple]) -> tuple | None:
        """Trim a large high-confidence ogkalu box around small overlapping primary boxes instead of dropping it."""
        if box[4] < 0.70 or sum(overlap_area(box, t) for t in taken) >= 0.30 * area(box):
            return None
        cur = box[:4]
        for t in taken:
            if overlap_area(cur, t) < 0.30 * min(area(cur), area(t)):
                continue
            cuts = [
                (cur[0], max(cur[1], t[3]), cur[2], cur[3]),
                (cur[0], cur[1], cur[2], min(cur[3], t[1])),
                (max(cur[0], t[2]), cur[1], cur[2], cur[3]),
                (cur[0], cur[1], min(cur[2], t[0]), cur[3]),
            ]
            valid = [c for c in cuts if c[2] - c[0] >= 12 and c[3] - c[1] >= 12]
            if not valid:
                return None
            cur = max(valid, key=area)
        if area(cur) < 0.50 * area(box):
            return None
        if any(overlap_area(cur, t) >= 0.30 * min(area(cur), area(t)) for t in taken):
            return None
        return (*cur, box[4], box[5])

    def _candidates(self, image: Image.Image, floor: float, used: DetectSettings) -> list[tuple]:
        """[(x1, y1, x2, y2, confidence, class)] above floor, from the detector(s) chosen in used."""
        self._tight_boxes = []
        self._skip_tighten = []
        self._heading_splits = {}
        self._detected_panels = []
        self._doubtful_panels = []
        self._moji_boxes = None
        if used.detector == "yolo":
            first = self._yolo(image, floor, used)
            self._skip_tighten = [b[:4] for b in first if b[5] == TEXT_CLASS]
            return first
        if used.detector != "yolo+ogkalu":
            return self._other(used.detector, image, floor, used)
        # the first detector's boxes, plus the second's where the first one found nothing (or only a small sliver)
        first = self._yolo(image, floor, used)
        og_all = self._other("ogkalu", image, min(used.conf2, DARK_OGKALU_FLOOR), used)
        second = [b for b in og_all if b[4] >= used.conf2]
        first = drop_lumps(first, second)
        whole, first = first, part_lumps(first, second)
        self._parted = [b[:4] for b in first if b not in whole]
        self._skip_tighten = [b[:4] for b in first if b[5] == TEXT_CLASS]
        taken = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
        gray_cache: np.ndarray | None = None
        for box in second:
            if box[5] == TEXT_CLASS and box[4] >= 0.85:
                covered = [t for t in taken if overlap_area(box, t) >= 0.70 * area(t)]
                bw = max(1.0, box[2] - box[0])
                sum_a = sum(area(t) for t in covered)
                if (len(covered) >= 2 and 0.55 * area(box) <= sum_a and area(box) <= 1.8 * sum_a
                        and all(
                            min(t1[2], t2[2]) - max(t1[0], t2[0]) >= 0.35 * min(t1[2] - t1[0], t2[2] - t2[0])
                            or abs(((t1[0] + t1[2]) - (t2[0] + t2[2])) / 2.0) <= 0.5 * bw
                            for i, t1 in enumerate(covered) for t2 in covered[i + 1:]
                        )):
                    cov_rects = {t[:4] for t in covered}
                    first = [b for b in first if not (b[5] == TEXT_CLASS and b[:4] in cov_rects)]
                    taken = [t for t in taken if t[:4] not in cov_rects]
                    self._skip_tighten = [s for s in self._skip_tighten if s not in cov_rects]
                    merged = seen_twice(covered, box) or (*box[:4], max(box[4], used.conf + 0.001), box[5])
                    first.append(merged)
                    taken.append(merged)
                    self._skip_tighten.append(merged[:4])
                    continue
                if len(covered) == 1:
                    t = covered[0]
                    tw, th = max(1.0, t[2] - t[0]), max(1.0, t[3] - t[1])
                    x_ov = min(box[2], t[2]) - max(box[0], t[0])
                    expanded = False
                    if x_ov >= 0.75 * min(tw, bw) and bw <= 1.35 * tw:
                        horiz_box = tw > th
                        max_ext_top = min(140.0, max(28.0, 0.35 * tw)) if horiz_box else max(28.0, 0.25 * th)
                        max_ext_bot = max(28.0, 0.25 * th)
                        new_x1, new_x2 = t[0], t[2]
                        new_y1, new_y2 = t[1], t[3]
                        ext_top = t[1] - box[1]
                        ext_bot = box[3] - t[3]
                        want_top = 4.0 < ext_top <= max_ext_top
                        want_bot = 4.0 < ext_bot <= max_ext_bot
                        if want_top or want_bot:
                            if gray_cache is None:
                                gray_cache = np.asarray(image.convert("L"), dtype=np.uint8)
                            dark_t = is_dark_ground(gray_cache, t[:4])
                            tx1 = max(0, int(t[0]))
                            tx2 = min(gray_cache.shape[1], int(t[2]))

                            for sy1, sy2, is_top in (
                                (int(box[1]), int(t[1]), True),
                                (int(t[3]), int(box[3]), False),
                            ):
                                if not (want_top if is_top else want_bot):
                                    continue
                                eff_sy1 = max(0, sy1)
                                strip = gray_cache[eff_sy1:min(gray_cache.shape[0], sy2), tx1:tx2]
                                if not strip.size:
                                    continue
                                ink = (strip >= 180) if dark_t else (strip < 140)
                                if is_top and horiz_box:
                                    trim = 0
                                    max_trim = min(12, strip.shape[0] // 4)
                                    while trim < max_trim and float(ink[trim].mean()) >= 0.70:
                                        trim += 1
                                    if trim:
                                        ink = ink[trim:]
                                        eff_sy1 += trim
                                    if ink.shape[0] < 4:
                                        continue
                                ink_frac = float(ink.mean())
                                outer_frac = float(ink[:2].mean()) if is_top else float(ink[-2:].mean())
                                if 0.015 <= ink_frac <= 0.55 and outer_frac < 0.70:
                                    if is_top:
                                        new_y1 = float(eff_sy1)
                                    else:
                                        new_y2 = box[3]
                            if horiz_box and new_y1 < t[1]:
                                bx0 = max(0, int(box[0]))
                                bx1 = min(gray_cache.shape[1], int(box[2]))
                                full_strip = gray_cache[int(new_y1):int(t[1]), bx0:bx1]
                                if full_strip.size:
                                    full_ink = (full_strip >= 180) if dark_t else (full_strip < 140)
                                    col_ink = full_ink.mean(axis=0)
                                    xs = np.flatnonzero(full_ink.any(axis=0) & (col_ink < 0.75))
                                    if len(xs):
                                        new_x1 = min(t[0], float(max(int(box[0]), bx0 + int(xs[0]) - 4)))
                                        new_x2 = max(t[2], float(min(int(box[2]), bx0 + int(xs[-1]) + 5)))
                        if new_x1 != t[0] or new_x2 != t[2] or new_y1 != t[1] or new_y2 != t[3]:
                            exp_rect = (new_x1, new_y1, new_x2, new_y2)
                            blocked = any(
                                o is not t and overlap_area(exp_rect, o) >= 0.20 * min(area(exp_rect), area(o))
                                for o in taken
                            )
                            if not blocked:
                                updated = (*exp_rect, t[4], t[5])
                                first = [updated if (b[5] == TEXT_CLASS and b[:4] == t[:4]) else b for b in first]
                                taken = [updated if o[:4] == t[:4] else o for o in taken]
                                self._skip_tighten = [exp_rect if s == t[:4] else s for s in self._skip_tighten]
                                if horiz_box and new_y1 < t[1]:
                                    self._heading_splits[exp_rect] = float(t[1])
                                expanded = True
                    if expanded:
                        continue
            # A label over the corner of a speech (横須賀基地) is no second look at it when this detector sees both apart
            apart = [o[:4] for o in second if o is not box and o[5] == TEXT_CLASS]
            if all((shared := overlap_area(box, t)) < 0.3 * min(area(box), area(t))
                   or shared < 0.5 * min(area(box), area(t)) and any(
                       overlap_area(o, t) >= 0.6 * (area(o) + area(t) - overlap_area(o, t)) for o in apart)
                   for t in taken):
                # its own threshold has been applied; make sure the first detector's does not drop it again
                first.append((*box[:4], max(box[4], used.conf + 0.001), box[5]))
            elif (upper := self._cut_line(image, box, taken)) is not None:
                longer = (min(upper[0], box[0] + 4), upper[1], max(upper[2], box[2] - 4), max(upper[3], box[3]), box[4], upper[5])
                first = [longer if b[5] == TEXT_CLASS and b[:4] == upper[:4] else b for b in first]
                taken = [longer if t[:4] == upper[:4] else t for t in taken]
                self._skip_tighten = [s for s in self._skip_tighten if s != upper[:4]]
            else:
                trimmed = self._trim_ogkalu_box(box, taken)
                if trimmed is not None and not is_blank(image, trimmed):
                    first.append((*trimmed[:4], max(trimmed[4], used.conf + 0.001), trimmed[5]))
        surer = [b for b in second if b[5] == TEXT_CLASS and b[4] >= 0.85]
        if surer:
            gray = np.asarray(image.convert("L"), dtype=np.uint8)
            sure = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
            joined = join_passages(gray, sure, surer)
            whole = to_the_end(gray, joined, surer)
            self._lengthened = [b[:4] for b in whole if b not in joined]
            self._skip_tighten.extend(b[:4] for b in whole if b not in sure)
            first = [b for b in first if b not in sure or b in whole] + [b for b in whole if b not in sure]
        all_taken = [b for b in first if b[5] == TEXT_CLASS and b[4] > used.conf]
        dark_rescued = self._rescue_dark_ogkalu(image, og_all, all_taken, used)
        first.extend(dark_rescued)
        light_taken = all_taken + dark_rescued + [b for b in first if b[5] != TEXT_CLASS and b[4] > used.sfx_conf]
        light_rescued = self._rescue_light_ogkalu(image, og_all, light_taken, used)
        self._tight_boxes = [b[:4] for b in light_rescued]
        self._skip_tighten.extend(self._tight_boxes)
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
        out_name = self._detector.get_outputs()[0].name
        output = self._detector.run([out_name], {self._detector.get_inputs()[0].name: tensor})[0]
        every = decode_detections(output, scale, pad, image.size, min(floor, REST_FLOOR), used.iou)
        self._parts_seen += [b for b in every if b[5] == TEXT_CLASS]
        raw = [b for b in every if b[4] >= floor]
        self._detected_panels = layout.dedup_detected_panels(raw, 0.45)
        self._doubtful_panels = layout.dedup_detected_panels(raw, 0.10)
        return [b for b in raw if b[5] in (TEXT_CLASS, 1)]

    def _panels_when_small(self, image: Image.Image, used: DetectSettings) -> list[tuple[int, int, int, int]]:
        """The panels as seen on the smaller page, leaving everything else found on the page as it was."""
        saved = self._detected_panels, self._doubtful_panels, self._parts_seen
        self._parts_seen = []
        try:
            self._yolo(image, used.sfx_conf, replace(used, imgsz=WIDE_VIEW))
            return self._detected_panels
        finally:
            self._detected_panels, self._doubtful_panels, self._parts_seen = saved

    def _read_blocks(self, image: Image.Image, settings: DetectSettings | None = None,
                     region_check: bool = False) -> list[tuple[str, tuple, bool]]:
        """[(text, box in image pixels, is a sound effect)]: the text in reading order, then the effects."""
        used = settings or self.settings
        self._tight_boxes = []
        self._skip_tighten = []
        self._heading_splits = {}
        self._detected_panels = []
        self._doubtful_panels = []
        self._small_panels = []
        self._parts_seen = []
        self._parted = []
        self._lengthened = []
        self._page_lines = []
        for kept in (self._sure_of, self._seen_in, self._agreed):
            kept.clear()
        self._row_quads: dict[tuple, list] = {}          # box of a table row -> its corners, which may be tilted
        if self._lean and self.sfx and not region_check and (lines_seen := self._ppocr_detector()):
            lines_seen.begin(image, self._strip_worker())
        confident, blockers, effects = self._detect(image) if settings is None else self._detect_with(image, used)
        tight_boxes, self._tight_boxes = self._tight_boxes, []
        skip_tighten, self._skip_tighten = self._skip_tighten, []
        heading_splits, self._heading_splits = self._heading_splits, {}
        detected_panels, self._detected_panels = self._detected_panels, []
        doubtful_panels, self._doubtful_panels = self._doubtful_panels, []
        conf_by_box = {b[:4]: b[4] for b in confident}
        boxes = [b if b in conf_by_box else self._rest_seen(b) for b in drop_nested(confident)]
        raw = effects
        effects = merge_effects(raw) if self.sfx else []
        if not boxes and not effects:
            return []
        gray = np.asarray(image.convert("L"), dtype=np.uint8)

        def is_tight(b: tuple) -> bool:
            return any(overlap_area(b, tb) >= 0.5 * min(area(b), area(tb)) for tb in tight_boxes)

        def skip_tighten_box(b: tuple) -> bool:
            return any(overlap_area(b, sb) >= 0.85 * max(area(b), area(sb)) for sb in skip_tighten)

        if used.tighten:
            refined = []
            for box in boxes:
                c = conf_by_box.get(box, 1.0)
                if is_tight(box) or skip_tighten_box(box):
                    refined.append(box)
                else:
                    parts = split_dot_columns(gray, tighten_to_ink(gray, box)[:4])
                    for p in parts:
                        conf_by_box[p] = c
                    refined += parts
            boxes = refined
            blockers += boxes                      # so that a split column's crop stops short of the next
        if not region_check:
            small_panels = self._small_panels
            if (not self.sfx and used.detector.startswith("yolo") and used.imgsz > WIDE_VIEW
                    and detected_panels and layout.outside_all(boxes, detected_panels)):
                small_panels = self._panels_when_small(image, used)       # the look for effects was not made
            detected_panels = layout.mend_cut_short(detected_panels, small_panels, boxes)
        xy_panels = layout.panels_in_reading_order(gray)
        in_order, panels = page_order(boxes, detected_panels, xy_panels, *gray.shape[:2], doubtful_panels)
        ordered_boxes: list[tuple] = []
        lines: list[tuple] | None = None
        for box in in_order:
            split = self._split_tall_strip(image, gray, box)
            if len(split) <= 1 and not region_check and box[2] - box[0] >= 1.2 * (box[3] - box[1]) >= 72:
                if lines is None:
                    lines = self._line_boxes(image)
                split = self._scattered_labels(lines, box)
            if len(split) <= 1 and not region_check:
                split = [q for p in self._two_letterings(image, box)
                         for q in self._two_letterings(image, p, *PART_AGAIN) or [p]]
            if len(split) <= 1 and not region_check:
                split = split_wide_gap(gray, box)
            if len(split) <= 1 and not region_check:
                split = split_spaced_column(gray, box)
            if len(split) <= 1 and not region_check and box[3] - box[1] >= 2.5 * (box[2] - box[0]):
                if lines is None:
                    lines = self._line_boxes(image)
                split = level_line_apart(box, [q[:4] for q in lines])
            if len(split) > 1:
                c = conf_by_box.get(box, 1.0)
                for p in split:
                    conf_by_box[p] = c
                ordered_boxes.extend(split)
                blockers += split
            else:
                ordered_boxes.append(box)
        pool = self._furi_worker() if self.furigana else None
        pending: list = []
        found = []
        read_from: dict[int, tuple] = {}         # speech in found -> (its box, the crop it was read from)

        def speech_crop(box: tuple, crop_box: tuple) -> tuple:
            intruding = [b for b in ordered_boxes if b != box and area(b) <= INTRUDING_SPEECH_AREA * area(box)
                         and overlap_area(box, b) > 0 and overlap_area(crop_box, b) >= NESTED_SHARE * area(b)]
            shown, shown_gray = image, gray
            if intruding:                              # smaller inset speech box (e.g. map label): blank it out
                shown = image.copy()
                fill = (0, 0, 0) if is_dark_ground(gray, box) else (255, 255, 255)
                for b in intruding:
                    shown.paste(fill, tuple(int(v) for v in b[:4]))
                shown_gray = np.asarray(shown.convert("L"), dtype=np.uint8)
            return shown, shown_gray, shown.crop(crop_box)

        def read_one_speech(box: tuple) -> None:
            if is_tight(box):
                crop_box = self._surest_read(image, box, False)[2]
            else:
                crop_box = contact_padded(box, blockers, *image.size, used.pad_cap)
            shown, shown_gray, crop = speech_crop(box, crop_box)
            share = area(box) / (image.width * image.height)
            if (share >= TABLE_AREA and (table := self._read_table(crop))
                    or share >= LINES_AREA and box[2] - box[0] >= 1.1 * (box[3] - box[1])
                    and (table := self._tilted_lines(crop))):
                for row_text, corners in table:        # no furigana pass: it cannot take in a whole table
                    row_box, on_page = self._row(corners, crop_box[0], crop_box[1])
                    if any(same_row(row_box, row_text, other[1], other[0]) for other in found if other[1] in self._row_quads):
                        continue                       # two boxes on one table
                    self._row_quads[row_box] = on_page
                    found.append([row_text, row_box, False])
                return
            heading_y = heading_splits.get(box)
            if heading_y is None and heading_splits:
                for hb, hy in heading_splits.items():
                    if overlap_area(box, hb) >= 0.85 * max(area(box), area(hb)):
                        heading_y = hy
                        break
            heading_split_y = (int(round(heading_y)) - crop_box[1]) if heading_y is not None else None
            if heading_split_y is not None:
                text = (self._read_speech(crop, gray, box, region_check=True, heading_split_y=heading_split_y)
                        if region_check else self._read_speech(crop, gray, box, heading_split_y=heading_split_y))
            else:
                text = self._read_speech(crop, gray, box, region_check=True) if region_check else self._read_speech(
                    crop, gray, box, inner=(box[0] - crop_box[0], box[1] - crop_box[1], box[2] - crop_box[0], box[3] - crop_box[1]))
                if text and box in self._lengthened:
                    text = self._last_column(crop, (box[0] - crop_box[0], box[1] - crop_box[1],
                                                    box[2] - crop_box[0], box[3] - crop_box[1]), text)
            if not region_check and raw and (freed := self._line_among_effects(image, box, text, merge_effects(raw))):
                text, line_box, shown = freed
                shown_gray = np.asarray(shown.convert("L"), dtype=np.uint8)
                ordered_boxes[ordered_boxes.index(box)] = line_box
                conf_by_box[line_box] = conf_by_box.get(box, 1.0)
                box = crop_box = line_box
            bh = box[3] - box[1]
            if text and bh > 800 and self._is_ultra_tall(box):
                text = self._read_in_parts(image, gray, box, text)
            if self._is_ultra_tall(box) and (not text or looped(text) or gibberish(text) or len(text) < bh / 90):
                chunks = self._split_tall_strip(image, gray, box, allow_single_chunk=True)
                if len(chunks) > 1:
                    c = conf_by_box.get(box, 1.0)
                    if box in ordered_boxes:
                        ordered_boxes.remove(box)
                    for sub in chunks:
                        conf_by_box[sub] = c
                    ordered_boxes.extend(chunks)
                    blockers.extend(chunks)
                    for sub in chunks:
                        read_one_speech(sub)
                    return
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
            if pool and _LATIN.fullmatch(text):
                text = self._latin_read(image, box, crop_box, text, pool)
            if pool and self.furigana:
                text = self._code_by_vlm(image, box, text, pool)
            stripped = _MARKS.sub("", text)
            if stripped and len(stripped) <= 3 and set(stripped) <= BLUSH_CHARS and conf_by_box.get(box, 1.0) < 0.70:
                if is_blush_hatching(gray, box):
                    return
            if text:
                text = self._spaced(image, gray, box, text)
                found.append([text, box, False])
                read_from[len(found) - 1] = (box, crop_box)
                if pool:                       # the model answers while the next block is read
                    left_lim = max(
                        (int(box[0]) - 1 for o in ordered_boxes
                         if o != box and min(box[3], o[3]) > max(box[1], o[1]) and 0 <= box[0] - o[2] <= 24),
                        default=None,
                    )
                    right_lim = min(
                        (int(o[0]) - 1 for o in ordered_boxes
                         if o != box and min(box[3], o[3]) > max(box[1], o[1]) and 0 < o[0] - box[2] <= 28),
                        default=None,
                    )
                    top_lim = max(
                        (int(o[3]) + 1 for o in ordered_boxes
                         if o != box
                         and min(box[2], o[2]) > max(box[0], o[0])
                         and 0 < box[1] - o[3] <= int(0.6 * (box[3] - box[1])) + 12
                         and (
                             box[1] - o[3] <= int(0.35 * (box[3] - box[1]))
                             or min(box[2], o[2]) - max(box[0], o[0]) >= 0.40 * max(1, box[2] - box[0])
                         )),
                        default=None,
                    )
                    if left_lim is not None or right_lim is not None or top_lim is not None:
                        pending.append((len(found) - 1, pool.submit(
                            self._furigana, shown, shown_gray, box, text,
                            left_limit=left_lim, right_limit=right_lim, top_limit=top_lim,
                        )))
                    else:
                        pending.append((len(found) - 1, pool.submit(self._furigana, shown, shown_gray, box, text)))

        if not region_check:
            self._read_ahead(speech_crop(b, contact_padded(b, blockers, *image.size, used.pad_cap))[2] for b in ordered_boxes[1:]
                             if not is_tight(b) and not heading_splits and b[2] - b[0] < 350 and b[3] - b[1] < 800
                             and area(b) < TABLE_AREA * image.width * image.height)
        for box in list(ordered_boxes):
            read_one_speech(box)
        # An effect already read as text is not listed twice: one that speech covers half of. A word drawn
        # large may well have a speech block inside its box and is still an effect.
        effects = [tuple(int(v) for v in e) for e in effects
                   if (over := sum(overlap_area(e, b) for b in ordered_boxes)) < 0.5 * area(e)
                   or pool and over < 0.7 * area(e) and self._word_beside_speech(image, e, pool, found)]
        sure = {box: max((r[4] for r in raw if overlap_area(r, box) >= SAME_EFFECT * min(area(r), area(box))),
                         default=1.0) for box in effects}
        faint: list[tuple] = []

        def effect_crop(box: tuple) -> tuple:
            # A word drawn across the page is read from its own box: the margin that helps speech brings in so
            # much art around big lettering that the reader gives up after the first letter.
            wide = box[2] - box[0] >= WIDE_EFFECT * (box[3] - box[1])
            crop = box if wide else contact_padded(box, blockers + effects, *image.size, used.pad_cap)
            shown, inside = image, [b for b in ordered_boxes if overlap_area(box, b) >= NESTED_SHARE * area(b)]
            if inside:                                  # blank out the speech, or the reader reads that
                shown = image.copy()
                for b in inside:
                    shown.paste((255, 255, 255), tuple(int(v) for v in b[:4]))
            return wide, shown, shown.crop(crop)

        effects_in_order = reading_order(effects, panels)
        self._read_ahead(effect_crop(b)[2] for b in effects_in_order[1:])
        for box in effects_in_order:
            wide, shown, picture = effect_crop(box)
            # the VLM is asked at once, on the furigana thread, while the reader reads this very crop
            opinion = pool.submit(self._vlm_text, picture) if pool else None
            raw_text = self._read_checked(picture)
            vlm_text = opinion.result() if opinion else ""
            text = effect_choice(raw_text, vlm_text) if opinion else raw_text
            if opinion and _SHOUT.fullmatch(raw_text) and raw_text == vlm_text == self._third_reading(shown, box):
                found.append((raw_text, box, True))
                continue
            if opinion and raw_text != vlm_text:
                third = self._third_reading(shown, box)
                text = referee(text, raw_text, vlm_text, third)
                if (text == vlm_text != raw_text and re.sub("[っッ]$", "", text) == raw_text and third[-1:] not in tuple("っッツ")
                        and self._seen_by_vlm(shown, box, pool) == raw_text):
                    text = raw_text                       # the VLM alone saw a っ, and only once
                if alone(text, vlm_text + third):
                    text = unshared_choice(text, pool.submit(self._vlm_text, self._close_crop(shown, box)).result(), third)
            elif opinion and swaps(text, third := self._third_reading(shown, box)):
                again = self._read_text(self._close_crop(shown, box))      # cut closer it may be ぐったり, not ぐったい
                text = again if same_reading(again, third) else text
            if pool:
                whole, (text, box) = box, self._without_nested(shown, box, text, effects, raw, pool)
                sure[box] = sure[whole]
            if wide and re.search(r"(.)\1", text):
                text = agreed(text, [self._read_text(picture.resize((max(1, picture.width // 2), picture.height))),
                                     self._read_text(picture.convert("L").point(lambda v: 0 if v < 100 else 255))])
            stripped = _MARKS.sub("", text)
            if stripped and len(stripped) <= 3 and set(stripped) <= BLUSH_CHARS and is_blush_hatching(gray, box):
                continue
            # a drawn cross or sparkle reads as a bare symbol, a doubted drawing as one stray letter
            keep_weak = False
            if weak_effect(text, sure[box]) and sure[box] >= 0.35 and len(stripped) == 1 and _JP_CHAR.match(stripped):
                if _MARKS.sub("", raw_text) == stripped and _MARKS.sub("", vlm_text) == stripped:
                    _, probs = self._read_scored(picture)
                    keep_weak = bool(probs) and min(probs) >= 0.85
            if pool and not keep_weak and weak_effect(text, sure[box]) and sure[box] >= 0.35 and (letter := self._one_letter(shown, box, pool)):
                faint.append((letter, box, True))
            if any(c.isalpha() for c in text) and (not weak_effect(text, sure[box]) or keep_weak):
                found.append((text, box, True))
        if self.sfx and not region_check and not self._ppocr_missing:
            self._color_sfx_supplement(image, gray, ordered_boxes, effects, pool, found)
        # the page is looked over for the safety net while the last furigana are still being read
        sight = self._net_sight(image) if self.sfx and not region_check and pool else None
        for index, future in pending:           # the furigana of each block, in the order they were asked for
            found[index][0] = future.result()
        for entry in found:                     # speech boxes take in the small print beside them, read or not
            if isinstance(entry, list) and entry[1] not in self._row_quads:
                entry[1] = ruby.box_with_furigana(gray, entry[1], entry[0], [b for b in ordered_boxes if b != entry[1]])
        # On copies, beside the safety net: one asks the furigana model on the card, the other the reader on the processor.
        # What it adds counts for a block the net has left as it was.
        before = [(e, e[0], list(e)) for e in found if isinstance(e, list)]
        filling = pool.submit(self._fill_bare, image, gray, [new for _, _, new in before]) if pending and not region_check else None
        if self.sfx and not region_check and pool:
            self._safety_net(image, ordered_boxes, effects, pool, found, sight)
        if filling is not None:
            filling.result()
            for entry, text, new in before:
                if entry[0] == text:
                    entry[0] = new[0]
        spoken = [e for e in found if isinstance(e, list)]
        for entry, text in zip(spoken, ruby.as_beside([e[0] for e in spoken])):
            entry[0] = text
        if self.sfx and not region_check and pool:
            # a lone faint letter counts where Moji sees lettering too (a cross on a steeple reads ナ) and no word holds it
            found += [e for e in faint if self._kind_there(e[1], ("sfx", "free"), ()) >= 0.3
                      and not any(overlap_area(e[1], o[1]) >= 0.3 * min(area(e[1]), area(o[1])) for o in found)]
            found = [type(e)((self._quoted_mark(image, e[0], e[1], pool), *e[1:])) for e in found]
            self._drop_label_letters(image, read_from, pool, found)
            self._place_labels(found, lambda new: page_order(
                boxes + new, detected_panels, xy_panels, *gray.shape[:2], doubtful_panels)[0])
            if self.furigana and any("《" in e[0] for e in found):        # a word the net found has furigana too (殺《ころ》)
                found = [(pool.submit(self._furigana, image, gray, e[1], e[0]).result(), *e[1:])
                         if isinstance(e, tuple) and not e[2] and e[1] not in self._row_quads and "《" not in e[0]
                         and "\n" not in e[0] and ruby.KANJI.search(e[0]) else e for e in found]
            self._page_numbers(image, gray, pool, found)
            self._file_effects(found)                  # last, or the first detector's view would file them back
            found = [e for e in found if (not is_folio(e[0], e[1], panels, gray) and not self._drawing_as_letter(image, e, pool)
                                          if not e[2] else not self._effect_is_drawing(image, e))]
        if not region_check:
            if pool is not None and self.furigana:              # what _effect_closer asks first: answered while the reader reads
                for entry in found:
                    if entry[2] and len(_LETTER.findall(entry[0])) > 1 and area(entry[1]) <= 0.25 * image.width * image.height:
                        pool.submit(self._vlm_text, self._near(image, entry[1], 2))
            found = self._part_cries(image, self._part_chapters(image, gray, found, pool), pool)
            if pool is not None:
                found = self._part_breaths(image, [(self._flat_closer(image, *e, pool), *e[1:]) for e in found], pool)
            found = self._repeated_by_columns(image, gray, found, pool)
            if pool is not None:
                found = self._letter_and_rest(image, self._whole_effects(image, found, pool), pool)
                found = [self._far_letter(image, self._longer_row(image, e, found, pool), found, pool) if e[2] else e for e in found]
                found = [(self._effect_closer(image, *e, pool) if e[2] else e[0], *e[1:]) for e in found]
                found = [(self._small_tsu_effect(image, e, self._made_level(image, e, pool)), *e[1:]) for e in found]
                # in an effect はあ and はぁ are both right: without the line reader not worth two slow looks each
                found = [e if e[2] and self._line_helper() is None else (
                    cry_vowels_small(e[0], self._closer_looks(image, e[1]), partial(self._seen_by_vlm, image, e[1], pool)), *e[1:])
                    for e in found]
                found = [self._leaning_laugh(image, e) if e[2] else e for e in found]
                found = [(self._sign_before(image, e), *e[1:]) for e in found
                         if not (e[2] and e[1] not in self._row_quads and (no_sound(e[0]) or self._nobody_sees(image, e, pool)))]
            if self.furigana and pool is not None:
                found = [self._furigana_alone(image, (self._rarer_kanji(image, e[0], e, pool), *e[1:]), pool) for e in found]
                found = [self._furigana_beside(image, e, pool) for e in found]
                found = [e if e[2] or e[1] in self._row_quads else (
                    pool.submit(self._letter_said, image, e[1], e[0]).result(), *e[1:]) for e in found]
                found = [e if e[2] or "《" not in e[0] else (ruby.name_between(e[0], (
                    pool.submit(self._furi.readings, self._near(image, e[1], pad)).result() for pad in (6, 10, 14, 18, 24))), *e[1:])
                         for e in found]
        return self._join_rows(image, self._join_spread(image, self._join_letters(image, [tuple(entry) for entry in found if entry[0]])))

    def _fill_bare(self, image: Image.Image, gray: np.ndarray, found: list) -> None:
        """On a page where most blocks with kanji have furigana, look twice more, with wider margins, at each block that
        still has a word without (a third time if those two differ): small print is missed or seen by a few pixels."""
        blocks = [e for e in found if isinstance(e, list) and ruby.KANJI.search(e[0])]
        printed = sum("《" in e[0] for e in blocks)
        for entry in blocks if printed else ():
            if not ruby.bare_runs(entry[0]):
                continue
            if 2 * printed <= len(blocks):          # few have any: names on cards, a word or two
                if self._may_have_furigana(gray, entry):
                    self._bare_made_small(image, gray, entry, found)
                continue
            x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
            elsewhere = {r for e in found if e is not entry for _, r in ruby.MARKED.findall(e[0])}
            looks: list[list[str]] = []
            for near, right in ((8, 20), (20, 40), (14, 30)):
                look = self._furi.readings(image.crop((max(0, x1 - near), max(0, y1 - near), min(image.width, x2 + right),
                                                       min(image.height, y2 + near))))
                for before in looks:
                    entry[0] = ruby.seen_twice(entry[0], before, look, elsewhere)
                looks.append(look)
                if len(looks) == 2 and looks[0] == looks[1] or not ruby.bare_runs(entry[0]):
                    break
            # Something is printed there that fits no word (さそ over 競): two looks at three times the size must agree.
            used = "".join(r for _, r in ruby.MARKED.findall(entry[0]))
            large = min(3.0, 1600 / (max(x2 - x1, y2 - y1) + 36))
            if large >= 2 and ruby.bare_runs(entry[0]) and any(r not in used for line in looks[-1] for r in line.split()):
                looks = []
                for pad in (10, 18):
                    crop = image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad)))
                    looks.append(self._furi.readings(crop.resize((round(crop.width * large), round(crop.height * large)),
                                                                 Image.Resampling.LANCZOS)))
                entry[0] = ruby.seen_twice(entry[0], *looks, elsewhere)
            self._bare_made_small(image, gray, entry, found)
            entry[0] = self._kanji_by_line_reader(image, gray, entry[1], entry[0])
        self._furigana_used()

    def _letter_said(self, image: Image.Image, box: tuple, marked: str) -> str:
        """marked, one long column, with the katakana printed beside a lone Latin letter after a word (公式X, エックス): too small to be
        listed with the whole line, two of four looks at that stretch alone, at twice the size, must list it."""
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        plain = ruby.MARKED.sub(r"\1", marked)
        if y2 - y1 < 0.6 * len(plain) * (x2 - x1) or "\n" in marked:
            return marked
        # the box may run on over a name in small print after the text: then a letter is as high as the column is wide, less its furigana
        for m, pitch in ((m, p) for m in re.finditer(r"》([A-ZＡ-Ｚ])(?![A-Za-zＡ-Ｚａ-ｚ])", marked)
                         for p in ((y2 - y1) / len(plain), 0.65 * (x2 - x1))):
            middle = y1 + (len(ruby.MARKED.sub(r"\1", marked[:m.start(1)])) + 0.5) * pitch
            said: list[str] = []
            for reach in (3, 4, 5, 6):
                crop = image.crop((max(0, x1 - 8), max(0, int(middle - reach * pitch)), min(image.width, x2 + 30), int(middle + 2.5 * pitch)))
                look = "".join("".join(self._furi.readings(crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS))).split())
                words = re.findall(r"(?<=[ぁ-ゖ])[ァ-ヺ][ァ-ヺー]+", look)
                if len(words) == 1 and words[0] in said:
                    return f"{marked[:m.start(1)]}｜{m[1]}《{words[0]}》{marked[m.end(1):]}"
                said += words
        return marked

    @staticmethod
    def _may_have_furigana(gray: np.ndarray, entry: list) -> bool:
        """Whether there is small print beside a block, or its letters are so large that theirs is no small print any more."""
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        high = gray.shape[0]
        if math.sqrt((x2 - x1) * (y2 - y1) / max(1, len(ruby.MARKED.sub(r"\1", entry[0])))) >= 0.025 * high:
            return True
        flat = x2 - x1 >= 1.5 * (y2 - y1)                       # turned a quarter: above becomes right
        return bool(ruby.strips(np.rot90(gray, -1), (high - y2, x1, high - y1, x2), False)[1] if flat
                    else ruby.strips(gray, (x1, y1, x2, y2))[1])

    def _bare_made_small(self, image: Image.Image, gray: np.ndarray, entry: list, found: list) -> None:
        """The furigana of large letters is passed over too (土屋 加奈子 on a card, a caption as high as the page): what two
        looks at half the size, at the block or at one column of it, both list goes on the words still bare."""
        if not ruby.bare_runs(entry[0]):
            return
        elsewhere = {r for e in found if e is not entry for _, r in ruby.MARKED.findall(e[0])}
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        views = [(x1, y1, x2, y2)]
        letter = math.sqrt((x2 - x1) * (y2 - y1) / max(1, len(ruby.MARKED.sub(r"\1", entry[0]))))
        columns = round((x2 - x1) / letter)
        if letter >= 100 and y2 - y1 > x2 - x1 and 2 <= columns <= 3:
            wide = (x2 - x1) / columns
            views += [(round(x2 - (n + 1) * wide), y1, round(x2 - n * wide), y2) for n in range(columns)]
        for left, top, right, bottom in views:
            looks: list[list[str]] = []
            for pad in (6, 10, 14, 24, 40):
                crop = image.crop((max(0, left - pad), max(0, top - pad), min(image.width, right + pad), min(image.height, bottom + pad)))
                look = self._furi.readings(crop.resize((max(1, crop.width // 2), max(1, crop.height // 2)), Image.Resampling.LANCZOS))
                for before in looks:
                    entry[0] = ruby.seen_twice(entry[0], before, look, elsewhere)
                looks.append(look)
                if not ruby.bare_runs(entry[0]):
                    return
                placed = "".join(r for _, r in ruby.MARKED.findall(entry[0]))
                if len(looks) == 2 and all(r in placed for line in looks[0] + looks[1] for r in line.split()):
                    break                                       # nothing is printed there but what is written already

    def _color_sfx_supplement(self, image: Image.Image, gray: np.ndarray, ordered_boxes: list[tuple],
                              effects: list[tuple], pool: ThreadPoolExecutor | None, found: list) -> None:
        """On colourful pages only, lazily run PP-OCRv5 to catch missed tilted/stylised colour SFX."""
        thumb = image.resize((max(1, min(256, image.width)), max(1, min(256, image.height))), Image.Resampling.BILINEAR)
        hsv = cv2.cvtColor(np.asarray(thumb), cv2.COLOR_RGB2HSV)
        if float((hsv[:, :, 1] > 40).mean()) <= 0.15:
            return
        pp = self._ppocr_detector()
        if pp is None:
            return
        existing = list(ordered_boxes) + list(effects)
        for pts, score, _ in pp.detect_quads(image, max_side=1280, thresh=0.3, box_thresh=0.65, unclip_ratio=1.5):
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            qbox = (int(round(min(xs))), int(round(min(ys))), int(round(max(xs))), int(round(max(ys))))
            if min(qbox[2] - qbox[0], qbox[3] - qbox[1]) < 16 or max(qbox[2] - qbox[0], qbox[3] - qbox[1]) < 24:
                continue
            if any(overlap_area(qbox, e) >= 0.25 * min(area(qbox), area(e)) for e in existing):
                continue
            picture = self._deskew_quad(image, pts)
            opinion = pool.submit(self._vlm_text, picture) if pool else None
            txt = self._read_checked(picture)
            if opinion:
                txt = effect_choice(txt, opinion.result())
            if len(_JP_CHAR.findall(txt)) < 2 and sum(c.isalnum() for c in txt) < 2:
                continue
            stripped = _MARKS.sub("", txt)
            if stripped and len(stripped) <= 3 and set(stripped) <= BLUSH_CHARS and is_blush_hatching(gray, qbox):
                continue
            if any(c.isalpha() for c in txt) and not weak_effect(txt, score):
                found.append((txt, qbox, True))
                existing.append(qbox)

    def _third_reading(self, image: Image.Image, box: tuple) -> str:
        """What the small line reader sees in a sound effect's own box, "" when its model is not there."""
        helper = self._line_helper()
        return "" if helper is None else helper.read(image.crop((
            max(0, int(box[0]) - 8), max(0, int(box[1]) - 8), min(image.width, int(box[2]) + 8), min(image.height, int(box[3]) + 8))))

    def _rest_seen(self, rest: tuple) -> tuple:
        """What drop_nested left of a box beside another passage is as high as the whole box was; the first detector's
        own boxes of that text, however faint, say where it really ends."""
        own = [b for b in self._parts_seen if overlap_area(b, rest) >= 0.9 * area(b) and area(b) < 0.85 * area(rest)
               and min(b[2], rest[2]) - max(b[0], rest[0]) >= 0.65 * (rest[2] - rest[0])]
        return (*(min(b[i] for b in own) for i in (0, 1)), *(max(b[i] for b in own) for i in (2, 3))) if own else rest

    def _two_letterings(self, image: Image.Image, box: tuple, floor: float = PART_FLOOR,
                        share: float = PART_SHARE) -> list[tuple]:
        """The two passages of an upright block written in different letters (おお〜っ!! by hand beside print), right one
        first; [] unless the first detector has a box for each and the letters of one are clearly larger."""
        if box[2] - box[0] > 1.5 * (box[3] - box[1]):
            return []
        whole = max((b[4] for b in self._parts_seen if overlap_area(b, box) >= 0.8 * max(area(b), area(box))), default=0.0)
        parts = [b for b in self._parts_seen if b[4] >= max(floor, share * whole) and area(b) < 0.85 * area(box)
                 and overlap_area(b, box) >= 0.8 * area(b)]
        pairs = [(min(a[4], b[4]), a, b) for a in parts for b in parts
                 if a[0] > b[0] and overlap_area(a, b) <= 0.15 * min(area(a), area(b))
                 and min(a[3], b[3]) - max(a[1], b[1]) >= 0.5 * min(a[3] - a[1], b[3] - b[1])
                 and max(a[2], b[2]) - min(a[0], b[0]) >= 0.65 * (box[2] - box[0])
                 and a[0] - b[2] <= 0.25 * (box[2] - box[0])]
        if not pairs:
            return []
        sizes, texts = [], []
        pair = [tuple(int(round(v)) for v in b[:4]) for b in max(pairs)[1:]]
        for b in pair:
            texts.append(self._read_text(image.crop((max(0, b[0] - 3), max(0, b[1] - 3), b[2] + 3, b[3] + 3))))
            letters = sum(0.5 if c in ".…!?！？ー〜っッゃゅょャュョ" else 1 for c in texts[-1])
            sizes.append(math.sqrt(area(b) / max(1, letters)))
        if sum(map(len, texts)) < 0.8 * len(self._read_text(image.crop(tuple(int(v) for v in box[:4])))):
            return []                                    # some of the block lies in neither
        if not all(_JP_CHAR.search(t) for t in texts) or texts[0] == texts[1] or max(sizes) < OTHER_LETTERING * min(sizes):
            return []
        return pair

    def _line_helper(self) -> LineReader | None:
        path = self.folder / REFEREE_SUBPATH
        if self._line_reader is None and path.is_file():
            import onnxruntime as ort

            options = self._lean_options(ort)
            options.intra_op_num_threads = 2           # a small model that runs beside the first reader
            session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
            self._line_reader = LineReader(session, path.with_name("dict.txt"))
        return self._line_reader

    def _moji_detector(self) -> MojiDetector | None:
        path = self.folder / MOJI_SUBPATH
        if self._moji is None and path.is_file():
            self._moji = MojiDetector(self._onnx_session(path)[0])
        return self._moji

    def _kind_there(self, box: tuple, names: tuple[str, ...], classes: tuple[int, ...]) -> float:
        """How sure Moji (names) or the first detector (classes) is of such lettering in this box."""
        there = [c for c in [*(b for b in self._moji_seen if b[5] in names), *(c for c in self._seen_first if int(c[5]) in classes)]
                 if overlap_area(c, box) >= 0.5 * max(1, min(area(c), area(box))) and area(c) < 4 * area(box)]
        return max((float(c[4]) for c in there), default=0.0)

    def _effect_there(self, box: tuple) -> bool:
        return self._kind_there(box, ("sfx",), (1,)) > 0

    def _page_numbers(self, image: Image.Image, gray: np.ndarray, pool: ThreadPoolExecutor, found: list) -> None:
        """A line of a table of contents takes in the page number its dots lead to, once both readers agree on it."""
        for i, entry in enumerate(found):
            if entry[2] or entry[1] in self._row_quads or not (there := leader_end(gray, entry[1])):
                continue
            if any(e is not entry and overlap_area(e[1], there) >= 0.3 * min(area(e[1]), area(there)) for e in found):
                continue
            margin = max(4, (there[3] - there[1]) // 3)
            picture = image.crop((there[0] - margin, there[1] - margin, there[2] + margin, there[3] + margin))
            number = self._read_text(picture)
            if not (number.isascii() and number.isdigit()) or number not in (
                    pool.submit(self._vlm_text, picture).result(), self._third_reading(image, there)):
                continue
            title = re.sub(rf"[\s.…‥・]*({number})?[\s.…‥・]*$", "", entry[0])
            box = (*(min(entry[1][k], there[k]) for k in (0, 1)), *(max(entry[1][k], there[k]) for k in (2, 3)))
            found[i] = type(entry)((f"{title}......{number}", box, entry[2]))

    def _part_chapters(self, image: Image.Image, gray: np.ndarray, found: list, pool: ThreadPoolExecutor | None) -> list:
        """The number of a chapter on a row of its own (第9話 over こまろとせいちょかい) is a line apart from the title."""
        def run(job: Callable, *args: Any) -> Any:
            return pool.submit(job, *args).result() if pool else job(*args)

        out: list = []
        for entry in found:
            plain = ruby.MARKED.sub(r"\1", entry[0]).replace("\n", "")
            number = _CHAPTER.search(plain)
            x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
            if (entry[2] or entry[1] in self._row_quads or not number or number.start() > 1
                    or len(_LETTER.findall(plain[number.end():])) < 2 or y2 - y1 < 40 or x2 - x1 < 0.8 * (y2 - y1)):
                out.append(entry)
                continue
            strokes = np.abs(np.diff(gray[y1:y2, x1:x2].astype(int), axis=1)).mean(axis=1)
            strokes = np.convolve(strokes, np.ones(3) / 3, "same")
            high = len(strokes)
            rows = [y for y in range(int(0.15 * high), int(0.8 * high))
                    if strokes[y] <= 0.6 * np.median(strokes) and strokes[y] == strokes[max(0, y - 6):y + 7].min()]
            rows = [y for n, y in enumerate(rows) if not n or y - rows[n - 1] > 1]
            for y in rows:
                top = image.crop((x1, y1, x2, y1 + y + 1))
                head = self._read_text(top)
                if _CHAPTER.fullmatch(head):
                    break
            else:
                out.append(entry)
                continue
            seen = run(self._vlm_text, top)
            if seen != head and _CHAPTER.fullmatch(seen) and seen == self._third_reading(image, (x1, y1 + 8, x2, y1 + y - 8)):
                head = seen
            lines = self._ppocr_detector()
            spans = [tuple(f(v) for f in (min, max) for v in zip(*q[0])) for q in (lines.detect_quads(top) if lines else [])]
            left, over, right, under = max(spans, key=area, default=(0, 0, x2 - x1, y))
            over = min([over - 0.5 * (under - over), *(s[1] for s in spans)])      # room for its furigana, seen or not
            left, right = min([left, *(s[0] for s in spans)]), max([right, *(s[2] for s in spans)])
            upper = (max(x1, int(x1 + left - 3)), max(y1, int(y1 + over)), min(x2, int(x1 + right + 3)), y1 + y)
            lower = tighten_to_ink(gray, (x1, y1 + y + 1, x2, y2))
            rest = self._read_speech(image.crop((max(0, x1 - 6), y1 + y + 1, x2 + 6, y2 + 6)), gray, lower)
            if len(_LETTER.findall(rest)) < 2:
                out.append(entry)
                continue
            for text, box in ((head, upper), (rest, lower)):
                out.append((run(self._furigana, image, gray, box, text) if self.furigana else text, box, False))
        return out

    def _spaced(self, image: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
        """text of one level line, with a space where the print has one the reader left out (悲しき心 優しき心), so that no
        reading runs over it (心優《こころやさ》): the line reader must see the text's own letters on each side of it."""
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        helper, high = self._line_helper(), y2 - y1
        if helper is None or x2 - x1 < 5 * high or " " in text or "\n" in text or not ruby.KANJI.search(text):
            return text
        rows = gray[y1 + high // 3:y2, x1:x2]                              # not the furigana, which may bridge it
        low, light = np.percentile(rows, 2), np.percentile(rows, 98)
        inked = np.flatnonzero((rows < (low + light) / 2).any(0))
        if light - low < 80 or not len(inked):
            return text
        steps = np.diff(inked)
        at = int(steps.argmax())
        if not 0.4 * high <= steps[at] <= 1.5 * high:
            return text
        cut = x1 + int(inked[at] + inked[at + 1]) // 2
        left = helper.read(image.crop((x1 - 3, y1, cut, y2)))
        right = helper.read(image.crop((cut, y1, x2 + 3, y2)))
        there = [i for i in range(1, len(text)) if ruby.KANJI.match(text[i - 1]) and ruby.KANJI.match(text[i])
                 and shared(left, text[:i]) >= 0.8 and shared(right, text[i:]) >= 0.8
                 and left.strip()[-1:] == text[i - 1] and right.strip()[:1] == text[i]]
        return f"{text[:there[0]]} {text[there[0]:]}" if len(there) == 1 else text

    def _lines_alone(self, image: Image.Image, box: tuple, room: int = 10) -> list[tuple[tuple, Image.Image]]:
        """Each line of a block, from the right: its box on the page and its picture at twice the size, with nothing of
        the lines beside it, however they lean."""
        lines = self._ppocr_detector()
        left, top = max(0, int(box[0]) - 10), max(0, int(box[1]) - room)
        near = image.crop((left, top, int(box[2]) + 10, min(image.height, int(box[3]) + room))).convert("RGB")
        near = near.resize((2 * near.width, 2 * near.height), Image.Resampling.BICUBIC)
        page, parts = np.asarray(near), []
        for line in lines.detect_quads(near) if lines else []:
            quad = np.array(line[0], dtype=np.float32)
            quad += 3 * np.sign(quad - quad.mean(axis=0))
            mask = np.zeros(page.shape[:2], np.uint8)
            cv2.fillPoly(mask, [quad.astype(np.int32)], 1)
            shown = np.where(mask[..., None] == 1, page, np.median(page.reshape(-1, 3), axis=0)).astype(np.uint8)
            (a, b), (c, d) = np.maximum(quad.min(axis=0), 0).astype(int), quad.max(axis=0).astype(int) + 1
            parts.append(((left + a // 2, top + b // 2, left + c // 2, top + d // 2), Image.fromarray(shown[b:d, a:c])))
        return sorted(parts, key=lambda p: -(p[0][0] + p[0][2]))

    def _repeated_by_columns(self, image: Image.Image, gray: np.ndarray, found: list, pool: ThreadPoolExecutor | None) -> list:
        """A block that says one word over and over (考えろ考考えろ考…) carries its readers away: each column is read alone,
        and that is the text where at each of them the second reader sees the same at two sizes, or most looks agree."""
        def seen(column: Image.Image) -> str:
            looks = []
            for picture in (column, column.resize((max(8, column.width // 2), max(8, column.height // 2)), Image.Resampling.LANCZOS)):
                looks += [self._vlm_text(picture), self._read_text(picture), self._third_reading(picture, (0, 0, *picture.size))]
            looks = [t.replace("…", "...").replace("十", "+") if "+" in looks[0] else t.replace("…", "...") for t in looks]
            if looks[0] == looks[3] and max(shared(looks[0], t) for t in (looks[1], looks[2], looks[4], looks[5])) >= 0.75:
                return looks[0]
            best = max(looks, key=looks.count)
            return best if looks.count(best) >= 3 else ""

        out: list = []
        for entry in found:
            plain = "".join(_LETTER.findall(ruby.MARKED.sub(r"\1", entry[0])))
            words = [plain[i:i + 3] for i in range(len(plain) - 2)]
            if (entry[2] or entry[1] in self._row_quads or pool is None
                    or not any(len(set(w)) > 1 and words.count(w) >= REPEATED for w in set(words))):
                out.append(entry)
                continue
            x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
            letter = max(10, round(math.sqrt((x2 - x1) * (y2 - y1) / len(plain))))         # the box may end a letter early
            columns = [c for c in self._lines_alone(image, entry[1], letter) if overlap_area(c[0], entry[1]) >= 0.6 * area(c[0])]
            wide = [min(cv2.minAreaRect(np.argwhere(np.asarray(c.convert("L")) < 128).astype(np.float32))[1]) for _, c in columns]
            columns = [c for c, w in zip(columns, wide, strict=True)                                      # without the furigana
                       if w >= 0.78 * max(wide) or not re.fullmatch("[ぁ-ゖー]*", self._read_text(c[1]))]
            level = any(b[3] - b[1] < 2 * (b[2] - b[0]) for b, _ in columns)
            texts = [] if level or len(columns) < 2 else [pool.submit(seen, c).result() for _, c in columns]
            text = "".join(texts)
            if not texts or not all(texts) or same_reading(text, plain):
                out.append(entry)
                continue
            top, bottom = min(c[0][1] for c in columns), max(c[0][3] for c in columns)
            box = entry[1]
            if y1 - top > 0.5 * letter or bottom - y2 > 0.5 * letter:                    # a whole letter lay outside
                box = tighten_to_ink(gray, (x1, min(y1, top), x2, max(y2, bottom)))
            if self.furigana:
                text = pool.submit(self._furigana, image, gray, box, text, settled=True).result()
                text = re.sub(r"｜([一-鿿])\1《([ぁ-ゖー]+)\2》", r"｜\1《\2》｜\1《\2》", text)    # 考|考 over two columns
                # so many readings alike get miscounted over the whole block: column by column none is lost
                alone = "".join(pool.submit(self._furigana, image, gray, c[0], t, settled=True).result()
                                for c, t in zip(columns, texts, strict=True))
                if ruby.accounted(alone) > ruby.accounted(text):
                    text = alone
            out.append((text, box, *entry[2:]))
        return out

    def _loose(self, box: tuple) -> bool:
        """Whether a block's box has room to spare round the lines PP-OCRv5 saw in it on the whole page."""
        boxes = [(min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q)) for q, *_ in self._page_lines]
        boxes = [b for b in boxes if overlap_area(b, box) >= 0.7 * area(b)]
        widest = max((b[2] - b[0] for b in boxes), default=0)
        room = 0.3 * widest
        return (not boxes or min(b[0] for b in boxes) - box[0] > room or min(b[1] for b in boxes) - box[1] > room
                or box[2] - max(b[2] for b in boxes) > widest or box[3] - max(b[3] for b in boxes) > room)

    def _furigana_beside(self, image: Image.Image, entry: tuple, pool: ThreadPoolExecutor) -> tuple:
        """An upright block, where furigana is printed beside its letters measured. It says which kana of the line an author's own
        reading stands over too (お辞儀《カーテシー》, 荷物運び《ポーター》, 引きこもり《こっち》), and shows a word left bare its own (付《つ》):
        read with nothing else in sight, it is written where two of the three readers see the same."""
        marked, helper, lines = entry[0], self._line_helper(), self._ppocr_detector()
        plain, marks = ruby.MARKED.sub(r"\1", marked), ruby.marks_in(marked)
        kana = re.compile("[ぁ-ゖ]")
        gloss = [m for m in marks if ruby.KATAKANA.match(m[1]) and ruby.KANJI.fullmatch(plain[slice(*m[0])])
                 and (kana.match(plain[m[0][0] - 1:m[0][0]]) or kana.match(plain[m[0][1]:]))]
        bare = [(m.span(), "") for m in ruby.KANJI.finditer(plain) if not any(a < m.end() and m.start() < b for (a, b), _ in marks)]
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        if (entry[2] or entry[1] in self._row_quads or "《" not in marked or "\n" in marked or not (gloss or bare)
                or helper is None or lines is None or x2 - x1 > 1.5 * (y2 - y1)):
            return entry
        columns, held_in, _ = self._columns_seen(image, (x1, y1, x2, y2), plain)
        gray = np.asarray(image.convert("L")).astype(int)
        for (a, b), reading in sorted(gloss + bare, reverse=True):
            column, held = next(((c, h) for c, h in zip(columns, held_in, strict=True) if a in h and b - 1 in h), (None, []))
            if column is None:
                continue
            wide, pitch = column[2] - column[0], (column[3] - column[1]) / (held[-1] + 1 - held[0])
            beside = min((c[0] for c in columns if c is not column and c[0] > column[2] - 3), default=image.width)
            left, right = int(column[2] - 0.05 * wide), int(min(beside, column[2] + 0.6 * wide, image.width))
            top = max(0, int(column[1] - 0.5 * pitch))
            strip = gray[top:int(column[3] + 0.3 * pitch), left:right]
            if strip.shape[1] < 5:
                continue
            inked = (np.abs(strip - np.median(strip)) > 70).sum(axis=1) >= 2
            rows = [(top + y - column[1]) / pitch + held[0] for y in np.flatnonzero(inked)]     # in letters of the text
            before = [e for (_, e), _ in marks if e <= a]
            after = [s for (s, _), _ in marks if s >= b]
            low, high = max([held[0] - 0.4, *before]), min([held[-1] + 1.0, *(s - 0.35 for s in after)])
            rows = [r for r in rows if low <= r <= high]
            # the reading of the word before hangs down over the kana between (問《クエスチョン》いを答《アンサー》): it is not this one's
            hung = next((k for k, (r, s) in enumerate(zip([low, *rows], [*rows, math.inf])) if s - r > 0.3), 0) if before else 0
            if hung and rows[hung - 1] < a - 0.2:
                rows = rows[hung:]
            ends: list[float] = []
            for r in rows:                                                  # one reading: no gap of more than a letter and a half
                if ends and r - ends[1] <= 1.5:
                    ends[1] = r
                elif not ends or ends[1] <= a + 0.2:
                    ends = [r, r]
            start, end = a, b
            # longer than the word itself is high, whatever a space in the line does to where its letters are thought to be
            if ends and ends[1] > a + 0.2 and ends[0] < b and ends[1] - ends[0] > b - a + 0.15:
                while start > max(held[0], *before, 0) and kana.match(plain[start - 1]) and ends[0] < start - 0.4:
                    start -= 1
                while end < min([held[-1] + 1, *after]) and kana.match(plain[end]) and ends[1] + max(0.0, ends[0] - a) > end + 0.4:
                    end += 1
                # set close, a long reading hangs over the kana beside its word; set wide, it belongs to them all
                if sum(ends[0] <= r <= ends[1] for r in rows) > 0.6 * (ends[1] - ends[0]) * pitch or end - start > b - a + 4:
                    start, end = a, b
            if reading:
                marks = [((start, end), reading) if m[0] == (a, b) else m for m in marks]
                continue

            def said(low: float, high: float, clean: bool = False, column: tuple = column, first: int = held[0], pitch: float = pitch,
                     left: int = left, right: int = int(min(beside + 5, right + 5, image.width))) -> str:
                small = image.crop((left, max(0, int(column[1] + (low - first) * pitch)),
                                    right, min(image.height, int(column[1] + (high - first) * pitch))))
                small = without_edges(small) if clean else small
                looks = [ruby.kana_of(look) for look in (helper.read(small), self._read_text(small),
                                                         pool.submit(self._vlm_text, small).result())]
                same = [look for look in looks if look and sum(ruby.same_kana(look, other) for other in looks) >= 2]
                return max(same, key=same.count) if same else ""

            word = said(ends[0] - 0.1, ends[1] + 0.1) if end > b and start == a else ""
            if len(word) >= 3 and word not in plain:
                marks.append(((a, end), word))
            elif word := next((w for w in (said(a - 0.1, b + 0.1), b - a == 1 and said(a + 0.2, b + 0.1, True))   # one kana stands in the middle
                               if w and ruby.can_read(plain[a:b], w)), ""):
                word = word.replace("っ", "つ") if len(word) == 1 else word
                marks.append(((a, b), word))
        return (ruby.with_marks(plain, marks), *entry[1:])

    def _columns_seen(self, image: Image.Image, box: tuple, plain: str) -> tuple[list[tuple], list[list[int]], list[tuple]]:
        """The columns of an upright block as the line detector finds them, right to left, which letters of plain stand in
        each, and all the pieces of print it finds."""
        x1, y1, x2, y2 = box
        left, top = max(0, x1 - 10), max(0, y1 - 10)
        near = image.crop((left, top, x2 + 14, y2 + 10)).convert("RGB")
        near = near.resize((2 * near.width, 2 * near.height), Image.Resampling.BICUBIC)
        quads = [q[0] for q in self._ppocr_detector().detect_quads(near)]
        boxes = [(left + min(x for x, _ in q) / 2, top + min(y for _, y in q) / 2,
                  left + max(x for x, _ in q) / 2, top + max(y for _, y in q) / 2) for q in quads]
        widest = max((b[2] - b[0] for b in boxes), default=0)
        columns = sorted((b for b in boxes if b[2] - b[0] >= 0.7 * widest), key=lambda b: -b[0])
        texts = [self._line_helper().read(image.crop((int(a) - 2, int(b) - 3, int(c) + 2, int(d) + 3))) for a, b, c, d in columns]
        same, at, held = difflib.SequenceMatcher(None, plain, "".join(texts), autojunk=False).get_matching_blocks(), 0, []
        for text in texts:
            held.append([m.a + k for m in same for k in range(m.size) if at <= m.b + k < at + len(text)])
            at += len(text)
        return columns, held, boxes

    def _furigana_alone(self, image: Image.Image, entry: tuple, pool: ThreadPoolExecutor) -> tuple:
        """An upright block, its furigana read once more with nothing else in sight (ruby.alone_says). Where it is printed
        follows from the letters beside it, so a pattern it touches or stripes behind it do no harm. Its box gives up
        such a pattern or stripes too, once the lines seen hold all of the text."""
        marked = entry[0]
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        helper, lines = self._line_helper(), self._ppocr_detector()
        # a pattern in the way of the furigana is in the way of the letters too: where two readers agree on those there is none
        if (entry[2] or entry[1] in self._row_quads or "《" not in marked or "\n" in marked or helper is None or lines is None
                or ruby.MARKED.sub(r"\1", marked) in self._agreed and not self._loose((x1, y1, x2, y2))
                or x2 - x1 > 1.5 * (y2 - y1)):
            return entry
        plain = ruby.MARKED.sub(r"\1", marked)
        columns, held_in, boxes = self._columns_seen(image, (x1, y1, x2, y2), plain)
        widest = max((b[2] - b[0] for b in boxes), default=0)
        for column, held in zip(columns, held_in, strict=True):
            if not held:
                continue
            first, wide = held[0], column[2] - column[0]
            pitch = (column[3] - column[1]) / (held[-1] + 1 - first)
            beside = min((c[0] for c in columns if c is not column and c[0] > column[2] - 3), default=image.width)
            for run in ruby.runs_in(marked, first, held[-1] + 1):
                place = (int(column[0] + 0.92 * wide), int(column[1] + (run[0] - first - 0.35) * pitch),
                         int(min(beside + 5, column[2] + 0.6 * wide)) + 1, int(column[1] + (run[1] - first + 0.35) * pitch))
                if place[2] - place[0] < 5 or place[3] - place[1] < 5:
                    continue
                small = image.crop(place)
                strip = small.resize((2 * small.width, 2 * small.height), Image.Resampling.BICUBIC)
                marked = ruby.alone_says(marked, run, (partial(helper.read, strip), partial(self._read_text, strip),
                                                       lambda strip=strip: pool.submit(self._vlm_text, strip).result(),
                                                       partial(helper.read, small), partial(self._read_text, small)))
        letters = [k for k, c in enumerate(plain) if _LETTER.match(c)]
        held = {k for some in held_in for k in some}
        if not letters or sum(k in held for k in letters) < 0.85 * len(letters) or not {letters[0], letters[-1]} <= held:
            return (marked, *entry[1:])
        first = columns[0]
        printed = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                   first[2] + min(0.7 * (first[2] - first[0]), max(0.6 * (first[2] - first[0]), *(b[2] - first[2] for b in boxes))),
                   max(b[3] for b in boxes))
        room = 0.3 * widest
        # dashes, dots and exclamation marks at the end of a line go unseen: the box may reach past the lines for them
        tall = math.inf if letters[0] or re.search(r"[―—–!?！？…]|\.\.|ー$", plain) else room
        box = (x1 if printed[0] - x1 <= room else int(printed[0]) - 3, y1 if printed[1] - y1 <= tall else int(printed[1]) - 3,
               x2 if x2 - printed[2] <= room else int(printed[2]) + 3, y2 if y2 - printed[3] <= tall else int(printed[3]) + 3)
        return (marked, box if box != (x1, y1, x2, y2) else entry[1], *entry[2:])

    def _made_level(self, image: Image.Image, entry: tuple, pool: ThreadPoolExecutor) -> str:
        """The text of a block without furigana, each line with a doubted letter read again cut alone and made level
        (reading_checks.made_level). The two other readers are only asked where the first one now says something new."""
        text, helper, lines = entry[0], self._line_helper(), self._ppocr_detector()
        if (len(text) < 3 or self._sure_of.get(text, 0.0) >= SURE_ALREADY or entry[1] in self._row_quads or "《" in text or "\n" in text
                or helper is None or lines is None or not hasattr(self._reader, "read_lettered")):
            return text
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        if len(set(filter(str.isalnum, text))) < 2:                      # はははは: one of its letters alone is no ほ
            return text

        @lru_cache(maxsize=1)
        def doubted() -> set[int]:
            seen, sure = self._reader.read_lettered(
                image.crop((max(0, x1 - 8), max(0, y1 - 8), x2 + 8, y2 + 8)).convert("RGB"), MAX_NEW_TOKENS)
            if len(seen) != len(sure):
                return set()
            sure_of = [1.0] * len(plain)                        # each letter, as far as this look saw the same one
            for tag, a, b, c, _ in difflib.SequenceMatcher(None, plain, seen, autojunk=False).get_opcodes():
                for k in range(a, b):
                    sure_of[k] = sure[c + k - a] if tag == "equal" else 0.0
            return {k for k, c in enumerate(plain) if c.isalnum() and c != "ー" and sure_of[k] < UNSURE_LEANING}

        def new_in(seen: str) -> bool:
            return "".join(filter(str.isalnum, seen)) not in "".join(filter(str.isalnum, text))

        plain = text
        near = image.crop((max(0, x1 - 10), max(0, y1 - 10), min(image.width, x2 + 10), min(image.height, y2 + 10))).convert("RGB")
        near = near.resize((2 * near.width, 2 * near.height), Image.Resampling.BICUBIC)
        page = np.asarray(near)
        ground = np.median(page.reshape(-1, 3), axis=0)
        fill = tuple(int(v) for v in ground)
        for quad, *_ in lines.detect_quads(near):
            middle, (wide, long), lean = cv2.minAreaRect(np.array(quad, dtype=np.float32))
            if wide > long:
                wide, long, lean = long, wide, lean - 90
            lean = (lean + 90) % 180 - 90                                           # of its long side, from upright
            upright = abs(lean) < 45
            mask = np.zeros(page.shape[:2], np.uint8)
            cv2.fillPoly(mask, [cv2.boxPoints((middle, (wide + 6, long + 6), lean)).astype(np.int32)], 1)
            size = (int(wide + 10), int(long + 10)) if upright else (int(long + 10), int(wide + 10))
            turn = cv2.getRotationMatrix2D(middle, lean if upright else lean - math.copysign(90, lean), 1)
            turn[:, 2] += size[0] / 2 - middle[0], size[1] / 2 - middle[1]
            line = Image.fromarray(cv2.warpAffine(np.where(mask[..., None] == 1, page, ground).astype(np.uint8), turn, size,
                                                  flags=cv2.INTER_CUBIC, borderValue=tuple(float(v) for v in ground)))
            views = [line if not slant else line.transform(
                (size[0], size[1] + int(abs(slant) * size[0]) + 1) if upright else (size[0] + int(abs(slant) * size[1]) + 1, size[1]),
                Image.Transform.AFFINE,
                (1, 0, 0, -slant, 1, -(int(-slant * size[0]) + 1) if slant < 0 else 0) if upright
                else (1, -slant, -(int(-slant * size[1]) + 1) if slant < 0 else 0, 0, 1, 0),
                Image.Resampling.BICUBIC, fillcolor=fill) for slant in SLANTS[upright]]
            theirs = [helper.read(view) for view in views]
            if not any(new_reading(t, plain) for t in theirs):        # it takes a hundredth of the time, and saw コミコミ where both had read フミコミ
                continue
            if not doubted():
                return text
            looks = []
            for view in views:
                looks.append(self._read_text(view))
                held = plain.find(looks[0])
                if len(looks) == 1 and held >= 0 and doubted().isdisjoint(range(held, held + len(looks[0]))):
                    break               # a line it was sure of; being sure of a level one says nothing (フミコミで, 0.89)
                if len(looks) == 2 and not any(map(new_in, looks)):
                    break                                                           # level and slanted it says the same
            if any(map(new_in, looks)):
                level = made_level(text, [(t, pool.submit(self._vlm_text, v).result(), p) for t, v, p in zip(looks, views, theirs)])
                # a kanji is told by the letters round it: cut alone all three saw 持大 and 再誘, in the block 特大 and 再訪.
                # So is a stylised kana of an effect (ビワッ for ビクッ), but not one that is a kanji (早で女 for 早乙女)
                old = [re.search("[ぁ-ヿ一-鿿]?$", text[:i])[0] + text[i:j] + re.match("[ぁ-ヿ一-鿿]?", text[j:])[0]
                       for kind, i, j, x, y in difflib.SequenceMatcher(None, text, level, autojunk=False).get_opcodes()
                       if kind != "equal" and re.search("[ぁ-ヿ一-鿿]" if entry[2] and not ruby.KANJI.search(level[x:y]) else "[一-鿿]", text[i:j])]
                whole = [helper.read(near), pool.submit(self._vlm_text, near).result()] if old else []
                if not old or not any(all(o in seen for o in old) for seen in whole):
                    text = level
        return text

    def _sign_before(self, image: Image.Image, entry: tuple) -> str:
        """The text of a line, with the sign printed in front of it that only the line reader knows (⛋難儀な恋が)."""
        text, helper = entry[0], self._line_helper()
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
        plain = ruby.MARKED.sub(r"\1", text)
        if plain[:1] in _LIST_LEAD and not entry[2] and entry[1] not in self._row_quads and len(plain) >= 12 and "\n" not in plain:
            # in a long line the mark is too small to tell ● from ◆: looked at again with the first letters alone
            reach = 5 * min(x2 - x1, y2 - y1)
            end = (x2, y1 + reach) if x2 - x1 < y2 - y1 else (x1 + reach, y2)
            near = {self._read_scored(image.crop((max(0, x1 - p), max(0, y1 - p), end[0] + p, end[1])))[0][:3] for p in (0, 3, 8)}
            if len(near) == 1 and (seen := near.pop())[1:] == plain[1:3] and seen[0] in _LIST_LEAD:
                return text.replace(plain[0], seen[0], 1)
        if (entry[2] or entry[1] in self._row_quads or helper is None or len(plain) < 3 or not plain[0].isalnum() or "\n" in plain
                or max(x2 - x1, y2 - y1) < 0.55 * len(plain) * min(x2 - x1, y2 - y1)):
            return text

        def look(beside: int, before: int) -> str:
            """The first two letters and the room in front of them."""
            across, along = (beside, before) if x2 - x1 < y2 - y1 else (before, beside)
            reach = 3 * min(x2 - x1, y2 - y1)
            end = (x2 + beside, y1 + reach) if x2 - x1 < y2 - y1 else (x1 + reach, y2 + beside)
            return helper.read(image.crop((max(0, x1 - across), max(0, y1 - along), *end)))

        if not sign_before(plain, [look(6, 10)]):
            return text
        return sign_before(plain, [look(a, b) for a in (4, 6, 8) for b in (8, 10, 12)]) + text

    def _rarer_kanji(self, image: Image.Image, marked: str, entry: tuple, pool: ThreadPoolExecutor) -> str:
        """marked, its kanji with furigana that the first reader is unsure of looked at by the second (ruby.rarer_kanji)."""
        if (entry[2] or entry[1] in self._row_quads or "《" not in marked or "\n" in marked or not hasattr(self._reader, "read_lettered")
                or self._sure_of.get(ruby.MARKED.sub(r"\1", marked), 0.0) >= UNSURE_KANJI):
            return marked
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])

        def cut(pad: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad)))

        plain = ruby.MARKED.sub(r"\1", marked)
        # the reader keeps what it made of a picture: asking again of the one plain was read from costs nothing
        seen, sure = self._reader.read_lettered(self._seen_in.get(plain) or cut(8).convert("RGB"), MAX_NEW_TOKENS)
        if len(seen) != len(sure):
            return marked
        doubted = {a + k for _, a, b, c, d in difflib.SequenceMatcher(None, plain, seen, autojunk=False).get_opcodes()
                   if b - a == d - c for k in range(b - a)
                   if ruby.KANJI.fullmatch(plain[a + k]) and (sure[c + k] < UNSURE_KANJI or seen[c + k] != plain[a + k])}
        return ruby.rarer_kanji(marked, doubted, [
            lambda pad=pad: pool.submit(self._vlm_text, cut(pad)).result() for pad in (3, 6, 9, 12, 16)]) if doubted else marked

    def _part_cries(self, image: Image.Image, found: list, pool: ThreadPoolExecutor | None) -> list:
        """Two cries lettered side by side outside a balloon, each with an end of its own (なんちゃってー♥ あはははー♥), are two."""
        lines, out = self._ppocr_detector(), []
        for entry in found:
            x1, y1, x2, y2 = (int(v) for v in entry[1][:4])
            plain = ruby.MARKED.sub(r"\1", entry[0])
            if (lines is None or entry[2] or entry[1] in self._row_quads or ruby.KANJI.search(plain) or not 6 <= len(plain) <= 24
                    or x2 - x1 > 1.2 * (y2 - y1) or not re.search(r"[♥♡♪!?！？]$", plain)
                    or self._kind_there(entry[1], ("bubble",), ()) >= 0.3
                    # without Moji to tell a balloon, only where the first cry's end was read as well
                    or self._moji_detector() is None and not re.search(r"[♥♡♪!?！？.…][^♥♡♪!?！？.…]", plain)):
                out.append(entry)
                continue
            parts = self._lines_alone(image, entry[1])
            if len(parts) != 2 or any(b[3] - b[1] < 1.3 * (b[2] - b[0]) for b, _ in parts):
                out.append(entry)
                continue
            (a, _), (b, _) = parts
            if self._moji_detector() is None and min(a[2], b[2]) - max(a[0], b[0]) < 0.25 * min(a[2] - a[0], b[2] - b[0]):
                out.append(entry)                               # upright columns, set in a frame: only leaning cries overlap
                continue
            texts = [pool.submit(self._read_line_by_three, c).result() if pool else self._read_text(c) for _, c in parts]
            if all(_CRY.fullmatch(t) for t in texts):
                out += [(t, tuple(int(v) for v in b), False) for t, (b, _) in zip(texts, parts, strict=True)]
            else:
                out.append(entry)
        return out

    def _part_breaths(self, image: Image.Image, found: list, pool: ThreadPoolExecutor) -> list:
        """One text over two small sounds a letter or more apart (はぁ… はぁ…) that the first detector saw one by one."""
        def large(seen: str) -> str:
            return "".join(_LETTER.findall(seen)).translate(str.maketrans("ァィゥェォぁぃぅぇぉ", "アイウエオあいうえお"))

        out, parted = [], []
        for entry in found:
            both = large(entry[0]) if not entry[2] and len(entry[0]) <= 16 else ""
            parts = [tuple(int(v) for v in c[:4]) for c in self._seen_first if c[5] != TEXT_CLASS and c[4] >= 0.5
                     and overlap_area(c, entry[1]) >= 0.5 * area(c)] if both and both[:len(both) // 2] * 2 == both else []
            if len(parts) == 2:
                parts.sort(key=lambda b: (b[1], -b[0]))
                a, b = parts
                gap = max(max(a[i], b[i]) - min(a[i + 2], b[i + 2]) for i in (0, 1))
                texts = [self._seen_by_vlm(image, p, pool) for p in parts]
                if gap >= 0.9 * min(min(p[2] - p[0], p[3] - p[1]) for p in parts) and all(large(t) * 2 == both for t in texts):
                    parted += [(t.replace("…", "..."), p, True) for t, p in zip(texts, parts, strict=True)]
                    continue
            elif entry[2] and (twins := self._twin_columns(image, entry, large, pool)):
                out += twins
                continue
            out.append(entry)
        return out + parted

    def _twin_columns(self, image: Image.Image, entry: Any, large: Callable[[str], str], pool: ThreadPoolExecutor) -> list:
        """One box over the same sound twice (ハァ ハァ), in two upright columns a step apart in height: both, the right one
        first, when both readers see the whole sound in either column alone. [] for anything else."""
        said, (x1, y1, x2, y2) = large(entry[0]), (int(v) for v in entry[1][:4])
        word, wide = said[:len(said) // 2], x2 - x1
        if len(word) not in (2, 3) or word * 2 != said or len(set(word)) < 2 or wide < 24 or wide >= 1.6 * (y2 - y1):
            return []
        dark = np.asarray(image.crop((x1, y1, x2, y2)).convert("L")) < 110
        middle = range(int(0.35 * wide), int(0.65 * wide) + 1)
        cut = min(middle, key=lambda x: int(dark[:, x:x + 2].sum()))
        sides = []
        for left, right in ((0, cut), (cut + 1, wide)):
            inked = [int(n) > 0.12 * wide / 2 for n in dark[:, left:right].sum(axis=1)]      # the longest run: art shows too
            runs, at = [], 0
            for on, run in groupby(inked):
                runs.append((sum(1 for _ in run), at, on))
                at += runs[-1][0]
            length, top, _ = max((r for r in runs if r[2]), default=(0, 0, False))
            if not length:
                return []
            sides.append((x1 + left, y1 + top, x1 + right, y1 + top + length))
        a, b = sides
        tall = min(s[3] - s[1] for s in sides)
        if (any(s[3] - s[1] < 1.3 * (s[2] - s[0]) for s in sides) or (a[1] - b[1]) * (a[3] - b[3]) <= 0
                or min(abs(a[1] - b[1]), abs(a[3] - b[3])) < 0.25 * tall):
            return []
        texts = [self._seen_by_vlm(image, s, pool) for s in sides]
        if any(large(t) != word or large(self._read_scored(self._near(image, s, 2))[0]) != word for t, s in zip(texts, sides, strict=True)):
            return []
        return [(texts[1], b, True), (texts[0], a, True)]

    def _flat_closer(self, image: Image.Image, text: str, box: tuple, sfx: bool, pool: ThreadPoolExecutor) -> str:
        """A flat line (ライプよかった皿様 on a poster) as two looks of three alike read it, where the manga VLM sides with them
        on some of the letters that differ and with the first look on none."""
        plain = ruby.MARKED.sub(r"\1", text)
        if self._reader is None or sfx or plain != text or not 6 <= len(text) <= 30 or "\n" in text or box[2] - box[0] < 2 * (box[3] - box[1]):
            return text
        looks = [re.sub("[\u3099\u309b]", "", self._read_scored(self._near(image, box, pad))[0]) for pad in (0, 2)]
        if text in looks:
            return text
        looks += [] if looks[0] == looks[1] else [re.sub("[\u3099\u309b]", "", self._read_scored(self._near(image, box, 8))[0])]
        look = max(looks, key=looks.count)
        differ = [i for i, (a, b) in enumerate(zip(text, look, strict=False)) if a != b]
        if len(look) != len(text) or not 1 < len(differ) <= len(text) // 3 or looks.count(look) < 2:
            return text
        said = self._seen_by_vlm(image, box, pool)
        sides = len(said) == len(text) and any(said[i] == look[i] for i in differ) and not any(said[i] == text[i] for i in differ)
        return look if sides else text

    def _quoted_mark(self, image: Image.Image, text: str, box: tuple, pool: ThreadPoolExecutor) -> str:
        """text, with the "×" its reader took for "X" or "メ as the second reader sees it, from a crop with room for the
        small quotes at its ends."""
        alone = _QUOTE_READ.fullmatch(text)
        if not alone and not _CROSS.search(text):
            return text
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        pad = max(8, round((0.6 if alone else 1.2) * min(x2 - x1, y2 - y1)))    # its line may be cut before the first quote
        seen = pool.submit(self._vlm_text, image.crop((max(0, x1 - pad), max(0, y1 - pad),
                                                       min(image.width, x2 + pad), min(image.height, y2 + pad)))).result()
        if alone:
            return seen if _QUOTED.fullmatch(seen) else text
        mark = _QUOTED.search(seen)
        return _CROSS.sub(lambda _: mark[0], text, count=1) if mark else text

    def _drawing_as_letter(self, image: Image.Image, entry: Any, pool: ThreadPoolExecutor) -> bool:
        """A line of one letter that the second reader sees no lettering in: an anger mark read as ハ, a face, the camera
        of a phone. It read all but 3 of 108 such lines on 727 pages, and those 3 were drawings."""
        if len(entry[0]) != 1 or entry[1] in self._row_quads:
            return False
        x1, y1, x2, y2 = (int(v) for v in entry[1][:4])

        def blank(pad: int) -> bool:
            return not pool.submit(self._vlm_text, image.crop((x1 - pad, y1 - pad, x2 + pad, y2 + pad))).result().strip()
        return blank(6) or blank(9) and blank(15) and blank(18)

    def _leaning_laugh(self, image: Image.Image, entry: Any) -> Any:
        """A laugh on a slant (アハハハ…), whose letters and dots the readers miscount: set straight, in the box Moji has of it,
        the line reader reads it alike at three angles of five."""
        text, box, helper = entry[0], entry[1], self._line_helper()

        def once(seen: str) -> str:
            return re.sub(r"(.)\1+", r"\1", "".join(_LETTER.findall(seen)))
        if box in self._row_quads or helper is None or not re.fullmatch(r"([ァ-ヺぁ-ゖ])?([ハはヒひフふヘへホほ])\2+[!！?？.…っッ]*", text):
            return entry
        own = max((c for c in self._moji_seen if c[5] == "sfx" and c[4] >= 0.5 and overlap_area(c, box) >= 0.8 * area(c)
                   and area(c) >= 0.4 * area(box)), key=lambda c: c[4], default=None)
        if own is None or own[3] - own[1] < 1.5 * (own[2] - own[0]):
            return entry
        x1, y1, x2, y2 = (int(v) for v in own[:4])
        letter, cx, cy = (y2 - y1) / max(2, len(text)), (x1 + x2) / 2, (y1 + y2) / 2
        half = (0.5 * max(letter, 0.6 * (x2 - x1)) + 4, 0.5 * (y2 - y1) + 4)
        for side in (-1, 1):
            looks = [helper.read(image.convert("RGB").rotate(side * turn, Image.Resampling.BICUBIC, center=(cx, cy)).crop(
                (int(cx - half[0]), int(cy - half[1]), int(cx + half[0]), int(cy + half[1])))) for turn in (12, 14, 16, 18, 20)]
            said, times = Counter(looks).most_common(1)[0]
            if times >= 3 and once(said) == once(text):
                return (said.replace("…", "..."), (x1, y1, x2, y2), *entry[2:])
        return entry

    def _through_screen(self, crop: Image.Image) -> str:
        """Lettering on a dotted ground (満 on a shirt) that is read only once the dots are smoothed away, by two readers alike."""
        helper = self._line_helper()
        if helper is None or min(crop.size) < 20:
            return ""
        smooth = crop.convert("RGB").filter(ImageFilter.GaussianBlur(1.2))
        text = self._read_scored(smooth)[0]
        letters = "".join(_LETTER.findall(text))
        return text if letters and _JP_CHAR.search(letters) and letters == "".join(_LETTER.findall(helper.read(smooth))) else ""

    def _nobody_sees(self, image: Image.Image, entry: Any, pool: ThreadPoolExecutor) -> bool:
        """A short effect in kana that the manga VLM and the line reader, in three looks and two, see no letter of more than
        once: strokes of surprise (ハハ), little arches over a pot (へっ). None of 293 real effects on 100 pages was such a one."""
        text, helper = entry[0], self._line_helper()
        if entry[1] in self._row_quads or helper is None or not self.furigana or not 1 < len(_LETTER.findall(text)) <= 3 or ruby.KANJI.search(text):
            return False
        if re.fullmatch("[ナメ]{2,}", text):
            return PLUSES.fullmatch(helper.read(self._near(image, entry[1], 6))) is not None
        # any small arch is a っ: where Moji sees nothing either it is no letter the readers have in common
        seen = self._kind_there(entry[1], ("sfx", "free", "bubble"), ()) > 0
        said = text if seen else re.sub("[っッ]", "", text) or text
        alike = 0
        for look in (*(partial(helper.read, self._near(image, entry[1], pad)) for pad in (3, 6)),
                     *(partial(self._seen_by_vlm, image, entry[1], pool, pad) for pad in (3, 6, 12))):
            alike += same_letter(said, look())
            if alike > 1:
                return False
        # seen just once (ヨロ...): lettering all the same if the first reader too says so
        return not (seen and alike) or not any(same_letter(said, self._read_scored(self._near(image, entry[1], pad))[0]) for pad in (3, 12))

    def _effect_is_drawing(self, image: Image.Image, entry: Any) -> bool:
        """Marks drawn round a person (lines of surprise, an arrow, plus signs) that the reader makes a sound of: only
        small tsu, or something the other readers and Moji do not see. Of 328 effects on 100 pages it leaves out 10 of
        the 17 that were such drawings, and no lettering."""
        text, box = entry[0], entry[1]
        if not entry[2] or box in self._row_quads:
            return False
        if no_sound(text):
            return True
        if self._kind_there(box, ("sfx",), ()) >= SURE_LETTERING:       # so it is of strokes of surprise (シ): another reader has to
            said = {self._vlm_text(self._near(image, box, pad)) for pad in (0, 3, 12)}      # see one kana, always the same (ゲ)
            if len(said) == 1 and re.fullmatch("[ぁ-ゖァ-ヺ]", next(iter(said))):
                return False
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        wide = max(12, round(0.1 * min(x2 - x1, y2 - y1)))          # パン as large as the page is cut off by 12 pixels

        def near(pad: int) -> Image.Image:
            return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad))).convert("RGB")
        if self._moji_detector() is not None and not any(
                overlap_area(c, box) > 0.4 * area(box) for c in self._moji_seen):
            return not any(same_letter(text, self._read_scored(near(pad))[0]) for pad in (3, wide))
        letters, helper = _LETTER.findall(text), self._line_helper()
        if not self.furigana or helper is None or len(letters) > 3:
            return False
        line = helper.read(near(3))
        if same_letter(text, line):
            return False
        second = self._vlm_text(near(3))
        if PLUSES.fullmatch(line) and PLUSES.fullmatch(second):
            return True
        if same_letter(text, second) or same_letter(text, wider := self._vlm_text(near(12))):
            return False
        if not second.strip() and not wider.strip():
            return True
        return len(letters) == 1 and all(sum(p) < 0.6 * len(p) for p in (self._read_scored(near(pad))[1] for pad in (3, 12)))

    def _file_effects(self, found: list) -> None:
        """Lettering outside balloons read as speech is an effect where Moji is surer of that than either detector is
        of plain writing (カチカチ): 21 of 23 on the graded pages, the others outcries."""
        for entry in [e for e in found if isinstance(e, list) and e[1] not in self._row_quads and len(e[0]) <= 12]:
            box = entry[1]
            if (self._kind_there(box, ("sfx",), ()) > max(MOJI_SURE_EFFECT, self._kind_there(box, ("free",), (TEXT_CLASS,)))
                    and self._kind_there(box, ("bubble",), ()) < 0.3):
                found.remove(entry)
                found.append((ruby.MARKED.sub(r"\1", entry[0]), box, True))

    def _place_labels(self, found: list, order: Callable[[list[tuple]], list[tuple]]) -> None:
        """What the net found (tuples in found, all as effects) is plain writing, a sign or a label, where the first
        detector saw writing there rather than an effect, only faintly; a bare number always is. It then takes its turn in the reading order."""
        def seen(box: tuple, kind: bool) -> float:
            return max((c[4] for c in self._seen_first if (c[5] == TEXT_CLASS) == kind
                        and overlap_area(c, box) >= 0.6 * max(area(c), area(box))), default=0.0)

        labels = {e[1]: e[0] for e in found if isinstance(e, tuple) and e[2]
                  and (_alone(e[0]) or ruby.KANJI.fullmatch(e[0]) or len(_LETTER.findall(e[0])) >= 2)
                  and (_alone(e[0]) or ruby.KANJI.fullmatch(e[0]) and seen(e[1], True) > seen(e[1], False)
                       or e[0].isdigit() or seen(e[1], True) > max(0.1, seen(e[1], False)) or not self._effect_there(e[1])
                       and (ruby.KANJI.search(e[0]) or len(_LETTER.findall(e[0])) >= 4))}      # ルヘ is a drawing
        if not labels:
            return
        found[:] = [e for e in found if not (isinstance(e, tuple) and e[1] in labels)]
        at = 0                                          # after the last box before it that was read
        for box in order(list(labels)):
            if box in labels:
                row = self._above_row(box, found)
                found.insert(at if row is None else row, (labels[box], box, False))
                at += 1
            else:
                at = max((k + 1 for k, e in enumerate(found) if not e[2]
                          and overlap_area(e[1], box) >= 0.5 * min(area(e[1]), area(box))), default=at)

    def _above_row(self, box: tuple, found: list) -> int | None:
        """Where a tilted line belongs among the rows of a tilted sheet: before the first that runs below it."""
        quads = getattr(self, "_row_quads", {})
        if box not in quads:
            return None
        x, y = (sum(p[i] for p in quads[box]) / 4 for i in (0, 1))

        def height_at_x(q: list) -> float:
            """How far down the middle line of a row is where it passes the line."""
            left, right = ((q[a][0] + q[b][0]) / 2 for a, b in ((0, 3), (1, 2)))
            top, end = ((q[a][1] + q[b][1]) / 2 for a, b in ((0, 3), (1, 2)))
            return top + (end - top) * (x - left) / max(1, right - left)

        return next((k for k, e in enumerate(found) if not e[2] and e[1] in quads and overlap_area(e[1], box) > 0
                     and height_at_x(quads[e[1]]) > y), None)

    def _net_sight(self, image: Image.Image) -> tuple[list, list]:
        """What Moji and PP-OCRv5 see on the whole page, for _safety_net."""
        moji, pp = self._moji_detector(), self._ppocr_detector()
        return moji.detect(image, MOJI_FLOOR) if moji else [], pp.detect_quads(image) if pp else []

    def _safety_net(self, image: Image.Image, ordered_boxes: list[tuple], effects: list[tuple],
                    pool: ThreadPoolExecutor, found: list, sight: tuple[list, list] | None = None) -> None:
        """Lettering every detector so far missed: signs, asides, small effects. Whole blocks from Moji first, then
        single lines from PP-OCRv5, which also sees signs drawn in perspective. Kept only when both readers agree."""
        moji = self._moji_detector()
        taken = [tuple(b[:4]) for b in [*ordered_boxes, *effects, *(entry[1] for entry in found)]]

        def is_new(box: tuple, share: float) -> bool:
            return not any(overlap_area(box, t) >= share * max(1, min(area(box), area(t))) for t in taken)

        numbers = [e[1] for e in found if not e[2] and _DIGIT.search(e[0]) and len(_LETTER.findall(e[0])) == len(e[0]) <= 4]

        def in_column(box: tuple) -> bool:
            """Under or over three other numbers: the page numbers of a table of contents."""
            return sum(abs(box[2] - n[2]) < n[3] - n[1] and 0.5 < (box[3] - box[1]) / (n[3] - n[1]) < 2.5
                       for n in numbers) >= 3

        helper = self._line_helper()

        def cut_off(picture: Image.Image, box: tuple) -> tuple[float, str]:
            """A level line running off the left of the page (回デート日): its first letter is cut and each reader takes it
            for another or leaves it out. The rest, read alike by all three; with that letter where two of them see the same."""
            if box[0] > 2 or helper is None or box[2] - box[0] < 1.5 * (box[3] - box[1]):
                return 0.0, ""
            line, (text, probs) = helper.read(picture), self._read_scored(picture)
            said = pool.submit(self._vlm_text, picture).result()
            rest = text[1:]
            if len(rest) < 4 or len(_JP_CHAR.findall(rest)) < 3 or min(probs[1:], default=0) < 0.5 or any(
                    rest not in (read, read[1:]) for read in (said, line)):
                return 0.0, ""
            return 1.0, next((read for read in (said, line) if read != rest and [text, said, line].count(read) >= 2), rest)

        def read(picture: Image.Image, line: bool, number: bool = False) -> tuple[float, str]:
            # of 400 lines the line reader saw no two letters in, none was kept (net_word), and it takes a hundredth of the time
            if line and not number and helper is not None and len(_JP_CHAR.findall(helper.read(picture))) < 2:
                return 0.0, ""
            text, probs = self._read_scored(picture)
            mean = sum(probs) / len(probs) if probs else 0.0
            if _SHOUT.fullmatch(text) and mean >= 0.95 and not line:
                return (mean, text) if pool.submit(self._vlm_text, picture).result() == text else (0.0, "")
            if not line and _QUOTE_READ.fullmatch(text.replace(" ", "")):
                mark = pool.submit(self._vlm_text, picture).result()
                return (1.0, mark) if _QUOTED.fullmatch(mark) else (0.0, "")
            wanted = (number and text.isascii() and text.isdigit() and mean >= 0.75) or net_word(text, mean, line)
            if not wanted or not same_reading(text, pool.submit(self._vlm_text, picture).result()):
                return 0.0, ""
            return mean, text

        seen, quads = sight or self._net_sight(image)
        self._moji_seen, self._page_lines = seen, quads
        self._join_split(image, [*seen, *self._seen_first], pool, found)
        self._join_pieces(image, seen, pool, found)
        sure = {tuple(int(v) for v in b[:4]) for b in seen if b[4] >= OUTVOTE_FLOOR}
        blocks = [tuple(int(v) for v in b[:4]) for b in seen]
        blocks = sorted((b for b in blocks if area(b) > 0 and is_new(b, 0.5)), key=area, reverse=True)
        for box in blocks:                                      # the largest first: its parts are then taken
            if not is_new(box, 0.5):
                continue
            wide = box[2] - box[0] >= WIDE_EFFECT * (box[3] - box[1])
            others = taken + [b for b in blocks if b != box]
            _, text = read(image.crop(box if wide else contact_padded(box, others, *image.size, 0.35)), False)
            if not text and box in sure:
                picture = self._close_crop(image, box)
                text = pool.submit(self._vlm_text, picture).result()
                if len(_JP_CHAR.findall(text)) < 2 or not same_reading(text, self._third_reading(image, box)):
                    text = ""
            if text:
                found.append((text, box, True))
                taken.append(box)
        self._read_leaning(image, quads, found)
        slants = {(int(min(p[0] for p in pts)), int(min(p[1] for p in pts)), int(max(p[0] for p in pts)), int(max(p[1] for p in pts))):
                  np.array(pts, dtype=np.float32) for pts, _, _ in quads}

        def beside(box: tuple) -> bool:
            """Only the upright boxes of two slanting lines, one under the other, meet: the lines themselves do not.
            A block nothing was listed for (its lines were, one by one) is in nobody's way."""
            met = [e[1] for e in found if overlap_area(box, e[1]) >= 0.3 * max(1, min(area(box), area(e[1])))]
            own = cv2.contourArea(slants[box])
            lines = [next((s for s in slants if s != box and overlap_area(s, t) >= 0.9 * max(area(s), area(t))), None) for t in met]
            return own < 0.7 * area(box) and None not in lines and all(
                cv2.intersectConvexConvex(slants[box], slants[s])[0] < 0.15 * own for s in lines)

        if helper is None:                                      # else it is asked first, and most lines end there
            wanted = []
            for box, pts in slants.items():
                if min(box[2] - box[0], box[3] - box[1]) >= 14:
                    quad = upright_quad(pts.tolist())
                    if is_new(box, 0.3):
                        wanted.append(self._deskew_quad(image, pts))
                    elif self._cut_off_there(quad, box, found) is not None:
                        wanted.append(self._perspective_crop(image, quad)[0] if quad else self._deskew_quad(image, pts))
            self._read_ahead(wanted)
        for pts, _, _ in quads:
            box = (int(min(p[0] for p in pts)), int(min(p[1] for p in pts)),
                   int(max(p[0] for p in pts)), int(max(p[1] for p in pts)))
            if min(box[2] - box[0], box[3] - box[1]) < 14:
                continue
            quad = upright_quad(pts)
            if not is_new(box, 0.3) and not beside(box):
                over = [e for e in found if overlap_area(box, e[1]) >= 0.3 * max(1, min(area(box), area(e[1])))]
                if over and all(e[2] for e in over) and not any(overlap_area(box, b) for b in ordered_boxes):
                    # a line of its own under large lettering whose box took it in (えび over チャーハンの素)
                    picture = self._deskew_quad(image, pts)
                    own = helper is None or all(alone(helper.read(picture), e[0]) for e in over)      # else: that lettering itself
                    mean, text = read(picture, True) if own else (0.0, "")
                    furigana = not re.search(r"[^ぁ-ゖー]", text) and any(ruby.KANJI.search(e[0]) for e in over)
                    if mean >= WEAK_EFFECT_SURE and not furigana and all(alone(text, e[0]) for e in over):
                        found.append((text, box, True))
                        taken.append(box)
                        continue
                self._complete_line(image, pts, quad, box, found, read)
                continue
            best = (*read(self._deskew_quad(image, pts), True, in_column(box)), None)
            if not best[1] and (column := leaning_column(pts)):
                best = (*read(self._line_crop(image, column), True), None)
            if quad:
                best = max(best, (*read(self._perspective_crop(image, quad)[0], True), quad), key=lambda r: r[0])
            if not best[1]:
                best = (*cut_off(self._deskew_quad(image, pts), box), None)
                if best[1] and beside(box):                     # its corners from the top left on, as the other rows have them
                    first = min(range(4), key=lambda k: sum(pts[k]))
                    best = (*best[:2], [tuple(pts[(first + k) % 4]) for k in range(4)])
            if best[1]:
                found.append((best[1], box, True))
                taken.append(box)
                if best[2]:
                    self._row_quads[box] = best[2]
        self._print_on_objects(image, seen, pool, found)
        self._lone_kanji(image, found)
        weak = [(b[4], tuple(int(v) for v in b[:4])) for b in self._seen_first if b[5] != TEXT_CLASS and b[4] >= WEAK_EFFECT_FLOOR]
        # one dropped for being a lone letter the detector doubted (ス, お) may come back, read this surely
        taken = [tuple(b[:4]) for b in [*ordered_boxes, *(entry[1] for entry in found)]]
        for _, box in sorted(weak, reverse=True):
            if area(box) > 0 and is_new(box, 0.6):                  # up to 0.6 for a whole line over a balloon
                mean, text = read(self._close_crop(image, box), False) if is_new(box, 0.5) else (0.0, "")
                if not text:                                         # the reader miscounts a laugh: わっはっはっは
                    mine = self._read_text(self._close_crop(image, box))
                    once = _REPEATED.sub(r"\1", "".join(_LETTER.findall(mine)))
                    if len(once) >= 3 and _REPEATED.search(mine):
                        theirs = pool.submit(self._vlm_text, self._close_crop(image, box)).result()
                        if once == _REPEATED.sub(r"\1", "".join(_LETTER.findall(theirs))):
                            mean, text = 1.0, theirs
                part = any(overlap_area(box, e[1]) and _MARKS.sub("", text) in _MARKS.sub("", e[0]) for e in found)
                if mean >= WEAK_EFFECT_SURE and not part:            # the end of a leaning line already read (よ!)
                    self._cut_under(image, box, pool, found)
                    found.append((text, box, True))
                    taken.append(box)
        ends = [e[1] for e in found if e[2] and re.fullmatch("[ッっ]+[!?.]*", e[0])]
        for b in moji.detect(image, HALF_EFFECT_FLOOR) if moji and ends else []:
            box = tuple(int(v) for v in b[:4])
            reach = max(box[2] - box[0], box[3] - box[1])
            if area(box) > 0 and is_new(box, 0.5) and any(
                    max(e[0] - box[2], box[0] - e[2], e[1] - box[3], box[1] - e[3]) <= reach for e in ends):
                mean, text = read(self._close_crop(image, box), False)
                if mean >= WEAK_EFFECT_SURE:
                    found.append((text, box, True))
                    taken.append(box)

    def _near(self, image: Image.Image, box: tuple, pad: int) -> Image.Image:
        x1, y1, x2, y2 = (int(v) for v in box[:4])
        return image.crop((max(0, x1 - pad), max(0, y1 - pad), min(image.width, x2 + pad), min(image.height, y2 + pad)))

    def _seen_by_vlm(self, image: Image.Image, box: tuple, pool: ThreadPoolExecutor, pad: int = 10) -> str:
        return pool.submit(self._vlm_text, self._near(image, box, pad)).result()

    def _longer_row(self, image: Image.Image, entry: Any, found: list, pool: ThreadPoolExecutor) -> Any:
        """A row of one sound (ゴゴゴ) whose last letter, half hidden behind a head, lies outside its box: as the manga VLM
        and the line reader alike read the longer box that Moji has there."""
        row = re.fullmatch(r"([ァ-ヺぁ-ゖ]{1,2})\1+", entry[0])
        helper = self._line_helper()
        for *box, _, kind in (c[:6] for c in self._moji_seen if row and helper is not None and c[4] >= 0.4):
            box = (max(0, int(box[0])), max(0, int(box[1])), int(box[2]), int(box[3]))
            if (kind != "sfx" or overlap_area(box, entry[1]) < 0.9 * area(entry[1]) or not 1.1 < area(box) / area(entry[1]) <= 1.7
                    or any(o is not entry and overlap_area(box, o[1]) >= 0.3 * min(area(box), area(o[1])) for o in found)):
                continue
            said, line = self._seen_by_vlm(image, box, pool, 4), helper.read(self._near(image, box, 3))
            if said == line and re.fullmatch(f"({row[1]})+", said) and len(said) == len(entry[0]) + len(row[1]):
                return (said, box, True)
        return entry

    def _far_letter(self, image: Image.Image, entry: Any, found: list, pool: ThreadPoolExecutor) -> Any:
        """An effect running across the picture whose first letter (ジ of ジャラ) stands so far from the rest that it was
        boxed alone and dropped: as the manga VLM reads the two together, alike at three sizes."""
        text, box = entry[0], entry[1]
        if re.match("[っッ]", text) and not no_sound(text):
            return self._letter_across(image, entry, found, pool)
        if not re.fullmatch("[ァ-ヺ]{2,3}", text):
            return entry
        for c in self._seen_first:
            first = tuple(int(v) for v in c[:4])
            both = (min(first[0], box[0]), min(first[1], box[1]), max(first[2], box[2]), max(first[3], box[3]))
            if (c[5] == TEXT_CLASS or c[4] < 0.4 or first[3] > box[1] or first[2] <= box[0] or first[0] >= box[2]
                    or not 0.3 <= area(first) / area(box) <= 1.5 or self._kind_there(first, ("sfx",), ()) < 0.5
                    or any(overlap_area(first, o[1]) > 0 or o is not entry and o[1] != box
                           and overlap_area(both, o[1]) >= 0.3 * area(o[1]) for o in found)):
                continue
            looks = {self._seen_by_vlm(image, both, pool, pad) for pad in (0, 4, 12)}
            said = looks.pop()
            if not looks and re.fullmatch("[ァ-ヺ]+", said) and len(said) == len(text) + 1 and said[-1] == text[-1]:
                return (said, both, True)
        return entry

    def _letter_across(self, image: Image.Image, entry: Any, found: list, pool: ThreadPoolExecutor) -> Any:
        """An effect that begins with a small tsu (ッス!) has lost its first letter, drawn across the panel (ゴ of ゴッ!): Moji
        sees that one alone, and the manga VLM reads the two together alike at three sizes."""
        box = entry[1]
        for c in self._moji_seen:
            first = tuple(int(v) for v in c[:4])
            both = (min(first[0], box[0]), min(first[1], box[1]), max(first[2], box[2]), max(first[3], box[3]))
            if (c[5] != "sfx" or c[4] < 0.4 or overlap_area(first, box) > 0 or not 0.3 <= area(first) / area(box) <= 3
                    or any(e is not entry and overlap_area(first, e[1]) >= 0.5 * area(first) for e in found)):
                continue
            looks = [self._seen_by_vlm(image, both, pool, round(by * min(both[2] - both[0], both[3] - both[1]))) for by in (0, 0.08, 0.16)]
            if all(re.fullmatch("[ァ-ヺ][っッ][!！]*", t) and t[:2] == looks[0][:2] for t in looks) and looks[0][0] != "ッ":
                return (max(looks, key=len), both, True)
        return entry

    def _one_letter(self, image: Image.Image, box: tuple, pool: ThreadPoolExecutor) -> str:
        """The kana of a faint one-letter effect (ぱ, る...) when the manga VLM reads it so at two sizes and the reader at
        all three, or at one with the line reader beside it; "" otherwise."""
        said = self._seen_by_vlm(image, box, pool, 2)
        letter = "".join(_LETTER.findall(said))
        if not re.fullmatch("[ぁ-ゖァ-ヺ]", letter) or letter in "っッ" or "".join(_LETTER.findall(self._seen_by_vlm(image, box, pool))) != letter:
            return ""
        looks = sum("".join(_LETTER.findall(self._read_scored(self._near(image, box, pad))[0])) == letter for pad in (0, 4, 10))
        helper = self._line_helper()
        return said if looks == 3 or looks and helper is not None and "".join(_LETTER.findall(helper.read(self._near(image, box, 3)))) == letter else ""

    def _word_beside_speech(self, image: Image.Image, box: tuple, pool: ThreadPoolExecutor, found: list) -> bool:
        """An effect half under the box of slanting speech (ドタ) that all three readers read alike, a word that speech
        does not hold."""
        if self._line_helper() is None:
            return False
        said = "".join(_LETTER.findall(self._read_scored(self._near(image, box, 4))[0]))
        return (re.fullmatch("[ぁ-ゖァ-ヺ]{2,}", said) is not None
                and not any(said in ruby.MARKED.sub(r"\1", e[0]) for e in found if overlap_area(e[1], box))
                and all("".join(_LETTER.findall(t)) == said for t in (self._seen_by_vlm(image, box, pool), self._third_reading(image, box))))

    def _without_nested(self, image: Image.Image, box: tuple, text: str, effects: list, raw: list,
                        pool: ThreadPoolExecutor) -> tuple[str, tuple]:
        """The text and box of an effect whose box holds a smaller one of the same word (イラ, イラ), without that one."""
        within = [e for e in effects if e != box and area(e) < 0.5 * area(box) and overlap_area(e, box) >= 0.8 * area(e)]
        plain = "".join(_LETTER.findall(text)).translate(str.maketrans("ァィゥェォぁぃぅぇぉ", "アイウエオあいうえお"))
        half = plain[:len(plain) // 2]
        if not within or len(half) < 2 or half * 2 != plain:
            return text, box
        rest = image.copy()
        for e in within:
            rest.paste((255, 255, 255), tuple(int(v) for v in e[:4]))
        own = next((tuple(int(v) for v in r[:4]) for r in raw if overlap_area(r, box) >= 0.8 * area(r) and 0.3 * area(box) <= area(r) < 0.9 * area(box)
                    and not any(overlap_area(r, e) for e in within)), box)          # another detector's box of the first alone
        reads = (self._read_scored(self._near(rest, own, 0))[0], self._seen_by_vlm(rest, own, pool, 0))
        return (half, own) if all("".join(_LETTER.findall(t)) == half for t in reads) else (text, box)

    def _unsure_effect(self, image: Image.Image, text: str, box: tuple, pool: ThreadPoolExecutor) -> str:
        """The text of an effect in kana its reader is never sure of. The manga VLM's, when two looks agree and one look of
        the reader has the same letters, long vowels aside (ぬぅううう for あううう); or, for lettering drawn in jagged
        strokes that nobody reads twice alike, what it sees once blurring has joined them (ギュ for ドドド)."""
        def bare(seen: str) -> str:
            large = "".join(_LETTER.findall(re.sub("[っッ]+$", "", seen))).translate(str.maketrans("ァィゥェォぁぃぅぇぉ", "アイウエオあいうえお"))
            return re.sub(r"(.)\1+", r"\1", large)

        if not re.fullmatch("[ぁ-ゖァ-ヺ]{2,}", text):
            return text
        looks = []
        for pad in (0, 4, 10):
            seen, probs = self._read_scored(self._near(image, box, pad))
            if min(probs, default=0.0) >= 0.5:
                return text
            looks.append(seen)
        first, second = (self._seen_by_vlm(image, box, pool, pad) for pad in (0, 4))
        if first == second and re.fullmatch("[ぁ-ゖァ-ヺ]{2,}", first):
            return first if first[0] != text[0] and len(bare(first)) > 1 and bare(first) in map(bare, looks) else text
        if set(map(len, looks)) != {1}:
            return text
        short = min(box[2] - box[0], box[3] - box[1])
        blurred = [pool.submit(self._vlm_text, self._near(image, box, pad).filter(ImageFilter.GaussianBlur(short * by))).result()
                   for by, pads in ((0.035, (0, 4, 12)), (0.05, (4, 12))) for pad in pads]
        return blurred[0] if len(set(blurred)) == 1 and re.fullmatch("[ァ-ヺぁ-ゖ]{2,}", blurred[0]) else text

    def _effect_closer(self, image: Image.Image, text: str, box: tuple, sfx: bool, pool: ThreadPoolExecutor) -> str:
        """The text of a sound effect in kana as the manga VLM reads it at two sizes alike (ガタガタン for ガタン), where the
        reader too sees that at one of three. Of 308 effects this put 4 right and spoiled none."""
        def kana(seen: str) -> str:
            return re.sub("[\u3099-\u309c]", "", "".join(_LETTER.findall(unicodedata.normalize("NFKC", seen))))
        if area(box) > 0.25 * image.width * image.height:       # パン over the whole page: a few pixels of room cut into it
            room = round(0.06 * min(box[2] - box[0], box[3] - box[1]))
            box = (max(0, box[0] - room), max(0, box[1] - room), min(image.width, box[2] + room), min(image.height, box[3] + room))
        said = kana(self._seen_by_vlm(image, box, pool, 2)) if re.fullmatch("[ぁ-ゖァ-ヺ]{2,}", kana(text)) else ""
        if said == kana(text) and re.search("[\u3099\u309b]", text):          # ギイ゙!: a full stop taken for a voicing mark
            looks = [self._read_scored(self._near(image, box, pad))[0] for pad in (0, 4, 10)]
            clean = [t for t in looks if kana(t) == said and not re.search("[\u3099\u309b]", t)]
            return clean[0] if len(clean) >= 2 else text
        if said != kana(text) and (sure := self._unsure_effect(image, text, box, pool)) != text:
            return sure
        if (said == kana(text) or not re.fullmatch("[ぁ-ゖァ-ヺ]{2,}", said)
                or re.search("[っッ]", text) and re.search("[ぁぃぅぇぉァィゥェォ]", said)):       # ハっー is no ハァー
            return text
        again, mine = self._seen_by_vlm(image, box, pool), kana(text)
        if kana(again) == said and mine[1:] == said and mine[0] != said[0]:     # a panel's edge before it: ニ|ケホ
            return again.replace("…", "...")
        looks, probs = zip(*(self._read_scored(self._near(image, box, pad)) for pad in (0, 4, 10)), strict=True)
        if (kana(again) == said and max(sum(p) / len(p) if p else 0.0 for p in probs) < 0.4
                and kana(self._seen_by_vlm(image, box, pool, 0)) == said):      # cut lettering the reader is never sure of: バタ
            return again.replace("…", "...")
        seen = {kana(t) for t in looks}
        if (len(seen) == 1 and len(full := seen.pop()) == len(mine) + 1 and re.sub("[っッ]$", "", said) == re.sub("[っッ]$", "", full)
                and any(full[:i] + full[i + 1:] == mine for i in range(1, len(full) - 1))):         # ヒン for ヒャン
            return looks[0]
        more = said.removesuffix(kana(text))                                  # ガタ said once too few
        twice = said != more and len(more) >= 2 and kana(text).startswith(more)
        if kana(again) != said or not twice and not any(kana(t) == said for t in looks):
            return text
        if said == mine.replace("ソ", "ン") and any(kana(look) == mine for look in self._line_looks(image, box)):
            return text                                     # コソ: two of the readers take a slanted ソ for ン
        return again.replace("…", "...")

    def _print_on_objects(self, image: Image.Image, seen: list, pool: ThreadPoolExecutor, found: list) -> None:
        """Print on a thing in the picture (the title of a magazine), in which no detector saw lettering: lines are looked
        for in it at twice the size, and it is read whole. Kept when the lines two readers read alike make up that text."""
        helper, lines = self._line_helper(), self._ppocr_detector()
        if helper is None or lines is None or not self.furigana:
            return
        for thing in seen:
            box = tuple(int(v) for v in thing[:4])
            if thing[5] != "object" or max(box[2] - box[0], box[3] - box[1]) > 600 or any(
                    overlap_area(box, e[1]) >= 0.2 * min(area(box), area(e[1])) for e in found):
                continue
            crop = image.crop((max(0, box[0] - 22), max(0, box[1] - 27), min(image.width, box[2] + 22), min(image.height, box[3] + 15)))
            large = crop.resize((2 * crop.width, 2 * crop.height), Image.Resampling.LANCZOS)
            agreed_lines, corners = [], []
            for pts, _, _ in lines.detect_quads(large):
                line = self._deskew_quad(large, pts)
                text = "".join(_LETTER.findall(helper.read(line)))
                other = "".join(_LETTER.findall(pool.submit(self._vlm_text, line).result())) if len(text) >= 2 else ""
                if other == text != "" or len(text) >= 4 and text in other:        # a letter cut off at one end
                    agreed_lines.append(other)
                    corners += [(x / 2, y / 2) for x, y in pts]
            if sum(len(t) >= 4 for t in agreed_lines) < 2:
                continue
            whole = pool.submit(self._vlm_text, crop).result()
            letters = "".join(_LETTER.findall(whole))
            if all(t in letters for t in agreed_lines) and sum(map(len, agreed_lines)) >= 0.8 * len(letters):
                left, top = max(0, box[0] - 22), max(0, box[1] - 27)
                xs, ys = [x + left for x, _ in corners], [y + top for _, y in corners]
                found.append((whole, (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))), True))

    def _lone_kanji(self, image: Image.Image, found: list) -> None:
        """One kanji left of a sentence the drawing covers (殺), which the first detector saw only faintly: kept when the
        reader is sure of it and the line reader sees the same."""
        helper = self._line_helper()
        for *box, _, kind in (c[:6] for c in self._seen_first):
            x1, y1, x2, y2 = (int(v) for v in box)
            if (helper is None or kind != TEXT_CLASS or not 0.5 < (x2 - x1) / max(1, y2 - y1) < 2
                    or any(overlap_area((x1, y1, x2, y2), e[1]) >= 0.3 * min(area((x1, y1, x2, y2)), area(e[1])) for e in found)):
                continue
            picture = image.crop((x1 - 3, y1 - 3, x2 + 3, y2 + 3))
            seen = helper.read(picture)
            if not re.fullmatch("[一-鿿]", seen):
                continue
            text, probs = self._read_scored(picture)
            if text == seen and min(probs, default=0) >= 0.9:
                found.append((text, (x1, y1, x2, y2), True))

    def _cut_under(self, image: Image.Image, line: tuple, pool: ThreadPoolExecutor, found: list) -> None:
        """An effect that took in letters of the line written over its top (わっはっは! over a balloon with !?) is read
        again without them; it is cut only where both readers see just the end of what was read."""
        for i, (text, box, sfx) in enumerate(found):
            if not sfx or not line[1] < box[1] < line[3] < box[3] or box[0] < line[0] or box[2] > line[2]:
                continue
            rest = (box[0], line[3], box[2], box[3])
            picture = self._close_crop(image, rest)
            mine = self._read_text(picture)
            if mine and mine != text and text.endswith(mine) and mine == pool.submit(self._vlm_text, picture).result():
                ink = np.asarray(image.convert("L").crop(box)) < 128           # letters the cut ran through stay whole
                _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
                cut = rest[1] - box[1]
                tops = [y - 1 for x, y, w, h, _ in stats[1:] if 0 < y < cut < y + h and x > 0 and x + w < ink.shape[1]]
                found[i] = (mine, (box[0], box[1] + min([cut, *tops]), box[2], box[3]), True)

    @staticmethod
    def _close_crop(image: Image.Image, box: tuple) -> Image.Image:
        return image.crop((max(0, box[0] - 5), max(0, box[1] - 5), min(image.width, box[2] + 5), min(image.height, box[3] + 5)))

    def _join_split(self, image: Image.Image, seen: list[tuple], pool: ThreadPoolExecutor, found: list) -> None:
        """A shout whose last word is drawn larger comes as speech and an effect (潰すぞ, コラ). They are one when a
        detector sees one block there and both readers read just the two of them in it."""
        def letters(text: str) -> str:
            return "".join(c for c in ruby.MARKED.sub(r"\1", text) if c.isalnum() or c == "ー")

        for speech in [e for e in found if not e[2]]:
            for effect in [e for e in found if e[2]]:
                a, b = speech[1], effect[1]
                both = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                if not any(s[4] >= JOIN_FLOOR and area(s) <= 1.5 * area(both)
                           and all(overlap_area(s, part) >= 0.8 * area(part) for part in (a, b)) for s in seen):
                    continue
                picture = self._close_crop(image, both)
                whole = letters(self._read_text(picture))
                first, second = letters(speech[0]), letters(effect[0])
                if whole not in (first + second, second + first) or whole != letters(pool.submit(self._vlm_text, picture).result()):
                    continue
                text = speech[0] + effect[0] if whole == first + second else effect[0] + speech[0]
                joined = [text, both, False]
                found[next(i for i, e in enumerate(found) if e is speech)] = joined
                found[:] = [e for e in found if e is not effect]
                speech = joined

    def _join_pieces(self, image: Image.Image, seen: list[tuple], pool: ThreadPoolExecutor, found: list) -> None:
        """Hand lettering in two or three lines (ゴメン, ちょっと…) comes as so many effects. They are one where Moji is sure
        of one block over them and it is read as just those pieces, or alike by both readers. Words only: ニヤ ニヤ may be one effect or two."""
        for whole in sorted((s for s in seen if s[4] >= WORDS_FLOOR), key=lambda s: -s[4]):
            parts = [e for e in found if e[2] and overlap_area(whole, e[1]) >= 0.8 * area(e[1])]
            sizes = sorted(len(_LETTER.findall(e[0])) for e in parts)
            if (len(sizes) < 2 or sizes[-2] < 3 or len({e[0] for e in parts}) < len(parts)
                    or any(not e[2] and overlap_area(whole, e[1]) > 0.1 * min(area(whole), area(e[1])) for e in found)):
                continue
            both = tuple(f(e[1][k] for e in parts) for f, k in ((min, 0), (min, 1), (max, 2), (max, 3)))
            picture = self._close_crop(image, both)
            text = self._read_text(picture)
            if (area(whole) <= 1.6 * area(both) and len(_LETTER.findall(text)) >= 0.8 * sum(sizes)
                    and (any(same_reading(text, "".join(order)) for order in permutations(e[0] for e in parts[:4]))
                         or same_reading(text, pool.submit(self._vlm_text, picture).result()))):
                found[:] = [e for e in found if not any(e is p for p in parts)] + [(text, both, True)]

    def _line_crop(self, image: Image.Image, corners: list[tuple[float, float]]) -> Image.Image:
        """One line set straight, with a little of the paper round it."""
        cx, cy = (sum(p[i] for p in corners) / 4 for i in (0, 1))
        return self._perspective_crop(image, [(x + (3 if x > cx else -3), y + (3 if y > cy else -3)) for x, y in corners])[0]

    def _read_leaning(self, image: Image.Image, quads: list[tuple], found: list) -> None:
        """A block of columns that lean (a headline on a held magazine) is read poorly as one picture, and its box may
        leave out where the longest column begins. It is read again column by column, each set straight."""
        columns = [(c, tuple(f(p[k] for p in c) for f in (min, max) for k in (0, 1)))
                   for c in (leaning_column(pts) for pts, _, _ in quads) if c]
        for i, (text, box, sfx) in enumerate(found):
            if sfx or "《" in text or box in self._row_quads:
                continue
            own = [c for c in columns if overlap_area(c[1], box) >= 0.4 * area(c[1])]
            if len(own) < 2:
                continue
            tl, _, _, bl = max((c[0] for c in own), key=lambda c: c[3][1] - c[0][1])
            lean = (bl[0] - tl[0]) / (bl[1] - tl[1])                # columns are ranked where they would cross one level
            own.sort(key=lambda c: -sum(x - lean * y for x, y in c[0]))
            lines = [self._read_scored(self._line_crop(image, corners)) for corners, _ in own]
            whole = "".join(line for line, _ in lines)
            if (all(line and probs and sum(probs) / len(probs) >= LEANING_SURE for line, probs in lines)
                    and len(_LETTER.findall(whole)) >= len(_LETTER.findall(text))
                    and difflib.SequenceMatcher(None, text, whole, autojunk=False).ratio() >= 0.5):
                joined = [box, *(b for _, b in own)]
                found[i] = (whole, (int(min(b[0] for b in joined)), int(min(b[1] for b in joined)),
                                    int(max(b[2] for b in joined)), int(max(b[3] for b in joined))), False)

    def _drop_label_letters(self, image: Image.Image, read_from: dict[int, tuple], pool: ThreadPoolExecutor,
                            found: list) -> None:
        """A label found after the speech beside it was read may have lent it a letter (そのために横日本を beside
        横須賀基地). That speech is read again with the label blanked out, and only the label's own letters may go."""
        labels = [(at, ruby.MARKED.sub(r"\1", entry[0]), entry[1]) for at, entry in enumerate(found)]
        for index, (box, crop_box) in read_from.items():
            old, shown_box, sfx = found[index]
            plain = ruby.MARKED.sub(r"\1", old)
            for at, label, there in labels:
                if (at == index or not overlap_area(box, there) or area(there) > INTRUDING_SPEECH_AREA * area(box)
                        or not set(_MARKS.sub("", label)) & set(plain)):
                    continue
                shown = image.copy()
                shown.paste((255, 255, 255), tuple(int(v) for v in there))
                gray = np.asarray(shown.convert("L"), dtype=np.uint8)
                text = self._read_speech(shown.crop(crop_box), gray, box)
                steps = difflib.SequenceMatcher(None, plain, text, autojunk=False).get_opcodes()
                gone = "".join(plain[a:b] for kind, a, b, _, _ in steps if kind == "delete")
                if gone and set(gone) <= set(label) and all(kind in ("equal", "delete") for kind, *_ in steps):
                    found[index] = [pool.submit(self._furigana, shown, gray, box, text).result(), shown_box, sfx]
                    break

    def _cut_off_there(self, quad: list | None, box: tuple, found: list) -> int | None:
        """Which entry a line found at box may show whole: the only one there, no longer than the line."""
        inside = [i for i, entry in enumerate(found) if overlap_area(box, entry[1]) >= 0.2 * area(entry[1])]
        if len(inside) != 1:
            return None
        text, old, _ = found[inside[0]]
        tall = box[3] - box[1] >= box[2] - box[0]
        length, had = (box[3] - box[1], old[3] - old[1]) if tall else (box[2] - box[0], old[2] - old[0])
        if "《" in text or old in self._row_quads or overlap_area(box, old) < 0.7 * area(old) or quad is None and length < 1.08 * had:
            return None
        return inside[0]

    def _complete_line(self, image: Image.Image, pts: list[list[float]], quad: list | None, box: tuple, found: list,
                       read: Callable[[Image.Image, bool], tuple[float, str]]) -> None:
        """A line already read, seen whole by the line finder: add a letter the block had cut off, and outline a
        sign in perspective as it is drawn."""
        at = self._cut_off_there(quad, box, found)
        if at is None:
            return
        text, old, sfx = found[at]
        picture, helper = self._perspective_crop(image, quad)[0] if quad else self._deskew_quad(image, pts), self._line_helper()
        if helper is not None and same_reading(helper.read(picture), text):         # nothing was cut off
            if quad is None or not net_word(text, 1.0, True):
                return
            whole = text
        else:
            whole = read(picture, True)[1]
        if same_reading(whole, text):
            if quad is None:
                return                                          # nothing was cut off: the box stays as it was
            whole = text
        elif not (len(whole) > len(text) >= 2 and (whole.startswith(text) or whole.endswith(text))):
            return
        joined = (min(box[0], old[0]), min(box[1], old[1]), max(box[2], old[2]), max(box[3], old[3]))
        found[at] = (whole, joined, sfx)
        if quad:
            self._row_quads[joined] = quad

    def _join_spread(self, image: Image.Image, found: list[tuple]) -> list[tuple]:
        """A heading set with wide gaps (特　別　読　切, 第　22　話) comes as a box for each letter or number. A row
        of three or more is one line when reading it whole gives just those letters."""
        lone = [e for e in found if not e[2] and "《" not in e[0]
                and (len(_LETTER.findall(e[0])) <= 1 or _DIGIT.sub("", e[0]) == "")]
        for first in lone:
            tall = first[1][3] - first[1][1]
            row = sorted((e for e in lone if abs(e[1][1] + e[1][3] - first[1][1] - first[1][3]) < 0.4 * tall
                          and 0.6 * tall < e[1][3] - e[1][1] < 1.6 * tall), key=lambda e: e[1][0])
            if (len(row) < 3 or sum(len(_LETTER.findall(e[0])) for e in row) < 3
                    or any(b[1][0] - a[1][2] > SPREAD_GAP * tall for a, b in zip(row, row[1:]))):
                continue
            both = (min(e[1][0] for e in row), min(e[1][1] for e in row),
                    max(e[1][2] for e in row), max(e[1][3] for e in row))
            line = self._read_text(image.crop(both))
            if _LETTER.findall(line) == _LETTER.findall("".join(e[0] for e in row)):
                at = min(found.index(e) for e in row)
                rest = [e for e in found if e not in row]
                return rest[:at] + [(line, both, False)] + rest[at:]
        return found

    def _join_rows(self, image: Image.Image, found: list[tuple]) -> list[tuple]:
        """A line of a list (the rows of a table of contents, which start under each other) sometimes comes in two boxes,
        cut at a space in it. Brackets lost at the cut (狐」) are taken from the whole line. Tilted lines came whole."""
        quads = getattr(self, "_row_quads", {})
        tilted = [box for box, q in quads.items() if abs(q[1][1] - q[0][1]) > 0.05 * abs(q[1][0] - q[0][0])]
        flat = [e for e in found if not e[2] and e[1] not in tilted and e[1][2] - e[1][0] >= 1.5 * (e[1][3] - e[1][1])]
        for first in flat:
            x1, y1, x2, y2 = first[1]
            tall = y2 - y1
            rows = [e for e in flat if abs(e[1][0] - x1) < 0.5 * tall and 0.6 * tall < e[1][3] - e[1][1] < 1.6 * tall]
            if len(rows) < 4 or first not in found:
                continue
            # another column of four lines or more may stand further off (第1話 ♥ 「距離感」)
            rest = next((e for e in found if not e[2] and e not in rows and e[1] not in tilted
                         and 0 <= e[1][0] - x2 <= (3 if sum(abs(o[1][0] - e[1][0]) < 0.5 * tall for o in flat) >= 4 else 1.2) * tall
                         and 0.6 * tall < e[1][3] - e[1][1] < 1.8 * tall
                         and min(y2, e[1][3]) - max(y1, e[1][1]) >= 0.7 * min(tall, e[1][3] - e[1][1])), None)
            if rest:
                there = rest[1]
                box, text = (x1, min(y1, there[1]), there[2], max(y2, there[3])), first[0] + rest[0]
                picture, helper = self._close_crop(image, box), self._line_helper()
                again = text if helper is not None and helper.read(picture).count("「") <= text.count("「") else self._read_text(picture)
                if again.count("「") > text.count("「") and balanced(again) and same_reading(again, text):
                    text = re.sub(r"(?<=」)(?=\d+$)", " ", again)
                whole = (text, box, False)
                found = [whole if e is first else e for e in found if e is not rest]
        return found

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
        read = self._with_less_memory(lambda: self._read_blocks(image))
        gray, shown = np.asarray(image.convert("L"), dtype=np.uint8), [box for _, box, _ in read]
        for i, (_, box, sfx) in enumerate(read):
            if not sfx and box not in getattr(self, "_row_quads", {}):
                shown[i] = whole_letters(gray, box, shown[:i] + shown[i + 1:])
        items = [{"id": number, "text": text, "box_2d": to_box_2d(box, *image.size), "sfx": sfx}
                 for number, ((text, _, sfx), box) in enumerate(zip(read, shown), 1)]
        for item, (_, box, _) in zip(items, read):
            if quad := getattr(self, "_row_quads", {}).get(box):
                item["quad"] = [[max(0, min(1000, round(x / image.width * 1000))),     # a tilted row at the edge
                                 max(0, min(1000, round(y / image.height * 1000)))] for x, y in quad]
        return items

    def read_region(self, path: Path, region: tuple[int, int, int, int], angle: float = 0.0,
                    quad: tuple[tuple[float, float], ...] | list[tuple[float, float]] | None = None) -> list[dict]:
        """Every block inside a hand-drawn region, each with its own box in page coordinates. When the
        detector finds nothing there, the whole region is read as one block. angle (degrees clockwise) rotates
        slanted text upright, or quad (4 [x, y] corners on page) perspective-warps 3D text upright before OCR."""
        return self._thread.run(lambda: self._with_less_memory(lambda: self._read_region_now(path, region, angle, quad)))

    def _by_turning(self, crop: Image.Image, text: str) -> str:
        """A short level line in a slanted hand-drawn frame, read again a few degrees each way when the reader is
        unsure of it: a frame never leans quite as the lettering does, and a letter is lost sooner than made up, so
        the longest text seen twice is kept."""
        if (not self.furigana or self._reader is None or crop.width < 2 * crop.height or ruby.MARKED.search(text)
                or not 2 <= len(_LETTER.findall(text)) <= 8):
            return text
        probs = self._read_scored(crop)[1]
        if not probs or sum(probs) / len(probs) >= SURE_LEANING:
            return text
        looks = [crop, *(crop.convert("RGB").rotate(turn, Image.Resampling.BICUBIC, expand=True, fillcolor="white")
                         for turn in (-12, -8, -4, 4))]
        seen = [self._vlm_text(look) for look in looks]
        twice = [s for s in seen if seen.count(s) >= 2 and len(_LETTER.findall(s)) >= 2 and not looped(s)]
        return max(twice, key=lambda s: (len(s), seen.count(s)), default=text)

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

    @staticmethod
    def _dot_spacing(crop: Image.Image) -> float:
        """Pixels from one printed dot to the next when the crop's ground is dotted, else 0."""
        gray = np.asarray(crop.convert("L"), dtype=np.float32)
        top, left = max(0, gray.shape[0] - 800) // 2, max(0, gray.shape[1] - 800) // 2
        gray = gray[top:top + 800, left:left + 800]
        gray = gray - cv2.GaussianBlur(gray, (0, 0), 12)
        size = (2 * gray.shape[0] + 50, 2 * gray.shape[1] + 50)
        match = np.fft.irfft2(np.abs(np.fft.rfft2(gray, s=size)) ** 2, s=size)     # with itself, moved by (y, x)
        if match[0, 0] <= 0:
            return 0.0
        match = match / match[0, 0]
        strong = [(math.hypot(x, y), float(match[y, x])) for y in range(25) for x in range(-24, 25)
                  if 4 <= math.hypot(x, y) <= 24 and match[y, x] >= DOTTED
                  and match[y // 2, int(x / 2)] < 0.5 * match[y, x]]       # solid black also matches itself, but all the way
        best = max((same for _, same in strong), default=0.0)
        return min((far for far, same in strong if same >= 0.9 * best), default=0.0)

    def _look_again(self, crop: Image.Image) -> tuple[str, int] | None:
        """(text, quarter turns to the left that set it upright) for a frame whose reading is doubtful, when it
        reads far better lying on a side, upside down, or with a ground of printed dots blurred to grey."""
        def sureness(image: Image.Image) -> tuple[str, float]:
            text, probs = self._read_scored(image)
            return text, float(np.mean(probs)) if probs else -1.0

        first = sureness(crop)[1]
        if not 0 <= first < LOOK_AGAIN:
            return None
        crop = crop.convert("RGB")
        looks = [(crop.rotate(90 * turns, expand=True), turns, LOOK_SURE) for turns in (1, 2, 3)]
        if spacing := self._dot_spacing(crop):
            looks.append((Image.fromarray(cv2.GaussianBlur(np.asarray(crop), (0, 0), spacing / 2)), 0, LOOK_SURE_DOTTED))
        best, best_sure = None, None
        for image, turns, floor in looks:
            text, sure = sureness(image)
            needed = max(floor, first + LOOK_GAP) if best_sure is None else best_sure
            # one letter alone proves nothing: a stroke of a drawing reads as a sure "ン" some way up
            if sure >= needed and len(_LETTER.findall(text)) >= 2 and not looped(text) and not gibberish(text):
                best, best_sure = (text, turns), sure
        return best

    @staticmethod
    def _rotated_crop(page: Image.Image, region: tuple[int, int, int, int], angle: float) -> Image.Image:
        cx = (region[0] + region[2]) / 2.0
        cy = (region[1] + region[3]) / 2.0
        rw = min(page.width * 2, max(8, int(round(region[2] - region[0]))))
        rh = min(page.height * 2, max(8, int(round(region[3] - region[1]))))
        mat = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
        mat[0, 2] += rw / 2.0 - cx
        mat[1, 2] += rh / 2.0 - cy
        rgb = np.asarray(page.convert("RGB"))
        warped = cv2.warpAffine(rgb, mat, (rw, rh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return Image.fromarray(warped)

    @staticmethod
    def _perspective_crop(page: Image.Image,
                          quad: tuple[tuple[float, float], ...] | list[tuple[float, float]]) -> tuple[Image.Image, np.ndarray]:
        tl, tr, br, bl = [(float(p[0]), float(p[1])) for p in quad]
        rw = min(page.width * 2, max(8, int(round((math.hypot(tr[0] - tl[0], tr[1] - tl[1])
                                                   + math.hypot(br[0] - bl[0], br[1] - bl[1])) / 2.0))))
        rh = min(page.height * 2, max(8, int(round((math.hypot(bl[0] - tl[0], bl[1] - tl[1])
                                                   + math.hypot(br[0] - tr[0], br[1] - tr[1])) / 2.0))))
        src = np.array([tl, tr, br, bl], dtype=np.float32)
        dst = np.array([[0.0, 0.0], [float(rw), 0.0], [float(rw), float(rh)], [0.0, float(rh)]], dtype=np.float32)
        mat = cv2.getPerspectiveTransform(src, dst)
        inv = cv2.getPerspectiveTransform(dst, src)
        rgb = np.asarray(page.convert("RGB"))
        warped = cv2.warpPerspective(rgb, mat, (rw, rh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return Image.fromarray(warped), inv

    @staticmethod
    def _to_page_quad(box: tuple, region: tuple[int, int, int, int], angle: float,
                      page_w: int, page_h: int,
                      inv_mat: np.ndarray | None = None,
                      corners: list | None = None) -> tuple[tuple[float, float, float, float], list[tuple[float, float]]]:
        corners = corners or ((float(box[0]), float(box[1])), (float(box[2]), float(box[1])),
                   (float(box[2]), float(box[3])), (float(box[0]), float(box[3])))
        if inv_mat is not None:
            mapped = cv2.perspectiveTransform(np.array([corners], dtype=np.float32), inv_mat)[0]
            pts = [
                (max(0.0, min(float(page_w), float(x))), max(0.0, min(float(page_h), float(y))))
                for x, y in mapped
            ]
        elif abs(angle) < 0.5:
            left, top = float(region[0]), float(region[1])
            pts = [
                (max(0.0, min(float(page_w), x + left)), max(0.0, min(float(page_h), y + top)))
                for x, y in corners
            ]
        else:
            cx = (region[0] + region[2]) / 2.0
            cy = (region[1] + region[3]) / 2.0
            hw = max(8, int(round(region[2] - region[0]))) / 2.0
            hh = max(8, int(round(region[3] - region[1]))) / 2.0
            rad = math.radians(angle)
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            pts = []
            for x, y in corners:
                dx, dy = x - hw, y - hh
                px = max(0.0, min(float(page_w), cx + dx * cos_a - dy * sin_a))
                py = max(0.0, min(float(page_h), cy + dx * sin_a + dy * cos_a))
                pts.append((px, py))
        pxs = [p[0] for p in pts]
        pys = [p[1] for p in pts]
        return (min(pxs), min(pys), max(pxs), max(pys)), pts

    @staticmethod
    def _to_page_box(box: tuple, region: tuple[int, int, int, int], angle: float,
                     page_w: int, page_h: int) -> tuple[float, float, float, float]:
        return LocalOcr._to_page_quad(box, region, angle, page_w, page_h)[0]

    def _read_region_now(self, path: Path, region: tuple[int, int, int, int], angle: float = 0.0,
                         quad: tuple[tuple[float, float], ...] | list[tuple[float, float]] | None = None) -> list[dict]:
        self._load_now()
        self._retake_card()
        page = load_rgb_image(path)
        inv_mat: np.ndarray | None = None
        if quad is not None and len(quad) == 4:
            crop, inv_mat = self._perspective_crop(page, quad)
            warped_shape = True
        elif abs(angle) >= 0.5:
            crop = self._rotated_crop(page, region, angle)
            warped_shape = True
        else:
            crop = page.crop(region)
            warped_shape = False
        crop_gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        used = self.settings
        # The detector sees a marked area at the scale it sees the whole page at. Blown up to the full size,
        # lettering is far larger than any it knows, and only scraps of a block are found.
        scaled = used.imgsz * max(crop.size) / max(page.size)
        size = min(used.imgsz, max(REGION_MIN_SIDE, -(-int(scaled) // 32) * 32))
        region_settings = replace(used, imgsz=size)
        found: list[tuple[str, tuple, bool]] = []
        self._row_quads = {}
        if not warped_shape:
            found_raw = self._read_blocks(crop, settings=region_settings, region_check=True)
            for text, box, sfx in found_raw:
                kept = text if box in self._row_quads else self._region_text_ok(
                    crop, crop_gray, box, text, from_detector=True)
                if kept:
                    found.append((kept, box, sfx))
        manual_fallback = False
        if (not warped_shape and found and not self._row_quads and crop.width >= ruby.FLAT_LINE * crop.height
                and (len(found) == 1 and (found[0][1][2] - found[0][1][0]) < 0.60 * crop.width
                     or len(found) > 1 and all(len(_LETTER.findall(text)) <= 1 for text, _, _ in found))):
            raw_whole = self._read_speech(crop, crop_gray, (0, 0, *crop.size), require_dark_patch=False, region_check=True)
            whole_text = self._region_text_ok(crop, crop_gray, (0, 0, *crop.size), raw_whole, from_detector=False)
            part_plain = "".join(ruby.MARKED.sub(r"\1", e[0]) for e in sorted(found, key=lambda e: e[1][0]))
            w_cmp, p_cmp = _MARKS.sub("", whole_text), _MARKS.sub("", part_plain)
            if len(found) > 1:                      # letters set wide apart: some are found, the marks as well
                w_cmp, p_cmp = "".join(_LETTER.findall(whole_text)), "".join(_LETTER.findall(part_plain))
            left = iter(w_cmp)
            held = p_cmp in w_cmp if len(found) == 1 else all(c in left for c in p_cmp)
            if whole_text and p_cmp and held and len(w_cmp) >= len(p_cmp) + 2:
                found = [(whole_text, (0, 0, *crop.size), False)]
                manual_fallback = True
        if not found:
            for row_text, corners in self._read_table(crop):
                row_box, self._row_quads[row_box] = self._row(corners, 0, 0)
                found.append((row_text, row_box, False))
                manual_fallback = True
        if not found:
            raw_text = self._read_speech(crop, crop_gray, (0, 0, *crop.size), require_dark_patch=False, region_check=True)
            if warped_shape:
                raw_text = self._by_turning(crop, raw_text)
            text = self._region_text_ok(crop, crop_gray, (0, 0, *crop.size), raw_text, from_detector=False)
            if text:
                found = [(text, (0, 0, *crop.size), False)]
                manual_fallback = True
        turns = 0
        whole = (0, 0, *crop.size)
        if not warped_shape and len(found) == 1 and "《" not in found[0][0] and area(found[0][1]) >= 0.5 * area(whole):
            found[0] = (self._steady_read(page, region, found[0][0]), *found[0][1:])
        if not self._row_quads and (not any(_LETTER.search(text) for text, _, _ in found)
                                    or len(found) == 1 and area(found[0][1]) >= 0.5 * area(whole)):
            if better := self._look_again(crop):
                found, turns = [(better[0], whole, False)], better[1]
                manual_fallback = True
        if sum(len(_LETTER.findall(text)) for text, _, _ in found) <= 1 and (letter := self._through_screen(crop)):
            found, turns, manual_fallback = [(letter, whole, False)], 0, True
        if not found:
            return []
        if getattr(self, "furigana", False) and manual_fallback and not self._row_quads and self._reader is not None:
            fb_text, fb_box, fb_sfx = found[0]
            if not warped_shape and turns == 0:
                page_gray = np.asarray(page.convert("L"), dtype=np.uint8)
                fb_text = self._furigana(page, page_gray, region, fb_text)
            else:
                rcrop = crop.rotate(90 * turns, expand=True) if turns else crop
                rgray = np.asarray(rcrop.convert("L"), dtype=np.uint8)
                fb_text = self._furigana(rcrop, rgray, (0, 0, *rcrop.size), fb_text)
            found[0] = (fb_text, fb_box, fb_sfx)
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
        page_boxes = []
        page_quads: list[list[list[int]] | None] = []
        pw, ph = page.size
        for i, (text, box, _) in enumerate(found):
            row = self._row_quads.get(box)
            there, pts = self._to_page_quad(box, region, angle, pw, ph, inv_mat=inv_mat, corners=row)
            pts = pts[turns:] + pts[:turns]                  # the first corner is where the text begins
            page_boxes.append(there)
            page_quads.append(
                [[round(px / pw * 1000), round(py / ph * 1000)] for px, py in pts]
                if warped_shape or row or turns else None
            )
            if any(overlap_area(e, there) >= 0.5 * min(area(e), area(there)) for e in effects) and not any(
                    overlap_area(t, there) >= 0.5 * area(there) for t in speech):
                found[i] = (text, box, True)
        results = []
        for number, (text, _box, sfx) in enumerate(found, 1):
            item: dict = {
                "id": number,
                "text": text,
                "sfx": sfx,
                "manual": True,
                "conf": crop_confs[number - 1],
                "box_2d": to_box_2d(page_boxes[number - 1], pw, ph),
            }
            if page_quads[number - 1] is not None:
                item["quad"] = page_quads[number - 1]
            results.append(item)
        return results
