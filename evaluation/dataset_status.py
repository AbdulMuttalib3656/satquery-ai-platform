"""Report truthful local benchmark readiness from dataset manifests."""

from __future__ import annotations

import json
from pathlib import Path


def main() -> None:
    manifest_dir = Path("data/manifests")
    names = ("bigearthnet_txt", "vrsbench", "rsvqa", "cdvqa")
    print("DATASET STATUS REPORT")
    for name in names:
        manifest = json.loads((manifest_dir / f"{name}.json").read_text(encoding="utf-8"))
        print(json.dumps({
            "dataset": manifest["dataset_name"],
            "classification": manifest.get("classification", manifest.get("status")),
            "files_available": manifest.get("files_available", []),
            "files_missing": manifest.get("files_missing", []),
            "intended_use": manifest.get("intended_use"),
            "split_status": manifest.get("split_status"),
            "download_status": manifest.get("download_status"),
        }, indent=2))


if __name__ == "__main__":
    main()