"""Updates: which release is newer, what may be fetched, and that a damaged file is never run."""

import hashlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mofu import update


def release(tag, package=True, host=update.OFFICIAL, draft=False):
    number = tag.lstrip("v")
    names = ["MoFu-Setup-%s.exe" % number] + ([f"MoFu-Update-{number}.exe", "SHA256SUMS.txt"] if package else [])
    return {"tag_name": tag, "draft": draft, "html_url": update.OFFICIAL + "tag/" + tag,
            "assets": [{"name": n, "size": 7, "browser_download_url": host + f"download/{tag}/{n}"} for n in names]}


class TestNewest(unittest.TestCase):
    def test_versions_are_compared_as_numbers(self):
        found = update.newest([release("v0.9.0"), release("v0.10.0"), release("v0.1.0")], "0.1.1")
        self.assertEqual(found["version"], "0.10.0")

    def test_nothing_newer(self):
        self.assertIsNone(update.newest([release("v0.1.0"), release("v0.1.1"), release("v0.2.0", draft=True)], "0.1.1"))

    def test_without_an_update_file_only_the_page_is_offered(self):
        found = update.newest([release("v0.2.0", package=False)], "0.1.1")
        self.assertEqual((found["package"], found["page"]), ("", update.OFFICIAL + "tag/v0.2.0"))

    def test_files_from_elsewhere_are_not_taken(self):
        found = update.newest([release("v0.2.0", host="https://evil.example/")], "0.1.1")
        self.assertEqual(found["package"], "")


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.found = update.newest([release("v0.2.0")], "0.1.1")

    def serve(self, body: bytes, listed: bytes):
        sums = f"{hashlib.sha256(listed).hexdigest()}  MoFu-Update-0.2.0.exe\n".encode()

        def opened(url, timeout):
            answer = io.BytesIO(sums if url.endswith("SHA256SUMS.txt") else body)
            answer.headers = {"Content-Length": str(len(body))}
            return answer
        return mock.patch.object(update, "_open", opened)

    def test_a_good_file_is_kept(self):
        with self.serve(b"program", b"program"):
            self.assertEqual(update.download(self.found, self.folder).read_bytes(), b"program")

    def test_a_damaged_or_changed_file_is_thrown_away(self):
        with self.serve(b"tampered", b"program"), self.assertRaises(ValueError):
            update.download(self.found, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_only_this_projects_files(self):
        with self.assertRaises(ValueError):
            update.download({**self.found, "package": "https://evil.example/MoFu-Update-0.2.0.exe"}, self.folder)

    def test_a_failed_download_leaves_no_partial_file(self):
        sums = f"{hashlib.sha256(b'program').hexdigest()}  MoFu-Update-0.2.0.exe\n".encode()

        class BrokenStream:
            headers = {"Content-Length": "100"}

            def __init__(self):
                self.calls = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _size=-1):
                self.calls += 1
                if self.calls == 1:
                    return b"part"
                raise OSError("connection dropped")

        def opened(url, timeout):
            if url.endswith("SHA256SUMS.txt"):
                answer = io.BytesIO(sums)
                answer.headers = {"Content-Length": str(len(sums))}
                return answer
            return BrokenStream()

        with mock.patch.object(update, "_open", opened), self.assertRaises(OSError):
            update.download(self.found, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
