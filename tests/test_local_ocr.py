"""Pure geometry of the on-device pipeline (no models needed)."""

import unittest

import numpy as np
from PIL import Image

from mofu.core.boxes import contact_padded, drop_nested, label_candidates
from mofu.core.detectors import (
    DETECTOR_LABELS,
    DetectSettings,
    is_dark_ground,
    letterbox,
    split_dot_columns,
    tighten_to_ink,
)
from mofu.core.local_ocr import LocalOcr

HUGE = (1016, 13, 1445, 1297)
TIGHT = (1106, 657, 1196, 837)


class TestNestedBoxes(unittest.TestCase):
    def test_a_barely_believed_box_around_a_sure_one_is_dropped(self) -> None:
        self.assertEqual(drop_nested([(*HUGE, 0.05), (*TIGHT, 0.88)]), [TIGHT])

    def test_a_part_of_a_block_gives_way_to_the_whole_block(self) -> None:
        whole, part = (100, 100, 200, 300), (150, 100, 200, 220)
        self.assertEqual(drop_nested([(*part, 0.80), (*whole, 0.60)]), [whole])

    def test_separate_blocks_are_all_kept(self) -> None:
        a, b = (0, 0, 50, 50), (100, 0, 150, 50)
        self.assertEqual(sorted(drop_nested([(*a, 0.9), (*b, 0.1)])), [a, b])



class TestWhyEachBoxIsUsedOrNot(unittest.TestCase):
    def test_every_candidate_is_labelled(self) -> None:
        found = [(*TIGHT, 0.88, 0), (*HUGE, 0.30, 0), (0, 0, 40, 40, 0.02, 0), (100, 0, 140, 40, 0.30, 1)]
        labelled = label_candidates(found, 0.25)
        self.assertEqual([item["state"] for item in labelled], ["keep", "filtered", "below", "keep"])
        self.assertTrue(labelled[3]["sfx"])                        # a sound effect is kept, and flagged as one


class TestContactPadding(unittest.TestCase):
    BOX = (100, 100, 140, 300)                      # short side 40: a 0.35 cap is 14 px

    def test_a_lone_box_grows_by_the_cap_on_every_side(self) -> None:
        self.assertEqual(contact_padded(self.BOX, [], 1000, 1000, 0.35), (86, 86, 154, 314))

    def test_it_stops_halfway_to_a_neighbour(self) -> None:
        neighbour = (150, 120, 190, 280)            # 10 px to the right
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 145, 314))

    def test_a_diagonal_neighbour_limits_only_one_side(self) -> None:
        neighbour = (148, 310, 190, 400)            # 8 px right, 10 px below
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 154, 305))

    def test_its_own_candidate_and_a_stray_around_it_do_not_block(self) -> None:
        own, stray = (98, 98, 142, 302), (0, 0, 900, 900)
        self.assertEqual(contact_padded(self.BOX, [own, stray], 1000, 1000, 0.35), (86, 86, 154, 314))

    def test_an_overlapping_neighbour_stops_that_side_only(self) -> None:
        neighbour = (135, 100, 180, 300)
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 140, 314))

    def test_the_page_edge_is_respected(self) -> None:
        self.assertEqual(contact_padded((2, 2, 42, 200), [], 50, 205, 0.35), (0, 0, 50, 205))


