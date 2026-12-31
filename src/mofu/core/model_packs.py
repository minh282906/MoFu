"""On-demand model packs: discovery, resumable download, SHA-256 verification, and safe extraction."""

from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

from mofu.core import net
from mofu.core.messages import Bilingual

PACK_TAG = "models-v1"
DEFAULT_BASE_URL = f"https://github.com/minh282906/MoFu/releases/download/{PACK_TAG}/"
CHUNK = 256 * 1024
PROGRESS_INTERVAL = 0.15
SERVER_NAME = "llama-server.exe" if sys.platform == "win32" else "llama-server"

_FURI_REQUIRED: tuple[str, ...] = (
    "paddleocr-vl-manga/PaddleOCR-VL-1.8-manga-ft-Q4_K_M.gguf",
    "paddleocr-vl-manga/PaddleOCR-VL-1.8-manga-ft-mmproj-Q8.gguf",
    f"llama/{SERVER_NAME}",
    *(("llama/llama.dll",) if sys.platform == "win32" else ()),
)

PACKS: dict[str, dict] = {
    "base": {
        "archive": "mofu-models-base-v1.zip",
        "download_mb": 547,
        "required": (
            "detector/hayai-yolo26l-seg.onnx",
            "ppocrv5/det.onnx",
            "ogkalu/detector.onnx",
            "ogkalu/config.json",
            "ogkalu/preprocessor_config.json",
            "hayai-onnx/hayai_prefill_int8.onnx",
            "hayai-onnx/hayai_decode_int8.onnx",
            "hayai-onnx/hayai_onnx_config.json",
            "hayai-onnx/pos_embedding.npy",
            "hayai-onnx/tokenizer.json",
            "hayai-onnx/tokenizer_config.json",
        ),
    },
    "furi": {
        "archive": "mofu-models-furi-v1.zip",
        "download_mb": 804,
        "required": _FURI_REQUIRED,
    },
}

_MARKER_FILES = (
    "detector/hayai-yolo26l-seg.onnx",
    "detector/manga-text.onnx",
    "hayai-onnx/hayai_prefill_int8.onnx",
    "ogkalu/detector.onnx",
    "paddleocr-vl-manga/PaddleOCR-VL-1.8-manga-ft-Q4_K_M.gguf",
)


class DownloadCancelled(Exception):
    """Raised when the user cancels an in-progress model pack download."""


def source_url(override: str | None = None) -> str:
    url = (override or os.environ.get("MOFU_MODELS_URL") or DEFAULT_BASE_URL).strip()
    return url if url.endswith("/") else url + "/"


def has_any_model(folder: Path) -> bool:
    """True when folder already holds any known model file (keeps old 0.1.x/0.2.x and offline installs working)."""
    if not folder.is_dir():
        return False
    return any((folder / rel).is_file() for rel in _MARKER_FILES)


def pack_installed(folder: Path, pack_id: str) -> bool:
    pack = PACKS.get(pack_id)
    if not pack or not folder.is_dir():
        return False
    return all((folder / rel).is_file() for rel in pack["required"])


def status(folder: Path) -> dict:
    base_ok = pack_installed(folder, "base")
    furi_ok = pack_installed(folder, "furi")
    return {
        "folder": str(folder),
        "base": base_ok,
        "furi": furi_ok,
        "missing": [pid for pid, ok in (("base", base_ok), ("furi", furi_ok)) if not ok],
        "sizes": {pid: {"download_mb": p["download_mb"]} for pid, p in PACKS.items()},
        "tag": PACK_TAG,
    }


def _parse_sums(text: str) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in text.splitlines():
        digest, _, name = line.strip().partition(" ")
        name = name.strip().lstrip("*")
        if name and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            sums[name] = digest.lower()
    return sums


