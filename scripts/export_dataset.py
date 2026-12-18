"""Split `.mofu` project files + page images into independent Detector and OCR(+furigana) datasets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from mofu.core.images import find_pages, load_rgb_image
from mofu.core.library import PROJECT_SUFFIX, page_hash, project_pages
from mofu.core.local_ocr import LocalOcr
from mofu.core.markup import strip_ruby


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _slug(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "page"


def _collect_projects(inputs: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        path = raw.resolve()
        candidates = (
            [path]
            if path.is_file() and path.suffix.lower() == PROJECT_SUFFIX
            else sorted(path.rglob(f"*{PROJECT_SUFFIX}")) if path.is_dir() else []
        )
        for item in candidates:
            if item not in seen:
                seen.add(item)
                found.append(item)
    return found


def _resolve_page(project_dir: Path, entry: dict, hash_cache: dict[Path, dict[str, Path]]) -> Path | None:
    root = project_dir.resolve()
    rel = (root / str(entry["file"])).resolve()
    if rel.is_relative_to(root) and rel.is_file():
        return rel
    digest = entry.get("hash")
    if isinstance(digest, str) and digest:
        if root not in hash_cache:
            hash_cache[root] = {page_hash(f): f for f in find_pages([root], limit=None)}
        return hash_cache[root].get(digest)
    return None


def _yolo_bbox_line(cls_id: int, box: list) -> str:
    y1, x1, y2, x2 = [float(v) / 1000.0 for v in box]
    x1, x2 = _clamp01(min(x1, x2)), _clamp01(max(x1, x2))
    y1, y2 = _clamp01(min(y1, y2)), _clamp01(max(y1, y2))
    w = max(1e-6, x2 - x1)
    h = max(1e-6, y2 - y1)
    cx = _clamp01((x1 + x2) / 2.0)
    cy = _clamp01((y1 + y2) / 2.0)
    return f"{cls_id} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}"


def _yolo_obb_line(cls_id: int, box: list, quad: list | None) -> str:
    if isinstance(quad, list) and len(quad) == 4:
        pts = [(_clamp01(float(p[0]) / 1000.0), _clamp01(float(p[1]) / 1000.0)) for p in quad]
    else:
        y1, x1, y2, x2 = [_clamp01(float(v) / 1000.0) for v in box]
        pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    coords = " ".join(f"{x:.6f} {y:.6f}" for x, y in pts)
    return f"{cls_id} {coords}"


def export_projects(inputs: list[Path], out_dir: Path, only_hand: bool = False) -> dict:
    """Export one or more `.mofu` project files (or folders containing them) into `detector/` and `ocr/`."""
    projects = _collect_projects(inputs)
    det_images = out_dir / "detector" / "images"
    det_bbox = out_dir / "detector" / "labels_bbox"
    det_obb = out_dir / "detector" / "labels_obb"
    ocr_crops = out_dir / "ocr" / "crops"
    for folder in (det_images, det_bbox, det_obb, ocr_crops):
        folder.mkdir(parents=True, exist_ok=True)
    (out_dir / "detector" / "classes.txt").write_text("text\nsfx\n", encoding="utf-8")

    summary = {
        "projects": len(projects),
        "pages": 0,
        "detector_boxes": 0,
        "detector_quads": 0,
        "ocr_crops": 0,
        "hand_boxes": 0,
    }
    hash_cache: dict[Path, dict[str, Path]] = {}
    used_slugs: set[str] = set()
    ocr_records: list[str] = []

    for project in projects:
        try:
            meta = json.loads(project.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        mofu_version = str(meta.get("version") or "")
        entries = project_pages(project)
        if not entries:
            continue
        pdir = project.parent
        proj_tag = hashlib.sha1(project.stem.encode("utf-8")).hexdigest()[:6]
        proj_prefix = _slug(project.stem)
        proj_slug = f"{proj_prefix}_{proj_tag}" if proj_prefix else f"p_{proj_tag}"
        for entry in entries:
            lines = entry.get("lines")
            if not isinstance(lines, list) or not lines:
                continue
            filtered = [
                ln for ln in lines
                if isinstance(ln, dict) and isinstance(ln.get("box"), list) and len(ln["box"]) == 4
                and (not only_hand or ln.get("hand"))
            ]
            if not filtered:
                continue
            img_path = _resolve_page(pdir, entry, hash_cache)
            if img_path is None:
                continue

            base = f"{proj_slug}_{_slug(img_path.stem)}"
            slug = base
            seq = 1
            while slug in used_slugs:
                seq += 1
                slug = f"{base}_{seq}"
            used_slugs.add(slug)

            im = load_rgb_image(img_path)
            w, h = im.size
            shutil.copy2(img_path, det_images / f"{slug}{img_path.suffix.lower()}")
            bbox_rows: list[str] = []
            obb_rows: list[str] = []

            for line_idx, line in enumerate(filtered, 1):
                cls_id = 1 if line.get("sfx") else 0
                box = line["box"]
                quad = line.get("quad")
                is_quad = isinstance(quad, list) and len(quad) == 4
                is_hand = bool(line.get("hand"))
                if is_hand:
                    summary["hand_boxes"] += 1
                if is_quad:
                    summary["detector_quads"] += 1
                bbox_rows.append(_yolo_bbox_line(cls_id, box))
                obb_rows.append(_yolo_obb_line(cls_id, box, quad if is_quad else None))
                summary["detector_boxes"] += 1

                text_furi = str(line.get("s") or "").strip()
                if not text_furi:
                    continue
                if is_quad:
                    quad_px = [(float(p[0]) / 1000.0 * w, float(p[1]) / 1000.0 * h) for p in quad]
                    crop, _ = LocalOcr._perspective_crop(im, quad_px)
                else:
                    y1, x1, y2, x2 = box
                    left = max(0, min(w - 1, int(round(min(x1, x2) / 1000.0 * w))))
                    top = max(0, min(h - 1, int(round(min(y1, y2) / 1000.0 * h))))
                    right = max(left + 1, min(w, int(round(max(x1, x2) / 1000.0 * w))))
                    bottom = max(top + 1, min(h, int(round(max(y1, y2) / 1000.0 * h))))
                    crop = im.crop((left, top, right, bottom))

                crop_rel = f"crops/{slug}_{line_idx:03d}.png"
                crop.save(out_dir / "ocr" / crop_rel)
                summary["ocr_crops"] += 1
                ocr_records.append(json.dumps({
                    "image": crop_rel,
                    "text_furi": text_furi,
                    "text_plain": strip_ruby(text_furi),
                    "sfx": bool(line.get("sfx")),
                    "hand": is_hand,
                    "manual": bool(line.get("manual")),
                    "is_quad": is_quad,
                    "page": str(entry.get("file") or img_path.name),
                    "mofu_version": mofu_version,
                }, ensure_ascii=False))

            (det_bbox / f"{slug}.txt").write_text("\n".join(bbox_rows) + "\n", encoding="utf-8")
            (det_obb / f"{slug}.txt").write_text("\n".join(obb_rows) + "\n", encoding="utf-8")
            summary["pages"] += 1

    (out_dir / "ocr" / "labels.jsonl").write_text(
        ("\n".join(ocr_records) + "\n") if ocr_records else "",
        encoding="utf-8",
    )
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Split .mofu project files into detector and OCR datasets.")
    parser.add_argument("inputs", nargs="+", type=Path, help=".mofu files or folders containing .mofu projects")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Destination dataset directory")
    parser.add_argument("--only-hand", action="store_true", help="Export only lines marked or adjusted by hand")
    args = parser.parse_args()
    summary = export_projects(args.inputs, args.output.resolve(), only_hand=args.only_hand)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