class TestTighteningOntoInk(unittest.TestCase):
    def test_a_character_poking_out_of_the_box_stays_whole(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[100:130, 100:130] = 0
        page[140:170, 100:130] = 0
        page[180:212, 100:130] = 0                     # ends 4 px below the detector's box
        self.assertEqual(tighten_to_ink(page, (90, 90, 140, 208)), (100, 100, 130, 212))

    def test_a_frame_running_past_the_box_is_not_lettering(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[100:130, 100:130] = 0
        page[0:300, 145:148] = 0                       # a panel line crossing the box
        self.assertEqual(tighten_to_ink(page, (90, 90, 150, 160)), (100, 100, 130, 130))

    def test_dark_ground_with_large_white_letters_and_top_furigana_stays_whole(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[30:130, 30:130] = 20                      # dark box with light border
        page[36:44, 55:95] = 250                       # top furigana
        page[55:118, 42:118] = 250                     # large white lettering pushing interior dark share < 0.55
        self.assertTrue(is_dark_ground(page, (30, 30, 130, 130)))
        self.assertLess((page[30:130, 30:130] < 128).mean(), 0.55)
        tight = tighten_to_ink(page, (30, 30, 130, 130))
        self.assertLessEqual(tight[1], 36)
        self.assertGreaterEqual(tight[3], 118)

    def test_faint_grey_ink_leaves_box_untouched(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[50:150, 80:110] = 155                     # faint/colored ink (< 3.5% under 128)
        tight = tighten_to_ink(page, (70, 40, 120, 160))
        self.assertEqual(tight, (70, 40, 120, 160))

    def test_halftone_beside_normal_black_ink_still_uses_128(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[60:140, 80:110] = 0                       # normal black lettering (>= 3.5% under 128)
        page[60:140, 120:135] = 155                    # adjacent grey halftone that should be ignored
        tight = tighten_to_ink(page, (70, 50, 145, 150))
        self.assertEqual(tight, (80, 60, 110, 140))


class TestIsDarkGround(unittest.TestCase):
    def test_border_distinguishes_dark_ground_from_light_ground_and_handles_tiny_boxes(self) -> None:
        page = np.full((120, 120), 255, np.uint8)
        page[10:90, 10:90] = 15
        page[22:78, 22:78] = 250                       # interior ~49% dark (>=45%), border dark -> True
        self.assertTrue(is_dark_ground(page, (10, 10, 90, 90)))
        framed = np.full((120, 120), 255, np.uint8)
        framed[10:90, 10:90] = 15
        framed[14:86, 14:86] = 250                     # thick black border around white interior (<45% dark)
        self.assertFalse(is_dark_ground(framed, (10, 10, 90, 90)))
        halo = np.full((120, 120), 15, np.uint8)
        halo[20:100, 20:100] = 250                     # white halo enclosing black strokes inside (>=8% dark)
        halo[35:85, 35:85] = 15
        self.assertFalse(is_dark_ground(halo, (10, 10, 110, 110)))
        light = np.full((100, 100), 255, np.uint8)
        light[30:70, 30:70] = 0
        self.assertFalse(is_dark_ground(light, (10, 10, 90, 90)))
        self.assertFalse(is_dark_ground(page, (10, 10, 10, 10)))
        self.assertFalse(is_dark_ground(page, (0, 0, 2, 2)))


class TestDarkAndHorizontalOcrCrops(unittest.TestCase):
    def _make_ocr(self) -> LocalOcr:
        ocr = LocalOcr()
        ocr._start_furigana = lambda: None
        ocr._furigana_used = lambda: None
        ocr._load_now = lambda: "CPU"
        ocr._retake_card = lambda: None
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.0)
        return ocr

    def test_furigana_horizontal_right_pad_and_dark_invert(self) -> None:
        class StubFuri:
            def __init__(self, orig: list[str], inv: list[str]) -> None:
                self.orig, self.inv = orig, inv
                self.calls: list[tuple[int, bool]] = []

            def readings(self, img: Image.Image) -> list[str]:
                is_inv = float(np.asarray(img).mean()) > 128
                self.calls.append((img.width, is_inv))
                return list(self.inv if is_inv else self.orig)

        ocr = self._make_ocr()
        ocr._read_text = lambda _img: ""
        ocr._furi = StubFuri(["かん"], ["かん"])
        page = Image.new("RGB", (600, 400), (245, 245, 245))
        gray = np.asarray(page.convert("L"), dtype=np.uint8)
        # Wide horizontal block (w=250 > 2.5*h=50): right edge must stop at x2 + 4
        ocr._furigana(page, gray, (50, 100, 300, 150), "漢")
        self.assertEqual(ocr._furi.calls[0], ((300 + 4) - (50 - 6), True))

        # Dark vertical block: orig succeeds -> inverted VLM is NOT called
        dark_page = Image.new("RGB", (600, 400), (20, 20, 20))
        dark_gray = np.asarray(dark_page.convert("L"), dtype=np.uint8)
        ocr._furi = StubFuri(["かん"], ["い"])
        res_orig = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "漢")
        self.assertEqual(res_orig, "｜漢《かん》")
        self.assertEqual(ocr._furi.calls, [((150 + 2 * 6 + 8) - (100 - 6), False)])

        # Dark block where orig returns [] -> falls back to inverted VLM
        ocr._furi = StubFuri([], ["い"])
        res_empty = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "要ら")
        self.assertEqual(res_empty, "｜要《い》ら")
        self.assertTrue(any(inv for _, inv in ocr._furi.calls))

        # Dark block where orig returns unattachable junk -> falls back to inverted VLM
        ocr._furi = StubFuri(["a"], ["い"])
        res_junk = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "要ら")
        self.assertEqual(res_junk, "｜要《い》ら")
        self.assertTrue(any(inv for _, inv in ocr._furi.calls))

    def test_dark_speech_picks_inverted_only_when_strictly_better_or_trailing_dash(self) -> None:
        class StubReader:
            def __init__(self, answers: dict[bool, tuple[str, list[float]]]) -> None:
                self.answers = answers
                self.calls: list[bool] = []

            def read(self, img: Image.Image, _max_tokens: int = 128) -> str:
                return self.read_scored(img, _max_tokens)[0]

            def read_scored(self, img: Image.Image, _max_tokens: int = 128) -> tuple[str, list[float]]:
                is_inv = float(np.asarray(img).mean()) > 128
                self.calls.append(is_inv)
                return self.answers[is_inv]

        ocr = self._make_ocr()
        ocr.furigana = False
        arr = np.full((120, 120, 3), 20, dtype=np.uint8)
        arr[40:80, 40:80] = 250                        # bright white text on dark background (p95=250)
        page = Image.fromarray(arr)
        gray = np.asarray(page.convert("L"), dtype=np.uint8)

        # 1. Both mean and min improve -> pick inverted
        ocr._reader = StubReader({False: ("江垣沼沼", [0.9, 0.25]), True: ("江垣沼", [0.92, 0.82])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "江垣沼")

        # 2. Inverted drops min -> keep original
        ocr._reader = StubReader({False: ("迷惑代表", [0.85, 0.30]), True: ("不思議代表", [0.86, 0.15])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "迷惑代表")

        # 3. Inverted extends original cleanly with trailing em-dashes -> pick inverted
        ocr._reader = StubReader({False: ("ギャルだ", [0.95, 0.92]), True: ("ギャルだ——", [0.96, 0.95, 0.17])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "ギャルだ——")

        # 4. Low-contrast colored text on dark (p95=150 < 200) -> does not run inverted check
        dim = np.full((120, 120, 3), 20, dtype=np.uint8)
        dim[40:80, 40:80] = 150
        dim_page = Image.fromarray(dim)
        dim_gray = np.asarray(dim_page.convert("L"), dtype=np.uint8)
        reader = StubReader({False: ("童貞", [0.8, 0.6]), True: ("重貞", [0.95, 0.95])})
        ocr._reader = reader
        self.assertEqual(ocr._read_speech(dim_page, dim_gray, (0, 0, 120, 120)), "童貞")
        self.assertEqual(reader.calls, [False])

        # 5. Shaded manual crop (<45% dark overall, dark border) rescues 3+ char stammer
        shade = np.full((80, 200, 3), 20, dtype=np.uint8)
        shade[6:74, 15:185] = 90                         # dark grey shaded interior (~85 orig vs ~170 inverted)
        shade[20:60, 30:60] = 250
        shade_page = Image.fromarray(shade)
        shade_gray = np.asarray(shade_page.convert("L"), dtype=np.uint8)
        ocr._reader = StubReader({False: ("ブブブブ", [0.9, 0.5, 0.5, 0.23]), True: ("ブス", [0.55, 0.48])})
        self.assertEqual(ocr._read_speech(shade_page, shade_gray, (0, 0, 200, 80), require_dark_patch=False), "ブス")

    def test_looping_dark_bordered_crop_recovers_via_invert_fallback(self) -> None:
        ocr = self._make_ocr()
        ocr.furigana = False
        arr = np.full((80, 200, 3), 20, dtype=np.uint8)
        arr[6:74, 15:185] = 180                        # grey interior (<45% dark overall), dark border >= 45%
        arr[20:60, 30:60] = 250
        crop = Image.fromarray(arr)
        ocr._read_text = lambda img: "ブス" if float(np.asarray(img).mean()) < 120 else "ブ" * 16
        self.assertEqual(ocr._read_checked(crop), "ブス")

    def test_intruding_smaller_speech_box_is_masked_for_larger_box_only(self) -> None:
        # 1. Light ground: small box (30x15, area 450 <= 0.35 * 10000) overlaps 62% (< NESTED_SHARE) of big itself,
        # so drop_nested keeps both, while big's contact_padded crop covers 93% (>= NESTED_SHARE = 0.8) of small.
        big = (10, 10, 110, 110)
        small = (90, 96, 120, 111)
        ocr = self._make_ocr()
        ocr.sfx = False
        ocr.furigana = True
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.35)
        ocr._detect = lambda img: ([(*big, 0.9), (*small, 0.9)], [], [])
        seen_speech: list[tuple[tuple, float]] = []
        seen_furi: list[tuple[tuple, float]] = []

        def fake_speech(crop: Image.Image, gray: np.ndarray, box: tuple, **_kw) -> str:
            patch = np.asarray(crop.convert("L"))
            # For big, crop_box starts at (0, 0); for small, contact_padded covers small itself inside crop
            region = patch[96:110, 90:120] if box == big else np.array([[patch.min()]])
            seen_speech.append((box, float(region.mean())))
            return "big" if box == big else "small"

        def fake_furi(img: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
            seen_furi.append((box, float(gray[96:110, 90:120].mean())))
            return text

        ocr._read_speech = fake_speech
        ocr._furigana = fake_furi

        page_arr = np.full((150, 150, 3), 255, dtype=np.uint8)
        page_arr[96:111, 90:120] = 0                    # black ink inside small box
        try:
            ocr._read_blocks(Image.fromarray(page_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)

        speech_map = dict(seen_speech)
        furi_map = dict(seen_furi)
        self.assertEqual(speech_map[big], 255.0)
        self.assertEqual(furi_map[big], 255.0)
        self.assertEqual(speech_map[small], 0.0)
        self.assertEqual(furi_map[small], 0.0)

        # 2. Dark ground masks the intruding small box with black (0)
        dark_arr = np.full((150, 150, 3), 20, dtype=np.uint8)
        dark_arr[96:111, 90:120] = 250                  # white ink inside small box
        seen_speech.clear()
        seen_furi.clear()
        ocr._pool = None
        try:
            ocr._read_blocks(Image.fromarray(dark_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        self.assertEqual(dict(seen_speech)[big], 0.0)
        self.assertEqual(dict(seen_furi)[big], 0.0)

        # 3. Partial overlap (10*14/450 = 31% < NESTED_SHARE = 0.8) is NOT masked out
        edge_small = (100, 96, 130, 111)
        page_arr.fill(255)
        page_arr[96:111, 100:130] = 0
        ocr._detect = lambda img: ([(*big, 0.9), (*edge_small, 0.9)], [], [])
        seen_speech.clear()
        seen_furi.clear()
        ocr._pool = None
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.05)   # contact_padded stops right at 110 -> crop (5, 5, 110, 110)
        try:
            ocr._read_blocks(Image.fromarray(page_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        # patch[96:105, 95:110] stays unmasked (black ink = 0), so mean over [96:105, 90:110] is ~64 < 200
        self.assertLess(dict(seen_speech)[big], 200.0)


class TestDotColumns(unittest.TestCase):
    @staticmethod
    def page(columns: tuple) -> np.ndarray:
        page = np.full((300, 300), 255, np.uint8)
        for x in columns:
            for y in range(100, 200, 16):
                page[y:y + 8, x:x + 8] = 0
        return page

    def test_each_column_of_dots_is_its_own_line(self) -> None:
        parts = split_dot_columns(self.page((100, 145, 190)), (100, 100, 198, 204))
        self.assertEqual(parts, [(100, 100, 108, 204), (145, 100, 153, 204), (190, 100, 198, 204)])

    def test_one_column_is_left_alone(self) -> None:
        self.assertEqual(split_dot_columns(self.page((100,)), (100, 100, 108, 204)), [(100, 100, 108, 204)])

    def test_a_box_with_a_letter_in_it_is_never_split(self) -> None:
        page = self.page((100, 145))
        page[100:140, 200:240] = 0
        self.assertEqual(split_dot_columns(page, (100, 100, 240, 204)), [(100, 100, 240, 204)])


class TestDroppedDetector(unittest.TestCase):
    def test_comic_text_detector_is_not_offered_and_a_saved_choice_falls_back(self) -> None:
        self.assertNotIn("ctd", DETECTOR_LABELS)
        saved = {"detector": "ctd", "conf": 0.25, "imgsz": 1024}
        self.assertEqual(DetectSettings.from_dict(saved), DetectSettings())


class TestLetterbox(unittest.TestCase):
    def test_the_long_side_takes_the_size_and_the_short_one_is_padded_to_a_step_of_32(self) -> None:
        canvas, scale, pad = letterbox(np.zeros((2048, 1445, 3), np.uint8), 1536)
        self.assertEqual((canvas.shape, scale, pad), ((1536, 1088, 3), 0.75, (2, 0)))
        self.assertEqual(int(canvas[0, 0, 0]), 114)
        self.assertEqual(int(canvas[0, 2, 0]), 0)


class TestDarkOgkaluRescue(unittest.TestCase):
    def test_rescues_dark_ground_japanese_candidate_and_drops_punctuation_or_light_ones(self) -> None:
        page = np.full((240, 420), 255, np.uint8)
        page[40:120, 40:160] = 0
        page[74:86, 65:135] = 255                                  # white lettering inside dark panel (x=40..160)
        page[40:120, 200:320] = 0
        page[74:86, 225:295] = 255                                 # second dark candidate returning punctuation
        image = Image.fromarray(page).convert("RGB")

        ocr = LocalOcr()
        ocr._reader = object()
        used = DetectSettings()                                     # yolo+ogkalu, conf=0.35, conf2=0.45
        sub_dark_jp = (55.0, 55.0, 145.0, 105.0, 0.38, 0)
        sub_dark_dots = (215.0, 55.0, 305.0, 105.0, 0.34, 0)
        sub_light = (55.0, 155.0, 145.0, 205.0, 0.39, 0)
        taken: list[tuple] = []

        patch_calls = 0

        def fake_other(name, patch, floor, conf, s):
            nonlocal patch_calls
            patch_calls += 1
            return [(20.0, 20.0, 120.0, 75.0, 0.81, 0)]

        texts = iter(["ない", "..."])
        ocr._other = fake_other
        ocr._read_text = lambda crop: next(texts)
        try:
            rescued = ocr._rescue_dark_ogkalu(image, [sub_dark_jp, sub_dark_dots, sub_light], taken, used)
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)

        self.assertEqual(patch_calls, 2)
        self.assertEqual(len(rescued), 1)
        self.assertGreater(rescued[0][4], used.conf)
        self.assertEqual(rescued[0][5], 0)

    def test_rejects_oversized_patch_box_overlap_with_neighbour_and_looped_ocr(self) -> None:
        page = np.full((240, 420), 255, np.uint8)
        page[40:120, 40:160] = 0
        page[74:86, 65:135] = 255
        page[40:120, 200:320] = 0
        page[74:86, 225:295] = 255
        image = Image.fromarray(page).convert("RGB")

        ocr = LocalOcr()
        ocr._reader = object()
        used = DetectSettings()
        sub_huge = (55.0, 55.0, 145.0, 105.0, 0.38, 0)
        sub_loop = (215.0, 55.0, 305.0, 105.0, 0.38, 0)

        responses = [
            [(0.0, 0.0, 170.0, 130.0, 0.90, 0)],                      # huge whole-patch box (area >> cand)
            [(40.0, 40.0, 130.0, 90.0, 0.85, 0)],                      # tight match, but OCR loops
        ]
        ocr._other = lambda *a: responses.pop(0)
        ocr._read_text = lambda crop: "あ" * 16
        try:
            rescued = ocr._rescue_dark_ogkalu(image, [sub_huge, sub_loop], [], used)
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        self.assertEqual(rescued, [])


if __name__ == "__main__":
    unittest.main()
