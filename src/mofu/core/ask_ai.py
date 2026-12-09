"""A debugging aid, not part of the app as users get it: have an online model read one box, to compare with the
models on this computer (logo lettering is beyond them). Shown only with MOFU_DEV; the crop is sent to Google
when the button is pressed, with the developer's own key."""

from __future__ import annotations

import io
import os

from PIL import Image

MODEL = "gemini-3.5-flash-lite"
PROMPT = ("Transcribe the lettering in this crop of a manga page, in reading order, exactly as printed. "
          "Where small furigana is printed beside a word, write ｜word《reading》; never add a reading that is "
          "not printed. Answer with the transcription only, on one line.")


def api_key() -> str:
    """The GEMINI_API_KEY environment variable ("" when it is not set)."""
    return os.environ.get("GEMINI_API_KEY", "").strip()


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
