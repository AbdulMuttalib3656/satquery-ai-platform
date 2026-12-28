"""Train an L2-regularized lightweight spectral-spatial adapter on BigEarthNet crops."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

import numpy as np

from backend.adaptation import extract_features


def load_records(path: Path) -> list[dict[str, Any]]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    required = {"image", "labels", "split"}
    if not records or any(not required.issubset(record) for record in records):
        raise ValueError("BigEarthNet adaptation manifest must contain image, labels, and split fields.")
    return records


def feature_vector(path: Path) -> np.ndarray:
    return extract_features(path)


def _macro_f1(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    f1s: list[float] = []
    for col in range(y_true.shape[1]):
        tp = float(np.sum((y_true[:, col] == 1) & (y_pred[:, col] == 1)))
        fp = float(np.sum((y_true[:, col] == 0) & (y_pred[:, col] == 1)))
        fn = float(np.sum((y_true[:, col] == 1) & (y_pred[:, col] == 0)))
        if (2 * tp + fp + fn) == 0:
            continue
        f1s.append((2 * tp) / (2 * tp + fp + fn))
    return float(np.mean(f1s)) if f1s else 0.0


def train(
    records: list[dict[str, Any]],
    output: Path,
    seed: int = 7,
    epochs: int = 250,
    lr: float = 0.08,
    l2: float = 0.05,
) -> dict[str, Any]:
    random.seed(seed)
    np.random.seed(seed)
    labels = sorted({label for record in records for label in record["labels"]})
    train_records = [record for record in records if record["split"] == "train"]
    validation_records = [record for record in records if record["split"] == "validation"]
    if not train_records or not validation_records:
        raise ValueError("Adaptation requires non-empty train and validation splits.")
    if len(labels) < 2:
        raise ValueError("Adaptation requires at least two traceable land-cover labels.")

    def matrix(items: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
        features = np.stack([feature_vector(Path(item["image"])) for item in items])
        targets = np.zeros((len(items), len(labels)), dtype=np.float32)
        for row, item in enumerate(items):
            for label in item["labels"]:
                targets[row, labels.index(label)] = 1.0
        return features, targets

    train_x_raw, train_y = matrix(train_records)
    val_x_raw, val_y = matrix(validation_records)

    feat_mean = train_x_raw.mean(axis=0)
    feat_std = train_x_raw.std(axis=0)
    feat_std_safe = np.where(feat_std < 1e-6, 1.0, feat_std)
    train_x = (train_x_raw - feat_mean) / feat_std_safe
    val_x = (val_x_raw - feat_mean) / feat_std_safe

    weights = np.zeros((train_x.shape[1], len(labels)), dtype=np.float32)
    bias = np.zeros(len(labels), dtype=np.float32)
    for _ in range(epochs):
        logits = np.clip(train_x @ weights + bias, -30.0, 30.0)
        probabilities = 1.0 / (1.0 + np.exp(-logits))
        error = probabilities - train_y
        grad_w = (train_x.T @ error) / len(train_x) + l2 * weights
        grad_b = error.mean(axis=0)
        weights -= lr * grad_w
        bias -= lr * grad_b

    val_probs = 1.0 / (1.0 + np.exp(-np.clip(val_x @ weights + bias, -30.0, 30.0)))
    val_pred_binary = (val_probs >= 0.5).astype(np.float32)
    element_accuracy = float((val_pred_binary == (val_y >= 0.5)).mean())
    top1_acc = float((np.argmax(val_probs, axis=1) == np.argmax(val_y, axis=1)).mean())
    macro_f1 = _macro_f1(val_y, val_pred_binary)

    majority_class = int(np.argmax(train_y.sum(axis=0)))
    majority_baseline_top1 = float((np.argmax(val_y, axis=1) == majority_class).mean())

    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        output,
        weights=weights,
        bias=bias,
        feat_mean=feat_mean,
        feat_std=feat_std_safe,
        labels=np.asarray(labels),
    )
    return {
        "model_name": "bigearthnet_spectral_adapter",
        "method": "l2_logistic_spectral_spatial_adapter",
        "dataset": "BigEarthNet official sample (spatial block split)",
        "feature_dim": int(train_x.shape[1]),
        "train_examples": len(train_records),
        "validation_examples": len(validation_records),
        "labels": labels,
        "validation_top1_accuracy": round(top1_acc, 4),
        "validation_element_accuracy": round(element_accuracy, 4),
        "validation_macro_f1": round(macro_f1, 4),
        "majority_baseline_top1": round(majority_baseline_top1, 4),
        "checkpoint": str(output).replace("\\", "/"),
        "seed": seed,
        "epochs": epochs,
        "l2_lambda": l2,
        "note": "Single-scene spatially blocked split; development adaptation proof-of-concept, not a multi-scene benchmark.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, default=Path("models/checkpoints/bigearthnet_adapter.npz"))
    parser.add_argument("--metrics", type=Path, default=Path("evaluation/results/bigearthnet_adapter_metrics.json"))
    args = parser.parse_args()
    try:
        metrics = train(load_records(args.manifest), args.checkpoint)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(json.dumps({"status": "NOT_EXECUTED", "reason": str(error)}, indent=2))
        return 2
    args.metrics.parent.mkdir(parents=True, exist_ok=True)
    args.metrics.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({"status": "EXECUTED", **metrics}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
