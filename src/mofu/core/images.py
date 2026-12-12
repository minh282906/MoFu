"""Finding, ordering and opening page images."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageOps

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
MAX_PAGES = 2000       # a whole volume or several; only against a whole disk dropped by mistake


def natural_key(path: Path) -> list:
    """2.png before 10.png, folder by folder."""
    return [[int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", part)] for part in path.parts]


def find_pages(paths: Iterable[str | Path], limit: int | None = MAX_PAGES) -> list[Path]:
    """The images among paths and inside the folders among them, in reading order, without repeats."""
    found: dict[Path, None] = {}
    for entry in map(Path, paths):
        candidates = entry.rglob("*") if entry.is_dir() else [entry]
        for path in candidates:
            if path.is_file() and path.suffix.lower() in EXTENSIONS:
                found[path.resolve()] = None
    return sorted(found, key=natural_key)[:limit]


def load_rgb_image(path: Path | str) -> Image.Image:
    """The page upright (EXIF) on white where it was transparent."""
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened)
        if image.mode in ("RGBA", "LA") or "transparency" in image.info:
            image = image.convert("RGBA")
            page = Image.new("RGB", image.size, "white")
            page.paste(image, mask=image.getchannel("A"))
            return page
        return image.convert("RGB")


def data_url(image: Image.Image, max_height: int, quality: int) -> str:
    """The image as a JPEG the web view can show, shrunk to max_height."""
    if image.height > max_height:
        image = image.resize((max(1, round(image.width * max_height / image.height)), max_height),
                             Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
