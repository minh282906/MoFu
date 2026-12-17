"""What this computer has to offer the models: memory, a graphics card, a thread of their own."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import uuid
from concurrent.futures import Future
from typing import Any, Callable

WORKER_STACK_BYTES = 32 * 1024 * 1024


def free_commit_gb() -> float | None:
    """How much more memory Windows can still promise to programs (RAM plus page files)."""
    if sys.platform != "win32":
        return None

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total_phys", "free_phys", "total_page", "free_page", "total_virtual", "free_virtual", "extended")]

    status = Status()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.free_page / 2**30


class ModelThread:
    """The one thread that touches the models: they are loaded and run in the same place every time."""

    def __init__(self) -> None:
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._start = threading.Lock()

    def run(self, job: Callable[[], Any]) -> Any:
        """Run job on the model thread and hand back its result (or its exception) to the caller."""
        with self._start:
            if self._thread is None:
                previous = threading.stack_size()
                threading.stack_size(WORKER_STACK_BYTES)  # kernel compilers recurse deeply
                try:
                    self._thread = threading.Thread(target=self._loop, name="obyg-models", daemon=True)
                    self._thread.start()
                finally:
                    threading.stack_size(previous)
        if threading.current_thread() is self._thread:
            return job()
        done: Future = Future()
        self._jobs.put((job, done))
        return done.result()

    def _loop(self) -> None:
        while True:
            job, done = self._jobs.get()
            try:
                done.set_result(job())
            except BaseException as exc:  # the caller decides what to do with it
                done.set_exception(exc)


def main_graphics_card(built_in: bool = False) -> tuple[int, str]:
    """(DirectML device number, name) of the card with the most memory of its own, or (-1, "") when there
    is none. On laptops device 0 is often the processor's built-in graphics, not the NVIDIA card. A card
    needs a gigabyte of its own to count, unless built_in: then the processor's graphics will do."""
    if sys.platform != "win32":
        return -1, ""

    class Description(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar * 128), ("ids", ctypes.c_uint * 4), ("video", ctypes.c_size_t),
                    ("system", ctypes.c_size_t), ("shared", ctypes.c_size_t), ("luid", ctypes.c_byte * 8),
                    ("flags", ctypes.c_uint)]

    def call(obj, slot, *types_and_args):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        types, args = types_and_args[::2], types_and_args[1::2]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[slot])(obj, *args)

    try:
        factory = ctypes.c_void_p()
        iid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
        if ctypes.windll.dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) != 0:
            return -1, ""
        best, index = (-1, "", -1 if built_in else 1 << 30), 0
        try:
            while True:
                adapter = ctypes.c_void_p()
                if call(factory, 12, ctypes.c_uint, index, ctypes.c_void_p, ctypes.byref(adapter)) != 0:  # EnumAdapters1
                    break
                try:
                    info = Description()
                    call(adapter, 10, ctypes.c_void_p, ctypes.byref(info))                                   # GetDesc1
                    if not info.flags & 2 and info.video > best[2]:                                         # not software
                        best = (index, info.name, info.video)
                finally:
                    call(adapter, 2)
                index += 1
        finally:
            call(factory, 2)
        return best[0], best[1]
    except (OSError, ValueError, AttributeError):
        return -1, ""


def disable_power_throttling(process_handle: int | None = None) -> bool:
    """Ask Windows 10/11 not to throttle this process onto E-cores (EcoQoS) when it has no focused window
    (browser mode, or minimized during batch OCR). Safe no-op on non-Windows or older Windows."""
    if sys.platform != "win32":
        return False

    class PowerThrottlingState(ctypes.Structure):
        _fields_ = [("version", ctypes.c_uint32), ("control_mask", ctypes.c_uint32), ("state_mask", ctypes.c_uint32)]

    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        kernel.SetProcessInformation.restype = ctypes.c_int
        handle = kernel.GetCurrentProcess() if process_handle is None else ctypes.c_void_p(process_handle)
        state = PowerThrottlingState(1, 1, 0)   # CURRENT_VERSION=1, EXECUTION_SPEED=1, StateMask=0 (disable)
        return bool(kernel.SetProcessInformation(handle, 4, ctypes.byref(state), ctypes.sizeof(state)))
    except (AttributeError, OSError):
        return False
