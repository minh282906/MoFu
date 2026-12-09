"""Synthetic Japanese text at many angles and perspectives, with labels, for testing manga text detectors and readers.

Everything is drawn here from open-licence fonts (SIL OFL): Noto Sans JP, Noto Serif JP, BIZ UD Gothic. No manga
page is used. Run:  python generate.py [output_folder]   (needs Pillow, numpy, opencv-python)

Each image is named  <font>_<word>_<kind>.png  and described in labels.json:
  text      what is written (vertical writing: characters stacked, read top to bottom)
  angle     degrees the whole picture is turned clockwise (0, 10, 20, 30, 45, 60, 90, 180, 270)
  kind      "turn" (plain rotation), "persp" (text on a tilted plane, like lettering across a floor), "tone" (rotation over
            a dot screentone, which is what real manga backgrounds look like)
  font, orientation ("vertical" / "horizontal")
"""
import os
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = os.environ.get("BENCH_FONT_DIR", "C:/Windows/Fonts")      # where the three open fonts are installed
FONTS = {"notosans": (FONT_DIR + "/NotoSansJP-VF.ttf", 700), "notoserif": (FONT_DIR + "/NotoSerifJP-VF.ttf", 700),
         "bizud": (FONT_DIR + "/BIZ-UDGothicB.ttc", None)}
WORDS = ["魔法少女", "緩急", "想像力", "世界観", "感情の表現", "データベース", "ありがとう", "本当に大丈夫", "音も心も", "新連載"]
ANGLES = [0, 10, 20, 30, 45, 60, 90, 180, 270]
SIZE = 56
LONG_VOWEL = "ー"


def font_of(name: str) -> ImageFont.FreeTypeFont:
    path, weight = FONTS[name]
    font = ImageFont.truetype(path, SIZE)
    if weight:
        try:
            font.set_variation_by_axes([weight])
        except Exception:
            pass
    return font


def vertical(text: str, font) -> Image.Image:
    """The characters one under another, the long-vowel bar turned upright."""
    pad = 12
    canvas = Image.new("L", (SIZE + 2 * pad, SIZE * len(text) + 2 * pad), 255)
    draw = ImageDraw.Draw(canvas)
    for i, ch in enumerate(text):
        tile = Image.new("L", (SIZE, SIZE), 255)
        ImageDraw.Draw(tile).text((SIZE / 2, SIZE / 2), ch, fill=0, font=font, anchor="mm")
        if ch == LONG_VOWEL:
            tile = tile.rotate(-90, fillcolor=255)
        canvas.paste(tile, (pad, pad + i * SIZE))
    return canvas


def turned(image: Image.Image, angle: int, fill: int = 255) -> Image.Image:
    return image.rotate(-angle, expand=True, fillcolor=fill, resample=Image.Resampling.BICUBIC)   # clockwise


def perspective(image: Image.Image, strength: float, side: str) -> Image.Image:
    """Squeeze one side to fake a plane receding away: the way lettering lies across a floor or a wall."""
    w, h = image.size
    d = strength * h
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = {"top": [[d, 0], [w - d, 0], [w, h], [0, h]], "bottom": [[0, 0], [w, 0], [w - d, h], [d, h]],
           "left": [[0, d], [w, 0], [w, h], [0, h - d]], "right": [[0, 0], [w, d], [w, h - d], [0, h]]}[side]
    matrix = cv2.getPerspectiveTransform(src, np.float32(dst))
    out = cv2.warpPerspective(np.asarray(image), matrix, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)
    return Image.fromarray(out)


def screentone(image: Image.Image, seed: int) -> Image.Image:
    """Dots over the whole picture, dark enough to compete with thin strokes."""
    rng = random.Random(seed)
    array = np.asarray(image).copy()
    step = rng.choice([4, 5, 6])
    for y in range(0, array.shape[0], step):
        for x in range((y // step % 2) * step // 2, array.shape[1], step):
            array[y:y + 2, x:x + 2] = np.minimum(array[y:y + 2, x:x + 2], 110)
    return Image.fromarray(array)


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    labels = {}
    count = 0
    for font_name in FONTS:
        font = font_of(font_name)
        for word in WORDS:
            base = vertical(word, font)
            jobs = [(f"turn{a}", turned(base, a), a, "turn") for a in ANGLES]
            jobs += [(f"tone{a}", turned(screentone(base, count), a), a, "tone") for a in (0, 20, 45)]
            jobs += [(f"persp_{side}{int(s * 100)}", perspective(base, s, side), 0, "persp")
                     for side in ("top", "bottom", "left", "right") for s in (0.12, 0.22)]
            jobs += [(f"persp_turn{a}", turned(perspective(base, 0.18, "top"), a), a, "persp") for a in (15, 30)]
            for name, image, angle, kind in jobs:
                file = f"{font_name}_{word}_{name}.png"
                image.save(out / file)
                labels[file] = {"text": word, "angle": angle, "kind": kind, "font": font_name, "orientation": "vertical"}
                count += 1
    (out / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1), encoding="utf-8")
    print(count, "images in", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "images")
