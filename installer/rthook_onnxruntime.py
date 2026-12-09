"""Runs before the program: load onnxruntime's own DLLs by full path. Windows ships an older onnxruntime.dll and
DirectML.dll in System32, and the bundled module otherwise ends up with those ("DLL initialization routine failed")."""
import ctypes
import os
import sys

if sys.platform == "win32" and getattr(sys, "frozen", False):
    capi = os.path.join(sys._MEIPASS, "onnxruntime", "capi")
    if os.path.isdir(capi):
        os.add_dll_directory(capi)
        for name in ("DirectML.dll", "onnxruntime.dll"):
            path = os.path.join(capi, name)
            if os.path.isfile(path):
                ctypes.WinDLL(path)
