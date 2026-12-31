"""The furigana reader: a manga fine-tune of PaddleOCR-VL, served by llama.cpp's llama-server on this computer.

Asked "OCR2:" about a block of text, it lists everything printed small there, which is the furigana. It runs as a
separate program that only this computer can reach, started when first needed and ended with the app."""

from __future__ import annotations

import atexit
import base64
import ctypes
import hashlib
import http.client
import io
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

from mofu.core.hardware import disable_power_throttling
from mofu.core.library import data_dir
from mofu.core.messages import Bilingual

FOLDER = "paddleocr-vl-manga"
WEIGHTS = "PaddleOCR-VL-1.8-manga-ft-Q4_K_M.gguf"
PROJECTOR = "PaddleOCR-VL-1.8-manga-ft-mmproj-Q8.gguf"
SERVER = Path("llama") / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
COMMIT_NEEDED_GB = 3.3          # measured: the server takes about 3.1 GB
START_SECONDS = 120
ASK_SECONDS = 120
CONNECT_SECONDS = 3             # on this computer it takes none; now and then Windows leaves one hanging for 21
MAX_IMAGE_PIXELS = 650_000      # 0.4 GB of graphics memory; 900_000 took 1.1 and, on a full card, 24 s or an error 500
MAX_IMAGE_SIDE = 1200
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def pick_device(listing: str, card: str) -> str:
    """llama.cpp's name for the graphics card called card, from its --list-devices output; "" when it is not
    there. The built-in graphics of the processor is listed too and must not be taken."""
    for line in listing.splitlines():
        name, _, rest = line.strip().partition(": ")
        if card and card in rest:
            return name
    return ""


def _kernel32():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    kernel.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    kernel.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel


def _log_furi(message: str) -> None:
    try:
        folder = data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "furi.log", "a", encoding="utf-8") as out:
            out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def _end_with_this_program(process: subprocess.Popen) -> None:
    """Have Windows end the server when this program ends, even if it is killed: it holds gigabytes."""
    if sys.platform != "win32":
        return

    class Limits(ctypes.Structure):
        _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("flags", ctypes.c_uint32),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", ctypes.c_uint32), ("f", ctypes.c_size_t),
                    ("g", ctypes.c_uint32), ("h", ctypes.c_uint32), ("io", ctypes.c_ulonglong * 6),
                    ("rest", ctypes.c_size_t * 4)]

    kernel = _kernel32()
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        _log_furi(f"CreateJobObjectW failed (error={ctypes.get_last_error()})")
        return
    limits = Limits(flags=0x2000)                                   # kill when the last handle closes
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        _log_furi(f"SetInformationJobObject failed (error={ctypes.get_last_error()})")
        kernel.CloseHandle(job)
        return
    if not kernel.AssignProcessToJobObject(job, int(process._handle)):
        _log_furi(f"AssignProcessToJobObject failed (error={ctypes.get_last_error()})")
        kernel.CloseHandle(job)
        return
    process._job = job                                              # the handle lives as long as the process object


class _QuickConnection(http.client.HTTPConnection):
    """Gives up soon on a connection that hangs, yet waits as long as asked for the answer."""

    def connect(self) -> None:
        patience, self.timeout = self.timeout, CONNECT_SECONDS
        try:
            super().connect()
        finally:
            self.timeout = patience
        self.sock.settimeout(patience)


class _QuickHandler(urllib.request.HTTPHandler):
    def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_QuickConnection, req)


_open = urllib.request.build_opener(_QuickHandler).open


