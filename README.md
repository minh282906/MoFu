# MoFu (漫振)

**English** · [Tiếng Việt](README.vi.md)

Read the text and the **furigana** of Japanese manga entirely on your own computer: no account, no API key, nothing is sent anywhere. Open a chapter folder, press read, and get every line of dialogue in reading order with its furigana attached to the right characters (`漢字《かんじ》`), sound effects in their own section, then fix mistakes by hand in the list and export to `.txt`.

https://github.com/user-attachments/assets/125ffa19-2018-4f6e-b268-71ffe272a79d

> **Status:** experimental release `0.1.4`, built in a few days and tested on a single machine (RTX 3070 Laptop). Not yet tried on other computers. See [Known limitations](#known-limitations) for what is still weak.
>
> **Help wanted:** a small local model that reads Japanese text together with its furigana. [Read why, and how to help](https://github.com/minh282906/MoFu/discussions/3).

## Contents

- [Why this exists](#why-this-exists)
- [Features](#features)
- [Install](#install) · [Usage](#usage)
- [Speed](#speed) · [Accuracy](#accuracy) · [Known limitations](#known-limitations)
- [Technology](#technology) · [How it works](#how-it-works)
- [Experiments](#experiments-and-why-things-are-the-way-they-are) · [Existing models, their limits, and an invitation](#existing-models-their-limits-and-an-invitation)
- [Run from source](#run-from-source) · [Project layout](#project-layout) · [License](#license-and-credits)

## Why this exists

MoFu started from [ObyG](https://github.com/HunderBlade/ObyG), a batch manga OCR app built on the Gemini API. It reads well, but it needs an API key, is bound by rate limits (the free tier allows 15 requests/minute and 500/day), often hits 429/503 errors when run with several threads, and sends your images to Google.

MoFu tries another way: **specialised models running locally** for most of the work (find text, read text, read furigana), no network needed. Goals, in priority order:

1. **Correct text boxes:** one box per block of text, not per balloon or decoration; dialogue split into groups becomes separate entries.
2. **Correct furigana:** only the furigana that is *actually printed*, attached to the right characters.
3. **Fast and light enough** for an ordinary computer.

## Features

- Automatic text-box detection, reading of the main Japanese text (vertical first, horizontal supported) and **reading order** that follows the panel layout.
- **Furigana** attached to each character or word right in the line, shown as ruby in the UI, exported with or without furigana.
- **Sound effects (SFX)** separated into their own section (green boxes), switchable on export.
- **Spreadsheet-style editing:** one row per box, edited in place; split, merge, drag to reorder, undo.
- **Read a missed region:** hold `Shift` and drag around it (or press `M`), then press `Space`; MoFu reads it and appends the result without touching existing rows.
- Read a **whole chapter** in one go, with pause/stop and a sound when it finishes. While it runs, a pink scan line sweeps down the page being read and the logo ring is the progress bar.
- Zoom up to 500%, thumbnails, page grid, light/dark theme, **English and Vietnamese UI**, remappable shortcuts.
- **Reads entirely on your computer.** Settings and recent chapters live in `%LOCALAPPDATA%\MoFu`. The one thing that uses the network is looking for a new version: at start the app asks GitHub for the list of releases (no picture or text is sent); it can be turned off in Settings.
- **Project files** (`.mofu`) lie beside the pages: move the folder or copy it to another computer and the text is still there.

## Install

| | Minimum | Recommended |
|---|---|---|
| OS | Windows 10 or 11, 64-bit | Windows 11 |
| Disk | 2 GB free | |
| Memory (RAM + free virtual memory) | about 2.5 GB for text only; **about 5.5 GB with furigana** | 8 GB free or more |
| Graphics card | optional | NVIDIA/AMD discrete, 4 GB VRAM or more |

**Option 1, zip (no install):** extract `MoFu-0.1.4-win64.zip` somewhere (keep the `models` folder next to `MoFu.exe`) and run `MoFu.exe`.

**Option 2, installer:** run `MoFu-Setup-0.1.4.exe`. No administrator rights needed.

Both files are on the repository's **Releases** page (they are far too big for git: about 1.4 GB each, because they include the models).

On first launch Windows may say *"Windows protected your PC"* because the program is not code-signed: click **More info**, then **Run anyway**. Give it a few seconds to load the models. The first furigana read takes about 4 extra seconds to load the furigana model, which unloads itself after 3 idle minutes to give the memory back.

| If you see | What to do |
|---|---|
| *Missing model file* | The `models` folder must sit **next to** `MoFu.exe`. Extract the whole folder again. |
| *Only ... GB of virtual memory left* | Close other programs (browsers with many tabs use the most), increase Windows virtual memory, or turn furigana off in Settings. |
| A DLL error dialog | Use the downloaded build as a whole (do not copy single files) and retry; if it persists, open an issue with a screenshot. |
| A blank window | Rare: WebView2 is missing. Install the "Evergreen Runtime" from <https://developer.microsoft.com/microsoft-edge/webview2/>. |

## Usage

1. **Open a chapter:** `Ctrl+O`, or drag a folder/images onto the window (`Ctrl+Shift+O` for loose images).
2. **Read:** `F5` reads the whole chapter (multi-page chapters), `F6` reads or re-reads the current page. While a chapter is being read, page navigation is locked and the boxes/list stay hidden (thumbnails remain free to scroll): results appear when it finishes or when you pause.
3. **Read an extra region:** `Shift` + drag around the missed text (or enable cursor-move Shift marking in Settings, or toggle `M`), then press `Space` (or click *Read marked areas*; you can click *Stop* while reading multiple areas). `Esc` clears the marked areas.
4. **Edit:** click a box on the page or a row number to select (`↑` / `↓` moves between rows, `Shift` + click or `Shift` + `↑` / `↓` selects a range to move/delete together, `Ctrl` + click toggles separate rows to batch-delete); double-click or press `Enter` (or click the text) to edit in place (the row being edited also shows the `《》` marks). While editing, `Enter` saves and returns to selection, `Esc` discards unsaved typing, `Shift+Enter` splits at the cursor, and `Backspace` at the start of a row merges with the row above. `Ctrl+↑/↓` or dragging the number column reorders rows, `Delete` / `Ctrl+Delete` removes selected rows, `Ctrl+Z` / `Ctrl+Y` undo/redo.
5. **Furigana:** the **ふり** button (key `R`) toggles the display.
   - **Translations and notes:** type one under any line (the empty field shows on the chosen line; Shift+Enter for a new line; the note button on the toolbar opens it on every line). Notes stay with their lines, survive reading the page again, and are written to .mofu and .txt. MoFu does not translate by itself.
6. **Save:** `Ctrl+S` writes `<folder name>.txt` into the chapter folder (it asks plain text or with furigana). Loose images from several folders ask where to save. The same dialog offers **Project (.mofu)**: a file beside the pages that keeps what was read and edited and stays up to date from then on. Pages already read are also recognised by their content, even after renaming or moving.
7. **Updates:** when there is a new version the app says so once at start (after *Later* it does not mention that one again); the version and a check button are under **Version** on the start screen, which keeps a dot while there is a newer one. The update package holds only the program (about 100 MB); the models stay.

Also: **right-click** a line to copy it as plain text (without `｜《》`), `←` / `→` change page, `Ctrl+G` page grid, `Ctrl+wheel` list text size, `B` show/hide boxes, `Ctrl+T` light/dark, `F11` full screen, `Ctrl+,` Settings.

Furigana format in the file: `漢字《かんじ》`; when one reading belongs to several consecutive characters, `｜` marks where the base text begins, e.g. `｜今世《こんせ》のわたし`.

### Look words up and make Anki cards with Yomitan

[Yomitan](https://yomitan.wiki/) is a browser extension: point at a Japanese word to see its reading and meaning. It only works in a browser, so MoFu can show itself in one:

1. Install Yomitan in your default browser (Chrome, Edge or Firefox) and import at least one dictionary.
2. In MoFu, press the **globe icon** on the toolbar. The page opens at `mofu.localhost`, together with a small window that can take you back to the app window; closing that window quits MoFu.
3. Hold `Shift` and point at the text in the **right-hand column**. In the browser one click only selects a line (so you can select text and look it up); **double-click** it or press `Enter` to edit. To proofread with one click instead, turn on **Settings → General → Edit with one click** (shown only in the browser).

The models still run in MoFu on your computer, and the page can only be reached from that computer. For flashcards, add [Anki](https://apps.ankiweb.net/) with the AnkiConnect add-on and turn on *Anki integration* in Yomitan's settings ([guide](https://yomitan.wiki/anki/)). Dropping a folder or pictures works here too. A browser does not say where they lie, so MoFu opens the originals when it already knows the folder (or the one beside it) and otherwise keeps a copy, asking where to save.

## Speed

Measured on an RTX 3070 Laptop (8 GB), models already loaded:

| Case | Speed |
|---|---|
| 18-page test chapter, ordinary dialogue | about **3 s/page** |
| A whole 200-page volume with heavy furigana (18 pairs/page) | **6.3 s/page** on average (median 5.1, worst page 30.5), **20.8 min** in total, 0 errors |
| Pages with ≤ 6 / ≥ 15 text blocks | 2.7 s / 10.2 s |
| **No graphics card** (CPU only, 8 pages) | about **34 s/page** on average |

The main cost is **reading furigana**: on text-heavy pages, the furigana matching step alone takes up to 25 s because it reads hundreds of tiny strips (see [experiments](#experiments-and-why-things-are-the-way-they-are)). With furigana turned off it is much faster (an estimated 4 s/page without a graphics card; that figure is inferred from an earlier measurement, not measured on its own).

For comparison, ObyG v0.4.0 on the same chapter (`gemini-3.5-flash-lite`, thinking level high): about 400 s for 18 pages on one thread (many 503 errors), about 194 s on 4 threads with 32 429/503 errors. MoFu takes about 55 s with no errors, but needs a capable machine.

## Accuracy

- **Text boxes and main Japanese text** (including handwriting) are good across many different series; speech balloons are almost never missed.
- **Furigana:** on the 18-page test chapter, **129/134** printed readings are correct (3 wrongly attached). On 16 other pages with hard furigana (readings that differ from the characters, wordplay): 312/327 correct, 6 wrongly attached.

  **Honest caveat:** both sets were used to *tune the code*, so they are not figures for a brand-new series. A blind test on 8 unseen series (71 furigana, scored by an independent grader) gave 65/71 (92%) at that point; the code was tuned further afterwards, so those pages are no longer "unseen" either. For new series, expect roughly 9 in 10.
- MoFu only reads furigana that is **actually printed**. It never guesses a reading for text that has none.

## Known limitations

- **Very large, stylised or decorative titles and shattered-glass lettering** (covers, chapter title pages): often missed, broken into fragments or misread, and usually without furigana. The detectors *do* see big text, but score it with low confidence so it gets dropped.
- **Large SFX** are sometimes split letter by letter; a few small SFX are mistaken for drawing (hearts, eyes, page numbers).
- **Text tilted more than about 30 degrees** or rotated: the reader gets it wrong (see [rotation experiment](#rotated-and-tilted-text)).
- **Small scans** (under roughly 900 px wide): furigana reads poorly; from 1400 px up it is clearly better.
- Dense faint text on screens/forums and many overlapping comments can merge or come out in the wrong order.
- Japanese only. English/Vietnamese text is not optimised (it came out as garbage in some tests).
- Not tested on other machines, not tested on weak machines, not code-signed.

## Technology

| Part | What |
|---|---|
| UI | Plain HTML/CSS/JS inside a [pywebview](https://pywebview.flowrl.com/) window (it uses the Microsoft WebView2 that Windows already ships) |
| Core | Python 3.11; `numpy`, `Pillow`, `OpenCV` (headless) for image work |
| Model runtime | `onnxruntime` (DirectML to run on a graphics card, CPU when memory is short) and `tokenizers` |
| Text detection | YOLO manga-text-detector (exported to ONNX) + `ogkalu/comic-text-and-bubble-detector` (RT-DETR) |
| Text reading | `hayai-ocr` v2.7, ONNX int8 export (runs on CPU) |
| Furigana | PaddleOCR-VL 1.8 fine-tuned for manga (`sorryhyun`), GGUF Q4_K_M quantisation, served by llama.cpp's `llama-server` on Vulkan |
| Kanji reading table | KANJIDIC2 (condensed into `readings.js`, 126 KB) |
| Packaging | PyInstaller (folder build), Inno Setup (installer) |

Models needed in total: about **1.47 GB**: detector 36 MB, ogkalu 168 MB, hayai int8 267 MB, furigana model 286 MB + projector 570 MB, llama.cpp about 100 MB.

## How it works

```
page image
  │
  ├─ [1] DETECT    YOLO (dialogue + SFX) ∪ ogkalu (text outside balloons) ──► candidate boxes
  │        shrink boxes to the ink · split dot-only blocks · merge overlapping SFX · drop weak drawing
  │
  ├─ [2] LAYOUT    reading order (XY-cut along the gutters between panels)
  │
  ├─ [3] READ      hayai-ocr reads each block ─► loop/garbage guard ─► (SFX: ask the furigana model too)
  │
  └─ [4] FURIGANA  the furigana model lists a block's readings (OCR2:)
           global alignment of the readings onto the base text (dynamic programming + dictionary + where tiny print stands)
```

**Detection.** Two detectors run and their boxes are united: YOLO for dialogue and SFX, ogkalu to add text outside balloons (titles, author names, signs). Then:
- *Shrink to the ink* and grow back by contact area, without cutting off overhanging characters or furigana.
- Split blocks made only of several dot columns (……) into columns; merge overlapping SFX boxes; drop weak YOLO boxes that cover several separate ogkalu boxes; drop low-confidence SFX that read as a single letter (usually drawing).
- A large SFX box that contains a line of dialogue is kept; the dialogue is blanked out before the SFX is read.

**Furigana** took the most work:
1. The furigana model reads the whole block and lists its small readings, but **does not say which characters they belong to**.
2. One **global dynamic-programming alignment** places each reading on the "atoms" of the base text (each kanji, each Latin word, and spans where furigana sits over kana). It scores by the KANJIDIC2 dictionary (can this kanji be read that way), by where tiny print stands on the page, and by katakana glosses such as `発掘《マイニング》`.
3. Only when a reading still has no place does it look for the small strips next to the column and **read each strip with hayai** to find the position. A reading with no evidence (unknown to the dictionary *and* no small print on the page there) is dropped, since it is usually the model making things up.
4. In the UI furigana is shown per kanji where KANJIDIC2 allows splitting; this only changes the display, the saved text stays per word.

**Memory and hardware.** The app picks a graphics card or the CPU for the detectors from the free virtual memory, and probes it before relying on it. The hayai reader always runs on the CPU (half the threads, so the machine is not pinned at its limit). The furigana model is a separate process attached to a Windows Job Object, so it dies with the app even if the app is killed. The bottom right corner of the window says whether each part runs on the GPU or the CPU (hover for the card and the reason); detection left on the CPU for lack of memory moves to the card at a later read once there is room.

**Garbage guard.** The decoder sometimes loops forever (`アアアアア…`, `ミミミミ…`) or emits long meaningless Latin strings. Those blocks are detected, re-read at another scale, and dropped if still broken.

## Experiments and why things are the way they are

Most of the time on this project went into trying and measuring. The record below keeps what worked and what was rejected, so nobody repeats it. (The test pages are copyrighted manga and are not in the repository, apart from a few frames in the demo video.)

### Detection

Measured on 18 pages with 122 hand-drawn reference boxes:

| Setup | Correct boxes | Extra boxes |
|---|---|---|
| YOLO at 1536, shrink to ink | 108-112 | 2-4 |
| ogkalu at 640 + shrink | 106 | 9 |
| YOLO + ogkalu (**current**) | 112-115 | 2-7 |
| comic-text-detector | 71 | - |

- **Shrinking boxes to the ink was the largest single improvement.** A rule "big stroke = drawing" once broke 5 pages, so every box rule is now re-run over the whole page set and checked by eye.
- **ogkalu int8** (11 MB) is 0.5 s/page faster but loses 3/126 boxes (2 real small texts) compared with the full model: the full model stays, because boxes come first.
- **AnimeText** (YOLO + AnimeText-m at 640) finds a library sign that YOLO misses and is lighter, but loses an author name and one SFX and adds page-number boxes: **not adopted yet**.
- **comic-text-detector's mask** sees some large faint lettering, but using it to rescue more text produced 36 candidates that were mostly hands/hair/ears and cost 1.3 GB more memory: dropped.
- Different image scales (640/960) and tiling into 4 crops did not improve dialogue boxes.

### Reading

| Reader | Result |
|---|---|
| **hayai-ocr int8** (current) | very good text; 108/134 furigana when reading strips |
| hayai fp16 | 111/134 but 3x slower and far more RAM: not worth it |
| manga-ocr 2025 (ONNX) | 96/134: rejected |
| PaddleOCR-VL manga, strip by strip | 113/134, 4x slower |

PaddleOCR-VL reads **large lettering** in a hand-drawn region very well (9/9 phrases on a colour cover where hayai fails) and matches hayai on 95% of normal dialogue, but it needs automatic region selection for big text and the CPU path still needs hayai, so it has not replaced it.

**A second opinion for SFX:** the furigana model (a VLM) also reads SFX; if the reader returns empty / one character / all Latin, or misses its last 1-2 characters, the VLM's answer is used. On 137 SFX over 97 pages 14 blocks changed, 7 clearly fixed (`ッ→ハハハ`, `ビク→ビクッ`, `RAPH→緊急`), 0 broken; it costs 1.5-6% more time.

### Furigana (measured on 134 readings of the test chapter)

| Version | Correct | Wrong |
|---|---|---|
| Read strips with hayai, attach by position | 82 | 19 |
| + attach per column | 108 | 11 |
| + furigana model lists the whole block (`OCR2:`) + matching | 120 | 7 |
| + multi-piece matching, split by span length | 123-129 | 5 |
| + global dynamic-programming alignment + dictionary (**current**) | **129** | **3** |

Blind test on 8 unseen series (71 furigana): MoFu 65/71, MoFu **without** the furigana model 43/71, ObyG with Gemini 66/71. On the 16 hard pages: MoFu 312/327 (6 wrong), Gemini 290/327 (33 wrong).

Other furigana experiments:
- **Let the furigana model read the strips too** (GPU, 3x faster, almost no CPU): same number right (312/327) but 11 wrong instead of 6, so **hayai stays**.
- **Batch several strips in one read** and **cache repeated reads**: no faster, and batching changed the result in 20 blocks: dropped. One strip read costs a fixed ~0.26 s on CPU.
- **Skip strip reading altogether:** faster, but on 60 new pages 8 blocks got worse and only 2 got better. "Only read strips when a reading still has no place" keeps both (380/381 blocks identical to the full version).
- On 36 text-heavy pages strip reading runs on only 16% of blocks; of the 32 blocks where the output differs, about 22 gain **correct** furigana from it and about 5 gain junk.
- **A rule dropping readings much longer than the base text** catches 29 readings, most of them correct (`緋《かすり》`, `発掘《マイニング》`); real junk can't be told apart by length: not added.
- **Forcing text corrections by rule** (`ぺ→べ`) was rejected from the start: replaced by re-reading five ways and taking the majority; rules may only *drop junk*, never rewrite a reading.
- Another "furigana OCR" model (LFM2-VL): unusable.
- Furigana on **small scans** (700-850 px wide) is poor and enlarging 2-3x does not rescue it.

### Rotated and tilted text

A synthetic image set (open fonts; generator and scorer in [`benchmarks/rotation`](benchmarks/rotation)) shows hayai reading **100% up to 30 degrees, 27% at 45, 0% at 60/90/180/270**; perspective-warped words score 50%. The detectors still find the boxes at any angle but the app does not correct orientation.
- Using comic-text-detector's mask + straightening + re-reading read 想像力, リズム, 曲想 correctly, but after filtering only about 50% were right and it gained around 2-3 words over 11 pages: **not added**.
- Image pre-processing on a colour cover (grey, CLAHE, adaptive threshold...): none was clearly better; they complement each other but `新連載` and `第1話` were unreadable under all of them.

### Large lettering

Detectors do see big text, but score it low (`恋の物語` 0.35, `新連載` under 0.25), so it falls under the 0.45 threshold. Lowering the threshold for large boxes over 70 pages rescued only 10 boxes: half were index lines or copyright notes, some were fake drawn glyphs, and `新連載` still got no box. Asking the VLM to re-read big blocks was inconsistent (right on `原作…構成`, wrong on `爆` and `AAAA`). The root cause is the **boxes**, not the reader: doing better needs a dedicated detector for large lettering and a reference set to score it against.

### Speed

- Reading text and furigana **in parallel** (two threads): the test chapter went from 64 s to 54 s.
- Detectors on the **GPU**: 0.22 s/page (CPU 2.0; integrated AMD 0.52) with identical boxes.
- The reader defaults to CPU with a minimal memory profile (arena off): the app takes 1.1 GB instead of 2.3 GB with identical output.
- Earlier history: 6.6 s/page → 3.5 s/page by reading strips only when needed; parallel reading → 3.0 s/page.

## Existing models, their limits, and an invitation

**There is not a single model in this project that I trained.** I do not have the hardware, the labelled data or the budget to train models, so all the "intelligence" is public models from GitHub and Hugging Face made by other people. What MoFu adds is **glue**: geometry, rules, and the algorithms that stitch several models' outputs together.

Each model does one job, and code decides the rest:

| Job | Model | What MoFu's code adds |
|---|---|---|
| Find text boxes | YOLO manga-text-detector + ogkalu RT-DETR | unite the two box sets, shrink to the ink, split dot columns, merge overlapping SFX, drop drawing, choose graphics card or CPU |
| Read text | hayai-ocr | reading order from the panel layout, split/merge dialogue by column spacing, guard against loops and garbage |
| List furigana | PaddleOCR-VL fine-tuned for manga | **align** each reading onto the right base text (the model returns a bare string, not which characters it sits beside) |
| Second opinion on SFX | the same PaddleOCR-VL | a rule to choose between the two readings (it only overrides the reader when the reader is clearly wrong) |

Where the models are still **limited**, as seen while combining them:

- **Detectors** (YOLO, RT-DETR): good on dialogue and small SFX; **very large / stylised / title lettering** gets low confidence or comes out in fragments. They cannot tell kinds of text apart (dialogue, SFX, title, text in the artwork, margin notes, text not to be translated), which MoFu has to guess with rules.
- **Text reader** (hayai): excellent on upright text but **falls off a cliff past 30 degrees**: 27% at 45, near 0% from 60, and when it cannot read it **does not refuse**, it emits unrelated Latin letters. It sometimes loops forever.
- **Furigana model** (a 1.8 B-parameter VLM): reads a whole block well but **returns no positions**; read strip by strip it lacks context and is less accurate than the dedicated reader; it takes about 3 GB of memory and practically needs a GPU.
- **Furigana in general:** no public model both reads furigana *and* attaches it to the base text. I had to write the alignment myself.

**What I hope for:**

- If there are **better models** (a detector for large and stylised lettering, a reader that tolerates rotation and perspective, a model that reads furigana together with its position or base text, a classifier for kinds of manga text), please open an issue or PR: MoFu is built to swap models one at a time, each sitting behind a small function in `src/mofu/core/`.
- If you have the means to **train a more specialised model**, that is where I see the most value: (1) a detector/classifier for manga text including big and stylised lettering, (2) a reader robust to rotation and perspective, (3) a model that outputs *(base text, furigana)* pairs. I left a [synthetic rotation/perspective benchmark](benchmarks/rotation) (no manga pages, open fonts) and a [draft message to model authors](benchmarks/rotation/message_to_authors.md) so anyone can reproduce the numbers.
- If you are the author of one of these models and think MoFu uses it wrongly, please say so: I am happy to fix it.

**Help wanted: let's upgrade the models together.** I believe a model built for this one job and trained on enough good data will do better than the commercial AI APIs people use today, not only on cost and privacy but on accuracy for exactly this kind of page: vertical text, furigana, hand lettering, sound effects. That is a belief, not a measurement, and the experiments above are the evidence I have so far. If you can contribute **training data you have the right to share, labelling work, compute, or a better model**, or just try MoFu on your own chapters and report what it gets wrong, please open an issue or a pull request. Every bad box or wrong reading you report is a training example for whoever builds the next model.

## Run from source

**Python `>= 3.11`** and [uv](https://docs.astral.sh/uv/) are required.

```powershell
uv sync
uv run mofu
```

**Developer mode** (optional — **end users do not need this**; intended only for inspecting raw detector boxes, tuning detection thresholds, and running experiments):

- Shows `Ctrl+D` (*Inspect*: every candidate detector box with its confidence, plus `M` / confidence tags on manually marked boxes).
- Exposes detector parameter tuning inside **Settings**.

```powershell
$env:MOFU_DEV="1"; uv run mofu
```

To turn it back off in the same PowerShell session, clear the variable instead of setting `0`:

```powershell
Remove-Item Env:MOFU_DEV -ErrorAction SilentlyContinue; uv run mofu
```

Models are **not** in git. Put them under `models/`:

| File | Source |
|---|---|
| `detector/manga-text.onnx` | `lordtrilink/manga-text-detector-v0` (YOLO), exported to ONNX with `tools/export_detector.py` |
| `ogkalu/detector.onnx` (+ `config.json`, `preprocessor_config.json`) | `ogkalu/comic-text-and-bubble-detector` |
| `hayai-onnx/` (`hayai_*_int8.onnx`, `tokenizer.json`, ...) | `JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx` |
| `paddleocr-vl-manga/*-Q4_K_M.gguf` and `*-mmproj-Q8.gguf` | `rroke/PaddleOCR-VL-1.8-manga-ft-GGUF` (original: `sorryhyun/paddleocr-vl-1.8-manga-ft`) |
| `llama/` (`llama-server.exe` and its `.dll`s) | llama.cpp, Windows Vulkan build |

Package:

```powershell
uv run --with pyinstaller python -m PyInstaller MoFu.spec --noconfirm
uv run python installer/bundle_models.py
uv run python installer/make_zip.py 0.1.4
# update package without the models: ISCC /DUpdateOnly /DMyAppVersion=0.1.4 installer\MoFu.iss
# (upload MoFu-Update-<version>.exe and list its checksum in the release's SHA256SUMS.txt)
```

`bundle_models.py` copies exactly the models that are needed and replaces the old C++ runtime that ships with Python 3.11 with the newer one from Windows (the old one makes `onnxruntime` crash). The installer uses [Inno Setup](https://jrsoftware.org/isinfo.php): `ISCC /DMyAppVersion=0.1.4 installer\MoFu.iss`.

Tests: `uv run python -m unittest tests.test_mofu`.

## Project layout

```
src/mofu/            MoFu
  app.py               pywebview window + the Api the web page calls
  core/
    local_ocr.py       the pipeline: detect → layout → read → furigana
    boxes.py           which boxes are text, how they are cropped, reading order
    reading_checks.py  rejecting looped or made-up readings
    detector_io.py, hardware.py  detector input/output; memory and graphics card
    detectors.py       YOLO / ogkalu, box shrinking, dot-column splitting, SFX merging
    hayai_onnx.py      the text reader (ONNX)
    furi_model.py      the furigana model through llama-server
    ruby.py            global furigana alignment
    panels.py, markup.py, images.py, library.py
  web/                 index.html, style.css, *.js (app.js loads last), furigana.js, readings.js
installer/           spec, packaging scripts, installer
tools/               export_detector.py (YOLO .pt -> ONNX)
benchmarks/rotation/ synthetic rotated/perspective text benchmark
tests/
docs/                demo videos
```

## License and credits

The source code is under the license in `LICENSE`. **The models have their own licenses:**

- The YOLO detector (`lordtrilink`): **CC BY-NC-SA 4.0**, non-commercial use only, so MoFu is non-commercial as a whole.
- `hayai-ocr`, `ogkalu/comic-text-and-bubble-detector` and the PaddleOCR-VL manga fine-tune by `sorryhyun`: Apache-2.0. llama.cpp: MIT.
- The kanji reading table comes from KANJIDIC2 (CC BY-SA 4.0).

Thanks to the authors of those models and of ObyG: MoFu only combines them and adds the furigana alignment, the layout logic and the interface.

The demo video contains frames from a commercially published manga, shown only to demonstrate the software; the rights belong to their owners.
