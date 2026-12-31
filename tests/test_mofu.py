"""MoFu: opening a chapter, keeping the text, exporting it, and placing furigana (no models, no window)."""

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from mofu.app import Api
from mofu.core import ruby
from mofu.core.boxes import drop_lumps, merge_effects, part_lumps, seen_twice, split_lumps
from mofu.core.detectors import DetectSettings, tighten_to_ink, whole_letters
from mofu.core.furi_model import pick_device
from mofu.core.images import find_pages
from mofu.core.library import DEFAULTS, Library, carry_notes, project_pages
from mofu.core.local_ocr import LocalOcr, NotEnoughMemoryError, check_memory
from mofu.core.reading_checks import agreed, weak_effect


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


    def test_images_opened_one_by_one_from_the_same_folder_are_saved_in_that_folder(self) -> None:
        pages = sorted(self.chapter.glob("*.png"))
        self.api.open_paths([str(p) for p in pages[:2]])           # not the folder itself, only some of its images
        self.api.set_lines(0, [{"s": "あ", "box": [0, 0, 1, 1]}])
        target = self.chapter / f"{self.chapter.name}.txt"
        self.assertEqual(self.api.save_text(True), {"saved": str(target.resolve())})
        self.assertTrue(target.is_file())
        # images from two different folders have no one place: it would ask
        other = self.root / "other"
        other.mkdir()
        shutil.copy(pages[0], other / "9.png")
        chapter = self.api._library.chapter([pages[0], other / "9.png"], None)
        self.assertIsNone(chapter.default_export())


class TestOpenInBrowser(unittest.TestCase):
    def test_starts_browser_mode_and_closes_the_window(self):
        api = Api(Library(Path(tempfile.mkdtemp())), mock.Mock(furigana=False, sfx=False))
        api._window = mock.Mock()
        with mock.patch("subprocess.Popen") as popen, mock.patch("threading.Timer") as timer:
            api.open_in_browser()
        command = popen.call_args.args[0]
        self.assertEqual(command[-3:], ["mofu", "--browser", "--takeover"])
        timer.assert_called_once_with(0.5, api._window.destroy)


class TestLoops(unittest.TestCase):
    def test_a_decoder_stuck_in_a_loop_is_told_from_a_real_laugh_or_rumble(self) -> None:
        from mofu.core.reading_checks import looped
        for real in ("うおおおおおおおおッ!!", "アッハハハハハハ!!", "ドキドキドキドキ", "ゴゴゴゴゴゴゴゴゴゴゴゴ", "......", "……………………………", "ーーーーーーーーーーーーーーーーーー"):
            self.assertFalse(looped(real), real)
        for junk in ("電子書籍版" + "版" * 18, "主人公の幼馴染が" + "グイ" * 20, "お" + "後の" * 12, "ド" * 200, "ルレアス" + "スル" * 7):
            self.assertTrue(looped(junk), junk)


    def test_long_latin_with_no_gaps_is_gibberish_but_real_english_is_not(self) -> None:
        from mofu.core.reading_checks import gibberish
        self.assertTrue(gibberish("Innalegrichlinson entraneuftenezeptements-Twittenefteneftenalthoughoutefitteneaturalegrane"))
        self.assertTrue(gibberish('"Sekks"(SBC Champions Companyi Mittario"Mixtskaws","Hark"(Seath)"Southerns"Sourian"'))
        for real in ("Geopolitics boys A company which CountRies work as businessmen.", "GANGAN COMICS UP!", "アメリカtheUnitedStatesofAmerica",
                     "She is the neighbor angel, I am spoilt by her."):
            self.assertFalse(gibberish(real), real)


class TestSecondOpinion(unittest.TestCase):
    def test_the_vlm_is_taken_only_where_the_reader_is_plainly_weak(self) -> None:
        from mofu.core.reading_checks import effect_choice
        # from 137 real effects: weak readings that the VLM fixes
        for mine, theirs, kept in (("ッ", "ハハハ", "ハハハ"), ("あ", "からめ", "からめ"), ("ビク", "ビクッ", "ビクッ"), ("ど", "どー", "どー"),
                                   ("RAPH", "緊急", "緊急"), ("HAM!!", "共コンロール", "共コンロール"), ("ッ", "", ""), ("", "ざわ", "ざわ")):
            self.assertEqual(effect_choice(mine, theirs), kept, (mine, theirs))
        # and large bold effects the VLM reads wrongly, which stay as the reader had them
        for mine, theirs in (("ドドン", "ド34"), ("ドーン", "ドスン"), ("ギュンッ", "♡ギュ♡"), ("ドタベース", "ズンズンズン"),
                             ("色のつけ方", "ヒのつけ方"), ("ごちゃ", "づちゃ"), ("ひ〜っ", "ひ˜っ")):
            self.assertEqual(effect_choice(mine, theirs), mine, (mine, theirs))
        self.assertEqual(effect_choice("ぼー...", "ぼー..."), "ぼー...")
        from mofu.core.reading_checks import referee
        self.assertEqual(referee("サワ・", "サワ・", "ザワ", "ザワ"), "ザワ")             # sides with the VLM
        self.assertEqual(referee("ドドガガ", "ドドガ", "ドドガガ", "ドドガ"), "ドドガ")     # sides with the reader
        for third in ("", "・", "バ"):                                                # nothing, or a third opinion
            self.assertEqual(referee("パン", "ド", "パン", third), "パン")
        self.assertEqual(referee("スウェットA", "スウェットA", "スウェット", "スウェット"), "スウェットA")
        self.assertEqual(referee("ぎゅ", "ぎゅ…", "ぎゅ", "ぎゅ"), "ぎゅ")               # they differ in marks only
        self.assertEqual(referee("ギャッ", "ギャ", "ギャッ", "ギャ"), "ギャッ")           # a small ッ is easily missed, not made up
        self.assertEqual(referee("ドイツ", "ドイツ", "ドイッ", "ドイッ"), "ドイツ")       # nor is its size the third one's to tell
        self.assertEqual(effect_choice("ドドン", "ド" * 100), "ドドン")             # a looping VLM is ignored too
        self.assertEqual(effect_choice("BANG", "BANG"), "BANG")                   # real Latin effects stay

    def test_without_the_furigana_model_the_reader_works_alone(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        self.assertEqual(ocr._vlm_text(Image.new("RGB", (10, 10), "white")), "")


class TestDevices(_Case):
    """Which part runs where, and the detector moving to the card once memory allows."""

    def engine_short_of_memory(self) -> LocalOcr:
        ocr = LocalOcr()
        ocr._reader, ocr._detector, ocr.device_name, ocr._why_cpu = object(), "cpu session", "CPU", "memory"
        ocr._extra["ogkalu"] = object()
        ocr.furigana = False
        return ocr

    def test_the_detector_moves_to_the_card_only_once_there_is_room(self) -> None:
        ocr = self.engine_short_of_memory()
        ocr._open_detector = lambda: ("card session", "RTX", "")
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=2.1):
            ocr._retake_card()
        self.assertEqual((ocr._detector, ocr.devices()["detector"]["why"]), ("cpu session", "memory"))
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=2.2):
            ocr._retake_card()
        self.assertEqual(ocr._detector, "card session")
        self.assertEqual(ocr.devices(), {"detector": {"gpu": True, "card": "RTX", "why": ""}, "furigana": None})
        self.assertEqual(ocr._extra, {})                          # the second detector is loaded again

    def test_a_card_is_used_lean_where_memory_is_short(self) -> None:
        for free, on_card, lean in ((12.0, True, False), (9.4, True, True), (6.7, True, True), (6.5, False, True)):
            ocr = LocalOcr()
            with self.subTest(free=free), mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=free):
                self.assertEqual((ocr._card_wanted(), ocr._lean), (on_card, lean))

    def test_one_picture_asked_for_twice_at_once_is_read_once_and_a_failed_read_is_tried_again(self) -> None:
        import threading
        from concurrent.futures import ThreadPoolExecutor

        from mofu.core.hayai_onnx import HayaiOnnx

        reader, calls = HayaiOnnx.__new__(HayaiOnnx), []
        reader.meta = {f"{name}_token_id": -1 for name in ("bos", "eos", "pad")}
        reader.tokenizer = mock.Mock(decode=lambda tokens, **_: "字" * len(tokens))
        reader._room, reader._seen, reader._seen_lock = threading.Semaphore(2), {}, threading.Lock()
        started, go_on = threading.Event(), threading.Event()

        def run(*_: object) -> list:
            calls.append(1)
            started.set()
            go_on.wait(5)
            if len(calls) == 1:
                raise RuntimeError("bad allocation")
            return [([7, 8], [0.9, 0.8])]

        reader._run_batch = run
        picture = Image.new("RGB", (20, 20))
        with ThreadPoolExecutor(2) as pool:
            ahead = pool.submit(reader.read_scored, picture)
            self.assertTrue(started.wait(5))
            asked = pool.submit(reader.read_scored, picture.copy())
            go_on.set()
            self.assertRaises(RuntimeError, ahead.result)
            if asked.exception():                               # it waited for the read that failed
                self.assertEqual(len(calls), 1)
        self.assertEqual(reader.read_scored(picture), ("字字", [0.9, 0.8]))
        self.assertEqual((reader.read_scored(picture)[0], len(calls)), ("字字", 2))

    def test_the_page_detectors_stay_fast_until_memory_really_runs_out(self) -> None:
        """Handing memory back after every look made both of them several times slower on a machine with 6 to 9 GB free."""
        ort = mock.Mock(get_available_providers=lambda: ["DmlExecutionProvider"])
        ocr = LocalOcr()
        ocr._on_card, ocr._lean = True, True
        for starved, lean, handed_back in ((False, False, 0), (False, True, 1), (True, False, 1)):
            ocr._starved, options = starved, mock.Mock()
            ort.SessionOptions = lambda options=options: options
            with (self.subTest(starved=starved, lean=lean), mock.patch.dict("sys.modules", onnxruntime=ort),
                  mock.patch("mofu.core.local_ocr.main_graphics_card", return_value=(0, "RTX"))):
                ocr._onnx_session(Path("x.onnx"), lean)
                self.assertEqual(options.add_session_config_entry.call_count, handed_back)

    def test_memory_that_runs_out_halfway_is_met_with_less_and_other_errors_are_not_hidden(self) -> None:
        for fails, message, tries, card in ((1, "Not enough memory resources", 2, True), (2, "bad allocation", 3, False),
                                            (3, "bad allocation", 3, False), (1, "wrong shape", 1, True), (1, "887A0006 The GPU will not respond", 2, True), (2, "887A0006", 3, False)):
            ocr, calls = LocalOcr(), []
            ocr._on_card, ocr._open_detector = True, lambda ocr=ocr: ("session", "RTX" if ocr._on_card else "", "")

            def read(calls=calls, fails=fails, message=message) -> str:
                calls.append(1)
                if len(calls) <= fails:
                    raise RuntimeError(message)
                return "page"

            with self.subTest(fails=fails, message=message):
                if len(calls) or tries <= fails:
                    self.assertRaises(RuntimeError, ocr._with_less_memory, read)
                else:
                    self.assertEqual(ocr._with_less_memory(read), "page")
                self.assertEqual((len(calls), ocr._on_card), (tries, card))

    def test_a_whole_page_is_looked_at_once_and_beside_the_card_when_lean(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        from mofu.core.detectors import PpOcrV5Detector

        def session() -> mock.Mock:
            return mock.Mock(run=mock.Mock(side_effect=lambda _, i: [np.zeros((1, 1, *i["x"].shape[2:]), np.float32)]))

        page, crop = Image.new("RGB", (900, 1280)), Image.new("RGB", (200, 200))
        with ThreadPoolExecutor(1) as pool:
            for large in (None, session()):
                card = session()
                lines = PpOcrV5Detector(card, large)
                lines.begin(page, pool)
                for picture in (page, page, crop, crop, page.copy()):
                    self.assertEqual(lines.detect_quads(picture), [])
                with self.subTest(lean=large is not None):
                    self.assertEqual((card.run.call_count, large and large.run.call_count), (4, None) if large is None else (2, 2))

    def test_furigana_not_yet_started_is_counted_and_a_card_that_fails_is_not_tried_again(self) -> None:
        ocr = self.engine_short_of_memory()
        ocr.furigana = True
        opened = []
        ocr._open_detector = lambda: opened.append(1) or ("x", "", "failed")
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=3.0):
            ocr._retake_card()
        self.assertEqual(opened, [])                              # no room for the furigana model as well
        ocr.furigana = False
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=9.0):
            ocr._retake_card()
            ocr._retake_card()
        self.assertEqual((opened, ocr._detector, ocr.devices()["detector"]["why"]), ([1], "cpu session", "failed"))

    def test_the_page_is_told_again_only_when_a_part_has_moved(self) -> None:
        card = {"detector": {"gpu": False, "card": "", "why": "memory"}, "furigana": None}
        self.engine.load = lambda: "CPU"
        self.engine.devices = lambda: json.loads(json.dumps(card))
        told = []
        self.api._send = lambda event, payload: told.append((event, payload.get("devices")))
        self.api.load_models()
        self.api.open_paths([str(self.chapter)])
        told.clear()
        self.api.read_page(0)
        self.assertEqual(told, [])
        card["detector"] = {"gpu": True, "card": "RTX", "why": ""}
        self.api.read_page(0)
        self.assertEqual(told, [("model", card)])
        self.assertEqual(self.api.boot()["model"]["devices"], card)


class TestWaitingForModels(_Case):
    def setUp(self) -> None:
        super().setUp()
        self.told, self.loads = [], 0
        self.engine.needs_load = True

        def load() -> str:
            self.loads += 1
            self.engine.needs_load = False
            return "CPU"

        self.engine.load = load
        self.api._send = lambda event, payload: self.told.append(payload["state"] if event == "model" else event)
        self.api.open_paths([str(self.chapter)])
        self.told.clear()

    def test_a_page_says_models_are_loading_before_it_is_read(self) -> None:
        self.assertIn("lines", self.api.read_page(0))
        self.assertEqual(self.told[:2], ["loading", "ready"])
        self.told.clear()
        self.api.read_page(0)
        self.assertEqual((self.loads, self.told), (1, []))                 # nothing to wait for the second time
        self.engine.needs_load = True                                       # put away after a quiet time
        self.api.read_page(0)
        self.assertEqual((self.loads, self.told[:2]), (2, ["loading", "ready"]))

    def test_a_chapter_too_and_a_stop_meanwhile_reads_nothing(self) -> None:
        self.api.start_batch()
        self.api._batch.join(10)
        self.assertEqual(self.loads, 1)
        self.assertLess(self.told.index("loading"), self.told.index("page"))
        self.engine.needs_load, self.told[:] = True, []
        load = self.engine.load
        self.engine.load = lambda: (self.api.stop_batch(), load())[1]
        self.api.start_batch(redo=True)
        self.api._batch.join(10)
        self.assertNotIn("page", self.told)

    def test_a_failed_load_is_reported_by_the_reading(self) -> None:
        def broken(*_: object) -> str:
            raise OSError("no models")

        self.engine.load = self.engine.read_page = broken
        self.assertEqual(self.api.read_page(0), {"error": "no models"})


class TestAskingOnline(_Case):
    def test_it_exists_only_for_the_developer_and_sends_only_the_box(self) -> None:
        self.api.open_paths([str(self.chapter)])
        with mock.patch("mofu.core.ask_ai.read_crop", side_effect=lambda image: f"{image.width}x{image.height}") as sent:
            with mock.patch.dict(os.environ, {"MOFU_DEV": ""}):
                self.assertIn("error", self.api.ask_ai(0, [0, 0, 500, 500]))
            sent.assert_not_called()
            with mock.patch.dict(os.environ, {"MOFU_DEV": "1"}):          # the page is 40 x 60
                self.assertEqual(self.api.ask_ai(0, [0, 0, 500, 500]), {"text": "20x30"})


