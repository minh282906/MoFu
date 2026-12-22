"""MoFu in the web browser (``mofu --browser``), so that browser extensions such as Yomitan work on its text.

The models and files stay in this program; the browser only shows the same page the app window shows. The page
calls the Api over HTTP on 127.0.0.1 and hears back through server-sent events (web/bridge.js). A small window
stands for the program: it owns the file dialogs and closing it ends everything.

Any web page open in the browser could try to call a server on this computer, so a call needs a random key that
only the address MoFu opens carries, in a header other sites cannot send, under this computer's own host name."""

from __future__ import annotations

import ctypes
import hmac
import http.server
import json
import queue
import secrets
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from PIL import Image, ImageTk

from mofu import single
from mofu.app import ICON, WEB, Api, start_again
from mofu.core import dropped
from mofu.core.images import EXTENSIONS
from mofu.core.library import PROJECT_SUFFIX

HOST = "mofu.localhost" # the browser itself takes any *.localhost name to this computer
PORT = 47615            # the same every time when free, so the browser keeps its per-site choices for MoFu
QUIET_SECONDS = 1       # a comment sent this often finds out that a closed tab is gone
LARGEST_CALL = 8 << 20
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".ico": "image/x-icon"}
WORDS = {
    "vi": {"title": "Đang mở trong trình duyệt", "note": "Đóng cửa sổ này là tắt MoFu.", "again": "Mở lại trang", "show": "Về trang web",
           "elsewhere": "MoFu đã mở ở tab khác. Bạn đóng tab này được rồi.",
           "back": "Về cửa sổ app",
           "gone_back": "MoFu đã chuyển về cửa sổ app. Bạn đóng tab này được rồi.",
           "gone_quit": "MoFu đã tắt. Bạn đóng tab này được rồi."},
    "en": {"title": "Open in your browser", "note": "Closing this window quits MoFu.", "again": "Open the page again", "show": "Go to the web page",
           "elsewhere": "MoFu is now open in another tab. You can close this one.",
           "back": "Back to the app window",
           "gone_back": "MoFu is back in its app window. You can close this tab.",
           "gone_quit": "MoFu has quit. You can close this tab."},
}
# the app window's colours (web/style.css), so that the small window looks like part of it
COLOURS = {
    "dark": {"panel": "#1e1c22", "ink": "#e6e2ea", "dim": "#9a93a3", "accent": "#ff7d9c", "on": "#18161b", "soft": "#322e39"},
    "light": {"panel": "#fafafb", "ink": "#1c1a1f", "dim": "#5d5764", "accent": "#b8214a", "on": "#ffffff", "soft": "#e2dfe6"},
}


class BrowserApi(Api):
    def __init__(self, *args, **kwargs) -> None:
        self._listeners: set[queue.Queue] = set()
        self._asked: queue.Queue = queue.Queue()       # dialogs wanted by the page, for the window's thread
        self._looks = threading.Event()                # the page changed language or theme: the window follows
        self._closing = threading.Event()              # an update is taking over: the program ends
        super().__init__(*args, **kwargs)

    def set_setting(self, name: str, value) -> None:
        super().set_setting(name, value)
        if name in ("lang", "theme"):
            self._looks.set()

    def _send(self, event: str, payload) -> None:
        for listener in list(self._listeners):
            listener.put([event, payload])

    def _ask(self, kind: str, name: str = "") -> list[str]:
        answer: queue.Queue = queue.Queue()
        self._asked.put((kind, name, answer))
        return answer.get()

    def open_in_browser(self) -> None:
        """Already there."""

    def open_dropped(self, token: str) -> dict | None:
        """Open what was dropped on the page; its files were sent to /drop first."""
        paths, copied = dropped.settle(self._library.store, token, self._library.recent())
        opened = self.open_paths([str(p) for p in paths]) if paths else None
        if opened:
            opened["copied"] = copied
        return opened

    def _quit(self) -> None:
        self._closing.set()

    def _retire(self) -> None:
        """A newer tab has come: tell the others, and end their streams."""
        words = WORDS.get(self._library.settings()["lang"], WORDS["en"])
        for listener in list(self._listeners):
            self._listeners.discard(listener)
            listener.put(["bye", {"text": words["elsewhere"]}])
            listener.put(None)

    def _leave(self, why: str) -> None:
        """Tell the page MoFu is going ("back" to the app window, or "quit"), then end its stream. Without this
        the tab keeps showing MoFu as if it still worked."""
        words = WORDS.get(self._library.settings()["lang"], WORDS["en"])
        self._send("bye", {"text": words[f"gone_{why}"]})
        self._disconnect()

    def _disconnect(self) -> None:
        for listener in list(self._listeners):
            listener.put(None)


