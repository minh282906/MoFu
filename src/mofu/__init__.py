"""MoFu (もふ): manga OCR with furigana, on this computer."""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")      # numpy sets 30 MB aside for each, before anything else runs

__version__ = "0.2.10"
