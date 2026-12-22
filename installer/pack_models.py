"""Pack models/ into two distributable zips (base + furi) and SHA256SUMS.txt under dist/model_packs/."""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "installer"))
import bundle_models  # noqa: E402

OUT_DIR = ROOT / "dist" / "model_packs"
BASE_ARCHIVE = "mofu-models-base-v1.zip"
FURI_ARCHIVE = "mofu-models-furi-v1.zip"


def _write_zip(target: Path, items: list[tuple[Path, str]]) -> str:
    digest = hashlib.sha256()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as zf:
        for n, (src, arc) in enumerate(items, 1):
            zf.write(src, arc)
            if n % 10 == 0 or n == len(items):
                print(f"  {target.name}: {n}/{len(items)} files", flush=True)
    with open(target, "rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    size_mb = target.stat().st_size / (1024 * 1024)
    print(f"{target.name}: {size_mb:.1f} MB  sha256={digest.hexdigest()}", flush=True)
    return digest.hexdigest()


def main() -> None:
    source = bundle_models.SOURCE
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    base_items: list[tuple[Path, str]] = []
    furi_items: list[tuple[Path, str]] = []
    for rel in bundle_models.FILES:
        src = source / rel
        if not src.is_file():
            sys.exit(f"missing: {src}")
        if rel.startswith("paddleocr-vl-manga/"):
            furi_items.append((src, rel))
        else:
            base_items.append((src, rel))

    for src in sorted((source / "llama").iterdir()):
        if src.is_file() and not src.name.startswith(bundle_models.LLAMA_SKIP) and src.name != "llama.exe":
            furi_items.append((src, f"llama/{src.name}"))

    base_zip = OUT_DIR / BASE_ARCHIVE
    furi_zip = OUT_DIR / FURI_ARCHIVE
    base_sum = _write_zip(base_zip, base_items)
    furi_sum = _write_zip(furi_zip, furi_items)

    sums_path = OUT_DIR / "SHA256SUMS.txt"
    sums_path.write_text(f"{base_sum}  {BASE_ARCHIVE}\n{furi_sum}  {FURI_ARCHIVE}\n", encoding="utf-8")
    print(f"Wrote {sums_path}")


if __name__ == "__main__":
    main()
