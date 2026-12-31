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
- **Version `0.2.5` extended benchmark (`253` pages = `227` furigana + `26` panel order):** `0` errors, `4.78` s/page average (median `3.86`, `p90 = 8.11`).
  - **Furigana (`227` pages = `160` old + `67` new hard pages):** **`2127/2208` (`96.33%` sure labels)** — `160` old (`1922/1987`) and `67` new hard/edge-case pages (`205/221 = 92.76%`). Using the same full `2018`-label denominator on the `160` old pages as `v0.2.0`/`v0.2.4` (`1959/2018`, `38` unmatched): the full `253`-page run scored `1956/2018` (`41` unmatched); after tightening vertical box expansion to reject solid black frame borders, the affected page recovered to `25/26` (`+2` matched, `-2` unmatched), bringing the result to **`1958/2018` (`97.03%`, `39` unmatched)** — on par with `v0.2.4` within VLM variance.
  - **Panel reading order (`26` pages / `21` pages with 2+ lines, `11` series):** **`17/21` exact pages**, **`99.29%` (`704/709` pairs)** — `16` brown-bordered watercolour pages (`10/11` exact, `316/317 = 99.68%`) and `10` diverse B&W pages (`7/10` exact, `388/392 = 98.98%`).
- **Version `0.2.7` extended regression (`253` pages = `227` furigana + `26` panel order):** `0` errors, `0` `HTTP 500` errors, **`4.28`** s/page average (median `3.64`, `p90 = 7.27`, max `22.91`).
  - **Furigana (`227` pages):** **`2136/2208` (`96.74%` sure labels, `+9` vs `0.2.5`, `60` unmatched)** — `160` old (`1926/1987 = 96.93%`; full `2018` denominator **`1958/2018 = 97.03%`**, `39` unmatched) and `67` new hard pages (**`210/221 = 95.02%`**, `+5` vs `0.2.5`).
  - **Panel reading order (`26` pages / `21` orderable):** unchanged **`17/21` exact pages**, **`99.29%` (`704/709` pairs)**.
- **Version `0.2.7` held-out blind acceptance benchmark (`gold_v2`, `86` pages = `78` story pages + `8` cover/ad/other):** `0` errors, **`4.14`** s/page average (median `3.51`, `p90 = 7.06`, max `14.52`).
  - **How it was graded:** pages were sampled and deduplicated via dhash against `TEST`/`temp` (excluding duplicates, non-Japanese translations, and declined pages). **2 independent Claude Sonnet subagents** graded blindly (pre-calibrated on 20 keyed pages: `222/222` furigana each, `256/256` and `271/272` order pairs; pre-merge agreement `2233/2239` order pairs, `93` matched / `8` one-sided SFX, `64` matched / `7` one-sided free-text), and **1 Claude Sonnet referee subagent** resolved 26 disputed pages. The author did not know which pages were sampled, ruled on only 1 borderline `either` case, and **made zero code changes for any page in this set**.

  | Group | Pages | Reading order (lines / pairs / exact pages) | Free-text (found / text matched) | SFX location (+ detected as dialogue) | SFX text (`text_agreed`) |
  |---|---:|---|---|---|---|
  | **All comic** | 78 | `525/535` (`98.13%`) · `2047/2090` (**`97.94%`**) · `57/70` | `57/61` (**`93.44%`**) · `45/52` (`86.54%`) | `74/87` (**`85.06%`**) `(+9)` | `43/56` (`76.79%`) |
  | **New series (`new_series`)** | 29 | `195/198` (`98.48%`) · `731/757` (**`96.57%`**) · `19/26` | `21/23` (**`91.30%`**) · `16/18` (`88.89%`) | `30/36` (**`83.33%`**) `(+5)` | `20/24` (`83.33%`) |
  | **Same series, unseen pages** | 49 | `330/337` (`97.92%`) · `1316/1333` (**`98.72%`**) · `38/44` | `36/38` (**`94.74%`**) · `29/34` (`85.29%`) | `44/51` (**`86.27%`**) `(+4)` | `23/32` (`71.88%`) |

- **Version `0.2.8` regression (`253 + 86` pages, `0` errors):**
  - Extended `253` pages unchanged: **`2136/2208` (`96.74%`)** furigana and **`704/709` (`99.29%`, `17/21`)** panel order.
  - Held-out `gold_v2` (`78` comic pages): unchanged **`2047/2090` (`97.94%`, `57/70`)** reading order, **`57/61` (`93.44%`)** free-text, **`74/87` (`85.06%`)** SFX location; SFX text (`text_agreed`) improved from `43/56` to **`44/56` (`78.57%`, `+1`)**.

