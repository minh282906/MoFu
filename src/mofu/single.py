"""One MoFu at a time: two would load the models twice and write over each other's chapters and settings.

Windows only; elsewhere nothing is checked."""

from __future__ import annotations

import ctypes
import hashlib
import re
import sys
import time

from mofu.core.library import data_dir

HANDOVER_SECONDS = 15        # how long a program taking over waits for the one that started it to end
BROWSER_TITLE = re.compile(r"^MoFu( and \d+ more pages?)? [-—–] ")     # "MoFu - Google Chrome", not our own "MoFu"
_held = []                   # the handle must live as long as the program


def claim(wait_seconds: float = 0) -> bool:
    """Become the only MoFu using this data folder. False when another one is running."""
    if sys.platform != "win32":
        return True
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    name = "Local\\MoFu-" + hashlib.sha1(str(data_dir()).lower().encode()).hexdigest()[:12]
    handle = kernel.CreateMutexW(None, False, name)
    if kernel.WaitForSingleObject(handle, int(wait_seconds * 1000)) == 0x102:          # still someone else's
        return False
    _held.append(handle)
    return True


def _windows() -> list[tuple[int, str]]:
    user = ctypes.windll.user32
    found: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(handle, _):
        if user.IsWindowVisible(handle):
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(handle, title, 256)
            found.append((handle, title.value))
        return True

    user.EnumWindows(each, 0)
    return found


def _raise(handle: int) -> None:
    user = ctypes.windll.user32
    if user.IsIconic(handle):
        user.ShowWindow(handle, 9)                       # SW_RESTORE
    user.SetForegroundWindow(handle)


def show_running() -> None:
    """Bring the window of the MoFu already running to the front: its app window or its small one."""
    if sys.platform != "win32":
        return
    for _ in range(20):                                  # it may only just be starting
        ours = [handle for handle, title in _windows() if title == "MoFu"]
        if ours:
            return _raise(ours[0])
        time.sleep(0.25)


def show_browser() -> bool:
    """Bring forward a browser window whose tab in front is MoFu. False when there is none: a program cannot pick
    another tab of a browser."""
    if sys.platform != "win32":
        return False
    for handle, title in _windows():
        if BROWSER_TITLE.match(title):
            _raise(handle)
            return True
    return False
