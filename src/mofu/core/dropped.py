"""Files dropped on MoFu in a web browser. The browser hands over what is in them, never where they lie, so they
arrive as copies. When the same files are found in a folder MoFu already knows, those are opened and the copies are
thrown away; otherwise the copies are what is read, and saving asks where to."""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from typing import BinaryIO

from mofu.core.images import EXTENSIONS
from mofu.core.library import DROPPED, PROJECT_SUFFIX, page_hash

LARGEST_FILE = 200 << 20
MOST_FOLDERS = 400           # how many known folders are looked through for the originals


def _parts(relative: str) -> list[str] | None:
    """The folders and name of a dropped file, None when it could leave the folder it is put in."""
    parts = [p for p in relative.replace("\\", "/").split("/") if p]
    if not parts or any(p in (".", "..") or re.search(r'[<>:"|?*\x00-\x1f]', p) or p != p.rstrip(" .") for p in parts):
        return None
    return parts if Path(parts[-1]).suffix.lower() in EXTENSIONS | {PROJECT_SUFFIX} else None


def _waiting(store: Path, token: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{6,40}", token):
        raise ValueError("bad drop")
    return store / DROPPED / f"incoming-{token}"


def receive(store: Path, token: str, relative: str, content: BinaryIO, length: int) -> None:
    """Take one dropped file; files sent with the same token belong together."""
    parts = _parts(relative)
    if parts is None or not 0 <= length <= LARGEST_FILE:
        raise ValueError("not a file MoFu opens")
    target = _waiting(store, token).joinpath(*parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as out:
        while length > 0:
            chunk = content.read(min(length, 1 << 20))
            if not chunk:
                raise ValueError("the file did not arrive whole")
            out.write(chunk)
            length -= len(chunk)


def _known_folders(store: Path, recent: list[dict]) -> list[Path]:
    """Where recent chapters lie, and the folders beside them: the next chapter is often there."""
    dropped_root = store / DROPPED
    found: dict[Path, None] = {}
    for entry in recent:
        for folder in dict.fromkeys(Path(f).parent for f in entry.get("files", [])):
            if not folder.is_relative_to(dropped_root):
                found[folder] = None
    for folder in list(found):
        try:
            found.update(dict.fromkeys(p for p in folder.parent.iterdir()
                                       if p.is_dir() and not p.is_relative_to(dropped_root)))
        except OSError:
            pass
    return list(found)[:MOST_FOLDERS]


def _originals(store: Path, files: list[Path], recent: list[dict]) -> list[Path] | None:
    """The same files, byte for byte and by name, in one folder already known."""
    for folder in _known_folders(store, recent):
        there = [folder / f.name for f in files]
        try:
            if all(t.is_file() and t.stat().st_size == f.stat().st_size for t, f in zip(there, files)) \
                    and all(page_hash(t) == page_hash(f) for t, f in zip(there, files)):
                return there
        except OSError:
            continue
    return None


def settle(store: Path, token: str, recent: list[dict]) -> tuple[list[Path], bool]:
    """(what to open, whether it is a copy) once every file of a drop has arrived."""
    incoming = _waiting(store, token)
    files = sorted(p for p in incoming.rglob("*") if p.is_file())
    if not files:
        return [], False
    top = {p.relative_to(incoming).parts[0] for p in files}
    one_folder = len(top) == 1 and (incoming / next(iter(top))).is_dir()

    originals = _originals(store, files, recent) if len({f.parent for f in files}) == 1 else None
    if originals:
        shutil.rmtree(incoming, ignore_errors=True)
        folder = originals[0].parent
        pages = [p for p in originals if p.suffix.lower() in EXTENSIONS]
        whole = one_folder and len(pages) == sum(p.suffix.lower() in EXTENSIONS for p in folder.iterdir())
        return ([folder] if whole else pages), False

    # the same drop again goes to the same place, so it is the same chapter as before
    listing = "\n".join(f"{p.relative_to(incoming).as_posix()}:{p.stat().st_size}" for p in files)
    kept = store / DROPPED / hashlib.sha1(listing.encode()).hexdigest()[:16]
    shutil.rmtree(kept, ignore_errors=True)
    if kept.exists():
        kept = incoming
    else:
        incoming.rename(kept)
    _clear(store, recent, kept)
    if one_folder:
        return [kept / next(iter(top))], True
    return [p for p in sorted(kept.rglob("*")) if p.is_file() and p.suffix.lower() in EXTENSIONS], True


def _clear(store: Path, recent: list[dict], keep: Path) -> None:
    """Throw away the copies no recent chapter uses any more."""
    used = {keep}
    root = store / DROPPED
    for entry in recent:
        for file in map(Path, entry.get("files", [])):
            if file.is_relative_to(root):
                used.add(root / file.relative_to(root).parts[0])
    for folder in root.iterdir():
        if folder.is_dir() and folder not in used:
            shutil.rmtree(folder, ignore_errors=True)
