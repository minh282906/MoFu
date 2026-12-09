# Demo video: storyboard (about 2 minutes) / Kịch bản video demo (khoảng 2 phút)

Aim: calm and unhurried, real time (no sped-up clips), one idea per scene, captions on screen for at least 4 seconds.
Mục tiêu: nhẹ nhàng, chạy thời gian thật (không tua nhanh), mỗi cảnh một ý, chú thích hiện tối thiểu 4 giây.

| Time | Scene / Cảnh | What to show / Quay gì |
|---|---|---|
| 0:00 | Home | The faint logo, "no account, no API key, offline". |
| 0:06 | Open a chapter | Drag a folder in, or `Ctrl+O`. Thumbnails appear. |
| 0:14 | Read the chapter (`F5`) | Real time, 25 to 35 s: the pink scan line on the page, the logo ring filling, `n / total`, time left. |
| 0:46 | Results | Page with boxes next to the list; click a box, the row lights up. |
| 0:58 | Edit | Click a row (the `《》` marks appear), fix a character, `Enter` splits, `Backspace` joins. |
| 1:12 | Furigana and SFX | The ふり button, the SFX section. |
| 1:22 | A missed text | `Shift` + drag around it, `Enter`; a new row appears at the end. |
| 1:34 | Look and feel | Zoom, light and dark theme, switch language. |
| 1:44 | Save | `Ctrl+S`, choose with furigana, open the `.txt` to show `漢字《かんじ》`. |
| 1:54 | End card | Repository link, "help us upgrade the models". |

## Recording tips
- OBS Studio, 1920x1080, 30 or 60 fps, window about 1280x760 so text stays readable. Move the mouse slowly.
- Add captions in Clipchamp or DaVinci Resolve. Export H.264 MP4 (1080p).
- For the README, drag the MP4 into the GitHub editor (see the README) to get a `user-attachments` link.
- A short, smooth GIF teaser from the MP4 (10 seconds starting at the reading scene):

```powershell
ffmpeg -ss 14 -t 10 -i demo.mp4 -vf "fps=12,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=5" teaser.gif
```
