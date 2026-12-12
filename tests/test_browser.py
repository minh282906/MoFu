"""Browser mode: the page is served to this computer's browser, and only that page may call the Api."""

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from mofu.browser import BrowserApi, make_server
from mofu.core.library import Library


class _Engine:
    furigana = sfx = False
    settings = None

    def release_furigana(self):
        pass


class TestServer(unittest.TestCase):
    def setUp(self):
        data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, data, True)
        self.api = BrowserApi(Library(data), _Engine())
        self.server = make_server(self.api, "secret", 0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.api._disconnect)

    def post(self, name, args=(), key="secret", host=None):
        headers = {"X-MoFu-Key": key, "Content-Type": "application/json"}
        if host:
            headers["Host"] = host
        request = urllib.request.Request(f"{self.base}/api/{name}", json.dumps(list(args)).encode(), headers)
        with urllib.request.urlopen(request, timeout=10) as answer:
            return json.load(answer)

    def refused(self, *args, **kwargs):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.post(*args, **kwargs)
        return caught.exception.code

    def test_serves_the_page(self):
        with urllib.request.urlopen(self.base + "/index.html?k=secret", timeout=10) as answer:
            self.assertIn(b"bridge.js", answer.read())

    def test_the_browser_does_not_start_another_copy(self):
        with mock.patch("subprocess.Popen") as popen:
            self.post("open_in_browser")
        popen.assert_not_called()

    def test_the_tab_has_the_logo(self):
        with urllib.request.urlopen(self.base + "/mofu.ico", timeout=10) as answer:
            self.assertEqual(answer.headers["Content-Type"], "image/x-icon")
        self.assertIn('href="mofu.ico"', (Path(__file__).parents[1] / "src/mofu/web/index.html").read_text("utf-8"))

    def test_serves_nothing_outside_the_web_folder(self):
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(self.base + "/..%2f..%2fapp.py", timeout=10)

    def test_calls_the_api(self):
        self.post("set_setting", ["theme", "dark"])
        self.assertEqual(self.post("boot")["settings"]["theme"], "dark")

    def test_refuses_without_the_key(self):
        self.assertEqual(self.refused("boot", key="guess"), 403)

    def test_refuses_another_host_name(self):
        # a web page whose domain was pointed at 127.0.0.1 would arrive under its own name
        self.assertEqual(self.refused("boot", host="evil.example"), 403)

    def test_answers_to_its_own_short_name(self):
        port = self.server.server_address[1]
        self.post("boot", host=f"mofu.localhost:{port}")
        self.assertEqual(self.refused("boot", host=f"other.localhost:{port}"), 403)

    def test_language_and_theme_reach_the_small_window(self):
        self.api._looks.clear()
        self.post("set_setting", ["sound", False])
        self.assertFalse(self.api._looks.is_set())
        for name, value in (("lang", "en"), ("theme", "light")):
            self.api._looks.clear()
            self.post("set_setting", [name, value])
            self.assertTrue(self.api._looks.is_set(), name)

    def test_one_click_editing_is_off_until_chosen(self):
        self.assertIs(self.post("boot")["settings"]["one_click_edit"], False)
        self.post("set_setting", ["one_click_edit", True])
        self.assertIs(self.post("boot")["settings"]["one_click_edit"], True)

    def test_only_public_methods(self):
        for name in ("_apply", "_ask", "_disconnect", "__init__", "nothing"):
            self.assertEqual(self.refused(name), 404, name)

    def test_events_reach_the_page(self):
        stream = urllib.request.urlopen(self.base + "/events?k=secret", timeout=10)
        self.addCleanup(stream.close)
        self.assertEqual(stream.readline(), b": ready\n")
        stream.readline()
        self.api._send("progress", {"done": 1})
        self.assertEqual(json.loads(stream.readline()[len(b"data: "):]), ["progress", {"done": 1}])

    def test_the_page_is_told_when_mofu_leaves_it(self):
        stream = urllib.request.urlopen(self.base + "/events?k=secret", timeout=10)
        self.addCleanup(stream.close)
        stream.readline(), stream.readline()
        self.api._leave("back")
        event, payload = json.loads(stream.readline()[len(b"data: "):])
        self.assertEqual(event, "bye")
        self.assertIn("app", payload["text"])
        stream.readline()
        self.assertEqual(stream.read(), b"")                  # and the stream ends

    def test_a_newer_tab_takes_over(self):
        first = urllib.request.urlopen(self.base + "/events?k=secret", timeout=10)
        self.addCleanup(first.close)
        first.readline(), first.readline()
        second = urllib.request.urlopen(self.base + "/events?k=secret", timeout=10)
        self.addCleanup(second.close)
        second.readline(), second.readline()
        line = first.readline()
        while line.startswith(b":") or line == b"\n":
            line = first.readline()
        self.assertEqual(json.loads(line[len(b"data: "):])[0], "bye")
        self.assertEqual(len(self.api._listeners), 1)

    def test_dialogs_are_the_given_ones(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        self.api._ask = lambda kind, name="": [str(folder)]
        self.assertIsNone(self.post("open_folder"))          # an empty folder holds no pages
        self.api._ask = lambda kind, name="": []
        self.assertIsNone(self.post("open_images"))


if __name__ == "__main__":
    unittest.main()
