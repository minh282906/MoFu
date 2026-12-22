"""Tests for on-demand model packs, resumable download, SHA-256 verification, zip-slip guard, and Api wiring."""

from __future__ import annotations

import hashlib
import http.server
import io
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mofu import update
from mofu.app import Api
from mofu.core import model_packs
from mofu.core.library import Library
from mofu.core.local_ocr import models_dir
from mofu.core.messages import Bilingual


def _make_pack_zip(rel_paths: tuple[str, ...], extra: dict[str, bytes] | None = None) -> tuple[bytes, str]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in rel_paths:
            zf.writestr(rel, f"data:{rel}".encode() * 40)
        for name, content in (extra or {}).items():
            zf.writestr(name, content)
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()


class _RangeServer:
    """Tiny local HTTP server serving in-memory bytes with configurable Range support."""

    def __init__(self, files: dict[str, bytes], allow_range: bool = True, chunk_delay: float = 0.0) -> None:
        self.files = files
        self.allow_range = allow_range
        self.chunk_delay = chunk_delay
        self.requests: list[tuple[str, str | None]] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                name = self.path.lstrip("/")
                range_hdr = self.headers.get("Range")
                outer.requests.append((name, range_hdr))
                if name not in outer.files:
                    self.send_response(404)
                    self.end_headers()
                    return
                payload = outer.files[name]
                total = len(payload)
                if outer.allow_range and range_hdr and range_hdr.startswith("bytes="):
                    start_s = range_hdr.removeprefix("bytes=").split("-", 1)[0]
                    start = int(start_s) if start_s else 0
                    if start >= total:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{total}")
                        self.end_headers()
                        return
                    body = payload[start:]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{total - 1}/{total}")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                else:
                    body = payload
                    self.send_response(200)
                    self.send_header("Content-Length", str(total))
                    self.end_headers()
                step = max(1, total // 8)
                for pos in range(0, len(body), step):
                    if outer.chunk_delay:
                        threading.Event().wait(outer.chunk_delay)
                    try:
                        self.wfile.write(body[pos:pos + step])
                        self.wfile.flush()
                    except OSError:
                        return

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _RangeServer:
        self.thread.start()
        return self

    def __exit__(self, *args) -> None:
        self.server.shutdown()
        self.server.server_close()


class TestModelPacksStatus(unittest.TestCase):
    def test_status_on_empty_base_only_full_and_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(model_packs.has_any_model(root))
            self.assertEqual(model_packs.status(root)["missing"], ["base", "furi"])

            for rel in model_packs.PACKS["base"]["required"]:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            self.assertTrue(model_packs.has_any_model(root))
            st = model_packs.status(root)
            self.assertTrue(st["base"])
            self.assertFalse(st["furi"])
            self.assertEqual(st["missing"], ["furi"])

            for rel in model_packs.PACKS["furi"]["required"]:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            st = model_packs.status(root)
            self.assertEqual(st["missing"], [])

            (root / model_packs.PACKS["base"]["required"][0]).unlink()
            self.assertFalse(model_packs.pack_installed(root, "base"))


class TestModelPacksDownload(unittest.TestCase):
    def test_fresh_download_verify_and_cleanup(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"])
        sums_txt = f"{sha}  {archive}\n".encode()
        events: list[dict] = []
        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}) as srv, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            model_packs.download_pack("base", folder, progress=events.append, base_url=srv.url)
            self.assertTrue(model_packs.pack_installed(folder, "base"))
            self.assertFalse((folder / ".downloads").exists())
            phases = {e["phase"] for e in events}
            self.assertTrue({"downloading", "verifying", "extracting"}.issubset(phases))

    def test_resume_partial_via_range_206(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"])
        sums_txt = f"{sha}  {archive}\n".encode()
        split = len(data) // 2
        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}, allow_range=True) as srv, \
                tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            part = folder / ".downloads" / f"{archive}.part"
            part.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(data[:split])
            model_packs.download_pack("base", folder, base_url=srv.url)
            self.assertTrue(model_packs.pack_installed(folder, "base"))
            self.assertIn((archive, f"bytes={split}-"), srv.requests)

    def test_server_ignoring_range_falls_back_to_200(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"])
        sums_txt = f"{sha}  {archive}\n".encode()
        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}, allow_range=False) as srv, \
                tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            part = folder / ".downloads" / f"{archive}.part"
            part.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(data[:100])
            model_packs.download_pack("base", folder, base_url=srv.url)
            self.assertTrue(model_packs.pack_installed(folder, "base"))

    def test_cancel_keeps_partial_file(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"])
        sums_txt = f"{sha}  {archive}\n".encode()
        cancel = threading.Event()

        def on_progress(info: dict) -> None:
            if info["phase"] == "downloading":
                cancel.set()

        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}, chunk_delay=0.01) as srv, \
                tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            with self.assertRaises(model_packs.DownloadCancelled):
                model_packs.download_pack("base", folder, progress=on_progress, cancel=cancel, base_url=srv.url)
            part = folder / ".downloads" / f"{archive}.part"
            self.assertTrue(part.is_file())
            self.assertGreater(part.stat().st_size, 0)

    def test_checksum_mismatch_deletes_part(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, _ = _make_pack_zip(model_packs.PACKS["base"]["required"])
        bad_sums = f"{'0' * 64}  {archive}\n".encode()
        with _RangeServer({archive: data, "SHA256SUMS.txt": bad_sums}) as srv, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            with self.assertRaises(Bilingual):
                model_packs.download_pack("base", folder, base_url=srv.url)
            part = folder / ".downloads" / f"{archive}.part"
            self.assertFalse(part.exists())

    def test_zip_slip_is_rejected(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"], extra={"../escape.txt": b"evil"})
        sums_txt = f"{sha}  {archive}\n".encode()
        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}) as srv, tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "models"
            with self.assertRaises(Bilingual):
                model_packs.download_pack("base", folder, base_url=srv.url)
            self.assertFalse((Path(tmp) / "escape.txt").exists())


