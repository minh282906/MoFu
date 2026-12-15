"""Files dropped on the browser: where they may be written, finding the originals, and what saving does with copies."""

import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from mofu.core import dropped
from mofu.core.library import Library


class TestDropped(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.library = Library(self.root / "data")
        self.pages = self.root / "series" / "chapter"
        self.pages.mkdir(parents=True)
        for n, shade in ((1, 10), (2, 20)):
            Image.new("L", (8, 8), shade).save(self.pages / f"{n}.png")

    def send(self, token, folder):
        for file in sorted(folder.iterdir()):
            body = file.read_bytes()
            dropped.receive(self.library.store, token, f"{folder.name}/{file.name}", io.BytesIO(body), len(body))
        return dropped.settle(self.library.store, token, self.library.recent())

    def test_nothing_is_written_outside_the_drop(self):
        for path in ("../x.png", "a/../../x.png", "C:/x.png", "a/x.exe", "", "a/b. /x.png"):
            with self.assertRaises(ValueError, msg=path):
                dropped.receive(self.library.store, "abcdef12", path, io.BytesIO(b"1"), 1)
        with self.assertRaises(ValueError):
            dropped.receive(self.library.store, "../../up", "x.png", io.BytesIO(b"1"), 1)
        self.assertFalse((self.root / "x.png").exists())

    def test_an_unknown_folder_is_kept_as_a_copy_and_saving_asks(self):
        paths, copied = self.send("aaaaaa11", self.pages)
        self.assertTrue(copied)
        self.assertEqual([p.name for p in paths], ["chapter"])
        chapter = self.library.chapter(sorted(paths[0].glob("*.png")), paths[0])
        self.assertIsNone(chapter.default_export())
        self.assertIsNone(chapter.project_target())
        self.assertEqual(self.send("bbbbbb22", self.pages)[0], paths)            # dropped again: the same place

    def test_a_known_folder_is_opened_where_it_lies(self):
        self.library.remember(self.library.chapter(sorted(self.pages.glob("*.png")), self.pages))
        self.assertEqual(self.send("cccccc33", self.pages), ([self.pages], False))
        self.assertEqual(list((self.library.store / "dropped").iterdir()), [])

    def test_the_folder_beside_a_known_one_is_found_too(self):
        self.library.remember(self.library.chapter(sorted(self.pages.glob("*.png")), self.pages))
        following = self.root / "series" / "next"
        following.mkdir()
        Image.new("L", (8, 8), 99).save(following / "1.png")
        self.assertEqual(self.send("dddddd44", following), ([following], False))

    def test_a_real_folder_named_dropped_is_still_matched(self):
        real_dropped = self.root / "dropped" / "chapter"
        real_dropped.mkdir(parents=True)
        Image.new("L", (8, 8), 77).save(real_dropped / "1.png")
        self.library.remember(self.library.chapter(sorted(real_dropped.glob("*.png")), real_dropped))
        self.assertEqual(self.send("eeeeee55", real_dropped), ([real_dropped], False))

    def test_locked_previous_copy_does_not_fail_redrop(self):
        first_paths, copied = self.send("ffffff66", self.pages)
        self.assertTrue(copied)
        with mock.patch("mofu.core.dropped.shutil.rmtree"):
            second_paths, second_copied = self.send("gggggg77", self.pages)
        self.assertTrue(second_copied)
        self.assertTrue(second_paths[0].is_dir())
        self.assertEqual(sorted(p.name for p in second_paths[0].glob("*.png")), ["1.png", "2.png"])


if __name__ == "__main__":
    unittest.main()