def _open(url: str, timeout: float, headers: dict[str, str] | None = None):
    req_headers = {"User-Agent": "MoFu"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    return net.open_url(req, timeout)


def fetch_sums(base_url: str, timeout: float = 20) -> dict[str, str]:
    """Fetch SHA256SUMS.txt from base_url and return {filename: sha256_hex}."""
    url = source_url(base_url) + "SHA256SUMS.txt"
    try:
        with _open(url, timeout) as resp:
            text = resp.read(65536).decode("utf-8", "replace")
    except net.CertificateProblem:
        raise
    except (OSError, urllib.error.URLError) as exc:
        raise Bilingual(
            f"Không tải được danh sách kiểm tra model ({exc}). Hãy kiểm tra mạng rồi thử lại.",
            f"Could not fetch model checksums ({exc}). Check your connection and try again.",
        ) from exc
    sums = _parse_sums(text)
    if not sums:
        raise Bilingual(
            "Danh sách SHA256SUMS.txt của gói model không hợp lệ.",
            "The model pack SHA256SUMS.txt file is invalid or empty.",
        )
    return sums


def _hash_file(path: Path, cancel: threading.Event | None = None) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract(archive: Path, target: Path, cancel: threading.Event | None = None) -> None:
    target_root = target.resolve()
    target_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled
            raw = info.filename.replace("\\", "/")
            posix = PurePosixPath(raw)
            if posix.is_absolute() or ".." in posix.parts:
                raise Bilingual(
                    f"Gói model chứa đường dẫn không an toàn: {info.filename}",
                    f"Model pack contains an unsafe path: {info.filename}",
                )
            dest = (target_root / posix).resolve()
            if not dest.is_relative_to(target_root):
                raise Bilingual(
                    f"Gói model chứa đường dẫn không an toàn: {info.filename}",
                    f"Model pack contains an unsafe path: {info.filename}",
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".tmp")
            try:
                with zf.open(info, "r") as src, open(tmp, "wb") as dst:
                    while chunk := src.read(CHUNK):
                        if cancel is not None and cancel.is_set():
                            raise DownloadCancelled
                        dst.write(chunk)
                os.replace(tmp, dest)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise


def _parse_content_range(header: str) -> tuple[int, int] | None:
    """Parse 'bytes start-end/total' into (start, total)."""
    match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", header.strip(), re.IGNORECASE)
    if not match:
        return None
    start = int(match.group(1))
    total = int(match.group(3)) if match.group(3) != "*" else 0
    return start, total


def _emit(progress: Callable[[dict], None] | None, pack_id: str, phase: str,
          done: int, total: int, speed: float = 0.0) -> None:
    if progress is None:
        return
    pct = min(100, done * 100 // total) if total > 0 else 0
    progress({"pack": pack_id, "phase": phase, "done": done, "total": total, "percent": pct, "speed": round(speed)})


def download_pack(
    pack_id: str,
    folder: Path,
    progress: Callable[[dict], None] | None = None,
    cancel: threading.Event | None = None,
    base_url: str | None = None,
    sums: dict[str, str] | None = None,
    timeout: float = 30,
) -> None:
    """Download, resume if partial, verify SHA-256, and safely extract one model pack into folder."""
    if pack_id not in PACKS:
        raise ValueError(f"Unknown model pack: {pack_id}")
    pack = PACKS[pack_id]
    archive_name = pack["archive"]
    root_url = source_url(base_url)
    table = sums if sums is not None else fetch_sums(root_url, timeout)
    expected = table.get(archive_name)
    if not expected:
        raise Bilingual(
            f"Không tìm thấy mã kiểm tra cho {archive_name}.",
            f"No checksum found for {archive_name}.",
        )

    stage = folder / ".downloads"
    stage.mkdir(parents=True, exist_ok=True)
    part = stage / (archive_name + ".part")
    url = root_url + archive_name

    # Download (with HTTP Range resume support)
    need_download = True
    offset = part.stat().st_size if part.is_file() else 0
    total = 0

    for attempt in range(2):
        headers = {"Range": f"bytes={offset}-"} if offset > 0 else None
        try:
            resp = _open(url, timeout, headers=headers)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and offset > 0 and attempt == 0:
                if _hash_file(part, cancel) == expected:
                    total = offset
                    need_download = False
                    break
                part.unlink(missing_ok=True)
                offset = 0
                continue
            raise Bilingual(
                f"Không tải được {archive_name} (HTTP {exc.code}). Bạn có thể thử tải lại sau.",
                f"Could not download {archive_name} (HTTP {exc.code}). You can retry later.",
            ) from exc
        except net.CertificateProblem:
            raise
        except (OSError, urllib.error.URLError) as exc:
            raise Bilingual(
                f"Mất kết nối khi tải {archive_name} ({exc}). Tiến độ đã giữ lại để tải tiếp.",
                f"Connection lost while downloading {archive_name} ({exc}). Progress is kept to resume.",
            ) from exc

        with resp:
            status_code = getattr(resp, "status", 200)
            mode = "wb"
            if offset > 0 and status_code == 206:
                parsed = _parse_content_range(resp.headers.get("Content-Range", ""))
                if parsed and parsed[0] == offset:
                    mode = "ab"
                    total = parsed[1]
                else:
                    offset = 0
                    total = int(resp.headers.get("Content-Length") or 0)
            else:
                offset = 0
                total = int(resp.headers.get("Content-Length") or 0)

            done = offset
            started = time.monotonic()
            last_emit = 0.0
            try:
                with open(part, mode) as out:
                    while chunk := resp.read(CHUNK):
                        if cancel is not None and cancel.is_set():
                            out.flush()
                            raise DownloadCancelled
                        out.write(chunk)
                        done += len(chunk)
                        now = time.monotonic()
                        if now - last_emit >= PROGRESS_INTERVAL or (total > 0 and done >= total):
                            elapsed = max(0.05, now - started)
                            speed = (done - offset) / elapsed
                            _emit(progress, pack_id, "downloading", done, total, speed)
                            last_emit = now
            except DownloadCancelled:
                raise
            except (OSError, urllib.error.URLError) as exc:
                raise Bilingual(
                    f"Mất kết nối khi tải {archive_name} ({exc}). Tiến độ đã giữ lại để tải tiếp.",
                    f"Connection lost while downloading {archive_name} ({exc}). Progress is kept to resume.",
                ) from exc
            if total == 0:
                total = done
            need_download = False
            break

    if need_download:
        raise Bilingual(
            f"Không tải được {archive_name}.",
            f"Could not download {archive_name}.",
        )

    _emit(progress, pack_id, "verifying", total, total)
    actual = _hash_file(part, cancel)
    if actual != expected:
        part.unlink(missing_ok=True)
        raise Bilingual(
            f"Gói {archive_name} không khớp mã SHA-256. Vui lòng thử tải lại.",
            f"Pack {archive_name} failed SHA-256 verification. Please try downloading again.",
        )

    _emit(progress, pack_id, "extracting", total, total)
    _safe_extract(part, folder, cancel)

    if not pack_installed(folder, pack_id):
        raise Bilingual(
            f"Gói {archive_name} bị thiếu tệp sau khi giải nén.",
            f"Pack {archive_name} is missing required files after extraction.",
        )

    part.unlink(missing_ok=True)
    try:
        stage.rmdir()
    except OSError:
        pass
