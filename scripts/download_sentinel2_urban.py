from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds


ITEM_ID = "S2A_18TWL_20260918_1_L2A"
ACQUISITION_DATE = "2026-09-18T16:02:00.453000Z"
CLOUD_COVER = 8.35842
LOCATION = "New York City, USA"
CROP_BOUNDS = (-74.005, 40.725, -73.955, 40.775)
OUTPUT_DIR = Path("data/raw/sentinel2_urban")
PREVIEW_PATH = Path("frontend/demo-assets/sentinel2-urban-true-color.png")

ASSETS = {
    "B02": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B02.tif",
    "B03": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B03.tif",
    "B04": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B04.tif",
    "B08": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B08.tif",
    "B11": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B11.tif",
    "B12": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/B12.tif",
    "SCL": "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/18/T/WL/2026/9/S2A_18TWL_20260918_1_L2A/SCL.tif",
}


def write_crop(name: str, href: str) -> tuple[np.ndarray, dict[str, object]]:
    with rasterio.open(href) as source:
        source_bounds = transform_bounds("EPSG:4326", source.crs, *CROP_BOUNDS)
        window = from_bounds(*source_bounds, transform=source.transform)
        window = window.round_offsets().round_lengths()
        array = source.read(1, window=window)
        transform = source.window_transform(window)
        profile = source.profile.copy()
        profile.update(
            driver="GTiff",
            height=array.shape[0],
            width=array.shape[1],
            count=1,
            transform=transform,
            compress="deflate",
            tiled=True,
        )
        output_path = OUTPUT_DIR / f"{name}.tif"
        with rasterio.open(output_path, "w", **profile) as target:
            target.write(array, 1)
        return array, {
            "file": str(output_path),
            "source": href,
            "band": name,
            "width": array.shape[1],
            "height": array.shape[0],
            "crs": source.crs.to_string() if source.crs else None,
            "transform": list(transform),
            "resolution": [float(source.res[0]), float(source.res[1])],
            "dtype": str(array.dtype),
            "nodata": source.nodata,
            "min": int(array.min()),
            "max": int(array.max()),
            "representative_mean": float(array[array != source.nodata].mean()) if source.nodata in array else float(array.mean()),
        }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {}
    band_metadata: dict[str, dict[str, object]] = {}
    for band in ("B02", "B03", "B04", "B08", "B11", "B12", "SCL"):
        arrays[band], band_metadata[band] = write_crop(band, ASSETS[band])

    with rasterio.open(OUTPUT_DIR / "B04.tif") as red_source:
        profile = red_source.profile.copy()
        profile.update(count=4, compress="deflate", tiled=True)
        with rasterio.open(OUTPUT_DIR / "urban-multispectral.tif", "w", **profile) as target:
            for index, band in enumerate(("B02", "B03", "B04", "B08"), start=1):
                target.write(arrays[band], index)
                target.set_band_description(index, band)

    reflectance = {
        band: arrays[band].astype(np.float32) * 0.0001 - 0.1
        for band in ("B02", "B03", "B04", "B08")
    }
    rgb = np.stack([reflectance["B04"], reflectance["B03"], reflectance["B02"]], axis=-1)
    rgb = np.clip(2.5 * rgb, 0.0, 1.0)
    Image.fromarray(np.uint8(rgb * 255), mode="RGB").save(PREVIEW_PATH)

    metadata = {
        "source": "AWS Registry of Open Data / Element 84 Earth Search",
        "stac_url": "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/S2A_18TWL_20260918_1_L2A",
        "collection": "sentinel-2-l2a",
        "item_id": ITEM_ID,
        "acquisition_date": ACQUISITION_DATE,
        "location": LOCATION,
        "cloud_cover": CLOUD_COVER,
        "crop_bounds_wgs84": CROP_BOUNDS,
        "rgb_formula": "R=B04, G=B03, B=B02; reflectance = DN * 0.0001 - 0.1",
        "bands": band_metadata,
        "analysis_file": str(OUTPUT_DIR / "urban-multispectral.tif"),
        "preview_file": str(PREVIEW_PATH),
    }
    (OUTPUT_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()