"""Score any text reader on the images made by generate.py.

Give it a Python file that defines  read(image: PIL.Image.Image) -> str  :
    python evaluate.py my_reader.py [images_folder]
It prints exact-match rate and mean character similarity by angle and by kind, and writes results.json.
"""
import difflib
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("reader", sys.argv[1])
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)
folder = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "images"
labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
squeeze = lambda t: "".join(t.split())
rows, results = defaultdict(list), {}
for file, info in labels.items():
    got = squeeze(reader.read(Image.open(folder / file).convert("RGB")))
    want = info["text"]
    exact = got == want
    similar = difflib.SequenceMatcher(None, got, want).ratio()
    results[file] = {"want": want, "got": got, "exact": exact}
    rows[("angle", info["angle"], info["kind"])].append((exact, similar))
    rows[("kind", info["kind"])].append((exact, similar))
(HERE / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"{'':28} {'n':>4} {'exact':>7} {'similarity':>11}")
for key in sorted(rows, key=lambda k: (k[0], str(k[1:]))):
    values = rows[key]
    label = " ".join(str(k) for k in key)
    print(f"{label:28} {len(values):4} {100 * sum(e for e, _ in values) / len(values):6.0f}% {sum(s for _, s in values) / len(values):10.2f}")
