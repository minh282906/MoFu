"""New versions, from the project's releases on GitHub.

Only the list of releases is asked for and, when the user says so, a file of one of them is fetched: nothing about
the computer or its pages is sent. A release may carry MoFu-Update-<version>.exe, the program without the models
(they rarely change), and lists its checksum in SHA256SUMS.txt; without that file the release page is offered."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable

from mofu.core import net

REPOSITORY = "minh282906/MoFu"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"
OFFICIAL = f"https://github.com/{REPOSITORY}/releases/"           # files are fetched from here and nowhere else
CHUNK = 1 << 20


def numbers(version: str) -> tuple[int, ...]:
    """"v0.10.1" -> (0, 10, 1); () for anything else."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+)*)", version.strip())
    return tuple(int(n) for n in found.group(1).split(".")) if found else ()


def _source() -> tuple[str, str]:
    """(where the releases are listed, what a download address must start with). MOFU_UPDATE_URL stands in for
    GitHub when the update is tried out before anything is published."""
    other = os.environ.get("MOFU_UPDATE_URL")
    return (other, other.rsplit("/", 1)[0] + "/") if other else (RELEASES, OFFICIAL)


def _open(url: str, timeout: float):
    request = urllib.request.Request(url, headers={"User-Agent": "MoFu", "Accept": "application/vnd.github+json"})
    return net.open_url(request, timeout)


def newest(releases: list, current: str, prefix: str = OFFICIAL) -> dict | None:
    """The newest release above current: {"version", "page", "package", "sums", "size"}; package and sums are ""
    when it has no update file to install."""
    best = None
    for release in releases:
        version = str(release.get("tag_name", ""))
        if release.get("draft") or not numbers(version) or numbers(version) <= numbers(current):
            continue
        if best is None or numbers(version) > numbers(best["version"]):
            number = ".".join(map(str, numbers(version)))
            files = {a.get("name"): a for a in release.get("assets", [])
                     if str(a.get("browser_download_url", "")).startswith(prefix)}
            package, sums = files.get(f"MoFu-Update-{number}.exe"), files.get("SHA256SUMS.txt")
            best = {"version": number, "page": str(release.get("html_url", "")),
                    "package": package["browser_download_url"] if package and sums else "",
                    "sums": sums["browser_download_url"] if package and sums else "",
                    "size": int(package.get("size", 0)) if package and sums else 0}
    return best


def check(current: str, timeout: float = 8) -> dict | None:
    """The release to update to, None when current is the newest. Raises OSError/ValueError when it cannot be asked."""
    listing, prefix = _source()
    with _open(listing, timeout) as answer:
        releases = json.load(answer)
    if not isinstance(releases, list):
        raise ValueError("unexpected answer from the release list")
    return newest(releases, current, prefix)


def expected_sum(sums: str, name: str) -> str:
    """The checksum SHA256SUMS.txt lists for a file, "" when it is not listed."""
    for line in sums.splitlines():
        digest, _, listed = line.strip().partition(" ")
        if listed.strip().lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            return digest.lower()
    return ""


def download(release: dict, folder: Path | None = None,
             progress: Callable[[int, int], None] = lambda done, total: None, timeout: float = 30) -> Path:
    """Fetch the update file and check it against the release's checksum. Raises when it does not match."""
    prefix = _source()[1]
    if not release.get("package", "").startswith(prefix) or not release.get("sums", "").startswith(prefix):
        raise ValueError("not a file of this project's releases")
    name = f"MoFu-Update-{'.'.join(map(str, numbers(release['version'])))}.exe"
    with _open(release["sums"], timeout) as answer:
        wanted = expected_sum(answer.read(65536).decode("utf-8", "replace"), name)
    if not wanted:
        raise ValueError("the release lists no checksum for the update")
    folder = folder or Path(tempfile.mkdtemp(prefix="MoFu-update-"))
    target, digest, done = folder / name, hashlib.sha256(), 0
    try:
        with _open(release["package"], timeout) as answer, open(target, "wb") as out:
            total = int(answer.headers.get("Content-Length") or release.get("size") or 0)
            while chunk := answer.read(CHUNK):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress(done, total)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != wanted:
        target.unlink(missing_ok=True)
        raise ValueError("the downloaded file does not match its checksum")
    return target


def install(package: Path, program: Path) -> None:
    """Run the update file over the folder MoFu runs from; it starts MoFu again when done. MoFu must close now."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(package), "/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/NORESTART",
                      f"/DIR={program}"], creationflags=flags, close_fds=True)
