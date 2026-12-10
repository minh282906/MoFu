# Demo video: storyboard (~2 minutes) / Kịch bản video demo (khoảng 2 phút)

Aim: calm and clear, real-time interactions showing every key workflow cleanly.
Mục tiêu: rõ ràng, nhịp vừa phải, minh hoạ đủ các thao tác quan trọng trong bản hiện tại.

| Time | Scene / Cảnh | What to show / Quay gì |
|---|---|---|
| 0:00 | Home | Faint MoFu logo, "100% offline, no API key". |
| 0:05 | Open a chapter | Click *Open chapter folder* (`Ctrl+O`); thumbnails appear, toolbar shows `Play ALL` + `Play`. |
| 0:11 | Read the chapter (`F5`) | Progress logo ring (`1 / 6` -> `6 / 6`), pink scan line, `Elapsed / Remaining / Speed`, `Pause` / `Stop` at left & right; scroll thumbnails freely while scanning; finishes with `Done.` toast and `Reload ALL` + `Reload` icons. |
| 0:33 | Browse & Boxes | Turn pages with `←` / `→`, open Page Grid (`Ctrl+G`), toggle boxes (`B`), click a box to select its row. |
| 0:44 | Edit & Instant Reorder | `Enter` enters edit mode (showing `《》`), `Shift+Enter` splits at the cursor, `Ctrl+Z` undoes, `Esc` discards unsaved typing, dragging `#` reorders immediately. |
| 0:57 | Multi-select (`Shift` & `Ctrl`) | **5a:** `Shift+click` selects a range (`2 → 5`) to move together (`Ctrl+↑`); **5b:** `Ctrl+click` picks separate rows (`1, 4, 6`) to delete at once (`Del` / `Ctrl+Z`). |
| 1:07 | Furigana & SFX | Toggle **ふり** (`R`), expand/collapse the SFX section at the bottom. |
| 1:16 | Missed text (`M` / `Shift` + drag + `Space`) | Switch to page 5 (`41.png`), zoom into handwritten `入れ替わる`, toggle `M` and draw box, show floating `#picks` bar (*Read marked areas [Space]* / *Clear all [Esc]*), press `Space` -> spinning MoFu logo + `Stop` button -> `入れ替わる` appended. |
| 1:34 | Re-read one page (`F6`) | Press `F6` -> spinning MoFu ring + pink scan sweep for the active page. |
| 1:40 | Settings, Theme & Language | Open Settings (`Ctrl+,`): show *Shift area marking* mode & key remapping; toggle Light/Dark (`Ctrl+T`) and `EN`/`VI`. |
| 1:54 | Save & End card | `Ctrl+S` -> *With furigana* -> show exported `.txt` (`漢字《かんじ》`), end card. |

## Recording notes
- Recorded at `1280x760` (30 fps H.264 MP4) directly against the app UI in `src/mofu/web/`.
- Teaser GIF (`10` seconds starting at the batch reading scene):

```powershell
ffmpeg -ss 10 -t 10 -i docs/media/MoFu-demo-en.mp4 -vf "fps=12,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=5" docs/media/MoFu-demo-en.gif
```
