# MoFu: measurements and experiments

[Back to the README](../README.md)

## Speed

Measured on 14 December 2026 with version `0.1.5` on 12 digital series (images 726–1445 px wide). Machine: RTX 3070 Laptop (8 GB) and a 16-thread CPU (the app uses half), models already loaded. Short works were measured whole; for volumes over 150 pages, 30 random pages.

**36 pages (3 random pages of each series), all four modes on the same pages, seconds per page:**

| | With the graphics card | CPU only |
|---|---|---|
| **Furigana off** | **2.1** | **3.0** |
| **Furigana on** | **2.8** | **21** (median 16.5; slowest 67) |

**All 353 pages on the card:** 2.2 seconds on average with furigana off, 2.9 with it on (median 2.4; slowest 12.3), no page failed. Series differ from 1.6 to 5 seconds, depending on how much text and furigana they have.

A 200-page volume heavy in furigana, measured earlier (older version, on the card): 6.3 seconds a page on average, 30.5 for the heaviest page.

Most of the time goes into **reading furigana**: that model is fairly heavy and without a card it runs on the CPU. On crowded pages the app also reads many strips of small print to learn which character a reading stands beside (see [experiments](#experiments-and-why-things-are-the-way-they-are)).

## Accuracy

- **Text boxes and the main Japanese text** (handwriting included) are quite good across many series; speech balloons are rarely missed. These were not re-measured this time.
- **Furigana**, blind test on 14 December 2026: 100 random pages from 9 series the app had never been tried on (images 835–1445 px wide), 1387 printed readings:

| Result | Readings |
|---|---|
| Correct | 1317 (**about 95%**) |
| Missed | 47 |
| Wrong | 23 |

  The app also added 1 reading that was not printed. Errors cluster on a few pages: more than half of the missed and wrong ones are on 5 pages, mostly opening and chapter-introduction pages.

  Small images are a weak spot: in an earlier round a series 726 px wide scored only about 82%, sharper ones about 98%.

  **How it was scored:** a subagent running the Claude Opus model copied every furigana from the images without seeing the app's results; differences were reviewed by a second Opus subagent that did not know which side was the app's; what was still unclear I decided myself. Only small print above or beside its base text counts as furigana. What both the grader and the app skip does not show up, so the true figure may be a little lower.

- Only furigana **actually printed** is read. The app does not guess readings for text that has none.
- **Version `0.2.0` graded regression (160 pages = `100 CHECK + 60 TEST`, `2018` printed readings):** matched furigana rose from `1936/2018` (`v0.1.11`, `35` unmatched) to **`1959/2018`** (`38` unmatched, **`+23`** matched: `CHECK 1333/1380`, `TEST 626/638`).

### Examples

From an earlier round (12 other series), cut exactly to the box the app drew, at original size (pages 726–1125 px wide).

| On the page | Kind | What the app read |
|---|---|---|
| ![correct](media/mau/dung.png) | Correct | all 8 readings right |
| ![missed 1](media/mau/sot_1.png) | Missed | no `こと` on 事 |
| ![missed 2](media/mau/sot_2.png) | Missed | no reading seen at all; small page image (726 px wide) |
| ![wrong 1](media/mau/sai_1.png) | Wrong | printed `どお`, read `とお` (lost the ゛) |
| ![wrong 2](media/mau/sai_2.png) | Wrong | `かくぶ` read correctly, but the main text 各部 was read as 名部 |
| ![added](media/mau/thua.png) | Added | the title has no furigana. 生 is partly covered, the app read it as 後 and added two readings `にも` that are not there |

## Known limitations

- **Very large titles, stylised lettering, shattered-glass lettering** (covers, chapter titles): often missed, broken into pieces or misread, sometimes with readings that are not in the book. The detector *does see* big lettering but scores it low, so it is dropped.
- **Large lettering split across artwork or a character's face** (for example two white characters spaced far apart over a face): both text detectors largely miss it and the reader cannot reliably read it as one box; mark each character separately or type it by hand.
- **Large SFX** are sometimes split letter by letter; a few small SFX are confused with drawing (hearts, eyes, page numbers).
- **Text tilted more than about 30 degrees** or on a 3D slanted surface: automatic OCR is weak (see the [rotation experiment](#rotated-and-tilted-text)), though manually drawing a selection and rotating it or dragging its 4 corner points to match a 3D plane recovers tilted and perspective text.
- **Small images** (about 700 px wide): furigana reads poorly; use a sharper copy if there is one.
- Thought/narration boxes placed beside or below speech bubbles inside a wide panel can be ordered strictly by box centres and occasionally interleave with adjacent speech bubbles (kept natural rather than forcing heuristic grouping).
- Dense faint text on screens or forums and many overlapping comments may be merged or out of order.
- Japanese only. English and Vietnamese are not optimised (garbage in some tests).
- Not code-signed.

## Experiments and why things are the way they are

Most of the time in this project went into trying and measuring. Both what worked and what was dropped is written down, so it need not be tried again. (The test pages are copyrighted manga and are not in the repository; only a few frames appear in the demo video.)

### Text detection

On 18 pages with 122 hand-made reference boxes:

| Setup | Correct boxes | Extra boxes |
|---|---|---|
| YOLO at 1536, boxes shrunk to the ink | 108–112 | 2–4 |
| ogkalu at 640 + shrinking | 106 | 9 |
| YOLO + ogkalu (**in use**) | 112–115 | 2–7 |
| comic-text-detector | 71 | - |

- **Shrinking boxes to the ink was the biggest gain.** A "big strokes = junk" rule once broke 5 pages; since then every box rule is rerun on the whole set and looked at.
- **ogkalu int8** (11 MB) was 0.5 s a page faster but lost 3 of 126 boxes (2 real small texts): the full model stays, because boxes come first.
- **AnimeText** (YOLO + AnimeText-m at 640) caught a library sign YOLO missed and was lighter, but lost the author's name and an SFX and added a page-number box: **set aside**.
- **The comic-text-detector mask** saw some large faint-edged lettering, but as a rescue pass its 36 candidates were mostly hands, hair and ears, for 1.3 GB more memory: dropped.
- Other image sizes (640/960) and cutting the page in four: no better dialogue boxes.

### Reading text

| Reader | Result |
|---|---|
| **hayai-ocr int8** (in use) | very good text; 108/134 on the furigana key when reading strips |
| hayai fp16 | 111/134 but 3 times slower and much more RAM: not worth it |
| manga-ocr 2025 (ONNX) | 96/134: dropped |
| PaddleOCR-VL manga, strip by strip | 113/134, 4 times slower |

PaddleOCR-VL reads **large lettering** in hand-marked areas very well (9/9 groups on a colour cover where hayai failed) and matched hayai 95% on the dialogue of the test chapter, but it needs large lettering to be selected automatically and the CPU path still needs hayai, so it has not replaced it.

**A second opinion for SFX:** the furigana model also reads SFX; if the reader returns nothing, one character, all Latin, or is short of the last 1–2 characters, the model's answer is used. On 137 SFX over 97 pages, 14 blocks changed, 7 clearly fixed (`ッ→ハハハ`, `ビク→ビクッ`, `RAPH→緊急`), none broken, for 1.5–6% more time.

### Furigana (on the 134 readings of the test chapter)

| Version | Correct | Wrong |
|---|---|---|
| Strips read by hayai, placed by position | 82 | 19 |
| + placed by column | 108 | 11 |
| + furigana model lists the block (`OCR2:`) + merge | 120 | 7 |
| + merge several pieces, split by cluster length | 123–129 | 5 |
| + global matching (dynamic programming) + dictionary (**current**) | **129** | **3** |

Blind test on 8 unfamiliar works (71 readings): MoFu 65/71, MoFu **without** the furigana model 43/71. On 16 furigana-heavy pages: MoFu 312/327 (6 wrong).

Other furigana experiments:
- **Letting the furigana model read the strips too** (GPU, 3 times faster, almost no CPU): equally correct (312/327) but 11 wrong instead of 6, so **hayai stays**.
- **Several strips per pass** and **caching reads**: not faster, and batching changed 20 blocks: dropped. Each strip read costs about 0.26 s on the CPU.
- **Dropping the strip pass altogether**: faster, but on 60 new pages 8 blocks got worse and only 2 better. "Read strips only while a reading is still unplaced" keeps both (380/381 blocks identical to the full version).
- On 36 crowded pages the strip pass ran on 16% of blocks; of the 32 blocks where results differed, about 22 gained **correct** furigana and about 5 gained junk.
- **A rule dropping readings much longer than their base**: caught 29, mostly correct ones (`緋《かすり》`, `発掘《マイニング》`); length cannot separate the real junk: not added.
- **Rewriting text by rule** (`ぺ→べ`) was rejected from the start: instead the text is read 5 ways and the majority taken; rules may only *drop junk*, never rewrite a reading.
- Another "furigana OCR" model (LFM2-VL): unusable.
- Furigana on **small scans** (700–850 px wide) is poor, and enlarging 2–3 times does not help.

### Rotated and tilted text

A synthetic set (open fonts; generator and scorer in [`benchmarks/rotation`](../benchmarks/rotation)) shows hayai reading **100% correctly up to 30 degrees, 27% at 45 and 0% at 60/90/180/270**; with perspective, 50%. The detector still finds the boxes at any angle, but the app does not straighten them.
- comic-text-detector mask + straighten + reread: got 想像力, リズム, 曲想..., but after filtering only about 50% precision for 2–3 words over 11 pages: **not in the app**.
- Preprocessing colour images (grey, CLAHE, adaptive thresholds...) on a colour cover: none clearly better; they complement each other, but none could read `新連載` or `第1話`.

### Large lettering

The detector sees large lettering but scores it low (`恋の物語` 0.35, `新連載` under 0.25), below the 0.45 threshold. Lowering the threshold for large boxes on 70 pages rescued only 10, half of them list or copyright lines and a few drawn fake letters; `新連載` still had no box. Rereading large blocks with the VLM was uneven (right on `原作…構成`, wrong on `爆`, `AAAA`). The cause is the **box**, not the reader: better results need a detector for large lettering and a set of pages with an answer key.

### Speed

- Reading text and furigana **in parallel** (two threads): the test chapter went from 64 to 54 seconds.
- Detector on the **GPU**: 0.22 s a page (CPU: 2.0; integrated AMD: 0.52) with identical boxes.
- The reader runs on the CPU with minimal memory by default (arena off): the app uses 1.1 GB instead of 2.3, with identical text.
- Earlier: 6.6 s a page → 3.5 by reading strips only when needed; then 3.0 with parallel reading.
