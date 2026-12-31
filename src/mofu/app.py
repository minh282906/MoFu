"""The window: a web page in WebView2, talking to the Api below. Every Api method is called from the page on
its own thread, so slow work (reading a page) can simply block."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import webview
from webview.dom import DOMEventHandler

from mofu import __version__, single, update
from mofu.core import model_packs
from mofu.core.detectors import DetectSettings
from mofu.core.hardware import disable_power_throttling
from mofu.core.images import EXTENSIONS, MAX_PAGES, data_url, find_pages, load_rgb_image
from mofu.core.library import PROJECT_SUFFIX, Chapter, Library, carry_notes, page_hash, project_pages, write_atomic
from mofu.core.local_ocr import LocalOcr
from mofu.core.messages import Bilingual, in_language
from mofu.core.model_packs import DownloadCancelled

WEB = Path(__file__).resolve().parent / "web"
ICON = WEB / "mofu.ico"
PAGE_HEIGHT = 2200      # enough to zoom in on; boxes are relative, so the size does not matter to them
THUMB_HEIGHT = 340


def _line(text: str, box, sfx, manual: bool = False, conf: float | None = None,
          note: str = "", quad=None, hand: bool = False, group: int | None = None) -> dict:
    """A line as it is kept; only sound effects, hand-marked boxes and noted lines carry extra fields."""
    item: dict = {"s": text, "box": box}
    if quad and len(quad) == 4:
        item["quad"] = [[int(round(p[0])), int(round(p[1]))] for p in quad]
    if note:
        item["note"] = note
    if sfx:
        item["sfx"] = True
    if manual:
        item["manual"] = True
    if hand:
        item["hand"] = True
    if conf is not None:
        item["conf"] = round(float(conf), 2)
    if group is not None:                       # lines the user put together as one item share a number
        item["group"] = int(group)
    return item


def start_again(*arguments: str) -> None:
    """Start MoFu as a second program, on its own: how one of its two faces (app window, browser) hands over to
    the other before closing."""
    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "mofu"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    # --takeover: the new program waits for this one to end instead of taking it for a second copy
    subprocess.Popen([*command, *arguments, "--takeover"], creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _lines(items: list[dict]) -> list[dict]:
    return [
        _line(i["text"], i["box_2d"], i.get("sfx"), bool(i.get("manual")),
              i.get("conf"), quad=i.get("quad"), hand=bool(i.get("hand")))
        for i in items
    ]


class Api:
    def __init__(self, library: Library | None = None, engine: LocalOcr | None = None) -> None:
        self._library = library or Library()
        self._engine = engine or LocalOcr()
        self._window = None
        self._full = self._maximised = False
        self._chapter: Chapter | None = None
        self._covers: dict[str, str] = {}
        self._release: dict | None = None                # the newer version found by the last check
        self._updating = threading.Lock()
        self._downloading_models = threading.Lock()
        self._loading = threading.Lock()
        self._model_cancel = threading.Event()
        self._written: set[Path] = set()                 # export files this run may overwrite without asking
        self._lock = threading.Lock()
        self._model = {"state": "idle", "detail": ""}
        self._model_error: Exception | None = None
        self._batch: threading.Thread | None = None
        self._reading = 0
        self._go = threading.Event()
        self._stop = threading.Event()
        self._apply(self._library.settings())

    def _busy(self) -> bool:
        return (self._batch is not None and self._batch.is_alive()) or self._reading > 0

    def _apply(self, settings: dict) -> None:
        """Hand the reading choices to the models."""
        want_furi = bool(settings["furigana_read"]) and self._packs_status().get("furi", True)
        self._engine.furigana = want_furi
        if not want_furi and hasattr(self._engine, "release_furigana"):
            self._engine.release_furigana()
        self._engine.sfx = settings["sfx_read"]
        self._engine.settings = DetectSettings.from_dict(settings["detect"])

    def _send(self, event: str, payload) -> None:
        if self._window is not None:
            self._window.evaluate_js(f"app.on({json.dumps(event)}, {json.dumps(payload)})")

    def _packs_status(self) -> dict:
        ask = getattr(self._engine, "packs_status", None)
        if ask is None:
            return {"folder": "", "base": True, "furi": True, "missing": []}
        return ask()

    # ---------------------------------------------------------------- start, settings, models
    def boot(self) -> dict:
        # detection tuning is for whoever works on the app, not for its users
        settings = self._library.settings()
        dev_env = bool(os.environ.get("MOFU_DEV"))
        return {"settings": settings, "recent": self.recent(), "model": self._model,
                "packs": self._packs_status(), "dev": bool(dev_env or settings.get("dev_mode")), "dev_env": dev_env}

    def set_setting(self, name: str, value) -> None:
        self._library.set(name, value)
        if name in ("furigana_read", "sfx_read", "detect"):
            self._apply(self._library.settings())
            self._refresh_devices()
        if name == "lang" and self._model_error is not None:        # reword the message already on show
            self._model = {"state": "error", "detail": self._say(self._model_error)}
            self._send("model", self._model)

    def _say(self, exc: Exception) -> str:
        """An error's words in the page's language."""
        return in_language(exc, self._library.settings()["lang"])

    def _devices(self) -> dict | None:
        ask = getattr(self._engine, "devices", None)
        return ask() if ask else None

    def _refresh_devices(self) -> None:
        """Tell the page when a part has moved: reading can move the detector to the card, and starts the
        furigana model."""
        if self._model["state"] != "ready":
            return
        devices = self._devices()
        if devices != self._model.get("devices"):
            self._model = {**self._model, "devices": devices}
            self._send("model", self._model)

    def detect_settings(self, detector: str = "") -> dict:
        """The values in use, or the recommended ones of another detector."""
        return (DetectSettings.from_dict({"detector": detector}) if detector else self._engine.settings).as_dict()

    def inspect(self, index: int) -> dict:
        """Every candidate box with its confidence, for tuning."""
        try:
            path = self._chapter.files[index]
            width, height = load_rgb_image(path).size
            found = self._engine.inspect(path)
        except Exception as exc:
            return {"error": self._say(exc)}
        return {"boxes": [{"box": [i["box"][1] * 1000 / height, i["box"][0] * 1000 / width,
                                   i["box"][3] * 1000 / height, i["box"][2] * 1000 / width],
                           "conf": i["conf"], "state": i["state"], "sfx": i.get("sfx", False)} for i in found]}

    def open_in_browser(self) -> None:
        """Hand over to the browser mode: start it as a second program, then close this window so that only one
        of the two works on the chapters and settings."""
        start_again("--browser")
        if self._window is not None:
            threading.Timer(0.5, self._window.destroy).start()          # after this call has answered the page

    def full_screen(self) -> None:
        """F11, both ways. Leaving it, the window library forgets that the window was maximised."""
        if self._window is None:
            return
        if not self._full:
            self._maximised = str(self._window.native.WindowState) in ("Maximized", "2")
        self._window.toggle_fullscreen()
        self._full = not self._full
        if not self._full and self._maximised:
            self._window.maximize()

    def beep(self) -> None:
        if self._library.settings()["sound"]:
            try:
                import winsound

                winsound.MessageBeep()
            except (ImportError, RuntimeError):
                pass

    def _ready_models(self) -> None:
        """Before a page is read: wait for the models, or bring back the ones put away, with the window saying so.
        What goes wrong is left for the reading itself to report."""
        if getattr(self._engine, "needs_load", False):
            with self._loading:
                if self._engine.needs_load:
                    self._load_models()

    def load_models(self) -> dict:
        with self._loading:
            return self._load_models()

    def _load_models(self) -> dict:
        """Load the models, telling the page how it goes."""
        packs = self._packs_status()
        if not packs.get("base", True):
            self._model = {"state": "missing", "detail": "", "packs": packs}
            self._model_error = None
            self._send("model", self._model)
            return self._model
        self._apply(self._library.settings())
        self._model = {"state": "loading", "detail": "", "packs": packs}
        self._model_error = None
        self._send("model", self._model)
        try:
            if not packs.get("furi", True) and hasattr(self._engine, "packs_status"):
                detail = self._engine.load(allow_missing_furi=True)
            else:
                detail = self._engine.load()
            self._model = {"state": "ready", "detail": detail, "devices": self._devices(), "packs": packs}
        except Exception as exc:
            self._model_error = exc
            self._model = {"state": "error", "detail": self._say(exc), "packs": packs}
        self._send("model", self._model)
        return self._model

    def model_packs(self) -> dict:
        return {**self._packs_status(), "downloading": self._downloading_models.locked()}

    def download_models(self, pack_ids: list[str]) -> dict:
        """Download selected missing model packs with resume + SHA-256 verification."""
        wanted = [p for p in pack_ids if p in model_packs.PACKS]
        if not wanted:
            return {"ok": True, "packs": self._packs_status()}
        if not self._downloading_models.acquire(blocking=False):
            return {"error": self._say(Bilingual("Đang tải model rồi.", "Already downloading models.")),
                    "packs": self._packs_status()}
        folder = Path(self._engine.folder)
        self._model_cancel.clear()
        try:
            to_fetch = [p for p in wanted if not model_packs.pack_installed(folder, p)]
            if not to_fetch:
                return {"ok": True, "packs": self._packs_status()}
            sums = model_packs.fetch_sums(model_packs.source_url())
            for idx, pid in enumerate(to_fetch):
                def on_progress(info: dict, _idx: int = idx, _count: int = len(to_fetch)) -> None:
                    self._send("model-download", {**info, "index": _idx, "count": _count})

                model_packs.download_pack(pid, folder, progress=on_progress, cancel=self._model_cancel, sums=sums)
        except DownloadCancelled:
            return {"cancelled": True, "packs": self._packs_status()}
        except Exception as exc:
            return {"error": self._say(exc), "packs": self._packs_status()}
        finally:
            self._downloading_models.release()
        return {"ok": True, "packs": self._packs_status()}

    def cancel_model_download(self) -> None:
        self._model_cancel.set()

    def open_models_folder(self) -> dict:
        folder = Path(self._engine.folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(folder))
            else:
                webbrowser.open(folder.as_uri())
        except OSError as exc:
            return {"error": self._say(exc)}
        return {"ok": True, "folder": str(folder)}

    # ---------------------------------------------------------------- opening
    def recent(self) -> list[dict]:
        items = self._library.recent()
        keep = {item["key"] for item in items}
        self._covers = {k: v for k, v in self._covers.items() if k in keep}
        entries = []
        for item in items:
            cover = self._covers.get(item["key"])
            if cover is None:
                try:
                    cover = self._covers[item["key"]] = data_url(load_rgb_image(item["files"][0]), 416, 78)
                except OSError:
                    continue
            entries.append({"key": item["key"], "name": item["name"], "cover": cover,
                            "read": item["read"], "total": len(item["files"]), "when": item["when"]})
        return entries

    def _ask(self, kind: str, name: str = "") -> list[str]:
        """The system's file dialog: kind is "folder", "images" or "save" (name: suggested file). [] = cancelled."""
        if kind == "folder":
            chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        elif kind == "images":
            pattern = ";".join(f"*{e}" for e in sorted(EXTENSIONS | {PROJECT_SUFFIX}))
            chosen = self._window.create_file_dialog(
                webview.FileDialog.OPEN, allow_multiple=True, file_types=(f"Images and MoFu projects ({pattern})",))
        else:
            kinds = (f"MoFu project (*{PROJECT_SUFFIX})",) if kind == "project" else ("Text (*.txt)",)
            chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name, file_types=kinds)
        if not chosen:
            return []
        return [chosen] if isinstance(chosen, str) else list(chosen)

    def open_folder(self) -> dict | None:
        chosen = self._ask("folder")
        return self.open_paths(chosen) if chosen else None

    def open_images(self) -> dict | None:
        chosen = self._ask("images")
        return self.open_paths(chosen) if chosen else None

    def _open_project(self, project: Path) -> dict | None:
        """The pages a project file lists, found beside it by name or, renamed, by what they are."""
        listed = project_pages(project)
        by_hash = None
        files = []
        for page in listed:
            file = (project.parent / page["file"]).resolve()
            if not file.is_file():
                if by_hash is None:
                    by_hash = {page_hash(f): f for f in find_pages([project.parent], limit=None)}
                file = by_hash.get(page.get("hash"))
            if file and file.suffix.lower() in EXTENSIONS:
                files.append(file)
        if not files:
            return None
        return self._use(self._library.chapter(files, project.parent.resolve()))

    def open_paths(self, paths: list[str]) -> dict | None:
        for path in paths:
            if str(path).lower().endswith(PROJECT_SUFFIX) and Path(path).is_file():
                return self._open_project(Path(path))
        found = find_pages(paths, limit=None)
        if not found:
            return None
        folder = Path(paths[0]).resolve() if len(paths) == 1 and Path(paths[0]).is_dir() else None
        opened = self._use(self._library.chapter(found[:MAX_PAGES], folder))
        if len(found) > MAX_PAGES:
            opened["left_out"] = len(found) - MAX_PAGES      # the page says so: nothing is dropped in silence
        return opened

    def open_recent(self, key: str) -> dict | None:
        for item in self._library.recent():
            if item["key"] == key:
                files = [Path(f) for f in item["files"] if Path(f).is_file()]
                folder = Path(item["folder"]) if item["folder"] else None
                return self._use(self._library.chapter(files, folder)) if files else None
        return None

    def _use(self, chapter: Chapter) -> dict:
        self.stop_batch()
        self._chapter = chapter
        if chapter.pages:
            chapter.save()                                   # also notes what the pages are, to find them if moved
        self._library.remember(chapter)
        return {"name": chapter.name, "labels": chapter.labels(), "page": min(chapter.page, len(chapter.files) - 1),
                "can_reveal": not chapter.copied,
                "counts": [len(chapter.pages[i]) if i in chapter.pages else None for i in range(len(chapter.files))]}

    def reveal_page(self, index: int) -> dict:
        """Open the folder containing page `index` and select that image file in the system file manager."""
        chapter = self._chapter
        if chapter is None or chapter.copied or not (0 <= index < len(chapter.files)):
            return {"error": self._say(ValueError("No file location available."))}
        path = chapter.files[index].resolve()
        if not path.is_file():
            return {"error": self._say(FileNotFoundError(str(path)))}
        if sys.platform == "win32":
            pidl = None
            com_inited = False
            ole32 = ctypes.windll.ole32
            ole32.CoInitialize.argtypes = [ctypes.c_void_p]
            ole32.CoInitialize.restype = ctypes.c_long
            shell32 = ctypes.windll.shell32
            shell32.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
            shell32.ILCreateFromPathW.restype = ctypes.c_void_p
            shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint32]
            shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
            shell32.ILFree.argtypes = [ctypes.c_void_p]
            try:
                com_inited = ole32.CoInitialize(None) in (0, 1)
                pidl = shell32.ILCreateFromPathW(str(path))
                if pidl and shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0) == 0:
                    return {"ok": True}
            except OSError:
                pass
            finally:
                if pidl:
                    shell32.ILFree(pidl)
                if com_inited:
                    ole32.CoUninitialize()
            try:
                subprocess.Popen(["explorer", "/select,", str(path)])
                return {"ok": True}
            except OSError as exc:
                return {"error": self._say(exc)}
        return {"ok": False}

    # ---------------------------------------------------------------- pages
    def thumb(self, index: int) -> str:
        return data_url(load_rgb_image(self._chapter.files[index]), THUMB_HEIGHT, 76)

    def page(self, index: int) -> dict:
        chapter = self._chapter
        image = load_rgb_image(chapter.files[index])
        with self._lock:                       # the batch may be filling pages in at the same moment
            chapter.page = index
            chapter.save()
        return {"image": data_url(image, PAGE_HEIGHT, 90), "size": image.size, "lines": chapter.pages.get(index)}

    def original(self, index: int) -> list[dict] | None:
        original = self._chapter.original.get(index)
        if original is None:
            return None
        return carry_notes(self._chapter.pages.get(index, []), original)

    def set_lines(self, index: int, lines: list[dict]) -> None:
        """What the user typed, reordered or deleted."""
        with self._lock:
            if self._chapter is None or not (0 <= index < len(self._chapter.files)):
                return
            self._chapter.pages[index] = [
                _line(
                    str(x["s"]),
                    x["box"],
                    x.get("sfx"),
                    bool(x.get("manual")),
                    x.get("conf"),
                    str(x.get("note") or ""),
                    quad=x.get("quad"),
                    hand=bool(x.get("hand")),
                    group=x.get("group"),
                )
                for x in lines
            ]
            self._chapter.save()

    def remove_page(self, index: int) -> dict:
        """Drop a page from the current workspace without deleting the file on disk."""
        if self._chapter is None or (self._batch is not None and self._batch.is_alive()):
            return {"error": "Busy"}
        with self._lock:
            old_key = self._chapter.key
            if not self._chapter.remove_page(int(index)):
                return {"error": "Invalid page"}
            if not self._chapter.files:
                self._chapter = None
                return {"closed": True}
            self._chapter.save()
            self._library.remember(self._chapter, replace_key=old_key)
            counts = [len(self._chapter.pages[i]) if i in self._chapter.pages else None
                      for i in range(len(self._chapter.files))]
            return {"labels": self._chapter.labels(), "counts": counts,
                    "page": min(int(index), len(self._chapter.files) - 1)}

    def _keep(self, chapter: Chapter, index: int, lines: list[dict]) -> list[dict]:
        """Keep what was just read; returns it with the notes the page already had."""
        with self._lock:
            noted = carry_notes(chapter.pages.get(index, []), lines)
            chapter.pages[index] = noted
            chapter.original[index] = lines
            chapter.save()
            if chapter is self._chapter:
                self._library.remember(chapter)
        return noted

    def read_page(self, index: int) -> dict:
        chapter = self._chapter
        with self._lock:
            self._reading += 1
        try:
            self._ready_models()
            items = self._engine.read_page(chapter.files[index])
        except Exception as exc:
            return {"error": self._say(exc)}
        finally:
            with self._lock:
                self._reading -= 1
            self._refresh_devices()
        return {"lines": self._keep(chapter, index, _lines(items))}

    def read_region(self, index: int, region: list[float]) -> dict:
        """Read a hand-drawn area (x1, y1, x2, y2[, angle_deg] or 8-float quad) and return its lines."""
        chapter = self._chapter
        with self._lock:
            self._reading += 1
        try:
            self._ready_models()
            width, height = load_rgb_image(chapter.files[index]).size
            if len(region) == 8:
                quad = [(float(region[i]) * width, float(region[i + 1]) * height) for i in range(0, 8, 2)]
                xs = [p[0] for p in quad]
                ys = [p[1] for p in quad]
                pixels = (
                    max(0, min(width - 1, int(round(min(xs))))),
                    max(0, min(height - 1, int(round(min(ys))))),
                    max(1, min(width, int(round(max(xs))))),
                    max(1, min(height, int(round(max(ys))))),
                )
                items = self._engine.read_region(chapter.files[index], pixels, quad=quad)
            else:
                angle = float(region[4]) if len(region) >= 5 else 0.0
                x1, y1 = int(region[0] * width), int(region[1] * height)
                x2, y2 = int(region[2] * width), int(region[3] * height)
                x1, x2 = min(x1, x2), max(x1, x2)
                y1, y2 = min(y1, y2), max(y1, y2)
                if abs(angle) < 0.5:
                    x1, x2 = max(0, min(width - 1, x1)), max(1, min(width, x2))
                    y1, y2 = max(0, min(height - 1, y1)), max(1, min(height, y2))
                    x2, y2 = max(x1 + 1, x2), max(y1 + 1, y2)
                pixels = (x1, y1, x2, y2)
                items = (
                    self._engine.read_region(chapter.files[index], pixels, angle=angle)
                    if angle else self._engine.read_region(chapter.files[index], pixels)
                )
        except Exception as exc:
            return {"error": self._say(exc)}
        finally:
            with self._lock:
                self._reading -= 1
            self._refresh_devices()
        return {"lines": _lines(items)}

    def ask_ai(self, index: int, box: list[float]) -> dict:
        """Debugging only: an online model reads one box (ymin, xmin, ymax, xmax on 0..1000)."""
        if not os.environ.get("MOFU_DEV"):
            return {"error": "Developer mode only."}
        from mofu.core import ask_ai

        try:
            image = load_rgb_image(self._chapter.files[index])
            width, height = image.size
            pad = 0.01 * width                       # a little air around the lettering
            crop = image.crop((max(0, int(box[1] * width / 1000 - pad)), max(0, int(box[0] * height / 1000 - pad)),
                               min(width, int(box[3] * width / 1000 + pad)), min(height, int(box[2] * height / 1000 + pad))))
            return {"text": ask_ai.read_crop(crop)}
        except Exception as exc:
            return {"error": self._say(exc)}

    # ---------------------------------------------------------------- the whole chapter
    def start_batch(self, redo: bool = False) -> int:
        """Read every page not read yet (every page with redo) in the background. Returns how many, or -1 if busy."""
        if self._batch is not None and self._batch.is_alive():
            return -1
        chapter = self._chapter
        if chapter is None:
            return 0
        todo = [i for i in range(len(chapter.files)) if redo or i not in chapter.pages]
        if not todo:
            return 0
        self._stop.clear()
        self._go.set()
        self._batch = threading.Thread(target=self._run, args=(chapter, todo), daemon=True)
        self._batch.start()
        return len(todo)

    def _run(self, chapter: Chapter, todo: list[int]) -> None:
        failed = []
        for done, index in enumerate(todo):
            self._go.wait()
            if self._stop.is_set():
                break
            self._send("progress", {"index": index, "done": done, "total": len(todo)})
            try:
                self._ready_models()
                if self._stop.is_set():
                    break
                items = self._engine.read_page(chapter.files[index])
            except Exception as exc:
                failed.append(index)
                self._send("failed", {"index": index, "error": self._say(exc)})
                if len(failed) >= 3 and len(failed) == done + 1:      # nothing works: stop trying
                    break
                continue
            self._refresh_devices()
            lines = _lines(items)
            if self._stop.is_set() or chapter is not self._chapter:
                break
            lines = self._keep(chapter, index, lines)
            self._send("page", {"index": index, "lines": lines})
        self._send("finished", {"failed": failed, "stopped": self._stop.is_set()})

    def pause_batch(self, paused: bool) -> None:
        self._go.clear() if paused else self._go.set()

    def stop_batch(self) -> None:
        self._stop.set()
        self._go.set()

    # ---------------------------------------------------------------- versions
    def app_info(self) -> dict:
        return {"version": __version__, "can_install": self._can_install()}

    def _can_install(self) -> bool:
        return sys.platform == "win32" and bool(getattr(sys, "frozen", False))

    def check_update(self) -> dict:
        """{"version": the newer one or "", "package": it can be installed from here, "size"} or {"error"}."""
        try:
            self._release = update.check(__version__)
        except (OSError, ValueError) as exc:
            return {"error": self._say(exc)}
        release = self._release or {}
        return {"version": release.get("version", ""), "size": release.get("size", 0),
                "package": bool(release.get("package")) and self._can_install()}

    def open_release_page(self) -> None:
        page = (self._release or {}).get("page") or update.OFFICIAL
        if page.startswith(update.OFFICIAL):
            webbrowser.open(page)

    def install_update(self) -> dict:
        """Fetch the newer version found by check_update, start its installer and close. Progress is sent as
        "update" events."""
        if not self._release or not self._release.get("package") or not self._can_install():
            return {"error": "No update to install."}
        if not self._updating.acquire(blocking=False):
            return {"error": "Already downloading."}
        try:
            seen = [-1]

            def progress(done: int, total: int) -> None:
                percent = done * 100 // total if total else 0
                if percent != seen[0]:
                    seen[0] = percent
                    self._send("update", {"percent": percent})

            package = update.download(self._release, progress=progress)
            self.stop_batch()
            update.install(package, Path(sys.executable).resolve().parent)
        except (OSError, ValueError) as exc:
            return {"error": self._say(exc)}
        finally:
            self._updating.release()
        self._quit()
        return {"started": True}

    def _quit(self) -> None:
        if self._window is not None:
            threading.Timer(0.5, self._window.destroy).start()          # after this call has answered the page

    # ---------------------------------------------------------------- export
    def save_project(self, save_as: bool = False) -> dict:
        """The chapter's text in a file beside its pages, which travels with them and is read back on opening."""
        chapter = self._chapter
        target = None if save_as else chapter.project_target()
        if target is None:
            chosen = self._ask("project", f"{chapter.name}{PROJECT_SUFFIX}")
            if not chosen:
                return {"cancelled": True}
            target = Path(chosen[0])
        try:
            with self._lock:
                chapter.save_project(target)
        except (OSError, ValueError) as exc:
            return {"error": self._say(exc)}
        return {"saved": str(target)}

    def save_text(self, furigana: bool, overwrite: bool = False, save_as: bool = False) -> dict:
        chapter = self._chapter
        self._library.set("furigana_export", bool(furigana))
        target = None if save_as else chapter.default_export()
        if target is None:
            chosen = self._ask("save", f"{chapter.name}.txt")
            if not chosen:
                return {"cancelled": True}
            target = Path(chosen[0])
        elif target.exists() and target not in self._written and not overwrite:
            return {"exists": target.name}
        try:
            settings = self._library.settings()
            write_atomic(target, chapter.export_text(furigana, settings["sfx_export"], settings["note_export"]))
        except OSError as exc:
            return {"error": self._say(exc)}
        self._written.add(target)
        return {"saved": str(target)}


