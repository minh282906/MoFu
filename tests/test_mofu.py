"""MoFu: opening a chapter, keeping the text, exporting it, and placing furigana (no models, no window)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from mofu.app import Api
from mofu.core import ruby
from mofu.core.detectors import tighten_to_ink
from mofu.core.images import find_pages
from mofu.core.library import Library
from mofu.core.local_ocr import LocalOcr, merge_effects, split_lumps, weak_effect


class _Engine:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail, self.read = fail or set(), []

    def read_page(self, path: Path) -> list[dict]:
        if path.name in self.fail:
            raise RuntimeError("broken")
        self.read.append(path.name)
        return [{"id": 1, "text": "｜今日《きょう》は", "box_2d": [10, 20, 30, 40]}]


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.chapter = self.root / "第1話"
        self.chapter.mkdir()
        for name in ("10.png", "2.png", "1.png"):
            Image.new("RGB", (40, 60), "white").save(self.chapter / name)
        (self.chapter / "note.txt").write_text("x", encoding="utf-8")
        self.engine = _Engine()
        self.api = Api(Library(self.root / "data"), self.engine)

    def run_batch(self, redo: bool = False) -> int:
        count = self.api.start_batch(redo)
        if self.api._batch is not None:
            self.api._batch.join(timeout=10)
        return count


class TestChapter(_Case):
    def test_pages_come_in_number_order_and_only_images(self) -> None:
        self.assertEqual([p.name for p in find_pages([self.chapter])], ["1.png", "2.png", "10.png"])

    def test_the_batch_reads_only_what_is_unread_unless_asked(self) -> None:
        self.api.open_paths([str(self.chapter)])
        self.api.set_lines(1, [{"s": "đã sửa", "box": [0, 0, 1, 1]}])
        self.assertEqual(self.run_batch(), 2)
        self.assertEqual(self.engine.read, ["1.png", "10.png"])
        self.assertEqual(self.run_batch(), 0)
        self.assertEqual(self.run_batch(redo=True), 3)

    def test_text_survives_closing_the_app(self) -> None:
        self.api.open_paths([str(self.chapter)])
        self.api.set_lines(2, [{"s": "漢字《かんじ》", "box": [1, 2, 3, 4]}])
        again = Api(Library(self.root / "data"), _Engine())
        [entry] = again.recent()
        self.assertEqual((entry["name"], entry["total"]), ("第1話", 3))
        opened = again.open_recent(entry["key"])
        self.assertEqual(opened["counts"], [None, None, 1])
        self.assertEqual(again.page(2)["lines"], [{"s": "漢字《かんじ》", "box": [1, 2, 3, 4]}])

    def test_a_page_that_fails_does_not_stop_the_rest(self) -> None:
        self.engine.fail = {"2.png"}
        self.api.open_paths([str(self.chapter)])
        self.run_batch()
        self.assertEqual(self.engine.read, ["1.png", "10.png"])

    def test_export_with_and_without_furigana_asks_before_replacing_a_file(self) -> None:
        self.api.open_paths([str(self.chapter)])
        self.api.set_lines(0, [{"s": "｜今日《きょう》は", "box": [0, 0, 1, 1]}])
        target = self.chapter / "第1話.txt"
        self.assertEqual(self.api.save_text(True), {"saved": str(target.resolve())})
        self.assertEqual(target.read_text(encoding="utf-8"), "/1.png\n｜今日《きょう》は\n\n\n/2.png\n\n\n/10.png\n")
        self.api.save_text(False)                                  # our own file: no question
        self.assertIn("\n今日は\n", target.read_text(encoding="utf-8"))
        later = Api(Library(self.root / "data"), _Engine())
        later.open_paths([str(self.chapter)])
        self.assertEqual(later.save_text(True), {"exists": "第1話.txt"})
        self.assertIn("saved", later.save_text(True, overwrite=True))


class TestAskingOnline(_Case):
    def test_it_exists_only_for_the_developer_and_sends_only_the_box(self) -> None:
        self.api.open_paths([str(self.chapter)])
        with mock.patch("mofu.core.ask_ai.read_crop", side_effect=lambda image: f"{image.width}x{image.height}") as sent:
            with mock.patch.dict(os.environ, {"MOFU_DEV": ""}):
                self.assertIn("error", self.api.ask_ai(0, [0, 0, 500, 500]))
            sent.assert_not_called()
            with mock.patch.dict(os.environ, {"MOFU_DEV": "1"}):          # the page is 40 x 60
                self.assertEqual(self.api.ask_ai(0, [0, 0, 500, 500]), {"text": "20x30"})


class TestSoundEffects(_Case):
    def test_they_are_kept_marked_and_written_apart_unless_turned_off(self) -> None:
        self.api.open_paths([str(self.chapter)])
        self.api.set_lines(0, [{"s": "うん", "box": [0, 0, 1, 1], "sfx": False}, {"s": "ドン", "box": [0, 0, 1, 1], "sfx": True}])
        self.assertEqual(self.api.page(0)["lines"][1], {"s": "ドン", "box": [0, 0, 1, 1], "sfx": True})
        self.assertIn("/1.png\nうん\nSFX: ドン\n", self.api._chapter.export_text(True))
        self.assertNotIn("ドン", self.api._chapter.export_text(True, sfx=False))

    def test_an_effect_over_a_text_box_is_not_read_twice(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        ocr._detect = lambda image: ([(10, 10, 60, 160, 0.9)], [(10, 10, 60, 160)],
                                     [(12, 12, 58, 150, 0.8), (120, 20, 180, 80, 0.7)])
        ocr._read_text = lambda crop: "あ"
        page = Image.new("RGB", (200, 200), "white")
        self.assertEqual([(box[0], sfx) for _, box, sfx in ocr._read_blocks(page)], [(10, False), (120, True)])
        ocr.sfx = False
        self.assertEqual([sfx for _, _, sfx in ocr._read_blocks(page)], [False])


    def test_a_big_effect_around_a_speech_block_is_kept_and_read_without_the_speech(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        ocr._detect = lambda image: ([(150, 20, 180, 90, 0.9)], [(150, 20, 180, 90)], [(10, 10, 190, 190, 0.75)])
        seen = []
        ocr._read_text = lambda crop: seen.append(np.asarray(crop.convert("L")).min()) or "きゅん"
        page = Image.new("RGB", (200, 200), "white")
        page.paste((0, 0, 0), (155, 25, 175, 85))                    # the speech
        self.assertEqual([sfx for _, _, sfx in ocr._read_blocks(page)], [False, True])
        self.assertEqual(seen, [0, 255])                              # the effect's crop no longer shows it


class TestMergingEffects(unittest.TestCase):
    def test_parts_of_one_big_word_join_but_a_weak_box_does_not_stretch_it(self) -> None:
        boxes = [(768, 223, 1325, 995, .58), (798, 33, 1307, 877, .40), (729, 11, 1307, 1078, .25)]
        self.assertEqual(merge_effects(boxes), [(768, 33, 1325, 995)])

    def test_a_weak_box_clipping_a_sure_one_is_dropped_and_neighbours_stay_apart(self) -> None:
        wide, stray, other = (672, 1099, 908, 1143, .69), (669, 1100, 720, 1259, .38), (100, 100, 150, 200, .30)
        self.assertEqual(sorted(merge_effects([stray, wide, other])), [other[:4], wide[:4]])


class TestWeakEffects(unittest.TestCase):
    def test_a_lone_letter_the_detector_doubts_is_a_drawing(self) -> None:
        self.assertTrue(weak_effect("ド", 0.34))
        self.assertTrue(weak_effect("つ...", 0.29))
        self.assertFalse(weak_effect("ド", 0.81))           # sure of it
        self.assertFalse(weak_effect("フフフン", 0.54))      # a word


class TestLumps(unittest.TestCase):
    PARTS = [(10, 10, 200, 60, .5, 0), (10, 70, 200, 120, .5, 0), (10, 130, 200, 180, .5, 0)]

    def test_a_doubtful_box_over_three_separate_ones_gives_way_to_them(self) -> None:
        lump, other = (5, 5, 205, 185, .36, 0), (300, 5, 340, 90, .9, 0)
        self.assertEqual(split_lumps([lump, other], self.PARTS, 0.35), [other])

    def test_a_sure_box_or_one_over_two_stays(self) -> None:
        sure, lump = (5, 5, 205, 185, .9, 0), (5, 5, 205, 185, .36, 0)
        self.assertEqual(split_lumps([sure], self.PARTS, 0.35), [sure])
        self.assertEqual(split_lumps([lump], self.PARTS[:2], 0.35), [lump])


class TestTightening(unittest.TestCase):
    def test_letters_joined_to_an_outline_at_the_end_of_a_line_are_not_cut_off(self) -> None:
        gray = np.full((140, 420), 255, np.uint8)
        for x in range(40, 340, 30):
            gray[50:74, x:x + 22] = 0
        for x in range(280, 340, 30):                        # the last two touch a line running off below
            gray[74:140, x + 10:x + 11] = 0
        self.assertGreaterEqual(tighten_to_ink(gray, (32, 44, 346, 80))[2], 330)


class TestFurigana(unittest.TestCase):
    def test_strips_over_one_word_are_joined_from_the_top(self) -> None:
        marked = ruby.mark("いくら前世の", [((3, 5), 90, "せ"), ((3, 5), 40, "ぜん")])
        self.assertEqual(marked, "いくら｜前世《ぜんせ》の")

    def test_a_strip_lands_on_the_kanji_at_its_height(self) -> None:
        # one column of 20 px cells: 私 / は / 学 / 生
        column = (100, 0, 120, 80)
        self.assertEqual(ruby.place("私は学生", [column], [4], (122, 42, 130, 78), 0), (2, 4))
        self.assertEqual(ruby.place("私は学生", [column], [4], (122, 2, 130, 18), 0), (0, 1))

    def test_a_blank_page_has_no_strips(self) -> None:
        self.assertEqual(ruby.strips(np.full((100, 100), 255, np.uint8), (10, 10, 60, 90)), ([], []))


if __name__ == "__main__":
    unittest.main()
