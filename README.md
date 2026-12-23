# MoFu (<ruby>漫<rt>も</rt>振<rt>ふ</rt></ruby>)

**English** · [Tiếng Việt](README.vi.md)

Read the text and the **furigana** of Japanese manga on your own computer: no account, no API key, fully offline. Open a chapter folder, press read, and get every line of dialogue in reading order with its furigana in the right place (`漢字《かんじ》`), sound effects in their own section, then fix mistakes right in the list and export to `.txt`.

https://github.com/user-attachments/assets/125ffa19-2018-4f6e-b268-71ffe272a79d

> **Status:** experimental release `0.2.8`. Improves multi-line horizontal blocks and tables of contents (no more truncated or garbled paragraphs, with automatic line breaks after headings and before bullet items), captures bold names/headings above descriptions, splits separated vertical labels cleanly, and turns `Shift+Enter` inside dialogue rows into a soft line break (`96.74%` furigana on `227` pages; `gold_v2` `78` story pages hit **`97.94%` reading order, `93.44%` free-text, `85.06%` SFX location, `78.57%` SFX text**, `0` errors). Reuses the [`models-v1`](https://github.com/minh282906/MoFu/releases/tag/models-v1) packs. See [Known limitations](#known-limitations) and [Measurements](docs/MEASUREMENTS.md).
>
> **Help wanted:** a small local model that reads Japanese text together with its furigana. [Read why, and how to help](https://github.com/minh282906/MoFu/discussions/3).

## Install

| | Minimum | Recommended |
|---|---|---|
| OS | Windows 10 or 11, 64-bit | Windows 11 |
| Disk | 2 GB free | |
| Memory (RAM + free virtual memory) | about 2.5 GB for text only; **about 5.5 GB with furigana** | 8 GB free or more |
| Graphics card | optional | NVIDIA/AMD discrete, 4 GB VRAM or more |

The app works without a graphics card, but reading with furigana is slow (about 20 seconds a page, against 3 seconds with a card).

**Option 1, zip (no install):** extract [`MoFu-0.2.8-win64.zip`](https://github.com/minh282906/MoFu/releases/download/v0.2.8/MoFu-0.2.8-win64.zip) (about 120 MB) into a folder and run `MoFu.exe`.

**Option 2, installer:** run [`MoFu-Setup-0.2.8.exe`](https://github.com/minh282906/MoFu/releases/download/v0.2.8/MoFu-Setup-0.2.8.exe) (about 110 MB). No administrator rights needed.

On first launch, MoFu downloads the full model pack once into `%LOCALAPPDATA%\MoFu\models` (**Base** 547 MB + **Furigana** 804 MB, with resume if cancelled and SHA-256 verification). Accurate printed furigana is what sets MoFu apart; only use the small *"Base pack only"* link if your PC is short on RAM or disk. For offline setups, download both zips from the [`models-v1` release](https://github.com/minh282906/MoFu/releases/tag/models-v1) and extract them into `models\` beside `MoFu.exe` (or into `%LOCALAPPDATA%\MoFu\models`). Existing `0.1.x`/`0.2.x` folders with `models\` beside `MoFu.exe` continue to work without downloading again.

All files are on the [**Releases**](https://github.com/minh282906/MoFu/releases/latest) page.

On first launch Windows may say *"Windows protected your PC"* because the program is not code-signed: click **More info**, then **Run anyway**. Give it a few seconds to load the models. The first furigana read takes about 4 extra seconds to load the furigana model, which unloads itself after 3 idle minutes to give the memory back.

| If you see | What to do |
|---|---|
| *Missing model file* | Click the model status at the bottom right (or **Settings → General → OCR models → Manage…**) to download the missing pack, or extract the `models-v1` zips into `%LOCALAPPDATA%\MoFu\models`. |
| *Only ... GB of virtual memory left* | Close other programs (browsers with many tabs use the most), increase Windows virtual memory, or turn furigana off in Settings. |
| A DLL error dialog | Use the downloaded build as a whole (do not copy single files) and retry; if it persists, open an issue with a screenshot. |
| A blank window | Rare: WebView2 is missing. Install the "Evergreen Runtime" from <https://developer.microsoft.com/microsoft-edge/webview2/>. |

## Features

- Finds the text boxes itself, reads them in order, puts the **furigana** on the right characters and collects SFX separately.
- Reads a whole chapter in one go; drag around anything it missed to read that too — move, resize, rotate, or drag its 4 corners independently for slanted/3D perspective text, with tight polygon result overlays.
- Edit right in the list: split, merge, reorder, type a translation or a note.
- Export a `.txt` with or without furigana, or save a `.mofu` project to continue later.
- **Browser mode** (the globe icon): use extensions such as Yomitan, Jiten Reader or a link to Anki.

Everything is read on your computer. The only thing that needs the network is looking for a new version, and it can be turned off in Settings.

## Why this exists

MoFu started from [ObyG](https://github.com/HunderBlade/ObyG), a batch manga OCR and translation app built on the Gemini API. MoFu takes a different direction, experimenting with OCR with furigana using specialised models on your own computer; if you are curious, go over and see what ObyG has.

## Known limitations

- **Very large titles and stylised lettering:** often missed or misread.
- **Small images** (about 700 px wide): furigana reads poorly.
- **Text tilted more than about 30 degrees or on 3D surfaces:** automatic detection is still weak, though you can mark an area, rotate it, or drag its 4 corner points to straighten perspective text before OCR.
- **A few smaller limitations** (SFX, faint text, languages…): see the [measurements page](docs/MEASUREMENTS.md#known-limitations).

## Help wanted

None of the models in MoFu was trained by me; MoFu is the glue between them. What would help most is a **small local model that reads Japanese text together with its furigana**. You can turn on **Settings → General → Developer mode** to draw or adjust 2D/3D boxes directly on pages (with or without OCR) and save a `.mofu` project next to the images — see the [data contribution guide](docs/CONTRIBUTING_DATA.md). If you can share `.mofu` + image data you have the right to share, labelling work, compute or a better model, or just want to report what MoFu reads wrong, join [this discussion](https://github.com/minh282906/MoFu/discussions/3) or open an issue.

## More

| Page | What is in it |
|---|---|
| [User guide](docs/GUIDE.md) | every action and shortcut, browser mode |
| [Measurements and experiments](docs/MEASUREMENTS.md) | speed, accuracy, limitations, what was tried and dropped |
| [How it works and the models](docs/HOW-IT-WORKS.md) | pipeline, technology, why Python + WebView2, limits of the models |
| [For developers](docs/DEVELOPMENT.md) | running from source, building, folder layout |

## License and credits

The source code is under the license in `LICENSE`. **The models have their own licenses:**

- The text/SFX/panel detector (`JustANormalTinkerer/hayai-yolo26l-segmentation`): **AGPL-3.0**, trained on Manga109-s (non-commercial use only), so these builds are for non-commercial use.
- `PP-OCRv5_server_det` (`PaddlePaddle`), `hayai-ocr`, `ogkalu/comic-text-and-bubble-detector` and the PaddleOCR-VL manga fine-tune by `sorryhyun`: Apache-2.0. llama.cpp: MIT.
- The kanji reading table comes from KANJIDIC2 (CC BY-SA 4.0).

Thanks to the authors of those models and of ObyG: MoFu only combines them and adds the furigana alignment, the layout and the interface.

The demo video contains frames from a commercially published manga, shown only to demonstrate the software; the rights belong to their owners.
