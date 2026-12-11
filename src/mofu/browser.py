"""MoFu in the web browser (``mofu --browser``), so that browser extensions such as Yomitan work on its text.

The models and files stay in this program; the browser only shows the same page the app window shows. The page
calls the Api over HTTP on 127.0.0.1 and hears back through server-sent events (web/bridge.js). A small window
stands for the program: it owns the file dialogs and closing it ends everything.

Any web page open in the browser could try to call a server on this computer, so a call needs a random key that
only the address MoFu opens carries, in a header other sites cannot send, under this computer's own host name."""

from __future__ import annotations

import hmac
import http.server
import json
import queue
import secrets
import threading
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from mofu.app import ICON, WEB, Api
from mofu.core.images import EXTENSIONS

PORT = 47615            # the same every time when free, so the browser keeps its per-site choices for MoFu
QUIET_SECONDS = 15      # a comment sent this often finds out that a closed tab is gone
LARGEST_CALL = 8 << 20
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".ico": "image/x-icon"}
WORDS = {
    "vi": {"running": "MoFu đang chạy trong trình duyệt.\nĐóng cửa sổ này để tắt.", "again": "Mở lại trang"},
    "en": {"running": "MoFu is running in your browser.\nClose this window to quit.", "again": "Open the page again"},
}


class BrowserApi(Api):
    def __init__(self, *args, **kwargs) -> None:
        self._listeners: set[queue.Queue] = set()
        self._asked: queue.Queue = queue.Queue()       # dialogs wanted by the page, for the window's thread
        super().__init__(*args, **kwargs)

    def _send(self, event: str, payload) -> None:
        for listener in list(self._listeners):
            listener.put([event, payload])

    def _ask(self, kind: str, name: str = "") -> list[str]:
        answer: queue.Queue = queue.Queue()
        self._asked.put((kind, name, answer))
        return answer.get()

    def open_in_browser(self) -> None:
        """Already there."""

    def _disconnect(self) -> None:
        for listener in list(self._listeners):
            listener.put(None)


def make_server(api: BrowserApi, key: str, port: int) -> http.server.ThreadingHTTPServer:
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _ours(self) -> bool:
            return self.headers.get("Host") in {f"{n}:{self.server.server_address[1]}"
                                                for n in ("127.0.0.1", "localhost")}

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
            name = urlsplit(self.path).path.removeprefix("/api/")
            method = None if name.startswith("_") else getattr(api, name, None)
            length = int(self.headers.get("Content-Length") or 0)
            if not callable(method) or length > LARGEST_CALL:
                return self._answer(404)
            try:
                result = method(*json.loads(self.rfile.read(length) or b"[]"))
                body = json.dumps(result).encode()
            except Exception as exc:
                return self._answer(500, str(exc).encode("utf-8", "replace"))
            self._answer(200, body, "application/json")

        def _events(self, given: str) -> None:
            if not self._keyed(given):
                return self._answer(403)
            mine: queue.Queue = queue.Queue()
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


def main() -> None:
    import tkinter as tk
    from tkinter import filedialog

    api = BrowserApi()
    key = secrets.token_urlsafe(24)
    server = make_server(api, key, PORT)
    address = f"http://127.0.0.1:{server.server_address[1]}/index.html?k={key}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    words = WORDS.get(api._library.settings()["lang"], WORDS["en"])
    window = tk.Tk()
    window.title("MoFu")
    window.resizable(False, False)
    try:
        window.iconbitmap(str(ICON))
    except tk.TclError:                                 # an icon is never worth failing to start over
        pass
    tk.Label(window, text=words["running"], padx=28, pady=14, justify="center").pack()
    tk.Button(window, text=words["again"], command=lambda: webbrowser.open(address), padx=10).pack(pady=(0, 14))

    pictures = " ".join(f"*{e}" for e in sorted(EXTENSIONS))

    def dialogs() -> None:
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
                chosen = filedialog.askopenfilenames(parent=window, filetypes=[("Images", pictures)])
            else:
                chosen = filedialog.asksaveasfilename(parent=window, initialfile=name, defaultextension=".txt",
                                                      filetypes=[("Text", "*.txt")])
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
        api.stop_batch()
        api._disconnect()
        server.shutdown()
