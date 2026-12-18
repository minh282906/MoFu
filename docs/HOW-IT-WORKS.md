# MoFu: how it works and the models

[Back to the README](../README.md)

## Goals

In priority order:

1. **Correct text boxes:** one box per block of text, not around the whole balloon or decorations; dialogue split into groups becomes separate entries.
2. **Furigana in the right place:** only furigana that is **actually printed**, on the right characters.
3. **Fast and light enough** for a personal computer.

## How it works

```
page image
  │
  ├─ [1] DETECT     YOLO (dialogue + SFX) ∪ ogkalu (text outside balloons) ──► candidate boxes
  │        shrink to the ink · split all-dot blocks · merge SFX · filter weak strokes
  │
  ├─ [2] LAYOUT     reading order (XY-cut along the gaps between panels)
  │
  ├─ [3] READ       hayai-ocr reads each block ─► loop/junk guard ─► (SFX: also ask the furigana model)
  │
  └─ [4] FURIGANA   the furigana model lists the readings of a block (OCR2:)
           all readings matched to the text at once (dynamic programming + dictionary + small-print positions)
```

**Detection.** Two detectors are combined: YOLO for dialogue and SFX, ogkalu for text outside balloons (titles, author names, signs). Then:
- Boxes are *shrunk to the ink* and widened where ink touches them, without cutting off overhanging characters or furigana.
- Blocks made only of columns of dots (……) are split; overlapping SFX boxes merged; a weak YOLO box covering several separate ogkalu boxes is dropped; an SFX read as a single character with low confidence is dropped (usually drawing).
- A large SFX box around a line of dialogue is kept, with the dialogue masked before the SFX is read.

**Widening for furigana.** Detectors box the main text, so furigana on the outer edge is often partly or wholly outside (of 231 vertical blocks with furigana, 89 were, nearly 40%). The app measures the small print and widens the box around it:
- Vertical text looks to the **right**, horizontal text **above**. A long line (2.5 times wider than tall) counts as horizontal; a block wider than tall with nothing on its right also looks above (name plates, two-line titles).
- A box widens only as far as small print measured on the page, and never past halfway to its neighbour.
- A block with no kanji and no readings is left alone. With furigana off, vertical boxes are still widened this way.
- Reading does the same: if the furigana model sees nothing on a horizontal block, the app shows it the picture again with more room above.

**Furigana** took the most work:
1. The furigana model reads the block and lists the small readings, but **does not say which characters they belong to**.
2. A **global match by dynamic programming** places each reading on the "atoms" of the main text (each kanji, each Latin word, kana with furigana printed over it). Scores come from the KANJIDIC2 dictionary (does the reading fit the characters), the positions of the small print, and katakana glosses (such as `発掘《マイニング》`).
3. Only while a reading is still unplaced does the app look for strips of small print beside the columns and **read each with hayai** to locate it. A reading with no evidence (unknown to the dictionary **and** no small print there) is dropped, usually an invention.
4. On screen, furigana is split over single kanji where the KANJIDIC2 table allows; this changes only the display, the saved text stays per word.

