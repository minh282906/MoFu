"""Copy into dist/MoFu/models only what the program reads (about 1.4 GB), not the experiments kept in models/."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE, TARGET = ROOT / "models", ROOT / "dist" / "MoFu" / "models"
FILES = [
    "detector/hayai-yolo26l-seg.onnx",
    "ppocrv5/det.onnx",
    "ogkalu/detector.onnx",
    "ogkalu/config.json",
    "ogkalu/preprocessor_config.json",
    "hayai-onnx/hayai_prefill_int8.onnx",
    "hayai-onnx/hayai_decode_int8.onnx",
    "hayai-onnx/hayai_onnx_config.json",
    "hayai-onnx/pos_embedding.npy",
    "hayai-onnx/tokenizer.json",
    "hayai-onnx/tokenizer_config.json",
    "paddleocr-vl-manga/PaddleOCR-VL-1.8-manga-ft-Q4_K_M.gguf",
    "paddleocr-vl-manga/PaddleOCR-VL-1.8-manga-ft-mmproj-Q8.gguf",
]
# llama.cpp: the server and the libraries it loads; the command-line tools are left out
LLAMA_SKIP = ("llama-batched-bench", "llama-bench", "llama-cli", "llama-completion", "llama-connect", "llama-fit-params",
              "llama-gemma3-cli", "llama-gguf-split", "llama-imatrix", "llama-llava-cli", "llama-minicpmv-cli",
              "llama-mtmd", "llama-perplexity", "llama-quantize", "llama-qwen2vl-cli", "llama-results", "llama-tokenize",
              "llama-tts", "ggml-rpc-server")


def newer_runtime() -> None:
    """Python 3.11 brings an old Microsoft C++ runtime (14.36); onnxruntime needs a newer one and crashes inside
    msvcp140.dll with it. Windows keeps a current copy: use that."""
    system = Path("C:/Windows/System32")
    for name in ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        if (system / name).is_file() and (TARGET.parent / "_internal" / name).is_file():
            shutil.copy2(system / name, TARGET.parent / "_internal" / name)
            print("runtime updated:", name)


def credits() -> None:
    """Who made what is shipped, and under which licence: beside the program, so every package carries it."""
    folder = TARGET.parent / "licenses"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "installer" / "MODEL-CREDITS.txt", TARGET.parent / "MODEL-CREDITS.txt")
    shutil.copy2(ROOT / "LICENSE", folder / "MoFu-LICENSE.txt")
    for licence in (ROOT / "installer" / "licenses").iterdir():
        shutil.copy2(licence, folder / licence.name)


def main() -> None:
    newer_runtime()
    credits()
    total = 0
    for relative in FILES:
        source = SOURCE / relative
        if not source.is_file():
            sys.exit(f"missing: {source}")
        (TARGET / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, TARGET / relative)
        total += source.stat().st_size
    for source in sorted((SOURCE / "llama").iterdir()):
        if source.is_file() and not source.name.startswith(LLAMA_SKIP) and source.name != "llama.exe":
            (TARGET / "llama").mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, TARGET / "llama" / source.name)
            total += source.stat().st_size
    print(f"models copied: {total / 1e9:.2f} GB -> {TARGET}")


if __name__ == "__main__":
    main()
