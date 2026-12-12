"""Files dropped on the browser: where they may be written, finding the originals, and what saving does with copies."""

import io
import shutil
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