class TestPagesAtOnce(_Case):
    def test_asking_for_pages_while_others_are_asked_for_or_read_never_fails(self) -> None:
        self.api.open_paths([str(self.chapter)])
        failures: list[Exception] = []

        def hammer(index: int) -> None:
            try:
                for k in range(40):
                    self.api.page(index)
                    self.api.set_lines((index + k) % 3, [{"s": "あ", "box": [0, 0, 1, 1]}])
            except Exception as exc:                       # in the app the page then never appears
                failures.append(exc)

        threads = [threading.Thread(target=hammer, args=(i % 3,)) for i in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertEqual(failures[:1], [])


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


    def test_a_wide_effect_is_read_from_its_own_box_without_the_art_around_it(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        ocr._detect = lambda image: ([], [], [(20, 40, 180, 90, 0.8), (20, 100, 60, 190, 0.8)])
        sizes = []
        ocr._read_text = lambda crop: sizes.append(crop.size) or "ドン"
        ocr._read_blocks(Image.new("RGB", (200, 200), "white"))
        self.assertIn((160, 50), sizes)                             # the wide one, as detected
        self.assertNotIn((40, 90), sizes)                           # the tall one still gets its margin


    def test_two_letters_apart_become_one_effect_only_if_reading_them_together_agrees(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        ocr._detect = lambda image: ([], [], [(10, 20, 60, 70, 0.8), (100, 20, 150, 70, 0.8)])
        page = Image.new("RGB", (200, 100), "white")
        for together, expected in (("ドン", [("ドン", (10, 20, 150, 70))]),
                                   ("ガガ", [("ン", (100, 20, 150, 70)), ("ド", (10, 20, 60, 70))])):
            ocr._read_text = lambda crop, together=together: together if crop.width > 100 else ("ド" if crop.getpixel((0, 0))[0] == 0 else "ン")
            page.paste((0, 0, 0), (0, 0, 40, 100))                    # tells the left crop from the right one
            self.assertEqual([(t, b) for t, b, _ in ocr._read_blocks(page)], expected)

    def test_the_number_of_repeats_goes_by_majority_but_letters_are_not_swapped(self) -> None:
        self.assertEqual(agreed("ドドドン", ["ドドン", "ドドン"]), "ドドン")
        self.assertEqual(agreed("バッ", ["ドッ", "ドッ"]), "バッ")
        self.assertEqual(agreed("ぽわわーん", ["ぽわーん", "ぽわわ"]), "ぽわわーん")


class TestDots(unittest.TestCase):
    def test_the_dots_after_a_word_are_counted_on_the_page(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = ocr.sfx = False
        ocr._detect = lambda image: ([(20, 10, 80, 230, 0.9)], [], [])
        ocr._read_text = lambda crop: "王..."
        page = Image.new("RGB", (120, 260), "white")
        page.paste((0, 0, 0), (25, 15, 75, 65))
        for k in range(6):
            page.paste((0, 0, 0), (45, 90 + 22 * k, 55, 100 + 22 * k))
        self.assertEqual(ocr._read_blocks(page)[0][0], "王......")


class TestMergingEffects(unittest.TestCase):
    def test_parts_of_one_big_word_join_but_a_weak_box_does_not_stretch_it(self) -> None:
        boxes = [(768, 223, 1325, 995, .58), (798, 33, 1307, 877, .40), (729, 11, 1307, 1078, .25)]
        self.assertEqual(merge_effects(boxes), [(768, 33, 1325, 995)])

    def test_a_weak_box_clipping_a_sure_one_is_dropped_and_neighbours_stay_apart(self) -> None:
        wide, stray, other = (672, 1099, 908, 1143, .69), (669, 1100, 720, 1259, .38), (100, 100, 150, 200, .30)
        self.assertEqual(sorted(merge_effects([stray, wide, other])), [other[:4], wide[:4]])

    def test_weak_deeply_overlapping_tail_extends_sfx_without_bloating(self) -> None:
        main, tail = (362, 8, 499, 244, .554), (372, 145, 463, 290, .255)
        self.assertEqual(merge_effects([main, tail]), [(362, 8, 499, 290)])
        bloated = (200, 0, 600, 400, .20)                          # > 1.8x area even with high overlap is still dropped
        self.assertEqual(merge_effects([main, bloated]), [main[:4]])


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

    def test_a_doubted_box_round_two_passages_is_parted(self) -> None:
        pair = [(5, 20, 100, 180, .8, 0), (98, 5, 205, 150, .7, 0)]
        big, own = (5, 5, 205, 200, .4, 0), (100, 8, 203, 148, .2, 0)
        self.assertEqual(part_lumps([big, own], pair), [(5, 20, 100, 200, .8, 0), pair[1]])   # one reaches the foot of the whole
        for first in ([big], [(*big[:4], .7, 0), own]):                                  # one detector's word; a sure box
            self.assertEqual(part_lumps(first, pair), first)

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


class TestListedFurigana(unittest.TestCase):
    """The furigana model lists the readings of a block; they still have to be put over the right words."""

    def test_as_many_readings_as_kanji_words_are_laid_over_them_in_turn(self) -> None:
        never = lambda: self.fail("no need to look for positions")
        self.assertEqual(ruby.attach("彼女が俺を好きになる", ["かのじょ おれ", "す"], never),
                         "｜彼女《かのじょ》が｜俺《おれ》を｜好《す》きになる")

    def test_the_strips_are_read_only_when_a_listed_piece_has_no_place(self) -> None:
        text = "ここ最近恋愛にうつつを抜かし過ぎた"
        never = lambda: self.fail("the strips need not be read")
        self.assertEqual(ruby.attach(text, ["さいきん", "れんあい"], never),
                         "ここ｜最近《さいきん》｜恋愛《れんあい》にうつつを抜かし過ぎた")
        # one piece that fits nowhere without them: now they are read, and what only they saw comes along
        seen = "ここ｜最近《さいっさん》｜恋愛《れんあい》にうつつを抜かし｜過《す》ぎた"
        self.assertEqual(ruby.attach(text, ["さいっさん", "れんあい"], lambda: seen), seen)

    def test_the_reading_left_over_replaces_the_one_that_was_misread_at_the_place_left_over(self) -> None:
        seen = "｜全然《げっしょいし》｜進《すす》まなかった"
        self.assertEqual(ruby.attach("全然進まなかった", ["ぜんぜん", "すす"], lambda: seen),
                         "｜全然《ぜんぜん》｜進《すす》まなかった")
        # two places and one word to spare: no telling which, so what was seen stays
        self.assertEqual(ruby.attach("全て進む", ["きょう"], lambda: "｜全《ぜん》て｜進《すす》む"), "｜全《ぜん》て｜進《すす》む")

    def test_with_no_positions_the_dictionary_says_which_kanji_a_reading_belongs_to(self) -> None:
        text = "金はだが借金と利息で貸し二つだからな"
        self.assertEqual(ruby.attach(text, ["かま", "しゃっきん", "か ふた"], lambda: text),
                         "金はだが｜借金《しゃっきん》と利息で｜貸《か》し｜二《ふた》つだからな")
        # a reading the dictionary knows for none of the words is left out, not forced somewhere
        self.assertEqual(ruby.attach("利息と二人", ["ぞう"], lambda: "利息と二人"), "利息と二人")

    def test_a_first_kana_printed_apart_is_joined_to_the_rest_of_its_word(self) -> None:
        text = "例の武闘大会優勝しないと"
        self.assertEqual(ruby.attach(text, ["れい ぶ とうたいかい", "ゆうしょう"],
                                     lambda: "｜例《れい》の｜武闘大会《とうたいかい》｜優勝《ゆうしょう》しないと"),
                         "｜例《れい》の｜武闘大会《ぶとうたいかい》｜優勝《ゆうしょう》しないと")

    def test_a_reading_no_one_can_see_or_look_up_is_not_shown(self) -> None:
        text = "アンゼルから預かりました"
        self.assertEqual(ruby.attach(text, ["いど"], lambda: text), text)
        # printed kana the first method can see are shown even when the dictionary has never heard of them
        self.assertEqual(ruby.attach("強敵だ", ["とも"], lambda: "｜強敵《とも》だ"), "｜強敵《とも》だ")
        # and a reading the dictionary knows needs no second look
        self.assertEqual(ruby.attach(text, ["あず"], lambda: self.fail("looked again")),
                         "アンゼルから｜預《あず》かりました")

    def test_an_authors_own_reading_is_kept_when_a_closer_look_reads_the_same(self) -> None:
        text = "それが理由だ"
        self.assertEqual(ruby.attach(text, ["わけ"], lambda: text, lambda: ["わけ"]), "それが｜理由《わけ》だ")
        # an invented one changes when the model looks again
        self.assertEqual(ruby.attach("預かりました", ["いど"], lambda: "預かりました", lambda: ["けど"]),
                         "預かりました")

    def test_where_the_small_print_stands_places_an_authors_own_reading(self) -> None:
        def attach(text, listed, spots, located=None):
            return ruby.attach(text, listed, lambda: located or text, lambda: listed, lambda: spots)

        # two runs of kanji and one reading: only its place on the page can say which
        self.assertEqual(attach("親友の仇だ", ["ダチ"], [(0, 2)]), "｜親友《ダチ》の仇だ")
        # printed over part of a run, not all of it
        self.assertEqual(attach("固有能力発動", ["ギフト"], [(0, 4)]), "｜固有能力《ギフト》発動")
        # listed kana by kana though it stands over one word
        self.assertEqual(attach("俺の強敵だ", ["と も"], [(2, 4)]), "俺の｜強敵《とも》だ")
        # what the dictionary already placed stays where it is
        self.assertEqual(attach("俺の宿敵だ", ["おれ", "ライバル"], [(0, 1), (2, 4)]),
                         "｜俺《おれ》の｜宿敵《ライバル》だ")
        # pieces already used for one long word are not handed out again
        self.assertEqual(attach("一般女子を全う", ["いっぱん", "じょし", "まつと"], [(0, 4), (5, 6)],
                                "｜一般女子《いっぱんじょし》を｜全《まつと》う"), "｜一般《いっぱん》｜女子《じょし》を｜全《まつと》う")
        # an ordinary reading never costs a second look at the page
        self.assertEqual(ruby.attach("勉強だ", ["べんきょう"], lambda: "勉強だ", None, lambda: self.fail("looked")),
                         "｜勉強《べんきょう》だ")

    def test_katakana_can_stand_over_a_latin_word(self) -> None:
        self.assertEqual(ruby.attach("英VS仏", ["バーサス"], lambda: "英VS仏"), "英｜VS《バーサス》仏")

    def test_all_the_readings_are_weighed_together(self) -> None:
        # one run of kanji, the second of which has no furigana: no chain of rules gets this right
        text = "第一次世界大戦後"
        self.assertEqual(ruby.attach(text, ["だい じ せかい たいせん ご"], lambda: text),
                         "｜第《だい》一｜次世界《じせかい》｜大戦後《たいせんご》")

    def test_a_reading_listed_in_three_pieces_is_put_back_together(self) -> None:
        seen = "｜一般女子中学生《いつぱんじよしちゆうがくせい》として"
        self.assertEqual(ruby.attach("一般女子中学生として", ["いっぱんじょ し ちゅうがくせい"], lambda: seen),
                         "｜一般女子中学生《いっぱんじょしちゅうがくせい》として")

    def test_nothing_listed_leaves_what_the_first_method_found(self) -> None:
        self.assertEqual(ruby.attach("寝る", [], lambda: "｜寝《ね》る"), "｜寝《ね》る")
        self.assertEqual(ruby.attach("うん", [], lambda: "うん"), "うん")

    def test_a_reading_printed_kana_by_kanji_covers_the_word_it_stands_beside(self) -> None:
        # 風 alone can sound かぜ, but the model listed か and ぜ apart and there is small print by the word
        out = ruby.attach("梅も風邪を", ["うめ か ぜ"], lambda: "梅も風邪を", places=lambda: [(0, 1), (2, 4)])
        self.assertEqual(out, "｜梅《うめ》も｜風邪《かぜ》を")

    def test_a_listed_piece_that_is_already_one_reading_is_not_spread_over_the_word(self) -> None:
        out = ruby.attach("風邪を", ["かぜ"], lambda: "風邪を", places=lambda: [(0, 2)])
        self.assertEqual(out, "｜風《かぜ》邪を")

    def test_a_word_the_dictionary_cannot_read_starts_where_the_small_print_starts(self) -> None:
        # 日 has no reading に, so only the strips speak for にほん: 本 and 日本 must not come out even
        out = ruby.attach("日本負担", ["にほん ふたん"], lambda: "｜日本負担《にほんふたん》")
        self.assertEqual(out, "｜日本《にほん》｜負担《ふたん》")

    def test_the_reading_of_a_word_the_reader_missed_is_not_glued_onto_its_neighbour(self) -> None:
        # はんりゅう belongs to 韓流, read here as 静流; 交 alone must not take it for starting where the strip does
        out = ruby.attach("交流", ["はんりゅう こうりゅう"], lambda: "｜交流《こうりゅう》")
        self.assertEqual(out, "｜交流《こうりゅう》")

    def test_a_kana_left_over_goes_to_the_last_kanji_when_the_pieces_are_one_each(self) -> None:
        # 染 is not known to sound じみ, but three pieces were listed for the three kanji of the word
        out = ruby.attach("幼馴染", ["おさな な じみ"], lambda: "幼馴染", places=lambda: [(0, 3)])
        self.assertEqual(out, "｜幼馴染《おさななじみ》")

    def test_the_strips_can_stand_in_when_no_small_print_is_measured(self) -> None:
        # as on a real page: nothing found by shape, but the strip beside the word ends in the left-over piece
        out = ruby.attach("幼馴染", ["おさな な じみ"], lambda: "｜幼馴染《おさなっなじみ》", places=lambda: [])
        self.assertEqual(out, "｜幼馴染《おさななじみ》")
        out = ruby.attach("幼馴染", ["おさな な じみ"], lambda: "｜幼馴《おさなな》染", places=lambda: [])
        self.assertEqual(out, "｜幼馴染《おさななじみ》")            # the word list knows the whole word

    def test_a_kana_left_over_goes_to_the_first_kanji_when_the_rest_are_taken(self) -> None:
        # 伊 is not known to sound だ, while 達 can sound て
        out = ruby.attach("伊達イノハ", ["だ て"], lambda: "伊達イノハ", places=lambda: [(0, 2)])
        self.assertEqual(out, "｜伊達《だて》イノハ")
        out = ruby.attach("伊達イノハ", ["だ て"], lambda: "｜伊達《だて》イノハ", places=lambda: [])
        self.assertEqual(out, "｜伊達《だて》イノハ")
        out = ruby.attach("伊達イノハ", ["だ て"], lambda: "伊｜達《て》イノハ", places=lambda: [])
        self.assertEqual(out, "｜伊達《だて》イノハ")               # the word list knows the whole word

    def test_exact_tie_prefers_adjacent_piece_and_closer_recovers_dropped_voicing(self) -> None:
        text = "もう二次元には戻れなくしてあげよっか?"
        # Mức 1: 元 can read both げん and もと; on an exact tie, take adjacent げん instead of skipping to もと
        self.assertEqual(ruby.attach(text, ["に じ げん", "もと"], lambda: text),
                         "もう｜二次元《にじげん》には戻れなくしてあげよっか?")
        # Mức 2: closer look reads もど -> recovers 戻《もど》
        self.assertEqual(ruby.attach(text, ["に じ げん", "もと"], lambda: text, lambda: ["に じ げん", "もど"]),
                         "もう｜二次元《にじげん》には｜戻《もど》れなくしてあげよっか?")
        # Never invents dakuten when closer look still does not read もど
        self.assertEqual(ruby.attach(text, ["に じ げん", "もと"], lambda: text, lambda: ["に じ げん", "もと"]),
                         "もう｜二次元《にじげん》には戻れなくしてあげよっか?")

    def test_confirmed_leftover_ateji_attaches_to_sole_bare_kanji_in_gap(self) -> None:
        # 18.jpg #3: キャンセル missed by spots because background line bridged columns 2 and 3
        text = "この魔法式危ないから一応解呪しておくの"
        listed = ["ま ほうしき", "あぶ いちおう", "キャンセル"]
        self.assertEqual(ruby.attach(text, listed, lambda: text, lambda: listed, lambda: [(2, 5)]),
                         "この｜魔法式《まほうしき》｜危《あぶ》ないから｜一応《いちおう》｜解呪《キャンセル》しておくの")
        # Not confirmed by 2x closer look -> stays bare
        self.assertEqual(ruby.attach(text, listed, lambda: text, lambda: ["ま ほうしき", "あぶ いちおう"], lambda: [(2, 5)]),
                         "この｜魔法式《まほうしき》｜危《あぶ》ないから｜一応《いちおう》解呪しておくの")
        # Hiragana ateji in a multi-word block works under the same 1-to-1 rule
        self.assertEqual(ruby.attach("俺の強敵だ", ["おれ", "とも"], lambda: "俺の強敵だ", lambda: ["おれ", "とも"], lambda: []),
                         "｜俺《おれ》の｜強敵《とも》だ")
        # Ambiguous (two bare kanji stretches in the same gap) -> untouched
        self.assertEqual(ruby.attach("親友の仇だ", ["ダチ"], lambda: "親友の仇だ", lambda: ["ダチ"], lambda: []),
                         "親友の仇だ")
        # Kana already written in the main text is never treated as ateji
        self.assertEqual(ruby.attach("生徒会にも!", ["にも"], lambda: "生徒会にも!", lambda: ["にも"], lambda: []),
                         "生徒会にも!")

    def test_who_a_name_is_stands_over_the_whole_name(self) -> None:
        for text, closer, marked in (("のよ...せい子", ["私"], "のよ...｜せい子《私》"), ("のよ...せい子", [], "のよ...せい子"),
                                     ("私はせい子", ["私"], "私はせい子")):
            with self.subTest(text=text, closer=closer):
                self.assertEqual(ruby.attach(text, ["私"], lambda text=text: text, lambda closer=closer: closer, lambda: []), marked)

    def test_katakana_gloss_on_multiple_spots_prefers_dictionary_known_word(self) -> None:
        # Chap 41 004.jpeg #8: both 中山 and 吸収 appear in spots, but only 中山 reads ナカヤマ
        text = "そもそもどうやって中山に吸収させれば..."
        self.assertEqual(ruby.attach(text, ["ナカヤマ"], lambda: text, places=lambda: [(9, 11), (12, 14)]),
                         "そもそもどうやって｜中山《ナカヤマ》に吸収させれば...")
        # A real ateji gloss on its spotted word (confirmed by closer look) still beats a bare dictionary match outside spots
        self.assertEqual(ruby.attach("超能力の力", ["チカラ"], lambda: "超能力の力", again=lambda: ["チカラ"], places=lambda: [(0, 3)]),
                         "｜超能力《チカラ》の力")

    def test_unsure_box_over_surer_rows_gives_way_to_them(self) -> None:
        rows = [(310, 100 * n, 600, 100 * n + 60, 0.6, 0) for n in range(1, 5)]
        lump, sure = (320, 90, 1070, 470, 0.39, 0), (320, 90, 1070, 470, 0.8, 0)
        self.assertEqual(drop_lumps([lump], rows), [])
        self.assertEqual(drop_lumps([sure], rows), [sure])                         # the first detector is surer
        self.assertEqual(drop_lumps([lump], rows[:2]), [lump])                     # two pieces of one block
        self.assertEqual(drop_lumps([lump], [rows[0]] * 3), [lump])                # one place found three times
        effect = (*lump[:5], 1)
        self.assertEqual(drop_lumps([effect], rows), [effect])

    def test_a_passage_seen_twice_keeps_its_snug_box(self) -> None:
        loose, snug, tall = (86, 253, 246, 570, 0.93, 0), (109, 279, 231, 545, 0.74, 0), (110, 141, 234, 551, 0.56, 0)
        self.assertEqual(seen_twice([tall, snug], loose), snug)
        self.assertIsNone(seen_twice([(109, 279, 160, 545, 0.74, 0), (170, 279, 231, 545, 0.7, 0)], loose))      # two pieces
        self.assertIsNone(seen_twice([(109, 279, 160, 545, 0.74, 0), tall], loose))            # the surest has one column
        self.assertIsNone(seen_twice([tall, snug], (86, 180, 246, 570, 0.93, 0)))              # a heading above it

    def test_a_box_takes_in_the_letter_its_edge_cuts(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[60:90, 60:90] = page[100:130, 60:90] = 0
        page[128:290, 95:97] = 0                                                               # a line running on
        self.assertEqual(whole_letters(page, (55, 55, 98, 124), []), (55, 55, 98, 131))
        self.assertEqual(whole_letters(page, (55, 55, 98, 124), [(50, 126, 100, 160)]), (55, 55, 98, 126))
        self.assertEqual(whole_letters(page, (55, 55, 98, 95), []), (55, 55, 98, 95))

    def test_a_reading_seen_over_more_than_the_word_keeps_its_marks(self) -> None:
        given, plain = "｜沢辺《さわべ》｜有司《ゆうじ》", lambda text: text
        self.assertEqual(ruby.settle(given, lambda _: "｜沢辺有司《ベゆうじ》", plain), given)                 # a name, not 有司 ゆうし
        self.assertEqual(ruby.settle("｜完璧《かんべき》", lambda _: "｜完璧《かんぺき》", plain), "｜完璧《かんぺき》")

    def test_a_name_of_ones_is_no_dash(self) -> None:
        for given, wanted in (("｜金田《きんだ》――一｜探偵《いちはじめ》です", "｜金田《きんだ》｜一一《いちはじめ》探偵です"),
                              ("金田ー｜探偵《いち》", "金田｜一《いち》探偵"), ("本当――｜一番《いちばん》", "本当――｜一番《いちばん》"),
                              ("本当――｜探偵《たんてい》", "本当――｜探偵《たんてい》")):
            self.assertEqual(ruby.ones_not_dashes(given), wanted)

    def test_the_speaker_is_a_word_of_its_own(self) -> None:
        for given, wanted in (("あの｜日俺《ひおれ》の", "あの｜日《ひ》｜俺《おれ》の"), ("｜私怖《わたしこわ》い", "｜私《わたし》｜怖《こわ》い"),
                              ("｜私達《わたしたち》", "｜私達《わたしたち》"), ("｜私立《しりつ》", "｜私立《しりつ》"), ("ある｜日彼女《ひかのじょ》", "ある｜日《ひ》｜彼女《かのじょ》"), ("｜彼女達《かのじょたち》", "｜彼女達《かのじょたち》"), ("｜俺《おれ》", "｜俺《おれ》")):
            self.assertEqual(ruby.part_pronouns(given), wanted)

    def test_furigana_seam_does_not_cut_a_word(self) -> None:
        for given, wanted in (
            ("この｜人漫《ひとまん》｜画好《がず》きの", "この｜人《ひと》｜漫画好《まんがず》きの"),
            ("｜小一《こいち》｜時間《じかん》", "｜小一時間《こいちじかん》"),                  # one word: joined
            ("｜大人《だいにん》｜気漫画《きまんが》", "｜大人気《だいにんき》｜漫画《まんが》"),
            ("｜今日《きょう》｜学校《がっこう》", "｜今日《きょう》｜学校《がっこう》"),        # whole words already
            ("｜人漫《ひとまん》と｜画好《がず》", "｜人漫《ひとまん》と｜画好《がず》"),        # not side by side
        ):
            self.assertEqual(ruby.mend_seams(given), wanted)

    def test_furigana_read_right_is_laid_over_the_right_word(self) -> None:
        for text, listed, closer, print_at, wanted in (
            ("黒川弥生様!", "くろ かわ や よい さま", "くろ かわ や よ い さま", [(0, 5)],
             "｜黒川《くろかわ》｜弥生《やよい》｜様《さま》!"),                                   # 弥生 is said as a word
            ("超ストイックな憑依型声優「声本優奈」", "ちょう ひょういがたせいゆうこえもとゆうな", "ちょう ひょういがたせいゆうこえもと ゆうな",
             [(0, 1)], "｜超《ちょう》ストイックな｜憑依型声優《ひょういがたせいゆう》「｜声本優奈《こえもとゆうな》」"),   # one piece, two words
            ("となりの底辺高校の生意気ギャル", "クソビッチ", "クソビッチ", [(10, 11), (12, 15)],
             "となりの底辺高校の｜生意気《クソビッチ》ギャル"),                          # the author's word for all of it
            ("博多の警察病院なら", "はかた けいざつびょういん", "はかた けいさつびょういん", [(0, 2), (3, 7)],
             "｜博多《はかた》の｜警察病院《けいさつびょういん》なら"),                   # marks the closer look puts right
            ("スマホにDLしたよ", "タウンロード", "ダウンロード", [], "スマホに｜DL《ダウンロード》したよ"),
        ):
            got = ruby.attach(text, listed.split(), lambda t=text: t, lambda c=closer: c.split(), lambda p=print_at: p)
            self.assertEqual(got, wanted)

    def test_one_kana_over_a_long_word_is_not_believed_twice(self) -> None:
        self.assertEqual(ruby.attach("独裁化", ["な"], lambda: "独裁化", lambda: ["な"], lambda: []), "独裁化")

    def test_a_small_tsu_the_listing_dropped_is_taken_from_a_look_that_saw_it(self) -> None:
        # the closer look saw it
        out = ruby.attach("覆さ", ["くがえ"], lambda: "覆さ", lambda: ["くつがえ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "｜覆《くつがえ》さ")
        # only the strips saw it
        out = ruby.attach("仰る", ["おしゃ"], lambda: "｜仰《おっしゃ》る", lambda: ["おしゃ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "｜仰《おっしゃ》る")
        # nothing saw it: what was listed stays, nothing is made up
        out = ruby.attach("仰る", ["おつじゃ"], lambda: "｜仰《おっしゃ》る", lambda: ["おしゃ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "｜仰《おっしゃ》る")          # a voicing mark too many, and the strips saw none
        out = ruby.attach("仰る", ["おつじゃ"], lambda: "仰る", lambda: ["おしゃ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "仰る")                       # no other look saw it: never made up
        out = ruby.attach("仰る", ["おしゃ"], lambda: "仰る", lambda: ["おしゃ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "｜仰《おしゃ》る")

    def test_a_reading_with_print_beside_it_is_still_corrected_by_a_better_look(self) -> None:
        # one listed piece a kanji: the print stands for it, and the closer look has the kana it dropped
        out = ruby.attach("完璧", ["かん", "き"], lambda: "完璧", lambda: ["かんべき"], places=lambda: [(0, 2)])
        self.assertEqual(out, "｜完璧《かんべき》")
        out = ruby.attach("出来る", ["て", "き"], lambda: "｜出来《でさ》る", lambda: ["でき"], places=lambda: [(0, 2)])
        self.assertEqual(out, "｜出来《でき》る")
        # only the strip over the two kanji saw the voicing: き is not left on 来 alone
        out = ruby.attach("出来たら", ["て", "き"], lambda: "｜出来《でき》たら", lambda: ["て", "き"], places=lambda: [])
        self.assertEqual(out, "｜出来《でき》たら")
        # the closer look agrees with the author's own reading: it stays
        out = ruby.attach("風邪", ["か", "ぜ"], lambda: "風邪", lambda: ["かぜ"], places=lambda: [(0, 2)])
        self.assertEqual(out, "｜風邪《かぜ》")

    def test_the_number_is_taken_in_when_the_reading_is_for_it_and_the_counter_together(self) -> None:
        self.assertEqual(ruby.attach("1人で", ["ひとり"], lambda: "1人で"), "｜1人《ひとり》で")

    def test_the_closer_look_settles_the_voicing_marks_it_reads_as_the_dictionary_does(self) -> None:
        out = ruby.attach("人生", ["しんせい"], lambda: "｜人生《しんせい》", lambda: ["じんせい"], places=lambda: [(0, 2)])
        self.assertEqual(out, "｜人生《じんせい》")

    def test_the_closer_look_reading_a_word_kanji_by_kanji_covers_all_of_it(self) -> None:
        out = ruby.attach("発売中", ["はっぱいちゅう"], lambda: "発｜売中《はっぱいちゅう》", lambda: ["はつ ばい ちゅう"],
                          places=lambda: [(0, 3)])
        self.assertEqual(out, "｜発売中《はつばいちゅう》")

    def test_the_box_takes_in_small_print_that_touches_the_column(self) -> None:
        gray = np.full((300, 200), 255, np.uint8)
        for top in (20, 100, 180):                                   # two columns of square letters
            for left, wide in ((60, 40), (10, 36)):
                gray[top:top + 44, left:left + wide] = 0
                gray[top + 10:top + 34, left + 9:left + wide - 9] = 255
        gray[30:52, 100:108] = 0                                     # furigana touching the right one
        self.assertGreaterEqual(ruby.box_with_furigana(gray, (6, 16, 102, 228), "｜匹《ぴき》")[2], 108)

    def test_a_misread_reading_gives_way_to_what_the_closer_look_saw(self) -> None:
        out = ruby.attach("限り", ["かなら"], lambda: "限り", lambda: ["かぎ"], places=lambda: [(0, 1)])
        self.assertEqual(out, "｜限《かぎ》り")

    def test_as_many_readings_as_kanji_go_to_each_word_by_its_length(self) -> None:
        never = lambda: self.fail("no need to look for positions")
        self.assertEqual(ruby.attach("第10話成績ピンチ、恋のさが!", ["だい", "わ せい せき こい"], never),
                         "｜第《だい》10｜話《わ》｜成績《せいせき》ピンチ、｜恋《こい》のさが!")

    def test_when_the_model_sees_nothing_it_is_shown_the_block_larger(self) -> None:
        ocr = LocalOcr()
        ocr.sfx = False
        ocr._detect = lambda image: ([(50, 20, 90, 180, 0.9)], [], [])
        ocr._read_text = lambda crop: "寝る"
        asked = []
        ocr._furi = mock.Mock(running=True, readings=lambda crop: asked.append(crop.size) or ([] if len(asked) < 2 else ["ね"]))
        self.assertEqual(ocr._read_blocks(Image.new("RGB", (200, 200), "white"))[0][0], "｜寝《ね》る")
        self.assertEqual(asked[1], (2 * asked[0][0], 2 * asked[0][1]))

    def test_a_block_of_two_horizontal_lines_is_shown_with_the_room_above_it(self) -> None:
        # twice as wide as tall: not one flat line, but its readings still stand above it and were cut off
        ocr = LocalOcr()
        ocr.sfx = False
        ocr._detect = lambda image: ([(30, 100, 190, 180, 0.9)], [], [])
        ocr._read_text = lambda crop: "会計"
        ocr._furi = mock.Mock(running=True, readings=lambda crop: ["かいけい"] if crop.height > 0.6 * crop.width else [],   # enlarging keeps the shape
                              text=lambda crop: "会計")
        self.assertEqual(ocr._read_blocks(Image.new("RGB", (220, 220), "white"))[0][0], "｜会計《かいけい》")

    def test_the_app_asks_the_model_about_each_block(self) -> None:
        ocr = LocalOcr()
        ocr.sfx = False
        ocr._detect = lambda image: ([(50, 20, 90, 180, 0.9)], [], [])
        ocr._read_text = lambda crop: "寝る"
        asked = []
        ocr._furi = mock.Mock(running=True, readings=lambda crop: asked.append(crop.size) or ["ね"])
        self.assertEqual(ocr._read_blocks(Image.new("RGB", (200, 200), "white"))[0][0], "｜寝《ね》る")
        self.assertEqual(len(asked), 1)

    def test_the_graphics_built_into_the_processor_is_not_taken(self) -> None:
        listing = "Available devices:\n  Vulkan0: AMD Radeon(TM) Graphics (12240 MiB)\n  Vulkan1: NVIDIA GeForce RTX 3070 Laptop GPU (8020 MiB)\n"
        self.assertEqual(pick_device(listing, "NVIDIA GeForce RTX 3070 Laptop GPU"), "Vulkan1")
        self.assertEqual(pick_device(listing, ""), "")


@unittest.skipUnless(shutil.which("node"), "node runs the page's script")
class TestKanaOverTheirKanji(unittest.TestCase):
    def test_a_reading_is_cut_only_where_the_kanji_can_be_read_that_way(self) -> None:
        web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
        cases = [("魔王", "まおう"), ("話成績", "わせいせき"), ("学校", "がっこう"), ("人々", "ひとびと"), ("勉強", "ベンキョウ"),
                 ("今日", "きょう"), ("真面目", "まじめ"), ("女の人", "リリさん"), ("王", "おう"),
                 ("六楔臣", "ろくけつしん"), ("六楔臣", "ろくけっしん"), ("楔臣", "けつしん"), ("六楔", "ろくけつ"),
                 ("伊達", "だて"), ("1人", "ひとり"), ("六楔楔", "ろくけつけつ")]
        script = "".join((web / name).read_text(encoding="utf-8") for name in ("readings.js", "furigana.js"))
        script += f"process.stdout.write(JSON.stringify({json.dumps(cases)}.map(c => FURIGANA.split(...c))))"
        done = subprocess.run(["node"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(json.loads(done.stdout), [["ま", "おう"], ["わ", "せい", "せき"], ["がっ", "こう"], ["ひと", "びと"],
                                                   ["ベン", "キョウ"], None, None, None, None,
                                                   ["ろく", "けつ", "しん"], ["ろく", "けっ", "しん"], ["けつ", "しん"], ["ろく", "けつ"],
                                                   None, None, None], done.stderr)


class TestIdleFurigana(unittest.TestCase):
    def test_the_model_is_shut_down_after_a_quiet_spell_but_not_while_in_use(self) -> None:
        ocr = LocalOcr()
        ocr._furi = mock.Mock(running=True)
        with mock.patch("mofu.core.local_ocr.FURIGANA_IDLE_SECONDS", 0.6):
            ocr._furigana_used()
            time.sleep(0.35)
            ocr._furigana_used()                         # still being read from
            time.sleep(0.35)
            ocr._furi.close.assert_not_called()
            time.sleep(0.9)
        ocr._furi.close.assert_called_once_with()

    def test_job_object_failure_logs_and_closes_handle(self) -> None:
        from mofu.core.furi_model import FuriganaModel, _end_with_this_program

        with tempfile.TemporaryDirectory() as tmp:
            kernel = mock.Mock()
            kernel.CreateJobObjectW.return_value = 1234
            kernel.SetInformationJobObject.return_value = 1
            kernel.AssignProcessToJobObject.return_value = 0
            process = mock.Mock(_handle=99, spec=["_handle", "poll"])
            process.poll.return_value = 0
            with mock.patch.dict(os.environ, {"MOFU_DATA": tmp}), \
                    mock.patch("mofu.core.furi_model._kernel32", return_value=kernel), \
                    mock.patch("mofu.core.furi_model.ctypes.get_last_error", return_value=5), \
                    mock.patch("mofu.core.furi_model.sys.platform", "win32"):
                _end_with_this_program(process)
                kernel.CloseHandle.assert_called_once_with(1234)
                self.assertFalse(hasattr(process, "_job"))
                log = (Path(tmp) / "furi.log").read_text(encoding="utf-8")
                self.assertIn("AssignProcessToJobObject failed (error=5)", log)

                kernel.reset_mock()
                kernel.AssignProcessToJobObject.return_value = 1
                _end_with_this_program(process)
                self.assertEqual(process._job, 1234)
                model = FuriganaModel(Path(tmp))
                model._process = process
                model.close()
                kernel.CloseHandle.assert_called_once_with(1234)
                self.assertIsNone(process._job)


class TestMemory(unittest.TestCase):
    def test_the_app_asks_only_for_what_it_uses_and_the_numbers_never_look_equal(self) -> None:
        self.assertIsNone(LocalOcr().use_gpu)               # decided by the memory free at loading time
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=12.0):
            self.assertTrue(LocalOcr()._card_wanted())
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=4.0):
            self.assertFalse(LocalOcr()._card_wanted())
            self.assertTrue(LocalOcr(use_gpu=True)._card_wanted())
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=2.1):
            check_memory()
        with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=1.97):
            with self.assertRaisesRegex(NotEnoughMemoryError, r"1\.9 GB.*2\.0 GB"):
                check_memory()


class TestFurigana(unittest.TestCase):
    def test_strips_over_one_word_are_joined_from_the_top(self) -> None:
        marked = ruby.mark("いくら前世の", [((3, 5), 90, "せ"), ((3, 5), 40, "ぜん")])
        self.assertEqual(marked, "いくら｜前世《ぜんせ》の")

    def test_a_strip_lands_on_the_kanji_at_its_height(self) -> None:
        # one column of 20 px cells: 私 / は / 学 / 生
        column = (100, 0, 120, 80)
        self.assertEqual(ruby.place("私は学生", [column], [4], (122, 42, 130, 78), 0), (2, 4))
        self.assertEqual(ruby.place("私は学生", [column], [4], (122, 2, 130, 18), 0), (0, 1))

    def test_speed_lines_behind_big_letters_do_not_hide_the_furigana(self) -> None:
        gray = np.full((340, 1400), 255, np.uint8)
        for top in (20, 120, 220):
            gray[top:top + 90, 50:140] = 0                          # three big characters
            gray[top + 15:top + 75, 62:128] = 255                   # open inside, as letters are
            for y in range(top + 10, top + 70, 22):
                gray[y:y + 18, 146:166] = 0                         # their small kana
        for y in range(8, 330, 9):
            gray[y, 30:48] = 0                                      # slivers of speed lines
        for y in (114, 214):
            gray[y, 138:146] = 0                                    # these bridge the letters and the kana
        columns, small = ruby.strips(gray, (44, 18, 144, 312))
        self.assertEqual(len(columns), 1)
        self.assertTrue(small)

    @staticmethod
    def _row_of_letters() -> np.ndarray:
        gray = np.full((220, 420), 255, np.uint8)
        for left in (50, 150, 250):
            gray[60:150, left:left + 90] = 0                        # three characters in a row
            gray[75:135, left + 12:left + 78] = 255
        for left in (58, 80, 102):
            gray[34:52, left:left + 18] = 0                         # small kana above the first
        return gray

    def test_furigana_above_a_horizontal_line_is_read_the_right_way_up(self) -> None:
        gray = self._row_of_letters()
        seen = []
        text = ruby.annotate(Image.fromarray(gray).convert("RGB"), gray, (50, 56, 340, 154), "学校へ",
                             lambda crop: seen.append(crop.size) or "がく")
        self.assertEqual(text, "｜学校《がく》へ")
        self.assertGreater(seen[-1][0], seen[-1][1])                # the strip is handed over lying flat

    def test_marks_that_are_no_reading_are_left_out(self) -> None:
        gray = self._row_of_letters()
        page = Image.fromarray(gray).convert("RGB")
        for junk, text in (("ー", "学校へ"), ("ーン", "学校へ"), ("カ", "学校へ"), ("がく", "?!へ")):
            if junk == "がく":
                self.assertNotIn("?《", ruby.annotate(page, gray, (50, 56, 340, 154), "?!?", lambda crop, junk=junk: junk))
            else:
                self.assertEqual(ruby.annotate(page, gray, (50, 56, 340, 154), text, lambda crop, junk=junk: junk), text)
        self.assertEqual(ruby.annotate(page, gray, (50, 56, 340, 154), "学校へ", lambda crop: "・がく"), "｜学校《がく》へ")

    def test_a_reading_stays_inside_the_column_it_stands_beside(self) -> None:
        # "ここ最近" on the right, "恋愛に" on the left with its kana: the four kanji run on in the text
        page = Image.new("RGB", (100, 100), "white")
        columns = [(60, 0, 80, 80), (30, 0, 50, 60)]
        with mock.patch.object(ruby, "strips", return_value=(columns, [((52, 2, 58, 38), 1)])):
            text = ruby.annotate(page, np.asarray(page.convert("L")), (30, 0, 80, 80), "ここ最近恋愛に",
                                 lambda crop: {0: "ここ最近", 1: "恋愛に"}.get(0 if crop.size == (24, 86) else
                                                                           1 if crop.size == (24, 66) else 2, "れんあい"))
        self.assertEqual(text, "ここ最近｜恋愛《れんあい》に")

    def test_kana_touching_a_column_are_found(self) -> None:
        gray = np.full((200, 200), 255, np.uint8)
        gray[10:190, 120:163] = 0
        gray[10:190, 151:163] = 255
        gray[20:90, 151:163] = 0                                    # kana stuck to the side of a column
        column, [rect] = ruby._stuck(gray, (120, 10, 163, 190), 30.0)
        self.assertLessEqual(column[2], 152)
        self.assertLessEqual(abs(rect[1] - 20) + abs(rect[3] - 90) + abs(rect[2] - 163), 2)
        self.assertIsNone(ruby._stuck(gray, (70, 10, 100, 190), 30.0))

    def test_regroup_does_not_slice_column_with_right_strip_or_false_narrow_baseline(self) -> None:
        gray = np.full((200, 200), 255, np.uint8)
        gray[10:190, 140:161] = 0                                   # narrow hiragana col (w=21)
        gray[10:190, 100:120] = 0                                   # kanji body left of internal gutter (w=20)
        gray[20:90, 122:130] = 0                                    # right stroke split by white col at 120..121 (total w=30)
        gray[10:70, 132:138] = 0                                    # existing detached furigana strip beside right edge
        gray[10:190, 60:84] = 0                                     # col 2 (w=24 in 3-col; below 1.3*21=27.3)
        gray[10:190, 20:49] = 0                                     # normal kanji col (w=29)

        def read_col(rect: tuple[int, int, int, int]) -> str:
            return {140: "そもそも", 100: "中山に吸収", 60: "どうやって", 20: "させれば"}.get(rect[0], "中山に吸収")

        read_col.gray = gray

        # 3-col layout (usual=21): col 100..130 already has right-side strip 132..138 -> must not be cut
        cols, _, placed = ruby._regroup(
            [(140, 10, 161, 190), (100, 10, 130, 190), (60, 10, 84, 190)],
            [((132, 10, 138, 70), 1)],
            "そもそも中山に吸収どうやって",
            read_col,
        )
        self.assertEqual(cols[1], (100, 10, 130, 190))
        self.assertEqual(placed, [((132, 10, 138, 70), 1)])

        # 4-col layout: one narrow col (w=21) must not make w=30 look >= 1.3x usual even without strips
        gray[10:190, 60:89] = 0
        cols4, _, placed4 = ruby._regroup(
            [(140, 10, 161, 190), (100, 10, 130, 190), (60, 10, 89, 190), (20, 10, 49, 190)],
            [],
            "そもそもどうやって中山に吸収させれば",
            read_col,
        )
        self.assertEqual(cols4[1], (100, 10, 130, 190))
        self.assertEqual(placed4, [])

    def test_what_the_reader_makes_of_a_strip_is_cleaned(self) -> None:
        self.assertEqual([ruby.clean(r) for r in ("れん・あい...", r"\き", "LA'うちゅう", "!)")], ["れんあい", "き", "", ""])
        for text, junk in (("気出す", "ドイイイ"), ("なやつ", "っ"), ("なって", "フー")):
            self.assertEqual(ruby.mark(text, [((1, 2), 0, junk)]), text)
        self.assertEqual(ruby.mark("筆で", [((0, 1), 0, "ぺん")]), "｜筆《ぺん》で")          # never rewritten

    def test_a_p_sound_is_changed_only_if_the_reader_itself_mostly_sees_the_other_mark(self) -> None:
        page = Image.new("RGB", (60, 120), "white")
        for later, expected in (("べん", "べん"), ("ぺん", "ぺん")):
            seen = ruby._second_looks(page, (20, 20, 32, 80), False, "ぺん", lambda crop, later=later: later)
            self.assertEqual(seen, expected)

    def test_a_blank_page_has_no_strips(self) -> None:
        self.assertEqual(ruby.strips(np.full((100, 100), 255, np.uint8), (10, 10, 60, 90)), ([], []))

    def test_box_with_furigana_grows_to_enclose_vertical_and_horizontal_readings(self) -> None:
        gray = np.full((340, 260), 255, np.uint8)
        for top in (20, 120, 220):
            gray[top:top + 80, 46:104] = 0
            gray[top + 14:top + 66, 56:94] = 255
        for y in range(130, 190, 20):
            gray[y:y + 15, 118:136] = 0                             # vertical furigana on the right
        box = (40, 18, 110, 302)
        # untouched when text has no kanji to carry a reading; with one, grown even though nothing was read
        self.assertEqual(ruby.box_with_furigana(gray, box, "ほしいもの"), box)
        self.assertGreaterEqual(ruby.box_with_furigana(gray, box, "欲しいもの")[2], 136)
        grown = ruby.box_with_furigana(gray, box, "｜欲《ほ》しいもの")
        self.assertGreaterEqual(grown[2], 136)
        # never crosses halfway into a neighbour on the right
        clamped = ruby.box_with_furigana(gray, box, "｜欲《ほ》しいもの", neighbours=[(140, 18, 200, 302)])
        self.assertLessEqual(clamped[2], 125)

        hgray = self._row_of_letters()
        hbox = (50, 56, 340, 154)
        hgrown = ruby.box_with_furigana(hgray, hbox, "｜学校《がく》へ")
        self.assertLessEqual(hgrown[1], 32)

        # Tight single-column box where glyph width ≈ box width (e.g. 律子)
        tgray = np.full((140, 120), 255, np.uint8)
        tgray[12:58, 10:58] = 0
        tgray[20:50, 18:50] = 255
        tgray[64:110, 11:58] = 0
        tgray[72:102, 19:50] = 255
        tgray[16:105, 62:74] = 0                                   # small furigana right beside x2=58
        tgrown = ruby.box_with_furigana(tgray, (10, 10, 58, 112), "｜律子《りつこ》")
        self.assertGreaterEqual(tgrown[2], 74)

    def test_the_box_of_two_horizontal_lines_grows_upward_to_its_readings(self) -> None:
        gray = np.full((220, 300), 255, np.uint8)
        for top in (60, 130):                                        # two lines of large letters
            for left in (40, 92, 144, 196):
                gray[top:top + 48, left:left + 44] = 0
                gray[top + 10:top + 38, left + 10:left + 34] = 255
        for left in range(48, 230, 22):
            gray[38:50, left:left + 14] = 0                          # furigana above the first line
        box = (36, 58, 244, 180)                                     # wider than tall, not one flat line
        self.assertLessEqual(ruby.box_with_furigana(gray, box, "｜会計《かいけい》照井")[1], 38)

    def test_half_strips_finds_furigana_when_lower_strokes_bridge_the_gap(self) -> None:
        gray = np.full((260, 140), 255, np.uint8)
        for top in (15, 70, 140, 195):
            gray[top:top + 42, 20:62] = 0
            gray[top + 10:top + 32, 30:52] = 255
        for top in (22, 76):
            gray[top:top + 16, 72:86] = 0
        gray[205:213, 60:78] = 0                                     # stroke in lower half bridging the column gap
        columns, small = ruby.strips(gray, (16, 12, 70, 245))
        self.assertEqual(len(columns), 1)
        self.assertLessEqual(columns[0][1], 20)
        self.assertGreaterEqual(columns[0][3], 230)
        self.assertEqual(len(small), 2)
        self.assertEqual(ruby.strips(gray, (16, 12, 70, 245), allow_half=False)[1], [])

        speck = gray.copy()
        speck[20:95, 70:90] = 255                                    # remove real kana; leave only a tiny 6x7 speck
        speck[25:32, 72:78] = 0
        self.assertEqual(ruby.strips(speck, (16, 12, 70, 245))[1], [])

        # Two columns bridged at the bottom so the whole box looks like 1 column: must not map a 2-col half onto it
        two = np.full((260, 160), 255, np.uint8)
        for left in (20, 80):
            for top in (15, 70, 140, 195):
                two[top:top + 42, left:left + 42] = 0
                two[top + 10:top + 32, left + 10:left + 32] = 255
        two[22:38, 65:76] = 0
        two[242:248, 56:86] = 0
        self.assertEqual(ruby.strips(two, (16, 12, 130, 255))[1], [])

    def test_halftone_dots_do_not_hide_furigana_in_spots_or_box_with_furigana(self) -> None:
        gray = np.full((200, 160), 255, np.uint8)
        for top in (15, 70, 125):
            gray[top:top + 42, 24:66] = 0
            gray[top + 10:top + 32, 34:56] = 255
        for top in (22, 76):
            gray[top:top + 16, 72:86] = 0
        for y in range(15, 165, 4):
            for x in range(66, 95, 4):
                patch = gray[y:y + 2, x:x + 2]
                patch[patch == 255] = 180
        page = Image.fromarray(gray).convert("RGB")
        self.assertEqual(ruby.spots(page, gray, (20, 12, 70, 175), "伊達です", lambda crop: "伊達です"), [(0, 2)])
        self.assertGreaterEqual(ruby.box_with_furigana(gray, (20, 12, 70, 175), "｜伊達《だて》です")[2], 86)

    def test_wide_horizontal_box_does_not_trigger_single_vertical_column_fallbacks(self) -> None:
        gray = np.full((180, 280), 255, np.uint8)
        for top in (30, 90):
            for left in (30, 75, 120, 165):
                gray[top:top + 40, left:left + 40] = 0
                gray[top + 10:top + 30, left + 10:left + 30] = 255
            gray[top + 18:top + 22, 68:168] = 0                     # joins row into one wide horizontal ink run
        gray[25:140, 212:232] = 180                                 # halftone turning to ink when threshold > 140
        gray[30:50, 232:246] = 0                                    # kana-sized decorative mark outside x2
        box = (20, 20, 220, 140)
        page = Image.fromarray(gray).convert("RGB")
        self.assertEqual(ruby._raw_single_strips(gray, box), ([], []))
        self.assertEqual(ruby._half_strips(gray, box, [(28, 30, 205, 130)]), [])
        self.assertEqual(ruby.spots(page, gray, box, "生徒会にも穴はある!", lambda crop: "生徒会にも穴はある!"), [])
        self.assertEqual(ruby.box_with_furigana(gray, box, "生徒会にも穴はある!"), box)

    def test_box_with_furigana_expands_over_stuck_furigana_via_valley_cut(self) -> None:
        gray = np.full((240, 220), 255, np.uint8)
        for top in (24, 62, 100, 138, 176):                          # stacked 18x26 characters across 3 columns
            for left in (30, 58, 86):
                gray[top:top + 26, left:left + 18] = 0
        gray[42:56, 102:118] = 0                                     # furigana fused past x2=105 (13px > w//6=5px)
        gray[70:84, 108:118] = 0
        box = (28, 18, 105, 206)
        grown = ruby.box_with_furigana(gray, box, "｜以上《いじょう》です")
        self.assertGreaterEqual(grown[2], 116)
        self.assertEqual(ruby.box_with_furigana(gray, box, "いじょうです"), box)
        # furigana only in a later column (not col 0) -> do not expand into right-edge art/lines
        self.assertEqual(ruby.box_with_furigana(gray, box, "あああああ｜以上《いじょう》"), box)
        # exceeds 0.85 * med outside x2 (123 - 105 = 18 > 15) -> treated as wide art, not expanded
        wide_art = gray.copy()
        wide_art[42:56, 102:123] = 0
        wide_art[70:84, 102:123] = 0
        self.assertEqual(ruby.box_with_furigana(wide_art, box, "｜以上《いじょう》です"), box)

    def test_parallel_strip_reader_matches_sequential_order(self) -> None:
        page = Image.new("RGB", (120, 120), "white")
        gray = np.asarray(page.convert("L"))
        calls: list[int] = []

        def read(crop) -> str:
            return "がく"

        def read_many(crops: list) -> list[str]:
            calls.append(len(crops))
            return ["がく" for _ in crops]

        read.many = read_many
        columns = [(40, 10, 70, 110)]
        small = [((74, 14, 86, 44), 0), ((74, 60, 86, 90), 0)]
        with mock.patch.object(ruby, "strips", return_value=(columns, small)):
            out = ruby.annotate(page, gray, (40, 10, 70, 110), "学校へ", read)
        self.assertEqual(out, "｜学校《がくがく》へ")
        self.assertIn(2, calls)


class TestSecondLook(unittest.TestCase):
    """A doubtful hand-drawn frame is read again turned and with its printed dots blurred."""
    QUAD = [(50, 50), (90, 50), (90, 150), (50, 150)]

    def engine(self, reads, blocks=(), dots=0):
        """reads(upside) -> (text, probabilities): upside is the side of the frame, "right" and so on, that is on
        top in the picture being read, or "blurred"."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        page = np.full((200, 200, 3), 255, np.uint8)
        page[50:150, 50:90] = (255, 0, 0)                        # the frame: red left, green right,
        page[50:150, 70:90] = (0, 255, 0)
        page[50:60, 50:90], page[140:150, 50:90] = (0, 0, 255), (0, 0, 0)      # blue top, black bottom
        Image.fromarray(page).save(folder / "p.png")
        engine = LocalOcr(folder)
        engine._dot_spacing = lambda crop: dots
        engine._load_now = engine._retake_card = lambda: None
        engine.settings, engine.sfx = DetectSettings(), False
        engine._candidates = lambda *a: []
        engine._read_table = lambda crop: []
        engine._read_blocks = lambda *a, **k: list(blocks)
        engine._read_speech = lambda *a, **k: "で"
        engine._region_text_ok = lambda crop, gray, box, text, from_detector: text
        self.looks = []

        def scored(image):
            top = tuple(int(v) for v in np.asarray(image)[2, image.width // 2])
            side = {(0, 0, 255): "top", (0, 255, 0): "right", (0, 0, 0): "bottom", (255, 0, 0): "left"}.get(top, "blurred")
            self.looks.append(side)
            return reads(side)
        engine._read_scored = scored
        return engine, folder / "p.png"

    def read(self, engine_page, quad=None):
        engine, page = engine_page
        return engine._read_region_now(page, (50, 50, 90, 150), quad=quad)

    def test_text_on_its_side_is_read_and_its_frame_starts_at_the_first_letter(self):
        for side, first in (("right", [450, 250]), ("bottom", [450, 750]), ("left", [250, 750])):
            for quad in (self.QUAD, None):
                with self.subTest(side=side, quad=bool(quad)):
                    item, = self.read(self.engine(lambda s, side=side: ("えび", [.94]) if s == side else ("で", [.13])), quad)
                    self.assertEqual(item["text"], "えび")
                    self.assertEqual(item["quad"][0], first)
                    self.assertEqual(item["box_2d"], [250, 250, 750, 450])

    def test_letters_on_printed_dots_are_read_without_turning_the_frame(self):
        item, = self.read(self.engine(lambda s: ("どき", [.9]) if s == "blurred" else ("...", [.33]), dots=10), self.QUAD)
        self.assertEqual((item["text"], item["quad"][0]), ("どき", [250, 250]))

    def test_printed_dots_are_told_from_plain_ground(self):
        page = np.full((120, 160), 255, np.uint8)
        page[40:80, 60:75] = 0
        self.assertEqual(LocalOcr._dot_spacing(Image.fromarray(page)), 0)
        for y in range(0, 120, 10):
            for x in range(0, 160, 10):
                page[y:y + 5, x:x + 5] = 0
        self.assertEqual(LocalOcr._dot_spacing(Image.fromarray(page)), 10)

    def test_a_sure_reading_is_left_alone(self):
        item, = self.read(self.engine(lambda s: ("で", [.7]) if s == "top" else ("えび", [.99])), self.QUAD)
        self.assertEqual((item["text"], self.looks), ("で", ["top"]))

    def test_a_second_look_must_be_sure_and_hold_two_letters(self):
        for other in (("えび", [.65]), ("ン", [.99]), ("...", [.99]), ("ヒ〜", [.99])):
            with self.subTest(other=other):
                item, = self.read(self.engine(lambda s, other=other: other if s != "top" else ("で", [.4])), self.QUAD)
                self.assertEqual(item["text"], "で")

    def test_several_blocks_in_one_frame_are_left_alone(self):
        blocks = [("一", (0, 0, 40, 45), False), ("二", (0, 50, 40, 100), False)]
        items = self.read(self.engine(lambda s: ("えび", [.99]) if s != "top" else ("で", [.1]), blocks))
        self.assertEqual(([i["text"] for i in items], self.looks), (["一", "二"], []))


class TestRegionFiltering(unittest.TestCase):
    def test_hallucinated_dots_without_printed_dots_are_dropped(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        crop = Image.new("RGB", (120, 120), "white")
        gray = np.asarray(crop.convert("L"))
        self.assertEqual(ocr._region_text_ok(crop, gray, (0, 0, 120, 120), "...", from_detector=False), "")
        self.assertEqual(ocr._region_text_ok(crop, gray, (0, 0, 120, 120), "……", from_detector=True), "")

    def test_real_printed_dots_in_a_region_are_kept(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        crop = Image.new("RGB", (80, 120), "white")
        arr = np.asarray(crop.convert("L")).copy()
        for y in (20, 40, 60):
            arr[y:y + 8, 36:44] = 0                                 # three uniform dots in a column
        self.assertEqual(ocr._region_text_ok(crop, arr, (0, 0, 80, 120), "...", from_detector=False), "...")

    def test_remove_page_shifts_indices_and_keeps_disk_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p1, p2 = root / "1.png", root / "2.png"
            Image.new("RGB", (40, 60), "white").save(p1)
            Image.new("RGB", (40, 60), "white").save(p2)
            api = Api(Library(root / "store"), mock.MagicMock())
            api.open_paths([str(p1), str(p2)])
            api.set_lines(1, [{"s": "hello", "box": [0, 0, 10, 10]}])
            res = api.remove_page(0)
            self.assertEqual(res["labels"], ["2.png"])
            self.assertEqual(res["counts"], [1])
            self.assertEqual(res["page"], 0)
            self.assertTrue(p1.exists())
            closed = api.remove_page(0)
            self.assertTrue(closed.get("closed"))
            self.assertTrue(p2.exists())

    def test_remove_page_recomputes_key_so_reopening_folder_keeps_page_alignment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "chapter"
            folder.mkdir()
            p1, p2 = folder / "1.png", folder / "2.png"
            Image.new("L", (40, 60), 10).save(p1)
            Image.new("L", (40, 60), 20).save(p2)
            api = Api(Library(root / "store"), mock.MagicMock())
            api.open_paths([str(folder)])
            api.set_lines(0, [{"s": "first", "box": [0, 0, 10, 10]}])
            api.set_lines(1, [{"s": "second", "box": [0, 0, 10, 10]}])
            api.remove_page(0)
            self.assertEqual(len(api.recent()), 1)
            reopened = api.open_paths([str(folder)])
            self.assertEqual(reopened["labels"], ["1.png", "2.png"])
            self.assertEqual(api.page(0)["lines"][0]["s"], "first")
            self.assertEqual(api.page(1)["lines"][0]["s"], "second")

    def test_read_region_maps_coordinates_and_does_not_mutate_settings(self) -> None:
        from mofu.core.detectors import DetectSettings

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.png"
            Image.new("RGB", (400, 400), "white").save(path)
            ocr = LocalOcr()
            ocr.furigana = False
            ocr.settings = DetectSettings(detector="yolo", imgsz=1536, tighten=False)
            original = ocr.settings
            observed_self_settings = []

            def fake_candidates(img, floor, used):
                observed_self_settings.append(ocr.settings)
                return [(10.0, 20.0, 50.0, 80.0, 0.9, 0)] if img.size == (200, 200) else []

            ocr._load_now = lambda: "CPU"
            ocr._retake_card = lambda: None
            ocr._yolo = lambda img, floor, used: []
            ocr._candidates = fake_candidates
            ocr._read_text = lambda crop: "あい"
            items = ocr.read_region(path, (100, 100, 300, 300))
            self.assertEqual(ocr.settings, original)
            self.assertTrue(all(s == original for s in observed_self_settings))
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["text"], "あい")
            self.assertTrue(items[0]["manual"])
            self.assertEqual(items[0]["box_2d"], [300, 275, 450, 375])

    def test_single_stray_character_disagreed_by_vlm_is_dropped(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = True
        crop = Image.new("RGB", (100, 100), "white")
        gray = np.asarray(crop.convert("L"))
        ocr._vlm_text = lambda img: "ワ"
        self.assertEqual(ocr._region_text_ok(crop, gray, (0, 0, 100, 100), "ン", from_detector=False), "")
        ocr._vlm_text = lambda img: "え"
        self.assertEqual(ocr._region_text_ok(crop, gray, (0, 0, 100, 100), "え", from_detector=False), "え")


class TestLongChapters(unittest.TestCase):
    def test_a_volume_opens_whole_and_a_cut_is_announced(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        pages = root / "volume"
        pages.mkdir()
        one = root / "one.png"
        Image.new("L", (4, 4), 0).save(one)
        for n in range(350):
            shutil.copy(one, pages / f"{n}.png")
        api = Api(Library(root / "data"), mock.Mock(furigana=False, sfx=False))
        opened = api.open_paths([str(pages)])
        self.assertEqual(len(opened["labels"]), 350)
        self.assertNotIn("left_out", opened)
        with mock.patch("mofu.app.MAX_PAGES", 300):
            self.assertEqual(api.open_paths([str(pages)])["left_out"], 50)


class TestNothingListed(unittest.TestCase):
    def attach(self, text, seen):
        return ruby.attach(text, [], lambda: seen, places=lambda: [(0, 1)])

    def test_a_word_from_the_strips_alone_is_not_believed_against_the_dictionary(self):
        # the edges of a sash read as kana, where the page prints no reading at all
        self.assertEqual(self.attach("害虫駆除班", "｜害虫駆除班《ハハド》"), "害虫駆除班")

    def test_one_the_dictionary_knows_is_kept(self):
        self.assertEqual(self.attach("害虫", "｜害虫《がいちゅう》"), "｜害虫《がいちゅう》")


class TestNotes(unittest.TestCase):
    old = [{"s": "a", "box": [0, 0, 100, 100], "note": "mine"}]

    def test_reading_again_keeps_the_note_on_the_line_now_there(self):
        read = [{"s": "b", "box": [500, 500, 600, 600]}, {"s": "a2", "box": [5, 0, 100, 110]}]
        self.assertEqual([x.get("note") for x in carry_notes(self.old, read)], [None, "mine"])
        self.assertNotIn("note", read[1])                        # what the machine read stays as it was

    def test_a_note_with_no_line_left_is_kept_with_its_own(self):
        read = [{"s": "b", "box": [500, 500, 600, 600]}, {"s": "boom", "box": None, "sfx": True}]
        self.assertEqual([x["s"] for x in carry_notes(self.old, read)], ["b", "a", "boom"])

    def test_notes_are_kept_and_written_under_their_lines(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        Image.new("L", (8, 8), 0).save(root / "1.png")
        api = Api(Library(root / "data"), mock.Mock(furigana=False, sfx=False))
        api.open_paths([str(root / "1.png")])
        api.set_lines(0, [{"s": "a", "box": None, "note": "chu thich"}, {"s": "b", "box": None, "note": ""}])
        chapter = api._chapter
        self.assertEqual(chapter.pages[0], [{"s": "a", "box": None, "note": "chu thich"}, {"s": "b", "box": None}])
        self.assertIn("a\n  → chu thich\nb", chapter.export_text(True))
        self.assertNotIn("chu thich", chapter.export_text(True, notes=False))
        api.set_lines(0, [{"s": "a", "box": None, "note": "dong 1\ndong 2"}])
        self.assertIn("a\n  → dong 1\n    dong 2", chapter.export_text(True))

    def test_grouped_lines_are_kept_and_written_line_by_line(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        Image.new("L", (8, 8), 0).save(root / "1.png")
        api = Api(Library(root / "data"), mock.Mock(furigana=False, sfx=False))
        api.open_paths([str(root / "1.png")])
        lines = [{"s": "a", "box": [0, 0, 5, 5], "group": 1}, {"s": "b", "box": [5, 5, 9, 9], "note": "cau", "group": 1}, {"s": "c", "box": None}]
        api.set_lines(0, lines)
        self.assertEqual(api._chapter.pages[0], lines)
        self.assertIn("a\nb\n  → cau\nc", api._chapter.export_text(True))
        again = Api(Library(root / "data"), mock.Mock(furigana=False, sfx=False))
        again.open_paths([str(root / "1.png")])
        self.assertEqual(again._chapter.pages[0], lines)


class TestMovedChapters(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.pages = self.root / "chapter"
        self.pages.mkdir()
        for n, shade in ((1, 10), (2, 20)):
            Image.new("L", (8, 8), shade).save(self.pages / f"{n}.png")

    def open(self, folder, store="data"):
        return Library(self.root / store).chapter(sorted(folder.glob("*.png")), folder)

    def test_text_follows_the_pictures_to_another_folder(self):
        chapter = self.open(self.pages)
        chapter.pages[1] = [{"s": "二", "box": [1, 2, 3, 4]}]
        chapter.save()
        moved = self.pages.rename(self.root / "elsewhere")
        (moved / "1.png").rename(moved / "cover.png")            # renaming changes nothing either
        again = self.open(moved)
        self.assertEqual(list(again.pages), [again.files.index(moved / "2.png")])

    def test_a_project_file_carries_the_text_to_another_computer(self):
        chapter = self.open(self.pages)
        chapter.pages[0] = [{"s": "一", "box": [1, 2, 3, 4]}]
        chapter.save_project(chapter.project_target())
        moved = self.pages.rename(self.root / "usb")
        other = self.open(moved, store="other-computer")
        self.assertEqual(other.pages[0][0]["s"], "一")
        other.pages[0][0]["s"] = "壱"                           # and it is kept up to date from then on
        other.save()
        third = self.open(moved, store="third")
        self.assertEqual(third.pages[0][0]["s"], "壱")

    def test_open_project_finds_renamed_image_by_hash(self):
        chapter = self.open(self.pages)
        chapter.pages[0] = [{"s": "一", "box": [1, 2, 3, 4]}]
        target = chapter.project_target()
        chapter.save_project(target)
        (self.pages / "1.png").rename(self.pages / "renamed.png")
        api = Api(Library(self.root / "other"), mock.MagicMock())
        opened = api.open_paths([str(target)])
        self.assertEqual(opened["labels"], ["renamed.png", "2.png"])
        self.assertEqual(api.page(0)["lines"][0]["s"], "一")


    def _listed(self, project):
        return {p["file"]: [x["s"] for x in p.get("lines") or []] for p in json.loads(project.read_text(encoding="utf-8"))["pages"]}

    def test_opening_one_picture_keeps_the_other_pages_in_the_project_file(self):
        chapter = self.open(self.pages)
        chapter.pages = {0: [{"s": "一", "box": [1, 2, 3, 4]}], 1: [{"s": "二", "box": [1, 2, 3, 4]}]}
        target = chapter.project_target()
        chapter.save_project(target)
        api = Api(Library(self.root / "other"), mock.MagicMock())
        api.open_paths([str(self.pages / "2.png")])
        self.assertEqual(self._listed(target), {"1.png": ["一"], "2.png": ["二"]})

    def test_a_page_taken_off_the_list_stays_in_the_project_file_only_when_it_has_text(self):
        api = Api(Library(self.root / "store"), mock.MagicMock())
        api.open_paths([str(self.pages)])
        api.set_lines(0, [{"s": "一", "box": [1, 2, 3, 4]}])
        target = Path(api.save_project()["saved"])
        api.remove_page(1)                                            # never read
        self.assertEqual(self._listed(target), {"1.png": ["一"]})
        api.open_paths([str(self.pages)])
        api.set_lines(1, [{"s": "二", "box": [1, 2, 3, 4]}])
        api.remove_page(1)                                            # read
        self.assertEqual(self._listed(target), {"1.png": ["一"], "2.png": ["二"]})

    def test_saving_over_the_project_file_of_other_pictures_replaces_it(self):
        target = self.pages / "other.mofu"
        target.write_text(json.dumps({"mofu": 1, "pages": [{"file": "gone.png", "hash": "x", "lines": []}]}), encoding="utf-8")
        chapter = self.open(self.pages)
        chapter.save_project(target)
        self.assertNotIn("gone.png", self._listed(target))

    def test_a_project_file_cannot_point_outside_by_an_absolute_or_network_path(self):
        target = self.pages / "evil.mofu"
        names = ["//192.0.2.1/share/a.png", "\\\\192.0.2.1\\share\\a.png", "C:/x/a.png", "/x/a.png", "../side/a.png", "1.png"]
        target.write_text(json.dumps({"mofu": 1, "pages": [{"file": n} for n in names]}), encoding="utf-8")
        self.assertEqual([p["file"] for p in project_pages(target)], ["../side/a.png", "1.png"])

    def test_recent_lists_a_folder_once(self):
        api = Api(Library(self.root / "store"), mock.MagicMock())
        api.open_paths([str(self.pages)])
        api.remove_page(1)
        api.open_paths([str(self.pages)])
        self.assertEqual([e["total"] for e in api.recent()], [2])

    def test_renamed_pictures_keep_their_text_when_saved_elsewhere(self):
        chapter = self.open(self.pages)
        chapter.pages = {0: [{"s": "一", "box": [1, 2, 3, 4]}], 1: [{"s": "二", "box": [1, 2, 3, 4]}]}
        target = chapter.project_target()
        chapter.save_project(target)
        (self.pages / "1.png").rename(self.pages / "x1.png")
        (self.pages / "2.png").rename(self.pages / "x2.png")
        self.open(self.pages, store="other-computer").save_project(target)
        self.assertEqual(self._listed(target), {"x1.png": ["一"], "x2.png": ["二"]})

    def test_a_page_taken_off_the_list_keeps_the_capitals_of_its_name(self):
        (self.pages / "2.png").rename(self.pages / "Page2.PNG")
        api = Api(Library(self.root / "store"), mock.MagicMock())
        api.open_paths([str(self.pages)])
        api.set_lines(1, [{"s": "二", "box": [1, 2, 3, 4]}])
        target = Path(api.save_project()["saved"])
        api.remove_page(1)
        self.assertIn("Page2.PNG", self._listed(target))

    def test_two_project_files_of_one_folder_both_stay_in_recent(self):
        for name in ("1", "2"):
            (self.pages / f"set{name}.mofu").write_text(json.dumps({"mofu": 1, "pages": [{"file": f"{name}.png"}]}), encoding="utf-8")
        api = Api(Library(self.root / "store"), mock.MagicMock())
        api.open_paths([str(self.pages / "set1.mofu")])
        api.open_paths([str(self.pages / "set2.mofu")])
        self.assertEqual(len(api.recent()), 2)

class TestTables(unittest.TestCase):
    ROWS = [(x, y, x + w, y + 30) for y in (10, 60, 110) for x, w in ((200, 99), (10, 49))]

    def read(self, boxes, tilted=None):
        engine = LocalOcr.__new__(LocalOcr)
        def quads(boxes):
            return [([[a, b], [c, b], [c, d], [a, d]], 0.9, 0.9) for a, b, c, d in boxes]
        detector = mock.MagicMock()
        # tilted: what is seen on the picture as it is, `boxes` then being what is seen once it is turned level
        detector.detect_quads.side_effect = lambda picture: tilted if tilted and picture.size == (600, 400) else quads(boxes)
        engine._ppocr_detector = lambda: detector
        engine._read_scored = lambda crop: (f"{crop.width}", [0.9])
        return engine._read_table(Image.new("RGB", (600, 400), "white"))

    def test_a_table_gives_one_line_per_row_cells_left_to_right(self):
        rows = self.read(self.ROWS)
        self.assertEqual([text for text, _ in rows], ["50 100"] * 3)
        self.assertEqual(rows[0][1], [(10, 10), (300, 10), (300, 41), (10, 41)])

    def test_a_column_of_short_lines_is_read_line_by_line(self):
        engine = LocalOcr.__new__(LocalOcr)
        engine._line_helper = lambda: None
        def column(*starts):
            page = np.full((400, 150), 255, np.uint8)
            for k in range(8):
                for x in starts:
                    page[10 + 40 * k:40 + 40 * k, x:x + 25] = 0
            return Image.fromarray(page)

        texts = iter([f"第{k}話" for k in range(1, 7)] + ["番外編"] * 2)
        engine._read_text = lambda crop: next(texts)
        rows = engine._numbered_lines(column(10, 40, 70, 125))                         # 第, 1, 話 and a piece of the next column
        self.assertEqual([text for text, _ in rows], ["第1話", "第2話", "第3話", "第4話", "第5話", "第6話", "番外編", "番外編"])
        self.assertEqual(rows[0][1], [(10, 10), (95, 10), (95, 40), (10, 40)])
        engine._read_text = lambda crop: "そうだな"
        self.assertEqual(engine._numbered_lines(column(10, 40, 70)), [])               # prose
        self.assertEqual(engine._numbered_lines(column(10)), [])                       # upright letters set apart

    def test_a_second_box_on_the_same_letters_is_read_once(self):
        rows = self.read(self.ROWS + [(20, 12, 45, 38)])
        self.assertEqual([text for text, _ in rows], ["50 100"] * 3)

    def page_engine(self):
        engine = LocalOcr.__new__(LocalOcr)
        engine._load_now = engine._retake_card = lambda: None
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        Image.new("RGB", (500, 400), "white").save(folder / "p.png")
        return engine, folder / "p.png"

    def test_a_row_of_a_page_keeps_its_tilted_frame_inside_the_page(self):
        engine, page = self.page_engine()
        def blocks(image):
            engine._row_quads = {(0, 10, 500, 90): [(-20, 40), (490, 10), (520, 60), (0, 90)]}
            return [("一", (0, 10, 500, 90), False), ("二", (10, 200, 60, 300), False)]
        engine._read_blocks = blocks
        first, second = engine._read_page_now(page)
        self.assertEqual(first["quad"], [[0, 100], [980, 25], [1000, 150], [0, 225]])
        self.assertNotIn("quad", second)

    def test_a_table_in_a_hand_drawn_frame_gives_one_tilted_line_per_row(self):
        engine, page = self.page_engine()
        engine.settings, engine.sfx = DetectSettings(), False
        engine._candidates = lambda *a: []
        engine._read_table = lambda crop: [("一", [(0, 0), (90, 10), (90, 40), (0, 30)]),
                                           ("二", [(0, 50), (90, 60), (90, 90), (0, 80)])]
        items = engine._read_region_now(page, (0, 0, 200, 100), quad=[(0, 0), (200, 0), (200, 100), (0, 100)])
        self.assertEqual([i["text"] for i in items], ["一", "二"])
        self.assertTrue(all(len(i["quad"]) == 4 for i in items))
        self.assertLess(items[0]["quad"][0][1], items[0]["quad"][1][1])

    def test_ranks_found_as_one_tall_box_are_cut_back_into_their_rows(self):
        names = [(100, y, 250, y + 30) for y in (10, 45, 80, 150)]
        rows = self.read(names + [(20, 10, 60, 110), (20, 150, 60, 180), (300, 150, 380, 180)])
        self.assertEqual(len(rows), 4)
        self.assertEqual([text for text, _ in rows[:3]], ["41 151"] * 3)

    def test_a_tilted_table_is_levelled_and_its_rows_are_given_tilted(self):
        slope = math.tan(math.radians(20))
        seen = [([[x, y], [x + 100, y + 100 * slope], [x + 100, y + 30 + 100 * slope], [x, y + 30]], 0.9, 0.9)
                for x in (50, 250) for y in (50, 120, 190)]
        rows = self.read(self.ROWS, tilted=seen)
        self.assertEqual(len(rows), 3)
        (x1, y1), (x2, y2) = rows[0][1][:2]
        self.assertAlmostEqual(math.degrees(math.atan2(y2 - y1, x2 - x1)), 20, delta=1)

    def test_vertical_speech_columns_of_prose_and_prose_with_furigana_are_not_tables(self):
        self.assertEqual(self.read([(x, 10, x + 30, 300) for x in range(10, 400, 50)]), [])
        self.assertEqual(self.read([(x, y, x + 280, y + 25) for y in (10, 60, 110) for x in (5, 310)]), [])
        prose = [(x, y, x + 150, y + 40) for y in (40, 140, 240) for x in (10, 200)]
        ruby = [(x + 20, y - 18, x + 70, y) for x, y, *_ in prose]
        self.assertEqual(self.read(prose + ruby), [])


class TestMessagesFollowTheLanguage(_Case):
    def test_a_refusal_to_load_is_told_in_the_chosen_language(self) -> None:
        def no_memory() -> None:
            with mock.patch("mofu.core.local_ocr.free_commit_gb", return_value=1.0):
                check_memory()

        api = Api(Library(self.root / "data"), _Engine())
        api._engine.load = no_memory
        api.set_setting("lang", "en")
        self.assertRegex(api.load_models()["detail"], r"^Only 1\.0 GB")
        api.set_setting("lang", "vi")                                  # the message already shown changes too
        self.assertRegex(api.boot()["model"]["detail"], r"^Máy chỉ còn 1\.0 GB")


class TestSettingsSavedTogether(unittest.TestCase):
    def test_one_click_edit_defaults_differ_between_app_and_browser(self):
        self.assertTrue(DEFAULTS["app_one_click_edit"])
        self.assertFalse(DEFAULTS["one_click_edit"])

    def test_no_change_undoes_another(self):
        changes = {"lang": "en", "theme": "light", "textsize": 24, "sound": False, "shift_mark": "hover",
                   "sfx_read": False, "sfx_export": False, "furigana_read": False, "one_click_edit": True,
                   "app_one_click_edit": False}
        for _ in range(10):
            data = Path(tempfile.mkdtemp())
            self.addCleanup(shutil.rmtree, data, True)
            library = Library(data)
            threads = [threading.Thread(target=library.set, args=item) for item in changes.items()]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual({name: library.settings()[name] for name in changes}, changes)


class TestOneAtATime(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_a_second_program_is_refused_until_the_first_ends(self):
        from mofu import single

        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        code = "from mofu import single; import sys, time; print(single.claim(), flush=True); time.sleep(float(sys.argv[1]))"
        env = {**os.environ, "MOFU_DATA": data}
        first = subprocess.Popen([sys.executable, "-c", code, "3"], env=env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(first.kill)
        self.assertEqual(first.stdout.readline().strip(), "True")
        second = subprocess.run([sys.executable, "-c", code, "0"], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(second.stdout.strip(), "False")
        with mock.patch.dict(os.environ, {"MOFU_DATA": data}):
            self.assertTrue(single.claim(wait_seconds=10))              # waits out a handover
        first.wait()

    def test_a_browser_window_is_told_from_our_own(self):
        from mofu.single import BROWSER_TITLE

        for title in ("MoFu - Google Chrome", "MoFu — Mozilla Firefox", "MoFu and 2 more pages - Personal - Microsoft Edge"):
            self.assertTrue(BROWSER_TITLE.match(title), title)
        for title in ("MoFu", "MoFu-demo.mp4 - VLC", "About MoFu - Google Chrome"):
            self.assertFalse(BROWSER_TITLE.match(title), title)


@unittest.skipUnless(shutil.which("node"), "node runs the page's script")
class TestEditorState(unittest.TestCase):
    def _run(self, body: str):
        web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
        script = (web / "editor.js").read_text(encoding="utf-8")
        script += "\nconst assert = require('assert');\n" + body
        done = subprocess.run(["node"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def test_ocr_reload_and_batch_clear_selection_and_edit_state(self) -> None:
        self._run("""
const ed = EDITOR.create();
ed.loadPage([
  {s: 'a', box: [0, 0, 10, 10]},
  {s: 'b', box: [10, 0, 20, 10]},
  {s: 'c', box: [20, 0, 30, 10]},
  {s: 'd', box: [30, 0, 40, 10]},
]);
ed.select(1);
ed.selectRange(3);
ed.beginEdit(2);
ed.setText(2, 'edited');
assert.deepStrictEqual([...ed.pickedRows], [1, 2, 3]);

// F6 single-page reread keeps one undo step but clears selection & edit buffer
ed.replaceFromOcr([{s: 'new1', box: null}, {s: 'new2', box: null}, {s: 'new3', box: null}], {keepUndo: true});
assert.strictEqual(ed.current, -1);
assert.strictEqual(ed.anchor, -1);
assert.strictEqual(ed.pickedRows.size, 0);
assert.strictEqual(ed.editOrigin, null);
assert.strictEqual(ed.typed, false);
assert.strictEqual(ed.unread, false);
assert.strictEqual(ed.undo(), true);
assert.strictEqual(ed.lines[2].s, 'edited');
assert.strictEqual(ed.current, -1);
assert.strictEqual(ed.pickedRows.size, 0);

// F5 batch page arrival resets selection, edit state AND prior undo history
ed.select(0);
ed.selectRange(2);
ed.beginEdit(1);
ed.setText(1, 'dirty');
ed.replaceFromOcr([{s: 'batch1', box: null}], {keepUndo: false});
assert.strictEqual(ed.current, -1);
assert.strictEqual(ed.anchor, -1);
assert.strictEqual(ed.pickedRows.size, 0);
assert.strictEqual(ed.editOrigin, null);
assert.strictEqual(ed.undo(), false);

// Undo stack caps at 100 steps even across repeated F6 reloads
for (let k = 0; k < 105; k++) ed.replaceFromOcr([{s: 'r' + k, box: null}], {keepUndo: true});
assert.strictEqual(ed.undoCount, 100);
        """)

    def test_no_two_scripts_of_the_page_declare_the_same_name(self) -> None:
        web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
        names = re.findall(r'<script src="([^"]+)"', (web / "index.html").read_text(encoding="utf-8"))
        self.assertIn("lines.js", names)
        whole = "\n".join((web / n).read_text(encoding="utf-8") for n in names)           # they share one scope
        done = subprocess.run(["node", "--check", "-"], input=whole, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])

    def test_grouped_lines_are_one_item(self) -> None:
        self._run("""
const ed = EDITOR.create(), texts = () => ed.lines.map(l => l.s + (l.group != null ? '*' : '')).join(' ');
const open = () => {ed.loadPage(['a', 'b', 'c', 'd', 'e'].map(s => ({s, box: null})).concat({s: 'x', box: null, sfx: true})); ed.select(1)};
open();
assert.strictEqual(ed.groupAction(), '');                       // one line alone
ed.setNote(1, 'note'); ed.togglePick(3);
assert.strictEqual(ed.toggleGroup(), 'group');                  // lines apart come together at the first
assert.strictEqual(texts(), 'a b* d* c e x');
assert.deepStrictEqual([ed.lines[1].note, ed.lines[2].note], [undefined, 'note']);
assert.strictEqual(ed.countItems(false), 4);
assert.strictEqual(ed.serialize()[1].group, ed.serialize()[2].group);
ed.select(2);
assert.deepStrictEqual([...ed.pickedRows], [1, 2]);             // either line picks both
assert.ok(ed.isOneItem());
ed.moveLines(1); assert.strictEqual(texts(), 'a c b* d* e x');
ed.select(1); ed.moveLines(1); assert.strictEqual(texts(), 'a b* d* c e x');       // over the group, never into it
ed.dragToIndex([4], 4, 1, true); assert.strictEqual(texts(), 'a b* d* e c x');
ed.select(1); ed.addLine(); assert.strictEqual(ed.lines[3].s, '');
ed.undo(); ed.select(1);
assert.strictEqual(ed.groupAction(), 'ungroup');
ed.toggleGroup(); assert.strictEqual(texts(), 'a b d e c x');
ed.undo(); assert.strictEqual(texts(), 'a b* d* e c x');
ed.select(2); ed.toggleSfx(); assert.strictEqual(texts(), 'a e c x b* d*');
ed.toggleSfx(); assert.strictEqual(texts(), 'a b* d* e c x');
ed.joinWithPrevious(2); assert.strictEqual(texts(), 'a bd e c x');                 // one line is no group
ed.undo(); ed.select(1); ed.removeLines(); assert.strictEqual(texts(), 'a e c x');
open(); ed.selectRange(5); assert.strictEqual(ed.groupAction(), '');               // dialogue and an effect
        """)

    def test_folding_sfx_drops_hidden_sfx_from_selection(self) -> None:
        self._run("""
const ed = EDITOR.create();
ed.loadPage([
  {s: 't1', box: null},
  {s: 't2', box: null},
  {s: 's1', box: null, sfx: true},
  {s: 's2', box: null, sfx: true},
]);
// Select range spanning dialogue + SFX, focus back onto dialogue row, then fold SFX
ed.select(1);
ed.selectRange(3);
ed.focusPicked(1);
assert.deepStrictEqual([...ed.pickedRows], [1, 2, 3]);
ed.clearSfxSelection();
assert.deepStrictEqual([...ed.pickedRows], [1]);
assert.strictEqual(ed.current, 1);
assert.strictEqual(ed.anchor, 1);
// Deleting now removes only dialogue t2, never hidden SFX s1/s2
ed.removeLines();
assert.deepStrictEqual(ed.lines.map(l => l.s), ['t1', 's1', 's2']);

// When only SFX rows were selected (and anchor was also in SFX), folding clears selection completely
ed.select(1);
ed.selectRange(2);
ed.clearSfxSelection();
assert.strictEqual(ed.current, -1);
assert.strictEqual(ed.anchor, -1);
assert.strictEqual(ed.pickedRows.size, 0);
        """)

    def test_toggle_sfx_single_multi_and_hovered_row(self) -> None:
        self._run("""
const ed = EDITOR.create();
ed.loadPage([
  {s: 't1', box: null},
  {s: 't2', box: null},
  {s: 's1', box: null, sfx: true},
]);

// Clicking SFX chip on hovered non-selected row [0] while row [1] is selected keeps current inside pickedRows
ed.select(1);
assert.strictEqual(ed.toggleSfx([0]), 'sfx');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t2', false], ['s1', true], ['t1', true]]);
assert.strictEqual(ed.pickedRows.size, 1);
assert.ok(ed.pickedRows.has(ed.current));
assert.strictEqual(ed.lines[ed.current].s, 't1');
assert.strictEqual(ed.lines[ed.current].sfx, true);

// Undo restores original order and flags
assert.strictEqual(ed.undo(), true);
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t1', false], ['t2', false], ['s1', true]]);

// Single selected talk -> SFX moves to end
ed.select(1);
assert.strictEqual(ed.toggleSfx(), 'sfx');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t1', false], ['s1', true], ['t2', true]]);
assert.strictEqual(ed.lines[ed.current].s, 't2');

// Multi-select mixed (1 talk + 1 SFX) -> all become SFX; toggling again restores previous talk order and puts original SFX at talkEnd
ed.select(0);
ed.togglePick(2);
assert.strictEqual(ed.toggleSfx(), 'sfx');
assert.ok(ed.lines.every(l => l.sfx));
assert.strictEqual(ed.pickedRows.size, 2);
assert.strictEqual(ed.toggleSfx(), 'talk');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t1', false], ['t2', false], ['s1', true]]);

// Toggling a single dialogue row to SFX and back restores its original position (not talkEnd) and never leaks _prevTalkIdx
ed.select(0);
assert.strictEqual(ed.toggleSfx(), 'sfx');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t2', false], ['s1', true], ['t1', true]]);
assert.strictEqual(ed.toggleSfx(), 'talk');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t1', false], ['t2', false], ['s1', true]]);
assert.ok(ed.serialize().every(l => !('_prevTalkIdx' in l)));

// Toggling two non-adjacent dialogue rows to SFX and back restores their exact original slots
ed.loadPage([
  {s: 't0', box: null},
  {s: 't1', box: null},
  {s: 't2', box: null},
  {s: 's1', box: null, sfx: true},
]);
ed.select(0);
ed.togglePick(2);
assert.strictEqual(ed.toggleSfx(), 'sfx');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t1', false], ['s1', true], ['t0', true], ['t2', true]]);
assert.strictEqual(ed.toggleSfx(), 'talk');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t0', false], ['t1', false], ['t2', false], ['s1', true]]);

// Toggling an originally-SFX line (no _prevTalkIdx) to talk places it at talkEnd
ed.select(3);
assert.strictEqual(ed.toggleSfx(), 'talk');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t0', false], ['t1', false], ['t2', false], ['s1', false]]);

// dragToSfx saves _prevTalkIdx; removing dialogue lines shrinks talkEnd, and toggling back clamps safely
ed.loadPage([
  {s: 't0', box: null},
  {s: 't1', box: null},
  {s: 't2', box: null},
  {s: 's1', box: null, sfx: true},
]);
assert.strictEqual(ed.dragToSfx([2], 2), true);   // t2 has _prevTalkIdx = 2
ed.select(0);
ed.removeLines();
ed.select(0);
ed.removeLines();                                  // only [s1, t2] remain; talkEnd() = 0
ed.select(1);
assert.strictEqual(ed.toggleSfx(), 'talk');
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['t2', false], ['s1', true]]);
        """)

    def test_edit_discard_undo_and_structural_operations(self) -> None:
        self._run("""
const ed = EDITOR.create();
ed.loadPage([
  {s: 'hello world', box: [0, 0, 10, 10], note: 'n1'},
  {s: 'second', box: [10, 10, 20, 20], note: 'n2'},
  {s: 'boom', box: [20, 20, 30, 30], sfx: true},
]);
// Discard edit restores text and pops typing undo
ed.beginEdit(0);
ed.setText(0, 'oops');
assert.strictEqual(ed.undoCount, 1);
const disc = ed.discardEdit(0);
assert.deepStrictEqual(disc, {changed: true, text: 'hello world'});
assert.strictEqual(ed.undoCount, 0);
assert.strictEqual(ed.editOrigin, null);

// Split & join preserve box union and note join; cross-SFX join is rejected
ed.beginEdit(0);
assert.strictEqual(ed.splitLine(0, 5), true);
assert.deepStrictEqual(ed.lines.slice(0, 2).map(l => l.s), ['hello', ' world']);
assert.strictEqual(ed.editOrigin, null);
assert.strictEqual(ed.joinWithPrevious(1), 5);
assert.strictEqual(ed.lines[0].s, 'hello world');
assert.strictEqual(ed.joinWithPrevious(2), null);

// Multi-select move and drag keep dialogue before SFX and detect no-ops
ed.select(0);
ed.selectRange(1);
assert.strictEqual(ed.moveLines(-1), false);
assert.strictEqual(ed.dragToIndex([0, 1], 0, 0, false), 'noop');
assert.strictEqual(ed.dragToSfx([0], 0), true);
assert.deepStrictEqual(ed.lines.map(l => [l.s, !!l.sfx]), [['second', false], ['boom', true], ['hello world', true]]);
assert.strictEqual(ed.undo(), true);
assert.strictEqual(ed.editOrigin, null);
assert.deepStrictEqual(ed.lines.map(l => l.s), ['hello world', 'second', 'boom']);
        """)

    def test_per_page_undo_redo_survives_page_switches_and_drops_on_reread_or_close(self) -> None:
        self._run("""
const ed = EDITOR.create();
ed.loadPage([{s: 'A0', box: null}], 1);
ed.beginEdit(0);
ed.setText(0, 'A1');
ed.endEdit(0);
assert.strictEqual(ed.undoCount, 1);

// Switching to page 2 starts empty history for page 2, without wiping page 1
ed.loadPage([{s: 'B0', box: null}], 2);
assert.strictEqual(ed.undoCount, 0);
assert.strictEqual(ed.undo(), false);
ed.beginEdit(0);
ed.setText(0, 'B1');
ed.endEdit(0);
assert.strictEqual(ed.undoCount, 1);

// Switching back to page 1 restores page 1's undo/redo stack
ed.loadPage([{s: 'A1', box: null}], 1);
assert.strictEqual(ed.undoCount, 1);
assert.strictEqual(ed.undo(), true);
assert.strictEqual(ed.lines[0].s, 'A0');
assert.strictEqual(ed.redoCount, 1);

// Visiting page 2 and coming back preserves redo stack on page 1 too
ed.loadPage([{s: 'B1', box: null}], 2);
assert.strictEqual(ed.undo(), true);
assert.strictEqual(ed.lines[0].s, 'B0');
ed.loadPage([{s: 'A0', box: null}], 1);
assert.strictEqual(ed.redo(), true);
assert.strictEqual(ed.lines[0].s, 'A1');

// Dropping page 2 history clears only page 2
ed.dropHistory(2);
ed.loadPage([{s: 'B0', box: null}], 2);
assert.strictEqual(ed.undoCount, 0);
ed.loadPage([{s: 'A1', box: null}], 1);
assert.strictEqual(ed.undoCount, 1);

        // Clear all history on chapter close
        ed.clearHistory();
        ed.loadPage([{s: 'A1', box: null}], 1);
        assert.strictEqual(ed.undoCount, 0);
        """)

    def test_strip_ruby_in_core_js_handles_marked_and_bare_kanji_readings(self) -> None:
        import re

        web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
        core_src = (web / "core.js").read_text(encoding="utf-8")
        match = re.search(r"const stripRuby = [\s\S]*?;", core_src)
        self.assertIsNotNone(match, "stripRuby helper missing from core.js")
        script = match.group(0) + """
const assert = require('assert');
assert.strictEqual(stripRuby('｜今世《こんせ》と漢字《かんじ》と|別《べつ》と普通'), '今世と漢字と別と普通');
assert.strictEqual(stripRuby('そのままの文。'), 'そのままの文。');
"""
        done = subprocess.run(["node"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_rotated_pick_clamp_shift_uses_real_corners(self) -> None:
        web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
        view_src = (web / "view.js").read_text(encoding="utf-8")
        script = f"""
const assert = require('assert');
const vm = require('vm');
const sandbox = {{
  Math, Number, Object, Array, Set, String, JSON,
  document: {{ querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {{}}, body: {{ classList: {{ toggle: () => {{}}, contains: () => false }} }} }},
  window: {{}}, ResizeObserver: class {{ observe() {{}} }}, addEventListener: () => {{}}, removeEventListener: () => {{}},
  view: {{ addEventListener: () => {{}}, clientWidth: 1000, clientHeight: 1000, scrollLeft: 0, scrollTop: 0 }},
  sheet: {{ style: {{}}, getBoundingClientRect: () => ({{ left: 0, top: 0, width: 1000, height: 1000 }}), querySelector: () => null, append: () => {{}} }},
  size: [1000, 1000], zoom: 1, chapter: true, $: () => ({{ textContent: '', setAttribute: () => {{}}, querySelector: () => null }}), $$: () => [],
}};
const ctx = vm.createContext(sandbox);
vm.runInContext({view_src!r}, ctx);
vm.runInContext(`
  const orig = {{ x1: 0.45, x2: 0.55, y1: 0.2, y2: 0.6, angle: -103 }};
  const pts = rectToPts(orig, 1000, 1000);
  const dyS = clampShift(Math.min(...pts.map(p => p[1])), Math.max(...pts.map(p => p[1])), -1.0);
  const moved = rectToPts({{ ...orig, y1: orig.y1 + dyS, y2: orig.y2 + dyS }}, 1000, 1000);
  if (Math.abs(Math.min(...moved.map(p => p[1]))) > 1e-9) throw new Error('expected top edge to reach 0');
  if (clampShift(-0.1, 1.1, 0.2) !== 0) throw new Error('expected oversized delta to stay 0');
`, ctx);
"""
        done = subprocess.run(["node"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)


class TestAuditFixes(_Case):
    @staticmethod
    def _save_page(path: Path) -> None:
        Image.new("RGB", (40, 60), "white").save(path)

    def test_furigana_model_close_resets_device_and_address(self) -> None:
        from mofu.core.furi_model import FuriganaModel

        model = FuriganaModel(Path(tempfile.mkdtemp()))
        model.device = "NVIDIA GeForce RTX 3070 Laptop GPU"
        model._address = "http://127.0.0.1:12345"
        model.why_cpu = "vulkan"
        model.close()
        self.assertEqual(model.device, "")
        self.assertEqual(model._address, "")
        self.assertEqual(model.why_cpu, "")

    def test_furigana_model_text_allows_long_blocks_up_to_256_tokens(self) -> None:
        from mofu.core.furi_model import FuriganaModel

        with tempfile.TemporaryDirectory() as tmp:
            model = FuriganaModel(Path(tmp))
            with mock.patch.object(model, "ask", return_value="あいう\nえお ") as ask:
                out = model.text(Image.new("RGB", (20, 20)))
        self.assertEqual(out, "あいうえお")
        self.assertEqual(ask.call_args.args[1:], ("OCR:", 256))

    def test_furigana_start_retries_vulkan_listing_and_logs_cpu_fallback(self) -> None:
        from mofu.core.furi_model import FuriganaModel

        class _Proc:
            def __init__(self):
                self._handle = 1

            def poll(self):
                return None

            def terminate(self):
                pass

            def wait(self, timeout=None):
                pass

        def _listed(stdout="", stderr="", returncode=0):
            return subprocess.CompletedProcess(["llama-server", "--list-devices"], returncode, stdout, stderr)

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            model = FuriganaModel(Path(tmp) / "models")
            seen_cmds = []
            runs = [OSError("transient vulkan error"), _listed(stderr="Available devices:\n  Vulkan1: RTX 2060\n")]
            with mock.patch.dict(os.environ, {"MOFU_DATA": str(data)}), \
                 mock.patch("mofu.core.furi_model.subprocess.run", side_effect=runs), \
                 mock.patch("mofu.core.furi_model._end_with_this_program"), \
                 mock.patch("mofu.core.furi_model.disable_power_throttling") as no_throttle, \
                 mock.patch("mofu.core.furi_model.time.sleep") as slept, \
                 mock.patch("mofu.core.furi_model.urllib.request.urlopen"), \
                 mock.patch("mofu.core.furi_model.subprocess.Popen", side_effect=lambda cmd, **kw: seen_cmds.append(cmd) or _Proc()):
                model.start("RTX 2060")
                model.close()
            self.assertTrue(slept.called)
            self.assertIn("Vulkan1", seen_cmds[0])
            if sys.platform == "win32":
                no_throttle.assert_called_once_with(1)
            self.assertFalse((data / "furi.log").exists())

            seen_cmds.clear()
            fail_runs = [_listed("Available devices:\n  Vulkan0: AMD Radeon\n"),
                         _listed("Available devices:\n  Vulkan0: AMD Radeon\n")]
            with mock.patch.dict(os.environ, {"MOFU_DATA": str(data)}), \
                 mock.patch("mofu.core.furi_model.subprocess.run", side_effect=fail_runs), \
                 mock.patch("mofu.core.furi_model._end_with_this_program"), \
                 mock.patch("mofu.core.furi_model.disable_power_throttling"), \
                 mock.patch("mofu.core.furi_model.time.sleep"), \
                 mock.patch("mofu.core.furi_model.urllib.request.urlopen"), \
                 mock.patch("mofu.core.furi_model.subprocess.Popen", side_effect=lambda cmd, **kw: seen_cmds.append(cmd) or _Proc()):
                model.start("RTX 2060")
                self.assertEqual(model.device, "CPU")
                self.assertEqual(model.why_cpu, "vulkan")
                model.close()
            self.assertIn("none", seen_cmds[0])
            log_text = (data / "furi.log").read_text(encoding="utf-8")
            self.assertIn("RTX 2060", log_text)
            self.assertIn("AMD Radeon", log_text)

    def test_devices_and_tooltip_report_furigana_cpu_fallback_separately(self) -> None:
        ocr = LocalOcr()
        ocr._reader, ocr._detector, ocr.device_name = object(), object(), "RTX 2060"
        ocr.furigana = True
        ocr._furi.device = "CPU"
        ocr._furi.why_cpu = "vulkan"
        info = ocr.devices()
        self.assertEqual(info["furigana"], {"state": "cpu", "card": "", "why": "vulkan"})

        if shutil.which("node"):
            import re

            web = Path(__file__).resolve().parents[1] / "src" / "mofu" / "web"
            text_src = (web / "text.js").read_text(encoding="utf-8")
            core_src = (web / "core.js").read_text(encoding="utf-8")
            fn_match = re.search(r"function deviceDetail\([\s\S]*?\n\}", core_src)
            self.assertIsNotNone(fn_match)
            script = (
                text_src.replace("const TEXT =", "globalThis.TEXT =")
                + "\nlet lang = 'vi';\nconst t = () => TEXT[lang];\n"
                + fn_match.group(0)
                + f"""
const assert = require('assert');
const d = {json.dumps(info)};
const vi = deviceDetail(d);
assert(vi.includes('RTX 2060') && vi.includes('Vulkan'), vi);
lang = 'en';
const en = deviceDetail(d);
assert(en.includes('RTX 2060') && en.includes('Vulkan'), en);
"""
            )
            done = subprocess.run(["node"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_disable_power_throttling_succeeds_on_windows(self) -> None:
        from mofu.core.hardware import disable_power_throttling

        self.assertTrue(disable_power_throttling())

    def test_start_batch_returns_minus_one_when_previous_batch_is_alive(self) -> None:
        self.api.open_paths([str(self.chapter)])
        blocker = threading.Event()
        alive = threading.Thread(target=blocker.wait, args=(5,), daemon=True)
        alive.start()
        self.api._batch = alive
        try:
            self.assertEqual(self.api.start_batch(False), -1)
        finally:
            blocker.set()
            alive.join(timeout=2)

    def test_set_lines_ignores_closed_chapter_and_out_of_bounds_index(self) -> None:
        self.api.set_lines(0, [{"s": "orphan", "box": [0, 0, 10, 10]}])
        self.api.open_paths([str(self.chapter)])
        self.api.set_lines(-1, [{"s": "neg", "box": [0, 0, 10, 10]}])
        self.api.set_lines(3, [{"s": "oob", "box": [0, 0, 10, 10]}])
        self.assertNotIn(-1, self.api._chapter.pages)
        self.assertNotIn(3, self.api._chapter.pages)

    def test_recent_prunes_stale_cover_cache_entries(self) -> None:
        self.api.open_paths([str(self.chapter)])
        self.api._covers["stale_key"] = "data:image/jpeg;base64,old"
        entries = self.api.recent()
        self.assertEqual(len(entries), 1)
        self.assertNotIn("stale_key", self.api._covers)
        self.assertIn(entries[0]["key"], self.api._covers)

    def test_busy_tracks_single_read_and_keep_skips_stale_chapter_remember(self) -> None:
        folder2 = self.root / "ch2"
        folder2.mkdir()
        self._save_page(folder2 / "1.png")
        seen_busy = []
        orig_read = self.engine.read_page

        def spying_read(path):
            seen_busy.append(self.api._busy())
            return orig_read(path)

        self.engine.read_page = spying_read
        self.api.open_paths([str(self.chapter)])
        ch1 = self.api._chapter
        self.api.read_page(0)
        self.assertEqual(seen_busy, [True])
        self.assertFalse(self.api._busy())

        self.api.open_paths([str(folder2)])
        ch2 = self.api._chapter
        self.api._keep(ch1, 0, [{"s": "late", "box": [0, 0, 10, 10]}])
        self.assertEqual(self.api._library.recent()[0]["key"], ch2.key)

    def test_multiline_text_and_ruby_preserve_newlines_in_export(self) -> None:
        from mofu.core.library import Chapter
        from mofu.core.markup import strip_ruby

        text = "｜目次《もくじ》\n・第1話《わ》"
        self.assertEqual(strip_ruby(text), "目次\n・第1話")
        ch = Chapter(files=[Path("p1.png")], folder=None, store=self.api._library.store)
        ch.pages = {0: [{"s": text, "box": [0, 0, 10, 10]}]}
        self.assertEqual(ch.export_text(furigana=True), "/p1.png\n｜目次《もくじ》\n・第1話《わ》\n")
        self.assertEqual(ch.export_text(furigana=False), "/p1.png\n目次\n・第1話\n")

    def test_js_ruby_and_strip_ruby_preserve_newlines(self) -> None:
        import subprocess

        core_js = (Path(__file__).resolve().parents[1] / "src" / "mofu" / "web" / "core.js").read_text(encoding="utf-8")
        ruby_lines = "\n".join(core_js.splitlines()[3:9])
        script = (
            "const assert = require('assert');\n"
            "const FURIGANA = { html: (b, r) => `<ruby>${b}<rt>${r}</rt></ruby>` };\n"
            f"{ruby_lines}\n"
            "const s = '｜目次《もくじ》\\n・第1話《わ》';\n"
            "assert.strictEqual(stripRuby(s), '目次\\n・第1話');\n"
            "assert.strictEqual(ruby(s), '<ruby>目次<rt>もくじ</rt></ruby>\\n・第1<ruby>話<rt>わ</rt></ruby>');\n"
            "assert.strictEqual(stripRuby('｜跨ぐ\\n文字《よみ》'), '｜跨ぐ\\n文字');\n"
            "assert.strictEqual(stripRuby('｜文字《よ\\nみ》'), '｜文字《よ\\nみ》');\n"
        )
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, msg=res.stderr)


class BareKanjiTests(unittest.TestCase):
    def test_a_reading_that_runs_on_is_laid_on_the_whole_name(self) -> None:
        from mofu.core import ruby

        for given, whole in (("鬼ヶ｜島《おにがしま》さん", "｜鬼ヶ島《おにがしま》さん"), ("｜鬼《おにがしま》ヶ島とて", "｜鬼ヶ島《おにがしま》とて"),
                             ("｜吉備《きびつ》津とは", "｜吉備津《きびつ》とは"), ("｜木《きのしま》ノ嶋", "｜木ノ嶋《きのしま》")):
            self.assertEqual(ruby.whole_places(given), whole)
        for right in ("｜洞《ほら》ヶ｜峠《とうげ》さん", "｜鬼《おに》ヶ島", "三ヶ｜月《げつ》", "｜吉備《きび》津", "｜学校《がっこう》長", "｜木《き》ノ｜嶋《しま》", "｜木《きのこ》ノ嶋"):
            self.assertEqual(ruby.whole_places(right), right)

    def test_rare_kanji_the_first_reader_does_not_know(self):
        def looks(*texts):
            return [lambda t=t: t for t in texts]
        text = "三途｜有太《ゆうた》16"
        self.assertEqual(ruby.rarer_kanji(text, {2}, looks("三途 宥太16", "三途宥太16")), "三途｜宥太《ゆうた》16")
        self.assertEqual(ruby.rarer_kanji(text, {2}, looks("三途宥太16", "三途有太16")), text)          # not at every margin
        self.assertEqual(ruby.rarer_kanji(text, set(), looks("三途宥太16")), text)                     # never in doubt
        self.assertEqual(ruby.rarer_kanji("｜一瞬《いっしゅん》で", {0}, looks("二瞬で", "二瞬で")), "｜一瞬《いっしゅん》で")

    def test_furigana_read_with_nothing_else_in_sight(self):
        def says(marked, *looks):
            run = ruby.runs_in(marked, 0, 99)[0]
            return ruby.alone_says(marked, run, [lambda t=t: t for t in looks])
        self.assertEqual(says("｜七月《なつき》を", "ななつき", "ななつき", "ナナツキ"), "｜七月《ななつき》を")
        self.assertEqual(says("｜李《い》｜美人《びじん》を", "りいびじん", "りびじん", "りびじん"), "｜李《り》｜美人《びじん》を")
        self.assertEqual(says("｜李《い》｜美人《びじん》を", "りいびじん", "リリびじん", "りびじん", "りいびじん", "りびじん"),
                         "｜李《り》｜美人《びじん》を")                                       # the second only at its own size
        for kept, *looks in (("｜七月《なつき》を", "ななつき", "なつき"),                       # one reader sees it as it is
                             ("｜李《い》｜美人《びじん》を", "りいびじん", "りびじん", "ひしん", "りいびじん", "りびじん"),  # each alone
                             ("｜学校《がっこう》", "がつこう", "がつこう", "がつこう"),               # size only
                             ("｜暴言《ぼうげん》", "ほうけん", "ほうけん", "ほうけん"),               # voicing marks only
                             ("｜演劇部《えんげきぶ》", "えんげき", "えんげき", "えんげき"),           # cut short
                             ("｜遅刻《ちこく》", "もこく", "もこく", "わこく")):                     # no way to read it
            self.assertEqual(says(kept, *looks), kept)

    def test_a_look_that_differs_in_a_voicing_mark_alone_counts_for_the_word(self) -> None:
        from mofu.core import ruby

        for first, second, whole in ((["さぐ"], ["さく"], "｜探《さぐ》る"), (["さぐ"], ["さご"], "探る"), (["さく"], ["ここ"], "探る")):
            self.assertEqual(ruby.seen_twice("探る", first, second, set()), whole)

    def test_a_listed_reading_covers_a_whole_name_with_a_small_ke(self) -> None:
        from mofu.core import ruby

        for listed in (["おにがしま"], ["じょうほう", "おに が しま"], ["おに か しま"]):
            for marked in ("鬼ヶ島の話", "｜鬼《おに》ヶ｜島《しま》の話"):
                self.assertEqual(ruby.over_small_ke(marked, listed), "｜鬼ヶ島《おにがしま》の話")
        for marked, listed in (("｜洞《ほら》ヶ｜峠《とうげ》", ["ほら とうげ"]), ("鬼ヶ島", ["おに しま"]), ("｜鬼《おに》ヶ島", ["おに"])):
            self.assertEqual(ruby.over_small_ke(marked, listed), marked)

    def test_an_own_reading_covers_the_whole_quoted_name(self) -> None:
        from mofu.core import ruby

        self.assertEqual(ruby.quoted_whole('"塔の｜一派《チャンドラ》"だ'), '"｜塔の一派《チャンドラ》"だ')
        for right in ("彼の｜精神面《メンタル》に", '"塔の｜一派《イッパ》"だ', '"塔の｜一派《チャンドラ》だ"'):
            self.assertEqual(ruby.quoted_whole(right), right)

    def test_a_name_stands_between_the_words_beside_it(self) -> None:
        from mofu.core import ruby

        marked = "｜梅《ばい》婕姉は｜亡《な》くなった｜李《り》｜美人《びじん》を"
        looks = [["ばいしょうよ", "な り いび じん"], ["ばいしょう よ", "な り び じん"], ["ばいしょうよ", "なりびじん"]]
        self.assertEqual(ruby.name_between(marked, looks), "｜梅婕姉《ばいしょうよ》は｜亡《な》くなった｜李《り》｜美人《びじん》を")
        self.assertEqual(ruby.name_between(marked, looks[:2]), marked)                     # seen once only
        self.assertEqual(ruby.name_between(marked.replace("美人《びじん》", "美人"), looks), marked.replace("美人《びじん》", "美人"))     # two words lack one

    def test_a_lone_figure_left_bare_is_no_name(self) -> None:
        from mofu.core import ruby

        for marked, said in (("｜野《の》ネズミ一｜匹《びき》｜残《のこ》すつもりは｜無《な》い!", ["の", "びきのこ", "な"]),
                             ("｜裏《うら》では｜粛清《しゅくせい》という二｜面性《めんせい》が｜垣間見《かいまみ》える", ["うら", "しゅくせい", "めんせい", "かいまみ"])):
            with self.subTest(marked=marked):
                self.assertEqual(ruby.name_between(marked, [said, said, said]), marked)

    def test_the_reading_of_a_word_and_a_latin_letter_is_two(self) -> None:
        from mofu.core import ruby

        self.assertEqual(ruby.attach("先生公式Xは", ["せんせいこうしきエックス"], lambda: "先生公式Xは"), "｜先生公式《せんせいこうしき》｜X《エックス》は")

    def test_bare_word_takes_the_reading_two_more_looks_agree_on(self) -> None:
        from mofu.core import ruby

        name = ["きとういちろう"]                                      # the reading beside it again, misread
        self.assertEqual(ruby.seen_twice("超人/キーパー｜佐藤一郎《さとういちろう》", name, name, set()),
                         "超人/キーパー｜佐藤一郎《さとういちろう》")
        wide = ["がっ たい ち か ら"]                                 # set wide: three pieces over one word
        self.assertEqual(ruby.seen_twice('"｜合体《がったい》"する能力!?', wide, wide, set()), '"｜合体《がったい》"する｜能力《ちから》!?')
        self.assertEqual(ruby.seen_twice("恋マヴで｜葵《あおい》たん", ["こい", "あおい"], ["こい", "あおい"], set()),
                         "｜恋《こい》マヴで｜葵《あおい》たん")
        self.assertEqual(ruby.seen_twice("恋マヴで｜葵《あおい》たん", ["こい", "あおい"], ["あおい"], set()),
                         "恋マヴで｜葵《あおい》たん")                       # only one look has it
        self.assertEqual(ruby.seen_twice("2巻発売?", ["かんはつ"], ["かんはつ"], set()), "2巻発売?")    # part of a word
        self.assertEqual(ruby.seen_twice("目立たない", ["めいだ"], ["めいだ"], set()), "｜目立《めいだ》たない")       # one kana off めだ: as seen
        credit = "｜原作《げんさく》たけぐし｜一本《いっぽん》みたらし三大"      # a name; the other words come and go between looks
        self.assertEqual(ruby.seen_twice(credit, ["いっぽん", "さんた"], ["いっぽん", "げんさく", "原作", "さんた"], set()),
                         "｜原作《げんさく》たけぐし｜一本《いっぽん》みたらし｜三大《さんた》")
        self.assertEqual(ruby.seen_twice(credit, ["いっぽん", "さんた"], ["げんさく", "さんだ"], set()), credit)
        self.assertEqual(ruby.seen_twice("目立たない", ["めだ"], ["めだ"], set()), "｜目立《めだ》たない")

    def test_word_read_as_it_cannot_sound_takes_the_slip_put_right(self) -> None:
        from mofu.core import ruby

        self.assertEqual(ruby.read_again("｜宮守《やもり》さん", "｜宮守《みやもり》さん"), "｜宮守《みやもり》さん")
        self.assertEqual(ruby.read_again("｜宮守《やもり》さん", "｜宮守《きゅうしゅ》さん"), "｜宮守《やもり》さん")  # another word
        self.assertEqual(ruby.read_again("｜学校《がっこう》だ", "｜学校《がくこう》だ"), "｜学校《がっこう》だ")  # nothing wrong
        self.assertEqual(ruby.read_again("｜本気《マジ》だ", "｜本気《ほんき》だ"), "｜本気《マジ》だ")

    def test_name_unknown_to_the_dictionary_takes_the_only_reading_listed(self) -> None:
        from mofu.core import ruby

        name = "わたしは「董野」さん"
        self.assertEqual(ruby.seen_twice(name, ["すみれの"], ["すみれの"], set()), "わたしは「｜董野《すみれの》」さん")
        self.assertEqual(ruby.seen_twice(name, ["すみれの"], ["ナみれの"], set()), name)
        self.assertEqual(ruby.seen_twice(name, ["すみれの"], ["すみれの"], {"すみれの"}), name)       # a neighbour's
        self.assertEqual(ruby.seen_twice("尾鳥たん", ["いる"], ["いる"], set()), "尾鳥たん")


if __name__ == "__main__":
    unittest.main()
