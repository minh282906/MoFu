"""dist/MoFu -> dist/MoFu-<version>-win64.zip, one thread, so the computer stays calm."""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
version = sys.argv[1] if len(sys.argv) > 1 else "0.2.7"
source = ROOT / "dist" / "MoFu"
target = ROOT / "dist" / f"MoFu-{version}-win64.zip"
files = [p for p in sorted(source.rglob("*")) if p.is_file() and "models" not in p.relative_to(source).parts]
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
    for n, path in enumerate(files, 1):
        z.write(path, Path("MoFu") / path.relative_to(source))
        if n % 200 == 0:
            print(n, "/", len(files), flush=True)
print(f"{target.name}: {target.stat().st_size / 1e9:.2f} GB")
