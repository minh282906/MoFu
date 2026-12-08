"""A debugging aid, not part of the app as users get it: have an online model read one box, to compare with the
models on this computer (logo lettering is beyond them). Shown only with MOFU_DEV; the crop is sent to Google
when the button is pressed, with the developer's own key."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

from PIL import Image

MODEL = "gemini-3.5-flash-lite"
PROMPT = ("Transcribe the lettering in this crop of a manga page, in reading order, exactly as printed. "
          "Where small furigana is printed beside a word, write ｜word《reading》; never add a reading that is "
          "not printed. Answer with the transcription only, on one line.")


def api_key() -> str:
    """GEMINI_API_KEY, or the key already saved by ObyG next to this project."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        saved = Path(__file__).resolve().parents[3] / "ObyG_Data" / "config.json"
        return str(json.loads(saved.read_text(encoding="utf-8")).get("api_key", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""


def read_crop(image: Image.Image) -> str:
    key = api_key()
    if not key:
        raise RuntimeError("No API key: set GEMINI_API_KEY.")
    from google import genai
    from google.genai import types

    png = io.BytesIO()
    image.convert("RGB").save(png, "PNG")
    client = genai.Client(api_key=key)
    try:
        answer = client.models.generate_content(
            model=MODEL, contents=[types.Part.from_bytes(data=png.getvalue(), mime_type="image/png"), PROMPT])
        return str(answer.text or "").strip()
    except Exception as exc:
        raise RuntimeError(str(exc).replace(key, "***").splitlines()[0]) from None
    finally:
        client.close()