class TestModelsDirAndUpdateIgnore(unittest.TestCase):
    def test_models_dir_frozen_prefers_existing_beside_exe_else_appdata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe_dir = Path(tmp) / "app"
            exe_dir.mkdir()
            fake_data = Path(tmp) / "data"
            with mock.patch.dict(os.environ, {"MOFU_DATA": str(fake_data)}, clear=False):
                os.environ.pop("OBYG_MODELS", None)
                with mock.patch.object(sys, "frozen", True, create=True), \
                        mock.patch.object(sys, "executable", str(exe_dir / "MoFu.exe")):
                    self.assertEqual(models_dir(), fake_data / "models")
                    # Old 0.1.x marker in a read-only folder must fall back to %LOCALAPPDATA%\MoFu\models
                    old_marker = exe_dir / "models" / "detector" / "manga-text.onnx"
                    old_marker.parent.mkdir(parents=True, exist_ok=True)
                    old_marker.write_bytes(b"old")
                    with mock.patch("mofu.core.local_ocr._can_write_dir", return_value=False):
                        self.assertEqual(models_dir(), fake_data / "models")
                    with mock.patch("mofu.core.local_ocr._can_write_dir", return_value=True):
                        self.assertEqual(models_dir().resolve(), (exe_dir / "models").resolve())
                    # Complete base pack beside exe works even when read-only
                    for rel in model_packs.PACKS["base"]["required"]:
                        p = exe_dir / "models" / rel
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_bytes(b"ok")
                    with mock.patch("mofu.core.local_ocr._can_write_dir", return_value=False):
                        self.assertEqual(models_dir().resolve(), (exe_dir / "models").resolve())

    def test_update_newest_ignores_models_v1_tag(self) -> None:
        releases = [
            {"tag_name": "models-v1", "draft": False, "html_url": "https://example/models", "assets": []},
            {"tag_name": "v0.2.5", "draft": False, "html_url": "https://example/025", "assets": []},
        ]
        self.assertIsNone(update.newest(releases, "0.2.5"))


class TestApiModelPacks(unittest.TestCase):
    def test_load_models_missing_and_download_emits_events(self) -> None:
        archive = model_packs.PACKS["base"]["archive"]
        data, sha = _make_pack_zip(model_packs.PACKS["base"]["required"])
        sums_txt = f"{sha}  {archive}\n".encode()

        class FakeEngine:
            def __init__(self, folder: Path) -> None:
                self.folder = folder

            def packs_status(self) -> dict:
                return model_packs.status(self.folder)

            def load(self, allow_missing_furi: bool = False) -> str:
                return "CPU"

        with _RangeServer({archive: data, "SHA256SUMS.txt": sums_txt}) as srv, tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api = Api(library=Library(root / "store"), engine=FakeEngine(root / "models"))
            sent: list[tuple[str, dict]] = []
            api._send = lambda event, payload: sent.append((event, payload))

            boot = api.boot()
            self.assertFalse(boot["packs"]["base"])
            res = api.load_models()
            self.assertEqual(res["state"], "missing")

            with mock.patch.dict(os.environ, {"MOFU_MODELS_URL": srv.url}):
                dl = api.download_models(["base"])
            self.assertTrue(dl.get("ok"))
            self.assertTrue(dl["packs"]["base"])
            self.assertTrue(any(ev == "model-download" for ev, _ in sent))

            res2 = api.load_models()
            self.assertEqual(res2["state"], "ready")
            self.assertFalse(api._engine.furigana)

            for rel in model_packs.PACKS["furi"]["required"]:
                p = root / "models" / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"x")
            res3 = api.load_models()
            self.assertEqual(res3["state"], "ready")
            self.assertTrue(api._engine.furigana)


if __name__ == "__main__":
    unittest.main()
