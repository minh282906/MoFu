# Rotated and perspective Japanese text: a small synthetic benchmark

Manga text is not always upright. Sound effects, titles and lettering laid over a floor or a wall are turned and
warped, and readers and detectors trained on text in speech balloons tend to fail on them. This folder lets you
measure that on **660 generated images** (no manga page is used):

- text: 10 short Japanese words, written vertically (`魔法少女`, `緩急`, `想像力`, `世界観`, `感情の表現`, `データベース`, ...)
- fonts: Noto Sans JP, Noto Serif JP, BIZ UD Gothic (all SIL OFL)
- conditions: plain rotation (0, 10, 20, 30, 45, 60, 90, 180, 270 degrees clockwise), rotation over a dot
  screentone, and text on a receding plane (perspective), alone and combined with a turn

## Run

```
python generate.py            # writes images/ and labels.json (needs Pillow, numpy, opencv-python)
python evaluate.py my_reader.py
```

`my_reader.py` defines `read(image: PIL.Image.Image) -> str`. The script prints the exact-match rate and the mean
character similarity per condition and writes `results.json`.

## Result for one reader

hayai-ocr v2.7 ("supernova"), ONNX int8 export, CPU. Exact match of the whole word:

| condition | images | exact match |
|---|---|---|
| turned 0, 10, 20, 30 degrees | 120 | 100% |
| turned 45 degrees | 30 | 27% |
| turned 60, 90, 180, 270 degrees | 120 | 0% |
| screentone, 0 and 20 degrees | 60 | 100% |
| screentone, 45 degrees | 30 | 23% |
| perspective, upright | 240 | 58% |
| perspective plus a 15 or 30 degree turn | 60 | 17-20% |

The reader is flawless up to 30 degrees and then falls off a cliff: it neither reads nor refuses, it answers with
unrelated Latin letters or single kana. A detector that reports oriented boxes, or a reader that tries the four
quarter turns and keeps the one it is sure of, would already remove most of the failures above 45 degrees.

## Notes

- The words and angles are easy to change at the top of `generate.py`.
- Vertical writing only for now; a horizontal set is a few lines more.
- This is a test of tilt and warp, not of reading difficulty: the same words, upright, are read perfectly.

Fonts: install Noto Sans JP, Noto Serif JP and BIZ UD Gothic (all SIL OFL) or point `BENCH_FONT_DIR` at the folder that holds them.