- **Version `0.2.10` (`100` pages of the `gold_v4` set, `0` errors):** this is the open half of the set, pages that were looked at while fixing errors, so results on unseen pages may be lower.

  | Kind of text | `0.2.8` | `0.2.10` |
  |---|---:|---:|
  | Dialogue | `673/717` | `697/717` |
  | Narration | `97/106` | `102/106` |
  | Text outside balloons | `107/137` | `122/137` |
  | Signs | `23/75` | `39/75` |
  | SFX | `274/315` | `293/315` |
  | Furigana | `777/827` | `814/828` |
  | Pages in the right order | `89/100` | `100/100` |

  - Extended set of `253` pages (`252` measured): furigana **`2217/2237`**, panel order right on `21/21` pages (`20/21` in `0.2.9`; both sets were read again, and besides the order of that page only one dash differs).
  - Speed: `6.6` s/page on the `100` pages, `5.7` s/page on the `252` (RTX 3070 Laptop).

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

## Heavy `0.3.0` trial (not released)

> This is a trial build and **cannot be downloaded**. The figures below are not those of the released MoFu. They are kept here because this is the most accurate build measured so far, and because it shows what makes the app slow.

It adds two light models: **Moji v5** (text detection, 41 MB) and **PP-OCRv6 manga** (line reading, 21 MB). It also adds many steps that check doubtful spots again.

### Results on the `gold_v4` set (200 pages, 60 series)

The set is split by series. The **open half** (100 pages) was used to find and fix errors, so its scores look better than real use. The **sealed half** (100 pages) was not used to change the app, so it is closer to unseen pages.

| Text type | Open half: `0.2.8` | Open half: trial | Sealed half: `0.2.8` | Sealed half: trial |
|---|---:|---:|---:|---:|
| Dialogue | `673/717` | `711/717` | `611/652` | `628/652` |
| Narration | `97/106` | `106/106` | `71/72` | `71/72` |
| Text outside balloons | `107/137` | `129/137` | `114/155` | `124/155` |
| Signs | `23/75` | `41/75` | not reviewed | not reviewed |
| SFX | `274/315` | `306/315` | not reviewed | not reviewed |
| Furigana | `777/827` | `826/829` | `488/524` | `497/524` |
| Pages in the right reading order | `89/100` | `100/100` | `91/100` | `95/100` |

- **Answers drafted by AI, then checked by a human:** two Claude Sonnet passes transcribed the pages independently without seeing MoFu's results; a third settled their differences. The app's author then looked at the page images wherever the app and the answers disagreed, and at ambiguous spots. Places where the app and the answers agreed were not checked one by one, so errors shared by both may remain hidden.
- **Some sealed-half answers were corrected after the first scoring**, while reviewing those disagreements; the app was not changed to match. In the first scoring, `0.2.8` → trial: dialogue `599/644` → `613/644`, narration `68/71` → `68/71`, text outside balloons `109/155` → `119/155`, furigana `488/525` → `496/525`, order `80/100` → `84/100`.
- The sealed-half answers for signs and SFX have not been reviewed by a human, so no figures are given.

### Why it is slow

Over all 200 pages, the trial takes about **13.4 s/page** on average, against about **4.0** for `0.2.8`.

**The main cause is the number of checking steps, not the number or size of the models:**

| On the 100 open pages | s/page |
|---|---:|
| First `0.2.9` build: old models, few checks | 4.0 |
| Trial code, **still only the old models**, all checks | 9.8 |
| Full trial with the new models | about 11–13 |

- With the same old models, adding only the checks took it from 4.0 to 9.8 s. The two new models add only about 1–3 s.
- Each doubtful spot is read again several times: cropped tighter, split by column, turned upright, unslanted, then compared across models. One hayai read on the CPU takes only about 0.15–0.2 s, but together they took 8.3 of 13.1 s when timed step by step.
- Part of it was a setup mistake: the memory-saving mode was switched on by error on the test machine, costing about 1.4 s/page with no gain in accuracy. `0.2.9` fixed that, lets hayai read ahead the pieces that will certainly be needed, and drops a few slow steps.
- **Most useful way to cut time:** let the very light line reader (a few thousandths of a second) look first, and have the heavier model check only when it sees something different.
- **Confidence alone cannot decide what to skip:** slanted `コミコミ` is read as `フミコミ` with confidence 0.89. Two models that agree are sometimes both wrong.

