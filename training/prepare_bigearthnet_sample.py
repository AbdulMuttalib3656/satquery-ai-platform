"""Prepare a spatially blocked patch manifest from official BigEarthNet sample assets."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path("data/raw/bigearthnet_txt")
OUTPUT = Path("data/processed/bigearthnet_adapter")
IMAGE = ROOT / "official_s2_sample.png"
REFERENCE_MAP = ROOT / "official_reference_map.png"
GRID = 6


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    # Remove old crops so manifest is strictly clean
    for old in OUTPUT.glob("crop_*.png"):
        old.unlink()

    with Image.open(IMAGE) as image, Image.open(REFERENCE_MAP) as reference:
        source = image.convert("RGB")
        labels = np.asarray(reference.convert("RGBA"))[:, :, :3]
        width, height = source.size

    records: list[dict[str, object]] = []
    crop_w = width // GRID
    crop_h = height // GRID
    for row in range(GRID):
        for column in range(GRID):
            left = column * crop_w
            top = row * crop_h
            right = width if column == GRID - 1 else left + crop_w
            bottom = height if row == GRID - 1 else top + crop_h
            crop_labels, counts = np.unique(labels[top:bottom, left:right].reshape(-1, 3), axis=0, return_counts=True)
            dominant = crop_labels[int(np.argmax(counts))]
            purity = float(counts.max() / counts.sum())
            if purity < 0.5:
                continue
            crop_name = f"crop_r{row}_c{column}.png"
            source.crop((left, top, right, bottom)).save(OUTPUT / crop_name)
            label = "reference_map_class_" + "_".join(str(int(value)) for value in dominant)
            # Disjoint spatial block split: rows 0..3 train, rows 4..5 validation
            records.append({
                "image": str((OUTPUT / crop_name).as_posix()),
                "labels": [label],
                "split": "validation" if row >= 4 else "train",
                "row": row,
                "column": column,
                "source_image": str(IMAGE.as_posix()),
                "source_reference_map": str(REFERENCE_MAP.as_posix()),
                "reference_color_rgb": [int(value) for value in dominant],
                "dominant_class_purity": round(purity, 4),
            })

    if len({record["labels"][0] for record in records}) < 2:
        raise RuntimeError("The official reference map did not yield two crop classes.")
    manifest = OUTPUT / "adaptation.jsonl"
    manifest.write_text("\n".join(json.dumps(record) for record in records) + "\n", encoding="utf-8")
    metadata = {
        "dataset": "BigEarthNet official sample assets",
        "source_image": str(IMAGE.as_posix()),
        "source_reference_map": str(REFERENCE_MAP.as_posix()),
        "grid": f"{GRID}x{GRID}",
        "crop_count": len(records),
        "train_count": sum(record["split"] == "train" for record in records),
        "validation_count": sum(record["split"] == "validation" for record in records),
        "label_derivation": "dominant exact RGB class in official reference map crop (purity >= 0.50)",
        "semantic_label_names": False,
        "limitation": "Spatial patches originate from one official sample scene (row-blocked split); development adaptation experiment, not a multi-scene benchmark.",
    }
    (OUTPUT / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
