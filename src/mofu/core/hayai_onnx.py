"""Run the hayai-ocr v2.7 ONNX export.

The sizing, preprocessing and decoding code below is copied from hayai-ocr 2.4.0 (hayai_ocr/onnx.py),
Copyright its authors, licensed under the Apache License 2.0. Changes: only loading from a local folder,
no logging, no downloading. Importing the original package would pull in torch.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import threading
import unicodedata
from concurrent.futures import Future
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple, Union

import numpy as np
import onnxruntime as ort
from PIL import Image
from tokenizers import Tokenizer


def joined_marks(text: str, probs: List[float]) -> Tuple[str, List[float]]:
    """A letter and its voicing mark given one after the other (カ and U+3099) as the one letter they are (ガ), or a search
    for it finds nothing. A mark on a letter that takes none (マ, あ) stays as it is printed."""
    for n in range(len(text) - 1, 0, -1):
        whole = unicodedata.normalize("NFC", text[n - 1:n + 1]) if text[n] in "\u3099\u309a" else ""
        if len(whole) == 1:
            if len(probs) == len(text):
                probs = [*probs[:n - 1], min(probs[n - 1:n + 1]), *probs[n + 1:]]
            text = text[:n - 1] + whole + text[n + 1:]
    return text, probs


@lru_cache(maxsize=16384)
def _naflex_target_size(
    height: int,
    width: int,
    max_patches: int = 256,
    patch_size: int = 16,
    min_patches: int = 64,
    max_scale: float = 4.0,
) -> Tuple[int, int, int, int]:
    scale_min, scale_max = 1e-5, max_scale
    while (scale_max - scale_min) >= 1e-5:
        scale = 0.5 * (scale_min + scale_max)
        th = max(patch_size, int(math.ceil(height * scale / patch_size)) * patch_size)
        tw = max(patch_size, int(math.ceil(width * scale / patch_size)) * patch_size)
        if (th // patch_size) * (tw // patch_size) <= max_patches:
            scale_min = scale
        else:
            scale_max = scale

    th = max(patch_size, int(math.ceil(height * scale_min / patch_size)) * patch_size)
    tw = max(patch_size, int(math.ceil(width * scale_min / patch_size)) * patch_size)
    nh, nw = th // patch_size, tw // patch_size

    if nh * nw < min_patches:
        s_min, s_max = scale_min, 100.0
        target_min = min(min_patches, max_patches)
        while (s_max - s_min) >= 1e-5:
            s = 0.5 * (s_min + s_max)
            th = max(patch_size, int(math.ceil(height * s / patch_size)) * patch_size)
            tw = max(patch_size, int(math.ceil(width * s / patch_size)) * patch_size)
            if (th // patch_size) * (tw // patch_size) <= target_min:
                s_min = s
            else:
                s_max = s
        th = max(patch_size, int(math.ceil(height * s_min / patch_size)) * patch_size)
        tw = max(patch_size, int(math.ceil(width * s_min / patch_size)) * patch_size)
        nh, nw = th // patch_size, tw // patch_size

    return th, tw, nh, nw


@lru_cache(maxsize=16384)
def _select_best_max_patches(
    height: int,
    width: int,
    patch_size: int = 16,
    min_patches: int = 64,
    max_scale: float = 4.0,
) -> Tuple[int, int, int]:
    info: Dict[int, Tuple[int, float, int]] = {}
    for mp in (128, 192, 256, 384):
        th, tw, nh, nw = _naflex_target_size(height, width, mp, patch_size, min_patches, max_scale)
        m_vis = ((nh + 1) // 2) * ((nw + 1) // 2)
        info[mp] = (nh * nw, min(th / max(1, height), tw / max(1, width)), m_vis)

    n128, s128, m128 = info[128]
    n192, s192, m192 = info[192]
    n256, s256, m256 = info[256]
    n384, _, m384 = info[384]

    if n128 == n384:
        return 128, n128, m128

    h_safe, w_safe = max(1, height), max(1, width)
    aspect = max(h_safe, w_safe) / min(h_safe, w_safe)
    w_over_h = w_safe / h_safe
    is_square = 0.77 <= w_over_h <= 1.30
    is_horizontal = w_over_h > 1.30

    if not is_square:
        if not is_horizontal and s128 >= 1.65 and aspect < 3.8:
            return 128, n128, m128
        if is_horizontal and s128 >= 2.35 and aspect < 3.2:
            return 128, n128, m128

    if n384 > n256:
        if (
            s256 < 1.28
            or (is_square and s256 < 2.20)
            or (is_horizontal and s256 < 1.45)
            or (aspect >= 3.8 and s256 < 1.75)
            or (aspect >= 5.0 and s256 < 2.20)
        ):
            return 384, n384, m384

    if n192 == n128:
        return 128, n128, m128
    if n256 == n192:
        return 192, n192, m192
    if not is_square:
        if not is_horizontal and s192 >= 1.55 and aspect < 3.6:
            return 192, n192, m192
        if is_horizontal and s192 >= 1.85 and aspect < 3.0:
            return 192, n192, m192

    return 256, n256, m256


class HayaiOnnx:
    """One text block image in, its text out."""

    def __init__(self, folder: Path, precision: str, providers: list, options: ort.SessionOptions) -> None:
        folder = Path(folder)
        self.meta = json.loads((folder / "hayai_onnx_config.json").read_text(encoding="utf-8"))
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.pos_w = np.load(folder / "pos_embedding.npy")
        self.pos_side = int(round(self.pos_w.shape[0] ** 0.5))
        self.pos_grid = self.pos_w.reshape(self.pos_side, self.pos_side, -1).astype(np.float32)
        suffix = "" if precision == "fp32" else f"_{precision}"
        self.prefill_sess = ort.InferenceSession(str(folder / f"hayai_prefill{suffix}.onnx"), options, providers=providers)
        self.decode_sess = ort.InferenceSession(str(folder / f"hayai_decode{suffix}.onnx"), options, providers=providers)
        self._room = threading.Semaphore(max(2, (os.cpu_count() or 4) // 8))    # reads at once: more on a larger processor
        self._seen: Dict[tuple, Future] = {}     # picture -> its tokens, or the read still under way: checks share many cuts
        self._seen_lock = threading.Lock()

    def read(self, image: Image.Image, max_new_tokens: int = 128) -> str:
        return self._run_scored(image, max_new_tokens)[0]

    def read_scored(self, image: Image.Image, max_new_tokens: int = 128) -> Tuple[str, List[float]]:
        """Read one block and return (text, per-token greedy probabilities excluding special tokens)."""
        return self._run_scored(image, max_new_tokens)

    def read_lettered(self, image: Image.Image, max_new_tokens: int = 128) -> Tuple[str, List[float]]:
        """Read one block and return (text, the probability of each letter: that of the token it came in)."""
        text, probs = self._run_scored(image, max_new_tokens, by_letter=True)
        start = len(text) - len(text.lstrip())
        return text.strip(), probs[start:start + len(text.strip())]

    @lru_cache(maxsize=512)  # noqa: B019 - the reader lives as long as the app, so nothing piles up
    def _pos_embed(self, nh: int, nw: int) -> np.ndarray:
        def _aa_1d(out_sz: int, in_sz: int) -> np.ndarray:
            scale = float(in_sz) / float(out_sz)
            invscale = (1.0 / scale) if scale > 1.0 else 1.0
            centers = scale * (np.arange(out_sz, dtype=np.float32) + 0.5)
            j = np.arange(in_sz, dtype=np.float32) + 0.5
            w = np.maximum(0.0, 1.0 - np.abs(j[None, :] - centers[:, None]) * invscale)
            return w / np.maximum(w.sum(axis=1, keepdims=True), 1e-12)

        wh = _aa_1d(nh, self.pos_side)
        ww = _aa_1d(nw, self.pos_side)
        return np.einsum("ih,jw,hwd->ijd", wh, ww, self.pos_grid).reshape(nh * nw, -1)

    def _preprocess(self, images: List[Image.Image], max_patches: Union[int, str] = "auto"):
        ps = self.meta["patch_size"]
        min_p = self.meta["min_patches"]
        ms = self.meta["max_scale"]
        mult = self.meta["pad_to_multiple_of"]
        patch_dim = ps * ps * 3

        decoded = []
        for im in images:
            rgb = im.convert("RGB") if im.mode != "RGB" else im
            w, h = rgb.size
            mp = _select_best_max_patches(h, w, ps, min_p, ms)[0] if max_patches == "auto" else int(max_patches)
            th, tw, nh, nw = _naflex_target_size(h, w, mp, ps, min_p, ms)
            if (tw, th) != (w, h):
                rgb = rgb.resize((tw, th), resample=Image.Resampling.BILINEAR)
            arr = np.asarray(rgb, dtype=np.uint8)
            patches = arr.reshape(nh, ps, nw, ps, 3).transpose(0, 2, 1, 3, 4).reshape(nh * nw, patch_dim)
            decoded.append((patches, nh, nw))

        b = len(decoded)
        max_valid = max(nh * nw for _, nh, nw in decoded)
        n_keep = max(mult, ((max_valid + mult - 1) // mult) * mult)

        pv = np.zeros((b, n_keep, patch_dim), dtype=np.float32)
        pos_embeds = np.zeros((b, n_keep, self.pos_w.shape[1]), dtype=np.float32)
        spatial_shapes = np.empty((b, 2), dtype=np.int64)

        for j, (patches, nh, nw) in enumerate(decoded):
            np_j = nh * nw
            pv[j, :np_j] = patches.astype(np.float32) * (2.0 / 255.0) - 1.0
            pos_embeds[j, :np_j] = self._pos_embed(nh, nw)
            spatial_shapes[j] = (nh, nw)

        ho = (spatial_shapes[:, 0] + 1) // 2
        wo = (spatial_shapes[:, 1] + 1) // 2
        l_vis = int(np.max(ho * wo))
        l_vis_arange = np.arange(l_vis, dtype=np.int64)
        return pv, pos_embeds, spatial_shapes, l_vis_arange

    @staticmethod
    def _top_probs(logits: np.ndarray, chosen: np.ndarray) -> np.ndarray:
        shifted = logits.astype(np.float64) - np.max(logits, axis=-1, keepdims=True)
        exp = np.exp(shifted)
        return exp[np.arange(logits.shape[0]), chosen] / np.sum(exp, axis=-1)

    def _run_scored(self, image: Image.Image, max_new_tokens: int, by_letter: bool = False) -> Tuple[str, List[float]]:
        image = image.convert("RGB")
        key = image.size, max_new_tokens, hashlib.sha256(image.tobytes()).digest()
        with self._seen_lock:
            seen = self._seen.get(key)
            if first := seen is None:
                seen = self._seen[key] = Future()
                for old in list(self._seen)[:-256]:
                    self._seen.pop(old, None)
        if first:
            try:
                with self._room:
                    seen.set_result(self._run_batch([image], "auto", max_new_tokens)[0])
            except BaseException as error:              # whoever waits for it learns of it, and the next one tries again
                with self._seen_lock:
                    self._seen.pop(key, None)
                seen.set_exception(error)
        read = seen.result()
        special = {self.meta[f"{name}_token_id"] for name in ("bos", "eos", "pad")}
        kept = [(t, p) for t, p in zip(*read) if t not in special]
        tokens, probs = [t for t, _ in kept], [p for _, p in kept]
        text = self.tokenizer.decode(tokens, skip_special_tokens=True)
        if by_letter:                           # a letter may take several tokens: it is there when the last of them is
            letters: List[float] = []
            for n, p in enumerate(probs, 1):
                seen = self.tokenizer.decode(tokens[:n], skip_special_tokens=True).rstrip("\ufffd")
                letters += [p] * (len(seen) - len(letters))
            probs = letters
        return joined_marks(text, probs)

    def _run_batch(
        self, images: List[Image.Image], max_patches: Union[int, str], max_new_tokens: int,
    ) -> List[Tuple[List[int], List[float]]]:
        b = len(images)
        bos = self.meta["bos_token_id"]
        eos = self.meta["eos_token_id"]
        pad = self.meta["pad_token_id"]

        pv, pos_embeds, spatial_shapes, l_vis_arange = self._preprocess(images, max_patches=max_patches)
        bos_ids = np.full((b, 1), bos, dtype=np.int64)

        logits, k_cache, v_cache, vis_valid = self.prefill_sess.run(
            None,
            {
                "pixel_values": pv,
                "pos_embeds": pos_embeds,
                "spatial_shapes": spatial_shapes,
                "bos_ids": bos_ids,
                "l_vis_arange": l_vis_arange,
            },
        )

        nxt = np.argmax(logits, axis=-1).astype(np.int64)
        step_probs = self._top_probs(logits, nxt)
        unfinished = (nxt != eos) & (nxt != pad)
        sequences = [[int(nxt[j])] if unfinished[j] else [] for j in range(b)]
        token_probs = [[float(step_probs[j])] if unfinished[j] else [] for j in range(b)]
        past_attn_mask = np.concatenate([vis_valid, np.ones((b, 1), dtype=np.int64)], axis=1)

        for step in range(1, max_new_tokens):
            if not np.any(unfinished):
                break
            logits, k_cache, v_cache = self.decode_sess.run(
                None,
                {
                    "input_ids": nxt[:, None],
                    "past_attention_mask": past_attn_mask,
                    "position_id": np.array([step], dtype=np.int64),
                    "k_cache_in": k_cache,
                    "v_cache_in": v_cache,
                },
            )
            past_attn_mask = np.concatenate([past_attn_mask, np.ones((b, 1), dtype=np.int64)], axis=1)
            nxt = np.where(unfinished, np.argmax(logits, axis=-1).astype(np.int64), pad)
            step_probs = self._top_probs(logits, nxt)
            done_now = (nxt == eos) | (nxt == pad)
            for j in range(b):
                if unfinished[j] and not done_now[j]:
                    sequences[j].append(int(nxt[j]))
                    token_probs[j].append(float(step_probs[j]))
            unfinished &= ~done_now

        return list(zip(sequences, token_probs))