### Checks that help

- **Slanted text** (`早乙女`, `コミコミ`, `その上に`): split into lines, turn upright, unslant and read again. Changed only when two models agree on the new text.
- **One handwritten column leaning differently from its neighbours** (`も――っ`): read alone, hayai's confidence is 0.99; within the whole balloon it is only 0.10.
- **Repeated letters** (`グマ゙アアア`): hayai often counts too many, so the count is taken from the other two models when they agree.
- **Kanji hayai does not know** (`宥`): ask PaddleOCR-VL at 5 margins, and change only when all 5 agree and match the furigana printed beside it.
- **Jagged SFX** (`ギュ`): blur the image slightly before reading. Used only when no reading is confident, because blurring often breaks other SFX.
- **A stray `゙`:** hayai often adds this mark. The app looks 6 times and keeps it only if it is seen at least twice.

### Cases tried and still not read

| Case | Why it is hard |
|---|---|
| `婕妤` (very rare kanji) | single characters are sometimes recognised, the whole word rarely (PaddleOCR-VL 3 of 36 tries); the app cannot tell which try is right |
| `目立《めだ》` | a background stroke falls exactly between two furigana letters about 8 px tall; the app leaves it blank rather than writing a wrong reading |
| Handwritten `ちゃわんに` | a small `ん` sits inside `に` and touches it, so the models see one letter |
| `梅ひじきおにぎり` | outlined, stylised letters; 0/18 for all three models even with a full frame |
| `ピキィィン‥` | one SFX with each letter in a different place, across two panels |
| `えー♥` | the heart is only about 5 px |
| `やっば` | hayai and PaddleOCR-VL both read `やっぱ`; PP-OCRv6 is right on 2 of 6 crops |
| Shouts scattered over the art | speed lines cut through the letters |

The crossed-out `漁師` is read at times, but not reliably. The tiny, faint `うそー！` is not found by a full-page scan; a hand-drawn frame reads it at 5 of 15 frame sizes.

### From the trial to `0.2.13`

`0.2.9` shares its code with the trial but runs only the old models and drops a few slow steps. Later versions fix more problems that the trial **does not have fixes for**: the order of two side-by-side columns of balloons (`0.2.10`), long passages cut in two and the certificate error when downloading models (`0.2.11`), clear notice while models load (`0.2.12`), and slanted lettering in hand-drawn frames (`0.2.13`).

So the figures above are not the scores of the future `0.3.0`. That version will start from the latest `0.2.x`, call the new models only on doubtful lines, and be measured again from scratch on more pages.

## Known limitations

### 1. Automatic full-page limits — missed, misread, or clipped

> **✓ Recoverable manually:** Full-page detection misses or misreads the cases below, but **drawing a manual selection (rotated or warped with 4 corner points to hug the text plane)** recovers them cleanly. Examples below are real frames captured directly in MoFu.

| On the page | Case | Workaround |
|---|---|---|
| ![3D slanted sign](media/mau/loai1_3d.png) | Text on a 3D slanted surface (`#3 → 真理峰探偵学園`) | Full-page scan still detects a 2D box but misreads or drops characters (diagonal background cuts in); draw manually and drag the 4 corner points to warp flat |
| ![separated dark headline box](media/mau/loai1_hop_tach.png) | Detached dark headline box (`熱愛`, boxed in pink) | Full-page scan misses the separated box; manual selection reads it |
| ![tilted table](media/mau/loai1_bang_nghieng.png) | Tilted table (`1位`–`6位`, and 90°/upside-down text) | Automatic detection or 4-corner manual selection splits the rows (from `v0.2.2`; left-edge labels like `41-60` may still leak into a row); rotated text is auto-rotated when boxed manually (from `v0.2.4`) |
| ![brush text_free lettering](media/mau/loai1_textfree.png) | Large brush `text_free` lettering over speed lines (`#19 → 大渋滞`) | Draw a rotated manual box hugging the lettering |
| ![handwriting on skin](media/mau/loai1_viet_tay.png) | Handwriting drawn directly on skin or objects (`#7 → 広井翔也`) | Draw a rotated manual box around the handwritten note |
| ![white text on halftone dots](media/mau/loai1_cham_bi.png) | White decorative text over halftone dots (`#7`, `#8 → どき`) | Select each shape separately so the dot-blur pass can read it |
| ![wide SFX split by character](media/mau/loai1_cat_ngang.png) | Wide SFX/text split across artwork (`S7 → デデン`) | Full-page detection misses or fragments it; drawing a rotated box across the whole SFX recovers `デデン` |
| ![occluded slanted lettering](media/mau/loai1_bi_che.png) | Slanted lettering partly occluded by art (`#9 → 蒼星ミラ`) | Full-page scan clips the final letter (`蒼星ミ`); drawing a rotated manual box along the lettering reads `蒼星ミラ` |

