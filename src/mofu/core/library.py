"""What MoFu remembers between runs: settings, the chapters opened recently and the text read so far.
Also the .txt export."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path, PureWindowsPath

from mofu import __version__
from mofu.core.images import natural_key
from mofu.core.markup import strip_ruby

RECENT_LIMIT = 12
DEFAULTS = {"lang": "vi", "theme": "dark", "navw": 140, "right": 400, "nonav": False, "furigana_export": True,
            "furigana_read": True, "sound": True, "shift_mark": "drag", "one_click_edit": False, "app_one_click_edit": True,
            "sfx_read": True, "sfx_export": True, "sfx_open": True, "note_export": True, "notes_all": False, "dev_mode": False,
            "dev_warn_skip": False, "textsize": 21, "keys": {}, "detect": {}, "update_check": True, "update_skipped": ""}
PROJECT_SUFFIX = ".mofu"
DROPPED = "dropped"                    # in the data folder: copies of files dropped on the browser (core/dropped.py)    # a chapter's text in a file that lies beside its pages and travels with them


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


_HASHES: dict[tuple, str] = {}


def page_hash(path: Path) -> str:
    """What a page is, wherever it lies: the sha1 of its file ("" when it cannot be read)."""
    try:
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        if key not in _HASHES:
            _HASHES[key] = hashlib.sha1(path.read_bytes()).hexdigest()
        return _HASHES[key]
    except OSError:
        return ""


def project_pages(project: Path) -> list[dict]:
    """[{"file": path relative to the project file, "hash", "lines", "original"}] of a project file, [] if it is none."""
    data = _read(project, {})
    pages = data.get("pages") if data.get("mofu") else None
    if not isinstance(pages, list):
        return []
    # A project file may come from someone else: a drive, root or \\\\server path would make Windows reach wherever it
    # says (and offer the login to another computer). MoFu only ever writes relative ones.
    return [p for p in pages if isinstance(p, dict) and isinstance(p.get("file"), str)
            and not PureWindowsPath(p["file"]).anchor]


def _place(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _overlap(a: list | None, b: list | None) -> float:
    """How much of the smaller of two boxes [y1, x1, y2, x2] the other covers."""
    if not a or not b:
        return 0.0
    height, width = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return height * width / smaller if height > 0 and width > 0 and smaller > 0 else 0.0


def carry_notes(old: list[dict], new: list[dict]) -> list[dict]:
    """new, with the notes of old on the lines that now stand where theirs stood. Reading again must never lose
    what a person wrote: a noted line that nothing stands on is kept as it was, at the end of its kind."""
    result = [dict(line) for line in new]
    for line in old:
        note = line.get("note")
        if not note:
            continue
        best, share = None, 0.5
        for candidate in result:
            covered = _overlap(line.get("box"), candidate.get("box"))
            if covered > share:
                best, share = candidate, covered
        if best is None:
            best = next((c for c in result if c["s"] == line["s"] and not c.get("note")), None)
        if best is None:
            talk = next((i for i, c in enumerate(result) if c.get("sfx")), len(result))
            result.insert(len(result) if line.get("sfx") else talk, dict(line))
        else:
            best["note"] = f'{best["note"]}\n{note}' if best.get("note") else note
    return result


class Chapter:
    """The pages opened together and the lines read on each: {"s": text with furigana, "box": [y1, x1, y2, x2]
    on a 0..1000 scale}. A page not read yet has no entry."""

    def __init__(self, files: list[Path], folder: Path | None, store: Path) -> None:
        self.files = files
        self.removed: dict[str, tuple] = {}                      # taken off the list: place -> (file, lines, original)
        self.folder = folder                                     # set when one folder was opened
        self.name = folder.name if folder else (files[0].parent.name if files else "")
        self.key = hashlib.sha1("\n".join(map(str, files)).encode()).hexdigest()[:16]
        self.store = store
        record = store / "chapters" / f"{self.key}.json"
        saved = _read(record, {})
        self.pages: dict[int, list[dict]] = {int(k): v for k, v in saved.get("pages", {}).items()}
        self.page = int(saved.get("page", 0))
        # what the reader gave, so a page can be put back after editing
        self.original: dict[int, list[dict]] = {int(k): v for k, v in saved.get("original", {}).items()}
        self.copied = any(f.is_relative_to(store / DROPPED) for f in files[:1])     # dropped on the browser
        self.project = self._find_project()
        # a project file wins when it is newer than what this computer remembers (brought from elsewhere, say)
        if self.project and (not saved or self.project.stat().st_mtime > record.stat().st_mtime):
            self._take({p["hash"]: p for p in project_pages(self.project) if p.get("hash")})
        elif not saved:
            self._take(self._remembered())                     # the same pages under another name or folder
        if self.copied:
            self.project = None                                # writing into a copy would help nobody

    def _find_project(self) -> Path | None:
        """A project file beside the pages that lists at least one of them."""
        folders = {f.parent for f in self.files}
        if self.folder:
            folders.add(self.folder)
        here = {f.name for f in self.files}
        for folder in sorted(folders):
            for project in sorted(folder.glob(f"*{PROJECT_SUFFIX}")):
                if any(Path(p["file"]).name in here for p in project_pages(project)):
                    return project
        return None

    def _remembered(self) -> dict[str, dict]:
        """Pages read before, by what they are: from every chapter this computer remembers, newest first."""
        found: dict[str, dict] = {}
        records = sorted((self.store / "chapters").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for record in records:
            data = _read(record, {})
            for index, digest in data.get("hashes", {}).items():
                if digest and digest not in found and index in data.get("pages", {}):
                    found[digest] = {"lines": data["pages"][index], "original": data.get("original", {}).get(index)}
        return found

    def _take(self, known: dict[str, dict]) -> None:
        """Give each of these pages what is known about the same picture."""
        if not known:
            return
        for index, file in enumerate(self.files):
            entry = known.get(page_hash(file))
            if entry and isinstance(entry.get("lines"), list):
                self.pages[index] = entry["lines"]
                if isinstance(entry.get("original"), list):
                    self.original[index] = entry["original"]

    def project_target(self) -> Path | None:
        """Where the project file goes without asking: beside the pages, as the text export does."""
        text = self.default_export()
        return self.project or (text.with_suffix(PROJECT_SUFFIX) if text else None)

    def save_project(self, target: Path) -> None:
        def entry(file: Path, lines, original) -> dict:
            made = {"file": Path(os.path.relpath(file, target.parent)).as_posix(), "hash": page_hash(file)}
            if lines is not None:
                made["lines"], made["original"] = lines, original
            return made

        here = {_place(f): (f, self.pages.get(i), self.original.get(i)) for i, f in enumerate(self.files)}
        kept = {_place(target.parent / p["file"]): p for p in project_pages(target)}
        hashes = {page_hash(f) for f in self.files}
        if not any(place in here or place in self.removed or p.get("hash") in hashes for place, p in kept.items()):
            kept = {}                                            # "save as" over the file of other pictures
        pages = {}
        for place, old in kept.items():                          # pages not open now are never dropped from it
            moved = old.get("hash") in hashes and not Path(place).is_file()     # renamed: listed under its new name
            if place not in here and not moved:
                pages[place] = old
        renamed = {p["hash"]: p for place, p in kept.items() if "lines" in p and p.get("hash") and not Path(place).is_file()}
        for place, (file, lines, original) in here.items():
            old = kept.get(place, {})
            if lines is None:                                    # not loaded: what the file has, also under an old name
                old = old if "lines" in old else renamed.get(page_hash(file), {})
                lines, original = old.get("lines"), old.get("original")
            pages[place] = entry(file, lines, original)
        for place, (file, lines, original) in self.removed.items():    # taken off the list: stays only if it has text
            if place in here:
                continue
            old = pages.pop(place, {})
            if lines is None:
                lines, original = old.get("lines"), old.get("original")
            if not lines:
                continue
            if file.is_file() and file.drive.lower() == target.drive.lower():   # no relative path across drives
                pages[place] = entry(file, lines, original)
            elif old:
                pages[place] = old
        pages = [pages[place] for place in sorted(pages, key=lambda p: natural_key(Path(p)))]
        write_atomic(target, json.dumps({"mofu": 1, "version": __version__, "name": self.name, "pages": pages}, ensure_ascii=False))
        self.project = target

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
        file = self.files[index]
        self.removed[_place(file)] = (file, self.pages.get(index), self.original.get(index))
        self.files.pop(index)
        self.key = hashlib.sha1("\n".join(map(str, self.files)).encode()).hexdigest()[:16]
        self.pages = {(k - 1 if k > index else k): v for k, v in self.pages.items() if k != index}
        self.original = {(k - 1 if k > index else k): v for k, v in self.original.items() if k != index}
        self.page = min(self.page, len(self.files) - 1) if self.files else 0
        return True

    def save(self) -> None:
        if self.project and self.project.is_file():            # keep the file beside the pages up to date
            try:
                self.save_project(self.project)
            except (OSError, ValueError):
                pass                                           # a folder that cannot be written to
        _write(self.store / "chapters" / f"{self.key}.json",
               {"pages": self.pages, "page": self.page, "original": self.original,
                "hashes": {k: page_hash(self.files[k]) for k in self.pages if 0 <= k < len(self.files)}})

    def export_text(self, furigana: bool, sfx: bool = True, notes: bool = True) -> str:
        blocks = []
        for index, label in enumerate(self.labels()):
            lines = []
            for line in self.pages.get(index, []):
                if not sfx and line.get("sfx"):
                    continue
                body = line["s"] if furigana else strip_ruby(line["s"])
                note_suffix = "\n  → " + line["note"].replace("\n", "\n    ") if notes and line.get("note") else ""
                if not body.strip() and not note_suffix:
                    continue
                lines.append(("SFX: " if line.get("sfx") and body.strip() else "") + body + note_suffix)
            blocks.append("\n".join([f"/{label}", *lines]))
        return "\n\n\n".join(blocks) + "\n"

    def default_export(self) -> Path | None:
        """Where the text goes without asking: the folder that was opened, or the one folder every opened
        image is in. Pages from several folders have no single place, and copies of dropped files no useful one:
        then the user is asked."""
        if self.copied:
            return None
        folder = self.folder
        if folder is None:
            parents = {f.parent for f in self.files}
            folder = next(iter(parents)) if len(parents) == 1 else None
        return folder / f"{folder.name or 'MoFu'}.txt" if folder else None


# The page calls on its own threads, several at once (OK in Settings saves every setting together). A change reads the
# file, alters it and writes it back, so without this lock each one would undo the others.
_CHANGING = threading.RLock()


class Library:
    def __init__(self, store: Path | None = None) -> None:
        self.store = store or data_dir()

    def settings(self) -> dict:
        return {**DEFAULTS, **_read(self.store / "settings.json", {})}

    def set(self, name: str, value) -> None:
        if name in DEFAULTS and isinstance(value, type(DEFAULTS[name])):
            with _CHANGING:
                _write(self.store / "settings.json", {**self.settings(), name: value})

    def recent(self) -> list[dict]:
        """Newest first, leaving out chapters whose files have gone."""
        return [r for r in _read(self.store / "recent.json", []) if r.get("files") and Path(r["files"][0]).is_file()]

    def remember(self, chapter: Chapter, replace_key: str = "") -> None:
        entry = {"key": chapter.key, "name": chapter.name, "files": [str(f) for f in chapter.files],
                 "folder": str(chapter.folder) if chapter.folder else "", "read": len(chapter.pages),
                 "when": time.time()}
        drop = {chapter.key, replace_key} if replace_key else {chapter.key}
        with _CHANGING:
            # one folder, opened whole again, stands for the shortened list it had before; other pictures stay apart
            files = set(entry["files"])
            others = [r for r in self.recent() if r.get("key") not in drop and not (
                entry["folder"] and r.get("folder") == entry["folder"]
                and (files.issuperset(r["files"]) or files.issubset(r["files"])))]
            _write(self.store / "recent.json", [entry, *others][:RECENT_LIMIT])

    def chapter(self, files: list[Path], folder: Path | None) -> Chapter:
        return Chapter(files, folder, self.store)