class FuriganaModel:
    def __init__(self, models: Path) -> None:
        self.models = Path(models)
        self._process: subprocess.Popen | None = None
        self._address = ""
        self._key = ""
        self.device = ""
        self.why_cpu = ""
        self._last_card = ""
        self._answers: dict[tuple, str] = {}   # picture and prompt -> its answer: checks share many cuts
        self._asking = threading.Lock()        # one question at a time: a failed one starts the server anew
        atexit.register(self.close)

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def missing(self) -> Path | None:
        for needed in (self.models / SERVER, self.models / FOLDER / WEIGHTS, self.models / FOLDER / PROJECTOR):
            if not needed.is_file():
                return needed
        return None

    @staticmethod
    def _probe_vulkan(server: Path, card: str) -> tuple[str, int | str, str]:
        """Return (vulkan_device, returncode_or_error, combined_output)."""
        try:
            listing = subprocess.run([str(server), "--list-devices"], capture_output=True, text=True,
                                     errors="replace", timeout=60, creationflags=HIDDEN)
            output = (listing.stdout or "") + (listing.stderr or "")
            return pick_device(output, card), listing.returncode, output
        except (OSError, subprocess.SubprocessError) as exc:
            return "", type(exc).__name__, str(exc)

    def start(self, card: str) -> None:
        """Start the server and wait until it has the model in. card is the graphics card to use, "" for none."""
        if self.running:
            return
        self._last_card = card
        server = self.models / SERVER
        device = ""
        if card:
            device, rc, output = self._probe_vulkan(server, card)
            if not device:
                time.sleep(0.5)
                device, rc, output = self._probe_vulkan(server, card)
            if not device:
                _log_furi(f"Vulkan device not found for card={card!r} (rc={rc}): {output.strip()[:600]!r}")
                self.why_cpu = "vulkan"
            else:
                self.why_cpu = ""
        else:
            self.why_cpu = "no_card"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self._key = secrets.token_hex(16)                     # so that no web page in a browser can use it
        # flash attention is off: with it this model reads nonsense on the graphics card
        # on the processor it would otherwise take every core, and a computer held at its limit for minutes may not cope
        where = ["--device", device, "-ngl", "99"] if device else ["--device", "none", "-t", str(max(2, (os.cpu_count() or 4) // 2))]
        proc = subprocess.Popen(
            [str(server), "-m", str(self.models / FOLDER / WEIGHTS), "--mmproj", str(self.models / FOLDER / PROJECTOR),
             "--jinja", "-c", "4096", "-np", "1", "--temp", "0", "-fa", "off", "--cache-ram", "0", "--host", "127.0.0.1",
             "--port", str(port), "--api-key", self._key, *where],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=HIDDEN)
        self._process = proc
        _end_with_this_program(proc)
        if sys.platform == "win32":
            disable_power_throttling(int(proc._handle))
        self._address = f"http://127.0.0.1:{port}"
        self.device = card if device else "CPU"
        deadline = time.monotonic() + START_SECONDS
        while time.monotonic() < deadline and proc.poll() is None and self._process is proc:
            try:
                urllib.request.urlopen(self._address + "/health", timeout=3).close()
                return
            except (urllib.error.URLError, OSError):
                time.sleep(0.5)
        self.close()
        raise Bilingual("Không khởi động được model furigana.", "The furigana model could not be started.")

    def _send_once(self, img: Image.Image, prompt: str, max_tokens: int) -> str:
        png = io.BytesIO()
        img.save(png, "PNG")
        url = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
        body = {"temperature": 0, "max_tokens": max_tokens, "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": prompt}]}]}
        request = urllib.request.Request(
            self._address + "/v1/chat/completions", json.dumps(body).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        with _open(request, timeout=ASK_SECONDS) as answer:
            return json.load(answer)["choices"][0]["message"]["content"]

    def ask(self, crop: Image.Image, prompt: str, max_tokens: int) -> str:
        """The model's answer to a prompt about a picture: "OCR:" reads the main text, "OCR2:" the small print."""
        key = prompt, max_tokens, crop.mode, crop.size, hashlib.sha256(crop.tobytes()).digest()
        with self._asking:
            if key not in self._answers:                        # it answers the same picture the same way every time
                self._answers[key] = self._ask_now(crop, prompt, max_tokens)
                for old in list(self._answers)[:-256]:
                    del self._answers[old]
            return self._answers[key]

    def _ask_now(self, crop: Image.Image, prompt: str, max_tokens: int) -> str:
        img = crop.convert("RGB")
        orig_size = img.size
        scale = min(
            1.0,
            MAX_IMAGE_SIDE / max(1, img.width, img.height),
            math.sqrt(MAX_IMAGE_PIXELS / max(1, img.width * img.height)),
        )
        if scale < 1.0:
            img = img.resize(
                (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
                Image.Resampling.LANCZOS,
            )
        try:
            try:
                return self._send_once(img, prompt, max_tokens)
            except urllib.error.HTTPError:
                raise
            except urllib.error.URLError as exc:            # not reached: one missed connection must not lose the page
                _log_furi(f"no connection for prompt={prompt!r}: {exc.reason!r}")
                if not self.running:
                    raise
                return self._send_once(img, prompt, max_tokens)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:600]
            except OSError:
                pass
            _log_furi(f"HTTP {exc.code} for prompt={prompt!r} orig={orig_size} sent={img.size}: {detail!r}")
            if exc.code != 500:
                raise
            retry_img = img
            if img.width * img.height > 400_000:
                rscale = min(1.0, 720.0 / max(1, img.width, img.height))
                if rscale < 1.0:
                    retry_img = img.resize(
                        (max(1, round(img.width * rscale)), max(1, round(img.height * rscale))),
                        Image.Resampling.LANCZOS,
                    )
            card = self._last_card
            self.close()
            self.start(card)
            try:
                return self._send_once(retry_img, prompt, max_tokens)
            except urllib.error.HTTPError as exc2:
                detail2 = ""
                try:
                    detail2 = exc2.read(400).decode("utf-8", errors="replace").strip()
                except OSError:
                    pass
                _log_furi(f"HTTP {exc2.code} (retry) for prompt={prompt!r} orig={orig_size} sent={retry_img.size}: {detail2!r}")
                raise

    def readings(self, crop: Image.Image) -> list[str]:
        """The lines of small lettering the model sees in a crop holding one block of text."""
        return [line for line in self.ask(crop, "OCR2:", 200).splitlines() if line.strip()]

    def text(self, crop: Image.Image) -> str:
        """What the model reads as the main text of a crop, on one line."""
        def lines(image: Image.Image) -> list[str]:
            return [line.strip() for line in self.ask(image, "OCR:", 256).split("\n") if line.strip()]

        seen = lines(crop)
        # A level line still leaning in its frame is taken for columns of one letter each, right to left: set it straight.
        if len(seen) >= 3 and crop.width >= 2 * crop.height and all(len(line) == 1 for line in seen):
            for turn in (-8, 8):
                again = lines(crop.convert("RGB").rotate(turn, Image.Resampling.BICUBIC, expand=True, fillcolor="white"))
                if len(again) == 1 and len(set(again[0]) & set(seen)) >= 2:
                    return again[0]
            seen.reverse()
        return "".join(seen)

    def close(self) -> None:
        process, self._process = self._process, None
        self.device = ""
        self._address = ""
        self.why_cpu = ""
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        job = getattr(process, "_job", None) if process is not None else None
        if job and sys.platform == "win32":
            _kernel32().CloseHandle(job)
            process._job = None