def make_server(api: BrowserApi, key: str, port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _ours(self) -> bool:
            return self.headers.get("Host") in {f"{n}:{self.server.server_address[1]}"
                                                for n in (HOST, "127.0.0.1", "localhost")}

        def _keyed(self, given: str) -> bool:
            return self._ours() and hmac.compare_digest(given.encode(), key.encode())

        def _answer(self, status: int, body: bytes = b"", kind: str = "text/plain") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            address = urlsplit(self.path)
            if address.path == "/events":
                return self._events(parse_qs(address.query).get("k", [""])[0])
            name = unquote(address.path).lstrip("/") or "index.html"
            file = WEB / name
            # only files lying directly in the web folder: nothing with a path in its name
            if not self._ours() or Path(name).name != name or file.suffix not in TYPES or not file.is_file():
                return self._answer(404)
            self._answer(200, file.read_bytes(), TYPES[file.suffix])

        def do_POST(self) -> None:
            if not self._keyed(self.headers.get("X-MoFu-Key", "")):
                return self._answer(403)
            address = urlsplit(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            if address.path == "/drop":
                return self._drop(parse_qs(address.query), length)
            name = address.path.removeprefix("/api/")
            method = None if name.startswith("_") else getattr(api, name, None)
            if not callable(method) or length > LARGEST_CALL:
                return self._answer(404)
            try:
                result = method(*json.loads(self.rfile.read(length) or b"[]"))
                body = json.dumps(result).encode()
            except Exception as exc:
                return self._answer(500, str(exc).encode("utf-8", "replace"))
            self._answer(200, body, "application/json")

        def _drop(self, query: dict, length: int) -> None:
            """One dropped file, as raw bytes: ?t=<which drop>&p=<its path inside what was dropped>."""
            try:
                dropped.receive(api._library.store, query.get("t", [""])[0], query.get("p", [""])[0], self.rfile, length)
            except (OSError, ValueError) as exc:
                self.close_connection = True                # what was not read must not be taken for a new request
                return self._answer(400, str(exc).encode("utf-8", "replace"))
            self._answer(200)

        def _events(self, given: str) -> None:
            if not self._keyed(given):
                return self._answer(403)
            mine: queue.Queue = queue.Queue()
            api._retire()                               # one tab at a time: two would edit over each other
            api._listeners.add(mine)
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b": ready\n\n")
                while True:
                    try:
                        item = mine.get(timeout=QUIET_SECONDS)
                    except queue.Empty:
                        self.wfile.write(b": still here\n\n")
                        continue
                    if item is None:
                        break
                    self.wfile.write(b"data: " + json.dumps(item).encode() + b"\n\n")
            except OSError:
                pass                                    # the tab was closed
            finally:
                api._listeners.discard(mine)

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False                     # a second copy must not share the port

    try:
        return Server(("127.0.0.1", port), Handler)
    except OSError:
        return Server(("127.0.0.1", 0), Handler)


def _card(tk):
    """The window that stands for MoFu while it is in the browser, still empty: see _fill."""
    if sys.platform == "win32":                     # sharp on a scaled screen, and not grouped under Python
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MoFu.App")
    window = tk.Tk()
    window.withdraw()
    scale = window.winfo_fpixels("1i") / 96
    px = lambda n: round(n * scale)
    window.title("MoFu")
    window.resizable(False, False)
    try:
        window.iconbitmap(str(ICON))
        picture = Image.open(ICON)
        picture.size = max(picture.info["sizes"])    # the largest drawing in the icon file
        window._logo = ImageTk.PhotoImage(picture.convert("RGBA").resize((px(72), px(72)), Image.Resampling.LANCZOS))
    except (tk.TclError, OSError, KeyError):         # a picture is never worth failing to start over
        window._logo = None
    return window


def _fill(tk, window, settings: dict, open_tab: bool, to_page, back) -> None:
    """Logo, what is going on and the ways on, in the language and theme the page uses now."""
    words = WORDS.get(settings["lang"], WORDS["en"])
    colour = COLOURS.get(settings["theme"], COLOURS["dark"])
    px = lambda n: round(n * window.winfo_fpixels("1i") / 96)
    for old in window.winfo_children():
        old.destroy()
    window.configure(bg=colour["panel"])

    top = tk.Frame(window, bg=colour["panel"])
    top.pack(padx=px(20), pady=(px(20), px(16)), anchor="w")
    if window._logo:
        tk.Label(top, image=window._logo, bg=colour["panel"]).pack(side="left", padx=(0, px(16)))
    texts = tk.Frame(top, bg=colour["panel"])
    texts.pack(side="left")
    tk.Label(texts, text=words["title"], bg=colour["panel"], fg=colour["ink"], font=("Segoe UI Semibold", 12)).pack(anchor="w")
    tk.Label(texts, text=words["note"], bg=colour["panel"], fg=colour["dim"], font=("Segoe UI", 9)).pack(anchor="w")

    row = tk.Frame(window, bg=colour["panel"])
    row.pack(fill="x", padx=px(20), pady=(0, px(16)))

    def button(text: str, command, main_one: bool = False) -> None:
        fill, ink = (colour["accent"], colour["on"]) if main_one else (colour["panel"], colour["ink"])
        edge = tk.Frame(row, bg=colour["accent"] if main_one else colour["soft"], padx=1, pady=1)
        edge.pack(side="right", padx=(px(8), 0))
        tk.Button(edge, text=text, command=command, bg=fill, fg=ink, activebackground=colour["soft"],
                  activeforeground=colour["ink"], relief="flat", bd=0, padx=px(12), pady=px(4), cursor="hand2",
                  font=("Segoe UI Semibold" if main_one else "Segoe UI", 9)).pack()

    button(words["show" if open_tab else "again"], to_page, True)        # packed from the right: the main one first
    button(words["back"], back)                      # no "quit" button: the title bar's own cross does that

    if sys.platform == "win32":                      # the title bar as dark or light as the rest
        window.update_idletasks()
        on = ctypes.c_int(settings["theme"] != "light")
        handle = ctypes.windll.user32.GetParent(window.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(on), ctypes.sizeof(on))


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog

    api = BrowserApi()
    key = secrets.token_urlsafe(24)
    server = make_server(api, key, PORT)
    address = f"http://{HOST}:{server.server_address[1]}/?k={key}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    window = _card(tk)
    why = ["quit"]                                   # why the window went, for the page to say

    def back() -> None:
        why[0] = "back"
        start_again()
        window.destroy()

    shown = [False]                                  # whether the card was last drawn for an open tab

    def to_page() -> None:
        # a tab is open and in front in some browser window: bring that window forward. Otherwise open the page;
        # an older tab, hidden behind others, is told to close by the new one.
        if not (api._listeners and single.show_browser()):
            webbrowser.open(address)

    def refresh() -> None:
        api._looks.clear()
        shown[0] = bool(api._listeners)
        _fill(tk, window, api._library.settings(), shown[0], to_page, back)

    refresh()
    window.deiconify()

    pictures = " ".join(f"*{e}" for e in sorted(EXTENSIONS | {PROJECT_SUFFIX}))

    def dialogs() -> None:                           # also the window's watch on the page's language and theme
        if api._closing.is_set():
            window.destroy()
            return
        if api._looks.is_set() or bool(api._listeners) != shown[0]:
            refresh()
        try:
            kind, name, answer = api._asked.get_nowait()
        except queue.Empty:
            window.after(100, dialogs)
            return
        window.deiconify()
        window.attributes("-topmost", True)             # the browser has the focus: come out in front of it
        window.focus_force()
        try:
            if kind == "folder":
                chosen = filedialog.askdirectory(parent=window, mustexist=True)
            elif kind == "images":
                chosen = filedialog.askopenfilenames(parent=window, filetypes=[("Images and MoFu projects", pictures)])
            else:
                ending, label = (PROJECT_SUFFIX, "MoFu project") if kind == "project" else (".txt", "Text")
                chosen = filedialog.asksaveasfilename(parent=window, initialfile=name, defaultextension=ending,
                                                      filetypes=[(label, "*" + ending)])
            answer.put([chosen] if isinstance(chosen, str) and chosen else list(chosen or []))
        except Exception:
            answer.put([])
        window.attributes("-topmost", False)
        window.after(100, dialogs)

    window.after(100, dialogs)
    window.after(200, lambda: webbrowser.open(address))
    try:
        window.mainloop()
    finally:
        api.cancel_model_download()
        api.stop_batch()
        api._leave(why[0])
        time.sleep(0.4)                                  # let the goodbye reach the tab before the program ends
        server.shutdown()