def _accept_drops(window, api: Api) -> None:
    """Folders and images dropped anywhere on the window open as a chapter."""

    def dropped(event) -> None:
        if api._busy():
            return
        paths = [f.get("pywebviewFullPath") for f in event["dataTransfer"]["files"]]
        paths = [p for p in paths if p]
        if paths:
            chapter = api.open_paths(paths)
            if chapter:
                api._send("opened", chapter)

    window.dom.document.events.drop += DOMEventHandler(dropped, True, False)


def _set_icon(window) -> None:
    """The window would otherwise wear Python's icon; pywebview has no option for it on Windows."""
    try:
        from System.Drawing import Icon

        window.native.Icon = Icon(str(ICON))
    except Exception:                      # an icon is never worth failing to start over
        pass


def create(api: Api, **options):
    window = webview.create_window("MoFu", str(WEB / "index.html"), js_api=api, width=1100, height=700,
                                   min_size=(900, 560), maximized=True, background_color="#1e1c22", **options)
    api._window = window
    window.events.loaded += lambda: _accept_drops(window, api)
    window.events.closing += lambda: (api.cancel_model_download(), api.stop_batch())
    window.events.before_show += lambda: _set_icon(window)
    return window


def main() -> None:
    if sys.platform == "win32":            # its own taskbar button, not grouped under Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MoFu.App")
    disable_power_throttling()
    if not single.claim(single.HANDOVER_SECONDS if "--takeover" in sys.argv[1:] else 0):
        single.show_running()
        return
    if "--browser" in sys.argv[1:]:        # the same app shown in the web browser, so its extensions work
        from mofu import browser

        browser.main()
        return
    api = Api()
    create(api)
    webview.start(icon=str(ICON))


if __name__ == "__main__":
    main()