- **Text tilted more than about 30 degrees or on a 3D slanted surface:** automatic detection still finds a 2D rectangle but often misreads or clips characters (see the [rotation experiment](#rotated-and-tilted-text)); manually rotating a selection or dragging its 4 corners onto a 3D plane straightens and reads it cleanly.
- **Tilted tables and 90°/upside-down text:** tables without furigana need 4-corner selection around the table plane; **tables with furigana currently use the older path without row splitting**.
- **Detached dark headline boxes:** e.g. `熱愛` set far from the rest of a newspaper headline is often missed automatically; manual selection recovers it.
- **Large stylised `text_free` lettering outside speech balloons** on speed lines or patterned grounds (for example `大渋滞`): full-page detection often drops it with very low confidence; manual region selection reads it.
- **Casual handwriting drawn directly on skin or objects** (for example ink notes written on a palm): full-page detection usually misses it; manual region selection reads it.
- **White decorative text over halftone dot shapes** (for example white `どき` inside dotted hearts): full-page detection usually skips it; manual region selection with the dotted-ground blur pass recovers it (**condition:** box each shape separately rather than grouping several shapes into one large rectangle).

### 2. Hard limits (still unrecoverable even after tightly rotated / split manual selection)

| On the page | Case | Why it is a hard limit |
|---|---|---|
| ![hollow thin-outlined kanji](media/mau/loai2_chu_rong.png) | Rare hollow thin-outlined kanji `餞` on pale sky (`#20 → 食`) | Even with a tightly rotated frame, both single-character OCR and the VLM only return its radical (`食`) instead of `餞` (`の` and `文` still read cleanly when boxed separately) |
| ![offset thought order](media/mau/loai2_thu_tu_cheo.png) | Offset thought/narration boxes inside one panel (`11`/`12`/`13`) | Ordered strictly by physical coordinates, so two diagonal boxes can swap flow (`11 → 12 → 13` instead of `11 → 13 → 12`) |

- **Very large titles, stylised lettering, shattered-glass lettering** (covers, chapter titles): often missed, broken into pieces or misread, sometimes with readings that are not in the book. The detector *does see* big lettering but scores it low, so it is dropped.
- **Rare hollow thin-outlined kanji on pale backgrounds** (specifically `餞` inside `餞の文`): both single-character OCR and the VLM fail on `餞` (`の` and `文` read cleanly on their own); edit by hand.
- **Characters occluded by decorative strokes** (e.g. `ラ` in `蒼星ミラ` covered by a white star point): full-page OCR may clip the covered letter, though a tightly rotated manual box can still recover it (see section 1).
- **Large lettering or SFX split across artwork, faces, or bodies** (e.g. `デデ … ン`): full-page detectors often miss or split it; a rotated manual box spanning the SFX can recover it (see section 1), otherwise box each character separately or type by hand.
- **Small images** (about 700 px wide): furigana reads poorly or is missed; use a sharper copy if there is one.
- **Oversized title blocks (`>= 500 px`) with small furigana on busy backgrounds** (e.g. `こい`/`よ` on `恋と呼ぶにはささやかですが`): **not a hard model limit** — at `1×` (`683×593 px`), the VLM sits on a pixel-sensitive boundary and often returns empty (shifting the right edge by `5 px` flips the output). Downscaling the exact same box to `~0.4×` (`273×237 px`) lets the model read `こい`/`よ` directly; a single downscale fallback is parked to be tested across the full `227`-page benchmark in a future release.
- **Tiny handwritten labels with arrows outside balloons** (for example `スウェットC`): full-page detectors score them too low; draw a separate manual box to read them.
- **Boxes adjacent to chibi hands or emphasis lines** (e.g. `すぐ戻る!`): the text reads right, though the box may loosely include nearby art to avoid clipping `!!` or furigana elsewhere.
- **Reading order inside large dividerless panels** or **thought/narration boxes offset from nearby bubbles**: boxes are ordered strictly by coordinates, so two diagonally placed lines can occasionally swap (kept natural rather than forcing rules that hurt narrow vertical bubbles).
- **Large SFX** are sometimes split letter by letter; a few small SFX are confused with drawing (hearts, eyes, page numbers).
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
