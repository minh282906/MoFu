"""Furigana kept inline in the text as Aozora-style ruby: 成績《せいせき》, or ｜base《reading》 when the
base is not simply the preceding run of kanji."""

from __future__ import annotations

import re

_KANJI = r"[\u3400-\u4dbf\u4e00-\u9fff々〆ヵヶ]"
_RUBY = re.compile(rf"[｜|]([^《》｜|\n]+)《([^《》\n]+)》|({_KANJI}+)《([^《》\n]+)》")


def parse_segments(text: str) -> list[tuple[str, str | None]]:
    """Split annotated text into (base, reading) pieces; plain text has reading None."""
    segments: list[tuple[str, str | None]] = []
    last = 0
    for match in _RUBY.finditer(text):
        if match.start() > last:
            segments.append((text[last:match.start()], None))
        base = match.group(1) or match.group(3)
        reading = match.group(2) or match.group(4)
        segments.append((base, reading))
        last = match.end()
    if last < len(text):
        segments.append((text[last:], None))
    return segments


def strip_ruby(text: str) -> str:
    """Return the text without furigana notation."""
    return "".join(base for base, _ in parse_segments(text))
