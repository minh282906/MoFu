# Message to the model authors (draft, in English)

Replace the bracketed parts. Post it as an issue or discussion on the model's page. Do not attach whole manga pages
(copyright); the synthetic benchmark below lets them reproduce everything without any.

---

**Title:** Accuracy drops sharply for rotated (>= 45 degrees) and perspective-warped Japanese lettering: reproducible synthetic benchmark

Hi, and thank you for [model name]. I use it in a local manga OCR tool for scanlation work and it is very good on
dialogue. I am writing about one family of cases where it fails, in the hope it is useful for a future version.

**What I see.** Text in speech balloons is fine, but lettering that is turned or laid on a receding plane (sound effects,
titles over artwork, words spread across a floor or wall in a double-page spread) is not detected or not read.

**A measurement that needs no manga page.** I generated 660 images of ten short Japanese words in three open fonts,
rotated and perspective-warped, with labels: [link to the repository or folder with `generate.py`, `evaluate.py`,
`labels.json`]. For [hayai-ocr v2.7 int8 ONNX / the detector], exact-match rate of the whole word:

| condition | exact match |
|---|---|
| turned 0-30 degrees | 100% |
| turned 45 degrees | 27% |
| turned 60, 90, 180, 270 degrees | 0% |
| text on a receding plane (perspective) | 58%, and 17-20% when also turned 15-30 degrees |

[For a detector, replace with: on real spreads the detector proposes almost nothing on such lettering even at confidence
0.01, while the text mask of comic-text-detector does light up on it.]

**A possible direction.** Random rotation (including the four quarter turns), perspective warps, hollow or outlined
fonts and screentone backgrounds in the training augmentation are cheap, need no new annotation, and target this
failure directly. For a detector, oriented boxes or polygons would let the reader straighten the text first.

I am happy to share the generator, adjust the benchmark (horizontal text, more fonts) or test a new checkpoint.

[your name / handle]

---

## Where to post, and how active each project is (checked 2026-12-09)

| Project | Last update | Notes |
|---|---|---|
| JustANormalTinkerer/hayai-ocr-v2.7-supernova-onnx (reader) | 2026-11-30 | active; Community tab is on. The original model page links `github.com/NopeNopeGuy/hayai-ocr` for utilities. |
| sorryhyun/paddleocr-vl-1.6-manga-lora and 1.8-manga-ft | 2026-11-29 / 2026-12-03 | active; a vision-language reader that already includes sound effects. Best place to suggest this kind of augmentation. |
| lordtrilink/manga-text-detector-v0 (detector) | 2026-08-16 | 3.8 months; Community tab on, no discussions yet. |
| kha-white/manga-ocr | 2026-07-19 | 4.7 months; 38 open issues. Contact address is on the repository page. |
| ogkalu/comic-text-and-bubble-detector | 2026-05-15 | 6.8 months; 6 discussions, the newest (8 days old) has no visible reply. |
| jzhang533/PaddleOCR-VL-For-Manga | 2025-11-12 | 13 months; 3 commits in total. Probably superseded by the sorryhyun work. |
| deepghs/AnimeText_yolo | 2025-10-10 | 14 months; no discussions. |
| dmMaze/comic-text-detector | 2023-08-13 | almost 40 months without a commit; 7 open issues. Do not expect a response. |

"Last update" is the Hugging Face field for the last change to any file in the repository (it can be a README edit) or the
last GitHub commit. I could not see whether maintainers answered recent threads.
