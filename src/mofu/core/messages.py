"""Errors the user reads, in both of the page's languages."""

from __future__ import annotations


class Bilingual(RuntimeError):
    """An error with its words in Vietnamese and in English. str() gives the Vietnamese."""

    def __init__(self, vi: str, en: str) -> None:
        super().__init__(vi)
        self.texts = {"vi": vi, "en": en}


def in_language(exc: BaseException, lang: str) -> str:
    """What to show for exc. Errors that come from elsewhere keep their own words."""
    return getattr(exc, "texts", {}).get(lang) or str(exc)
