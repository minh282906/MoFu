# MoFu: for developers

[Back to the README](../README.md)

## Running from source

You need **Python `>= 3.11`** and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run mofu
```

**Developer mode** (optional — turn it on in **Settings → General → Developer mode** for in-app data labeling, or launch with `MOFU_DEV="1"` to inspect all detector candidates, tune detector thresholds, and use online `askAI`):

- In-app (**Settings → Developer mode**): unlocks **Add without OCR** on the selection bar (saves raw `box`/`quad` geometry with `"hand": true`), **Adjust box** (edit an existing box's 2D/3D frame without losing its text), a quick **SFX** toggle button, and a first-time overwrite warning before re-reading or resetting edited pages.
- Launched with `MOFU_DEV="1"`: also unlocks `Ctrl+D` (show every candidate box with its confidence and `M` manual tags), **Settings → Detection** thresholds, and online `askAI` debug.
- Split contributed `.mofu` project files + images cleanly into independent `detector/` (`labels_bbox` + `labels_obb`) and `ocr/` (warped upright crops + `labels.jsonl` with furigana & plain text) datasets (see [CONTRIBUTING_DATA.md](CONTRIBUTING_DATA.md)):

```powershell
uv run python scripts/export_dataset.py <path-to-mofu-or-folder> -o dataset_out
```

Full developer launch with detector threshold tuning tab (**Settings → Detection**) + online `askAI`:

```powershell
$env:MOFU_DEV="1"; uv run mofu
```

To turn it off in the same PowerShell window, remove the variable rather than setting it to `0`:

```powershell
Remove-Item Env:MOFU_DEV -ErrorAction SilentlyContinue; uv run mofu
```

The models are **not** in git. Put them in `models/`:

| File | Source |
|---|---|
| `detector/hayai-yolo26l-seg.onnx` | `JustANormalTinkerer/hayai-yolo26l-segmentation` (4-class ONNX at 1280 px, AGPL-3.0) |
| `ppocrv5/det.onnx` | `PaddlePaddle/PP-OCRv5_server_det` (Apache-2.0; used for ultra-tall strips, loop/junk fallback, and color SFX) |
| `ogkalu/detector.onnx` (+ `config.json`, `preprocessor_config.json`) | `ogkalu/comic-text-and-bubble-detector` |
| `hayai-onnx/` (`hayai_*_int8.onnx`, `tokenizer.json`, ...) | `JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx` |
| `paddleocr-vl-manga/*-Q4_K_M.gguf` and `*-mmproj-Q8.gguf` | copy from the `models` folder of a released MoFu. MoFu converted and quantised them itself from the original `sorryhyun/paddleocr-vl-1.8-manga-ft` (its `v1-preview`) |
| `llama/` (`llama-server.exe` and its `.dll`s) | llama.cpp, Windows Vulkan build |

> *History:* releases `0.1.x` used `detector/manga-text.onnx` (`lordtrilink/manga-text-detector-v0`, exported with `tools/export_detector.py`). Since `0.2.0` it has been replaced by `hayai-yolo26l-seg.onnx` + `ppocrv5/det.onnx`; `installer/MoFu.iss` removes the old file automatically via `[InstallDelete]`.

Building:

```powershell
uv run --with pyinstaller python -m PyInstaller MoFu.spec --noconfirm
uv run python installer/bundle_models.py          # local test copy in dist/MoFu/models
uv run python installer/pack_models.py            # dist/model_packs/ (base + furi zips + SHA256SUMS.txt)
uv run python installer/make_zip.py 0.2.6         # lightweight zip without models/
# installer & update package without models:
# ISCC /DMyAppVersion=0.2.6 installer\MoFu.iss
# ISCC /DUpdateOnly /DMyAppVersion=0.2.6 installer\MoFu.iss
```

Packaged builds look for models beside `MoFu.exe` first (for existing `0.1.x`/`0.2.x` installs and manual offline folders), and otherwise store downloaded packs in `%LOCALAPPDATA%\MoFu\models`. Override the download base URL with `MOFU_MODELS_URL` (for testing against a local server). `bundle_models.py` copies exactly the models needed and replaces the old C++ libraries shipped with Python 3.11 with Windows' newer ones (the old ones crash `onnxruntime`). The installer uses [Inno Setup](https://jrsoftware.org/isinfo.php).

Tests: `uv run python -m unittest discover -s tests`.

## Folder layout

```
src/mofu/            MoFu
  app.py               pywebview window + the Api for the web page
  core/
    local_ocr.py       pipeline: detect → layout → read → furigana
    boxes.py           which boxes are text, how to cut them, reading order
    reading_checks.py  drops looping or invented text
    detector_io.py, hardware.py  detector input/output; memory and graphics card
    detectors.py       YOLO / ogkalu, shrinking, dot columns, merging SFX
    hayai_onnx.py      the text reader (ONNX)
    furi_model.py      the furigana model through llama-server
    ruby.py            global furigana matching
    panels.py, markup.py, images.py, library.py
  web/                 index.html, style.css, *.js (app.js loads last), furigana.js, readings.js
installer/           spec, packaging scripts, installer
tools/               export_detector.py (YOLO .pt -> ONNX)
benchmarks/rotation/ synthetic rotation and perspective benchmark
tests/
docs/                these pages, the demo video
```
