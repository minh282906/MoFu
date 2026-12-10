"""What MoFu remembers between runs: settings, the chapters opened recently and the text read so far.
Also the .txt export."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

from mofu.core.markup import strip_ruby

RECENT_LIMIT = 12
DEFAULTS = {"lang": "vi", "theme": "dark", "navw": 140, "right": 400, "nonav": False, "furigana_export": True,
            "furigana_read": True, "sound": True, "shift_mark": "drag",
            "sfx_read": True, "sfx_export": True, "sfx_open": True, "textsize": 21, "keys": {}, "detect": {}}


def data_dir() -> Path:
    override = os.environ.get("MOFU_DATA")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MoFu"


def _read(path: Path, fallback):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback
    return value if isinstance(value, type(fallback)) else fallback


def write_atomic(path: Path, text: str) -> None:
    """Never leave half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITING:                      # the window asks from several threads, all through the same temporary file
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)


_WRITING = threading.Lock()


def _write(path: Path, value) -> None:
    write_atomic(path, json.dumps(value, ensure_ascii=False))


class Chapter:
    """The pages opened together and the lines read on each: {"s": text with furigana, "box": [y1, x1, y2, x2]
    on a 0..1000 scale}. A page not read yet has no entry."""

    def __init__(self, files: list[Path], folder: Path | None, store: Path) -> None:
        self.files = files
        self.folder = folder                                     # set when one folder was opened
        self.name = folder.name if folder else (files[0].parent.name if files else "")
        self.key = hashlib.sha1("\n".join(map(str, files)).encode()).hexdigest()[:16]
        self.store = store
        saved = _read(store / "chapters" / f"{self.key}.json", {})
        self.pages: dict[int, list[dict]] = {int(k): v for k, v in saved.get("pages", {}).items()}
        self.page = int(saved.get("page", 0))
        # what the reader gave, so a page can be put back after editing
        self.original: dict[int, list[dict]] = {int(k): v for k, v in saved.get("original", {}).items()}

    def labels(self) -> list[str]:
        """File names, with their folder when the pages come from more than one."""
        if len({f.parent for f in self.files}) <= 1:
            return [f.name for f in self.files]
        root = Path(os.path.commonpath([str(f.parent) for f in self.files]))
        return [f.relative_to(root).as_posix() for f in self.files]

    def remove_page(self, index: int) -> bool:
        """Remove a page from the chapter workspace (never deletes the file on disk)."""
        if index < 0 or index >= len(self.files):
            return False
        self.files.pop(index)
        self.pages = {(k - 1 if k > index else k): v for k, v in self.pages.items() if k != index}
        self.original = {(k - 1 if k > index else k): v for k, v in self.original.items() if k != index}
        self.page = min(self.page, len(self.files) - 1) if self.files else 0
        return True

    def save(self) -> None:
        _write(self.store / "chapters" / f"{self.key}.json",
               {"pages": self.pages, "page": self.page, "original": self.original})

    def export_text(self, furigana: bool, sfx: bool = True) -> str:
        blocks = []
        for index, label in enumerate(self.labels()):
            lines = [("SFX: " if line.get("sfx") else "") + (line["s"] if furigana else strip_ruby(line["s"]))
                     for line in self.pages.get(index, []) if sfx or not line.get("sfx")]
            blocks.append("\n".join([f"/{label}", *lines]))
        return "\n\n\n".join(blocks) + "\n"

    def default_export(self) -> Path | None:
        """Where the text goes without asking: the folder that was opened, or the one folder every opened
        image is in. Pages from several folders have no single place, so the user is asked."""
        folder = self.folder
        if folder is None:
            parents = {f.parent for f in self.files}
            folder = next(iter(parents)) if len(parents) == 1 else None
        return folder / f"{folder.name or 'MoFu'}.txt" if folder else None


class Library:
    def __init__(self, store: Path | None = None) -> None:
        self.store = store or data_dir()

    def settings(self) -> dict:
        return {**DEFAULTS, **_read(self.store / "settings.json", {})}

    def set(self, name: str, value) -> None:
        if name in DEFAULTS and isinstance(value, type(DEFAULTS[name])):
            _write(self.store / "settings.json", {**self.settings(), name: value})

    def recent(self) -> list[dict]:
        """Newest first, leaving out chapters whose files have gone."""
        return [r for r in _read(self.store / "recent.json", []) if r.get("files") and Path(r["files"][0]).is_file()]

    def remember(self, chapter: Chapter) -> None:
        entry = {"key": chapter.key, "name": chapter.name, "files": [str(f) for f in chapter.files],
                 "folder": str(chapter.folder) if chapter.folder else "", "read": len(chapter.pages),
                 "when": time.time()}
        others = [r for r in self.recent() if r.get("key") != chapter.key]
        _write(self.store / "recent.json", [entry, *others][:RECENT_LIMIT])

    def chapter(self, files: list[Path], folder: Path | None) -> Chapter:
        return Chapter(files, folder, self.store)
