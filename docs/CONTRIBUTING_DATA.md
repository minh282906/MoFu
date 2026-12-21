# Contributing training data (`.mofu` + images)

[Tiếng Việt](CONTRIBUTING_DATA.vi.md) · [Back to the README](../README.md)

Every `.mofu` project file already stores everything needed for both **Detector** and **OCR + Furigana** training in one format — contributors never need to prepare or send two separate files.

---

## Part A: For contributors

### 1. Prepare & turn on Developer mode
- Only share pages/chapters **you have the right to share**.
- Open **MoFu** → **Settings → General → enable `Developer mode`** → click **OK** (click the `?` button beside the setting for a quick summary).
  - Turning this on in `.exe`/`.zip` builds unlocks **Add without OCR** and **Adjust box** (the quick **SFX** chip / <kbd>S</kbd> shortcut is available directly on every row for all users; show-every-box `Ctrl+D`, detector hyperparameter tuning, and online `askAI` remain strictly behind `MOFU_DEV=1`).
  - Re-reading (`F5`/`F6`) or resetting a page while Developer mode is on shows a warning dialog once (with a *Don't ask again* checkbox) so edited labels are not overwritten by accident.

### 2. Review and label pages
1. Open the image folder and run OCR first (`F5`/`F6`) to save time (or draw everything by hand).
2. Fix text & furigana in the right-hand list using `漢字《かんじ》` (and `｜compound《reading》` when one reading spans multiple kanji), mark SFX rows (drag into SFX, click the **SFX** chip on the row, or press <kbd>S</kbd>), and delete noisy boxes.
3. Refine boxes and add missed text:
   - **Slightly clipped or slanted box:** click the box → click **Adjust box** (or press <kbd>E</kbd>) at the bottom → resize edges, rotate, or warp its 4 corner points in 3D → press `Enter` to save (keeps the existing text intact).
   - **Missed area:** hold `Shift` + drag → refine the frame if needed → click **Read marked areas** (`Space`), or click **Add without OCR** to save raw coordinates directly and type the text yourself (leave the line empty if you are labeling detection boxes only).
4. **Complete vs partial pages:**
   - Pages where **all text boxes on the page** are checked and complete work for both **Detector** and **OCR** training.
   - Pages where only 1–2 boxes were added by hand still provide valid **OCR** crops, but should be kept out of full-page Detector training.

### 3. Package & send
1. Click **Save → Save project (`.mofu`)** — saved beside the images.
2. Zip the **image folder + `.mofu` file** together.
3. Share via [GitHub Discussion #3](https://github.com/minh282906/MoFu/discussions/3) or open an issue with a short note on whether pages were fully reviewed.

---

## Part B: Maintainer workflow (after receiving a `.zip`)

1. Extract the folder and open its `.mofu` file directly in **MoFu** (with *Developer mode* enabled).
2. **Visually inspect & clean up:**
   - `original` inside `.mofu` preserves what the models read initially, while `"hand": true` marks every box drawn or adjusted by hand — making it easy to verify alignment and find where the models struggled.
   - Fix any misaligned box with **Adjust box** or edit text right inside MoFu and save.
   - Separate partially labeled pages from fully verified pages before feeding pages into Detector training.
3. **Split into independent `detector/` and `ocr/` datasets:**

```powershell
uv run python scripts/export_dataset.py <path-to-reviewed-folder-or-mofu> -o dataset_out
```

*(Pass `--only-hand` to export only boxes marked or adjusted by hand.)*

4. **Output layout under `dataset_out/`:**
   - `detector/`:
     - `classes.txt` (`0 = text`, `1 = sfx`)
     - `images/` (copied source pages)
     - `labels_bbox/` (YOLO `<cls> <cx> <cy> <w> <h>`, includes bbox-only lines where `s == ""`)
     - `labels_obb/` (YOLO 4-corner polygon `<cls> <x1> <y1> ... <x4> <y4>`, using rotated/3D `quad` when present)
   - `ocr/`:
     - `crops/` (per-line crops; rotated/3D `quad` regions are automatically rectified with `warpPerspective`)
     - `labels.jsonl` (only non-empty text lines `s != ""`, with `image`, `text_furi`, `text_plain`, `sfx`, `hand`, `manual`, `is_quad`, `page`, `mofu_version`)
   - `summary.json`: counts of projects, pages, detector boxes, quads, OCR crops, and hand boxes.
