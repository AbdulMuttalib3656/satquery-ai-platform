from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


CHECKPOINT = Path("models/checkpoints/bigearthnet_adapter.npz")


def extract_features(path: str | Path) -> np.ndarray:
    """Extract 18 spectral + spatial texture features from an RGB satellite patch."""
    with Image.open(path) as image:
        arr = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    means = arr.mean(axis=(0, 1))
    stds = arr.std(axis=(0, 1))
    p25 = np.percentile(arr, 25, axis=(0, 1))
    p75 = np.percentile(arr, 75, axis=(0, 1))
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    total = r + g + b + 1e-5
    exg = (2.0 * g - r - b) / total
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    gx = np.abs(np.diff(luma, axis=1)).mean()
    gy = np.abs(np.diff(luma, axis=0)).mean()
    extra = np.array([
        float(exg.mean()),
        float(exg.std()),
        float(luma.mean()),
        float(luma.std()),
        float(gx),
        float(gy),
    ], dtype=np.float32)
    return np.concatenate([means, stds, p25, p75, extra]).astype(np.float32)


def predict(path: str | Path, checkpoint: Path = CHECKPOINT) -> dict[str, Any]:
    if not checkpoint.exists():
        raise FileNotFoundError(f"Adapted checkpoint is missing: {checkpoint}")
    model = np.load(checkpoint, allow_pickle=False)
    weights = model["weights"]
    bias = model["bias"]
    labels = [str(label) for label in model["labels"].tolist()]
    feats = extract_features(path)
    if "feat_mean" in model and "feat_std" in model:
        feat_mean = model["feat_mean"]
        feat_std = np.where(model["feat_std"] < 1e-6, 1.0, model["feat_std"])
        feats = (feats - feat_mean) / feat_std
    # Handle legacy 6-feature checkpoints gracefully
    if feats.shape[0] != weights.shape[0]:
        feats = feats[: weights.shape[0]]
    logits = np.clip(feats @ weights + bias, -30.0, 30.0)
    probabilities = 1.0 / (1.0 + np.exp(-logits))
    ranked = sorted(zip(labels, probabilities.tolist()), key=lambda item: item[1], reverse=True)
    return {
        "model": "bigearthnet_spectral_adapter",
        "checkpoint": str(checkpoint).replace("\\", "/"),
        "predictions": [{"label": label, "score": round(float(score), 4)} for label, score in ranked],
    }
