"""Convert the YOLO manga text detector (best.pt, from lordtrilink/manga-text-detector-v0) to an ONNX file that
accepts any input size, as MoFu expects at models/detector/manga-text.onnx.

    pip install ultralytics        # only needed for this one-off conversion, not to run MoFu
    python tools/export_detector.py path/to/best.pt models/detector/manga-text.onnx
"""
import shutil
import sys
import tempfile
from pathlib import Path

from ultralytics import YOLO

source, target = Path(sys.argv[1]), Path(sys.argv[2])
with tempfile.TemporaryDirectory() as work:
    copy = Path(work) / "best.pt"
    shutil.copy(source, copy)
    made = YOLO(str(copy)).export(format="onnx", dynamic=True, simplify=False, imgsz=1536, opset=17, device="cpu")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(made, target)
print("->", target, round(target.stat().st_size / 1e6, 1), "MB")