**Memory and hardware.** The app picks graphics card or CPU for the detector by the free virtual memory, and probes before use. The hayai reader always runs on the CPU (half the threads, so the machine is not held at full load). The furigana model is a separate process attached to a Windows Job Object, so it closes with the app (even if killed). The bottom right of the window shows whether each part runs on GPU or CPU (hover for the card's name and the reason); if it is on the CPU for lack of memory, the app moves detection to the card at a later read once there is enough.

**Junk guard.** The decoder sometimes loops (`アアアアア…`, `ミミミミ…`) or emits long meaningless Latin: such blocks are detected, reread at another size, and dropped if still broken.

## Technology

| Part | What |
|---|---|
| Interface | plain HTML/CSS/JS in a [pywebview](https://pywebview.flowrl.com/) window (using Microsoft WebView2, part of Windows) |
| Core | Python 3.11; `numpy`, `Pillow`, `OpenCV` (headless) for images |
| Running models | `onnxruntime` (DirectML on the card, CPU when memory is short) and `tokenizers` |
| Text & panel detection | `JustANormalTinkerer/hayai-yolo26l-segmentation` (4-class ONNX at 1280 px) + `ogkalu/comic-text-and-bubble-detector` (RT-DETR) + `PaddlePaddle/PP-OCRv5_server_det` (line / color SFX supplement) |
| Reading text | `hayai-ocr` v2.7, ONNX int8 (CPU) |
| Furigana | PaddleOCR-VL 1.8 fine-tuned for manga (`sorryhyun`), GGUF Q4_K_M, run by llama.cpp's `llama-server` on Vulkan |
| Kanji readings | KANJIDIC2 (reduced to `readings.js`, 126 KB) |
| Packaging | PyInstaller (folder), Inno Setup (installer) |

The models the app needs total about **1.63 GB**: `hayai-yolo26l-seg` 113 MB, `PP-OCRv5` 88 MB, `ogkalu` 168 MB, `hayai` int8 267 MB, furigana model 286 MB + projector 570 MB, llama.cpp about 100 MB.

## Existing models, their limits, and an invitation

**No model in this project was trained by me.** I have neither the machines, the labelled data nor the budget, so all the "intelligence" is other people's public models from GitHub and Hugging Face, and MoFu's part is the **glue**: geometry, rules, and the algorithms that join the results of several models.

Each model does one job, and code decides the rest:

| Job | Model | What MoFu's code adds |
|---|---|---|
| Find text boxes & panels | `hayai-yolo26l-segmentation` + `ogkalu` RT-DETR + `PP-OCRv5_server_det` | combine detectors, shrink ogkalu boxes to ink, split ultra-tall columns and dot blocks, sort nested inset panels in manga order, rescue dark-ground text & color SFX, filter blush hatching, choose card or CPU |
| Read text | hayai-ocr | reading order by panels, split and merge dialogue by column gaps, stop loops and junk |
| List furigana | PaddleOCR-VL fine-tuned for manga | **match** each reading to its characters (the model returns a list, not where each stands) |
| Second opinion on SFX | the same PaddleOCR-VL | rules choosing between the two (changes only when the reader is clearly wrong) |

**Limits** of the models, as seen while joining them:

- **Detectors** (YOLO, RT-DETR): good on dialogue and small SFX; **very large, stylised or title lettering** is scored low or found in pieces. They do not tell kinds of text apart (dialogue, SFX, title, signs, margin notes, text not to translate), which MoFu has to guess by rules.
- **Text reader** (hayai): very good on upright text, but **stops at 30 degrees**: 27% at 45, nearly 0% from 60, and when it cannot read it does **not refuse** but returns meaningless Latin. Sometimes loops.
- **Furigana model** (a VLM of nearly 1 billion parameters): reads a whole block well but **gives no positions**; on single strips it lacks context and errs more than the dedicated reader; uses about 3 GB of memory and nearly needs a GPU to be usable.
- **Attaching furigana to text:** the model in use only lists readings, so I had to write the matching step. `sorryhyun`'s newer v1 (December 2026) writes each reading right after its kanji; I have not tried it.

**What I hope for:**

- If there is a **better** model (a detector for large and stylised lettering, a reader that stands rotation and perspective, a furigana reader that gives positions or base text, a classifier of manga text), open an issue or pull request: MoFu is built to swap one model at a time, each behind a small function in `src/mofu/core/`.
- If you can **train a more specialised model**, this is where I see the most to gain: (1) a detector and classifier for manga text including large and stylised lettering, (2) a reader for rotated and perspective text, (3) a model that outputs *(base text, furigana)* pairs. There is a [synthetic rotation and perspective benchmark](../benchmarks/rotation) (no manga pages, open fonts) and a [letter to model authors](../benchmarks/rotation/message_to_authors.md) so anyone can reproduce the numbers.
- If you wrote one of the models above and MoFu uses it wrongly, say so: I will gladly fix it.

**Help make the models better.** I believe a model made for exactly this job, given good training data, would beat the commercial AI APIs people use today, not only on cost and privacy but on accuracy on this kind of page: vertical text, furigana, handwriting, sound effects. That is a belief, not a measurement; [the experiments](MEASUREMENTS.md#experiments-and-why-things-are-the-way-they-are) are the evidence I have so far. If you can share **training data you have the right to share, labelling work, compute or a better model**, or just try MoFu on your chapters and report what it reads wrong, join [this discussion](https://github.com/minh282906/MoFu/discussions/3), or open an issue or pull request. Every wrong box or misread character you report is a training example for whoever makes the next model.
