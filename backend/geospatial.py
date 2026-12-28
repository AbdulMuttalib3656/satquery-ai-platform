from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .overlays import (
    extract_change_hotspots,
    generate_change_overlays,
    generate_multispectral_overlays,
    generate_optical_sar_overlays,
    generate_rgb_overlays,
)


def inspect_raster(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    size_bytes = file_path.stat().st_size if file_path.exists() else 0
    sha_prefix = hashlib.sha256(file_path.read_bytes()).hexdigest()[:12] if file_path.exists() and size_bytes <= 25 * 1024 * 1024 else None
    suffix = file_path.suffix.lower()
    if suffix in {".tif", ".tiff"}:
        import rasterio

        with rasterio.open(file_path) as dataset:
            bounds = [round(float(value), 4) for value in dataset.bounds]
            sample = dataset.read(1, out_dtype="float32")
            valid_mask = np.isfinite(sample)
            if dataset.nodata is not None:
                valid_mask &= sample != dataset.nodata
            valid_ratio = float(valid_mask.mean()) if sample.size else 0.0
            return {
                "format": "GeoTIFF",
                "width": dataset.width,
                "height": dataset.height,
                "bands": dataset.count,
                "dtype": dataset.dtypes[0],
                "crs": dataset.crs.to_string() if dataset.crs else None,
                "bounds": bounds,
                "resolution": [round(float(dataset.res[0]), 4), round(float(dataset.res[1]), 4)],
                "nodata": dataset.nodata,
                "valid_pixel_ratio": round(valid_ratio, 4),
                "size_bytes": size_bytes,
                "sha256": sha_prefix,
            }

    with Image.open(file_path) as image:
        return {
            "format": image.format or suffix.lstrip(".").upper(),
            "width": image.width,
            "height": image.height,
            "bands": len(image.getbands()),
            "dtype": "uint8",
            "crs": None,
            "bounds": None,
            "resolution": None,
            "nodata": None,
            "valid_pixel_ratio": 1.0,
            "size_bytes": size_bytes,
            "sha256": sha_prefix,
        }


def _read_array(path: str | Path) -> np.ndarray:
    file_path = Path(path)
    if file_path.suffix.lower() in {".tif", ".tiff"}:
        import rasterio

        with rasterio.open(file_path) as dataset:
            array = dataset.read(out_dtype="float32")
        return np.moveaxis(array, 0, -1)

    with Image.open(file_path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.float32)


def _to_display_rgb(array: np.ndarray) -> np.ndarray:
    if array.ndim == 2:
        p_lo, p_hi = np.percentile(array, [2, 98])
        norm = np.clip((array - p_lo) / max(p_hi - p_lo, 1e-5), 0.0, 1.0) * 255.0
        return np.stack([norm, norm, norm], axis=-1)
    if array.shape[-1] >= 4:
        # Sentinel-2 B02, B03, B04, B08 -> R=B04, G=B03, B=B02
        rgb = np.stack([array[..., 2], array[..., 1], array[..., 0]], axis=-1)
        out = np.zeros_like(rgb, dtype=np.float32)
        for ch in range(3):
            band = rgb[..., ch]
            p_lo, p_hi = np.percentile(band[np.isfinite(band)], [2, 98])
            out[..., ch] = np.clip((band - p_lo) / max(p_hi - p_lo, 1e-5), 0.0, 1.0) * 255.0
        return out
    rgb = array[..., :3]
    if rgb.max() > 255.0:
        p_lo, p_hi = np.percentile(rgb, [2, 98])
        return np.clip((rgb - p_lo) / max(p_hi - p_lo, 1e-5), 0.0, 1.0) * 255.0
    return np.clip(rgb, 0.0, 255.0)


def _mean_rgb(array: np.ndarray) -> tuple[float, float, float]:
    if array.ndim == 2:
        mean = float(array.mean())
        return mean, mean, mean
    channels = min(array.shape[-1], 3)
    means = array[..., :channels].mean(axis=(0, 1))
    values = [round(float(value), 2) for value in means]
    return tuple((values + [values[-1]] * 3)[:3])  # type: ignore[return-value]


def _box_from_mask(mask: np.ndarray) -> list[float] | None:
    rows, columns = np.where(mask)
    if not len(rows):
        return None
    height, width = mask.shape
    return [
        round(float(columns.min() / width), 4),
        round(float(rows.min() / height), 4),
        round(float(columns.max() / width), 4),
        round(float(rows.max() / height), 4),
    ]


def _resize_to(arr: np.ndarray, target_hw: tuple[int, int]) -> np.ndarray:
    th, tw = target_hw
    if arr.shape[0] == th and arr.shape[1] == tw:
        return arr
    rgb = np.uint8(np.clip(_to_display_rgb(arr), 0, 255))
    return np.asarray(Image.fromarray(rgb).resize((tw, th), Image.Resampling.BILINEAR), dtype=np.float32)


def _compute_s2_reflectance(band: np.ndarray) -> np.ndarray:
    """Convert Sentinel-2 L2A uint16 DN to non-negative surface reflectance.

    Earth Search / Copernicus assets occasionally omit the PB04+ +1000 DN offset
    (water pixels sit near DN 70–550). Subtracting 0.1 there yields negative
    reflectance and inverts NDWI/NDVI, so only apply the -0.1 offset when the
    lower tail actually lies above 1000 DN.
    """
    arr = band.astype(np.float32)
    finite = arr[np.isfinite(arr) & (arr > 0)]
    if finite.size and np.percentile(finite, 1) >= 1000.0:
        return np.clip(arr * 0.0001 - 0.1, 0.0, 2.0)
    if arr.max() > 1.5:
        return np.clip(arr / 10000.0, 0.0, 2.0)
    return np.clip(arr, 0.0, 2.0)


def _is_unsupported_query(query_text: str) -> bool:
    unsupported_terms = (
        "count ",
        "how many",
        "number of individual",
        "individual building",
        "individual buildings",
        "individual car",
        "individual cars",
        "exact location",
        "identify each",
        "school",
        "license plate",
    )
    return any(term in query_text for term in unsupported_terms)


def _classify_multispectral_pixels(red: np.ndarray, green: np.ndarray, blue: np.ndarray, nir: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict[str, Any]]:
    eps = 1e-5
    ndvi = (nir - red) / (nir + red + eps)
    ndwi = (green - nir) / (green + nir + eps)
    brightness = (red + green + blue) / 3.0

    valid = np.isfinite(red) & np.isfinite(green) & np.isfinite(blue) & np.isfinite(nir) & ((nir + red) > 0.02)
    landcover = np.zeros(ndvi.shape, dtype=np.uint8)  # 0 = bare/cloud/other
    water_mask = valid & (ndwi > 0.05) & (ndvi < 0.12)
    veg_mask = valid & (~water_mask) & (ndvi >= 0.25)
    built_mask = valid & (~water_mask) & (~veg_mask) & (ndvi < 0.20) & (brightness > 0.05) & (brightness < 0.45)

    landcover[water_mask] = 1
    landcover[veg_mask] = 2
    landcover[built_mask] = 3

    ndvi_valid = ndvi[valid]
    ndwi_valid = ndwi[valid]
    metrics = {
        "bands_used": ["B02", "B03", "B04", "B08"],
        "ndvi_mean": round(float(ndvi_valid.mean()), 4) if ndvi_valid.size else None,
        "ndvi_p10": round(float(np.percentile(ndvi_valid, 10)), 4) if ndvi_valid.size else None,
        "ndvi_p90": round(float(np.percentile(ndvi_valid, 90)), 4) if ndvi_valid.size else None,
        "ndwi_mean": round(float(ndwi_valid.mean()), 4) if ndwi_valid.size else None,
        "water_fraction": round(float(water_mask.mean()), 4),
        "vegetation_fraction": round(float(veg_mask.mean()), 4),
        "built_up_fraction": round(float(built_mask.mean()), 4),
        "bare_or_cloud_fraction": round(float((landcover == 0).mean()), 4),
        "valid_pixel_fraction": round(float(valid.mean()), 4),
    }
    return ndvi, ndwi, landcover, metrics


def _classify_rgb_pixels(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    norm = np.clip(rgb, 0.0, 255.0) / 255.0
    r, g, b = norm[..., 0], norm[..., 1], norm[..., 2]
    total = r + g + b + 1e-5
    exg = (2.0 * g - r - b) / total
    luma = 0.299 * r + 0.587 * g + 0.114 * b

    landcover = np.zeros(luma.shape, dtype=np.uint8)  # 0 = open / bare
    veg_mask = (exg >= 0.06) & (g > r * 1.02)
    water_shadow_mask = (~veg_mask) & (luma <= 0.28)
    built_mask = (~veg_mask) & (~water_shadow_mask) & (luma >= 0.52) & (np.abs(r - g) < 0.12) & (np.abs(g - b) < 0.12)
    landcover[water_shadow_mask] = 1
    landcover[veg_mask] = 2
    landcover[built_mask] = 3

    metrics = {
        "index_type": "RGB_ExG_proxy",
        "exg_mean": round(float(exg.mean()), 4),
        "luminance_mean": round(float(luma.mean()), 4),
        "vegetation_proxy_fraction": round(float(veg_mask.mean()), 4),
        "water_shadow_proxy_fraction": round(float(water_shadow_mask.mean()), 4),
        "bright_built_proxy_fraction": round(float(built_mask.mean()), 4),
        "open_bare_proxy_fraction": round(float((landcover == 0).mean()), 4),
    }
    return exg, landcover, metrics


def analyze_real_images(
    task: str,
    query: str,
    image_paths: list[str],
    use_adapted_model: bool = False,
    artifact_dir: Path | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    arrays = [_read_array(path) for path in image_paths]
    metadata = [inspect_raster(path) for path in image_paths]
    ingest_ms = int(round((time.perf_counter() - t0) * 1000))

    query_text = query.lower()
    stage_timings: list[dict[str, Any]] = [
        {"stage": "raster_ingestion", "duration_ms": ingest_ms, "summary": f"Decoded {len(image_paths)} raster input(s) and extracted metadata."},
    ]

    if _is_unsupported_query(query_text):
        return {
            "answer": (
                "Unsupported query: the local raster baseline does not perform individual object "
                "counting or instance-level identification. Supported queries include scene-level "
                "spectral statistics (NDVI/NDWI), land-cover composition, bi-temporal change maps, "
                "and optical–SAR cross-modal comparison."
            ),
            "evidence": [{
                "evidence_id": "ev_unsupported_01",
                "type": "statistic",
                "geometry": None,
                "label": "Capability boundary refusal",
                "source_tool": "capability_guard",
                "confidence": 1.0,
                "safe_display": {"supported_scope": ["spectral_indices", "land_cover_composition", "bi_temporal_change", "optical_sar_fusion"]},
            }],
            "visual_outputs": [],
            "metadata": metadata,
            "metrics": {"refused": True, "reason": "instance_level_query"},
            "analysis_mode": "unsupported_capability",
            "confidence_score": 0.0,
            "stage_timings": stage_timings,
        }

    # --- BI-TEMPORAL CHANGE ANALYSIS ---
    if task == "change_vqa" and len(arrays) == 2:
        t_an = time.perf_counter()
        first_rgb = _to_display_rgb(arrays[0])
        second_rgb = _resize_to(arrays[1], (first_rgb.shape[0], first_rgb.shape[1]))

        diff_per_ch = np.abs(first_rgb - second_rgb)
        difference = diff_per_ch.mean(axis=-1)
        mean_delta = float(difference.mean())
        p95_delta = float(np.percentile(difference, 95))
        threshold = max(12.0, float(mean_delta + difference.std()))
        mask = difference >= threshold
        changed_fraction = float(mask.mean())

        # Vegetation proxy delta between T1 and T2 (ExG)
        def _exg_mean(rgb_arr: np.ndarray) -> float:
            n = rgb_arr / 255.0
            return float(((2.0 * n[..., 1] - n[..., 0] - n[..., 2]) / (n[..., 0] + n[..., 1] + n[..., 2] + 1e-5)).mean())

        veg_delta = _exg_mean(second_rgb) - _exg_mean(first_rgb)
        channel_deltas = {
            "red": round(float(second_rgb[..., 0].mean() - first_rgb[..., 0].mean()), 2),
            "green": round(float(second_rgb[..., 1].mean() - first_rgb[..., 1].mean()), 2),
            "blue": round(float(second_rgb[..., 2].mean() - first_rgb[..., 2].mean()), 2),
        }
        hotspots = extract_change_hotspots(mask, difference, max_hotspots=5)
        box = _box_from_mask(mask)
        analyze_ms = int(round((time.perf_counter() - t_an) * 1000))
        stage_timings.append({
            "stage": "change_detection",
            "duration_ms": analyze_ms,
            "summary": f"Computed pixel delta, adaptive threshold ({threshold:.1f}), and {len(hotspots)} spatial hotspot(s).",
        })

        visuals: list[dict[str, Any]] = []
        if artifact_dir is not None:
            t_ov = time.perf_counter()
            visuals = generate_change_overlays(first_rgb, second_rgb, difference, mask, hotspots, artifact_dir)
            ov_ms = int(round((time.perf_counter() - t_ov) * 1000))
            stage_timings.append({
                "stage": "overlay_generation",
                "duration_ms": ov_ms,
                "summary": f"Rendered {len(visuals)} change visualization overlay(s).",
            })

        veg_trend = (
            "increase in green vegetation signal"
            if veg_delta > 0.015
            else "decrease in green vegetation signal"
            if veg_delta < -0.015
            else "minor shift in spectral tone"
        )
        hotspot_phrase = (
            f"across {len(hotspots)} concentrated hotspot region(s)"
            if hotspots
            else "diffusely across the aligned scene"
        )
        answer = (
            f"Measurable pixel change covers {changed_fraction:.1%} of the aligned footprint "
            f"(mean Δ={mean_delta:.1f}, p95 Δ={p95_delta:.1f}, adaptive threshold={threshold:.1f}), "
            f"{hotspot_phrase}. Relative ExG shifts by {veg_delta:+.3f}, indicating a {veg_trend}."
        )
        evidence: list[dict[str, Any]] = [
            {
                "evidence_id": "ev_real_change_01",
                "type": "bbox" if box else "statistic",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]], [box[0], box[1]]]],
                } if box else None,
                "label": f"Observed pixel change across {changed_fraction:.1%} of the aligned footprint",
                "source_tool": "real_pixel_change_adapter",
                "confidence": round(min(0.95, max(0.58, 0.58 + changed_fraction)), 3),
                "safe_display": {
                    "threshold": round(threshold, 2),
                    "mean_delta": round(mean_delta, 2),
                    "p95_delta": round(p95_delta, 2),
                    "vegetation_exg_delta": round(veg_delta, 4),
                    "channel_deltas": channel_deltas,
                },
            }
        ]
        for hs in hotspots:
            bx0, by0, bx1, by1 = hs["bbox"]
            evidence.append({
                "evidence_id": f"ev_{hs['id']}",
                "type": "bbox",
                "geometry": {"type": "Polygon", "coordinates": [[[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1], [bx0, by0]]]},
                "label": f"Hotspot {hs['id'].split('_')[-1]} ({hs['severity']}): {hs['area_fraction'] * 100:.1f}% area, Δ={hs['mean_delta']:.1f}",
                "source_tool": "hotspot_extractor",
                "confidence": round(min(0.94, max(0.60, hs["mean_delta"] / 60.0)), 3),
                "safe_display": hs,
            })

        metrics = {
            "changed_fraction": round(changed_fraction, 4),
            "mean_delta": round(mean_delta, 2),
            "p95_delta": round(p95_delta, 2),
            "threshold": round(threshold, 2),
            "vegetation_exg_delta": round(veg_delta, 4),
            "hotspot_count": len(hotspots),
            "hotspots": hotspots,
            "channel_deltas": channel_deltas,
        }
        conf_score = round(min(0.92, max(0.60, 0.60 + changed_fraction * 0.9)), 3)
        return {
            "answer": answer,
            "evidence": evidence,
            "visual_outputs": visuals,
            "metadata": metadata,
            "metrics": metrics,
            "analysis_mode": "real_pixel_difference",
            "confidence_score": conf_score,
            "stage_timings": stage_timings,
        }

    # --- OPTICAL + SAR CROSS-MODAL FUSION ---
    if task == "optical_sar_analysis" and len(arrays) == 2:
        t_an = time.perf_counter()
        opt_rgb = _to_display_rgb(arrays[0])
        sar_aligned = _resize_to(arrays[1], (opt_rgb.shape[0], opt_rgb.shape[1]))
        sar_gray = sar_aligned.mean(axis=-1) if sar_aligned.ndim == 3 else sar_aligned
        visuals = []
        if artifact_dir is not None:
            visuals, fusion_metrics = generate_optical_sar_overlays(opt_rgb, sar_gray, artifact_dir)
        else:
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as tmp:
                _, fusion_metrics = generate_optical_sar_overlays(opt_rgb, sar_gray, Path(tmp))
        analyze_ms = int(round((time.perf_counter() - t_an) * 1000))
        stage_timings.append({
            "stage": "optical_sar_fusion",
            "duration_ms": analyze_ms,
            "summary": "Computed speckle-filtered SAR backscatter, optical ExG proxy, and cross-modal correlation.",
        })

        answer = (
            f"Co-registered optical + SAR fusion processed ({fusion_metrics['aligned_shape'][1]}×{fusion_metrics['aligned_shape'][0]}). "
            f"High-backscatter built-up candidates cover {fusion_metrics['built_up_candidate_fraction']:.1%}, "
            f"smooth/low-SAR water candidates cover {fusion_metrics['water_candidate_fraction']:.1%}, "
            f"and optical vegetation proxy covers {fusion_metrics['vegetation_proxy_fraction']:.1%} "
            f"(cross-modal correlation r={fusion_metrics['cross_modal_correlation']:+.3f}, speckle CV={fusion_metrics['speckle_cv']:.3f})."
        )
        evidence = [
            {
                "evidence_id": "ev_fusion_01",
                "type": "statistic",
                "geometry": None,
                "label": "Cross-modal optical–SAR fusion statistics",
                "source_tool": "optical_sar_fusion_baseline",
                "confidence": 0.72,
                "safe_display": fusion_metrics,
            },
            {
                "evidence_id": "ev_fusion_02",
                "type": "raster_overlay",
                "geometry": None,
                "label": f"Built-up proxy ({fusion_metrics['built_up_candidate_fraction']:.1%}) and water proxy ({fusion_metrics['water_candidate_fraction']:.1%})",
                "source_tool": "speckle_filtered_sar_analyzer",
                "confidence": 0.70,
                "safe_display": {"built_up_rule": "normalized SAR >= 0.68", "water_rule": "normalized SAR <= 0.28 and optical luma <= 0.48"},
            },
        ]
        return {
            "answer": answer,
            "evidence": evidence,
            "visual_outputs": visuals,
            "metadata": metadata,
            "metrics": fusion_metrics,
            "analysis_mode": "real_optical_sar_fusion",
            "confidence_score": 0.72,
            "stage_timings": stage_timings,
        }

    # --- SINGLE-IMAGE MULTISPECTRAL / RGB ANALYSIS ---
    t_an = time.perf_counter()
    means = [_mean_rgb(array) for array in arrays]
    primary = arrays[0]
    is_multispectral = primary.ndim == 3 and primary.shape[-1] >= 4
    visuals = []
    spectral_context: dict[str, Any] = {}

    if is_multispectral:
        blue = _compute_s2_reflectance(primary[..., 0])
        green = _compute_s2_reflectance(primary[..., 1])
        red = _compute_s2_reflectance(primary[..., 2])
        nir = _compute_s2_reflectance(primary[..., 3])
        ndvi, ndwi, landcover, spectral_context = _classify_multispectral_pixels(red, green, blue, nir)
        if artifact_dir is not None:
            visuals = generate_multispectral_overlays(red, green, blue, nir, ndvi, ndwi, landcover, artifact_dir)
        dominant_candidates = {
            "vegetation": spectral_context["vegetation_fraction"],
            "water": spectral_context["water_fraction"],
            "built-up/impervious": spectral_context["built_up_fraction"],
            "bare/cloud/other": spectral_context["bare_or_cloud_fraction"],
        }
        dominant_class = max(dominant_candidates, key=dominant_candidates.get)  # type: ignore[arg-type]
        scene = f"{dominant_class}-dominant multispectral"
        tool = "sentinel2_spectral_statistics"
        analyze_ms = int(round((time.perf_counter() - t_an) * 1000))
        stage_timings.append({
            "stage": "spectral_analysis",
            "duration_ms": analyze_ms,
            "summary": f"Computed reflectance-calibrated NDVI/NDWI and 4-class land-cover fractions across {primary.shape[1]}×{primary.shape[0]} px.",
        })
    else:
        rgb = _to_display_rgb(primary)
        exg, landcover, spectral_context = _classify_rgb_pixels(rgb)
        if artifact_dir is not None:
            visuals = generate_rgb_overlays(rgb, exg, landcover, artifact_dir)
        r_m, g_m, b_m = means[0]
        if g_m > r_m * 1.1 and g_m > b_m * 1.05:
            scene = "vegetation-dominant"
        elif r_m > b_m * 1.2:
            scene = "warm-toned built or bare-ground"
        else:
            scene = "mixed spectral"
        tool = "real_scene_captioner" if ("caption" in query_text or task == "captioning") else "real_scene_vqa_baseline"
        analyze_ms = int(round((time.perf_counter() - t_an) * 1000))
        stage_timings.append({
            "stage": "spectral_analysis",
            "duration_ms": analyze_ms,
            "summary": f"Computed RGB ExG proxy and coarse tonal composition across {metadata[0]['width']}×{metadata[0]['height']} px.",
        })

    learned_output: dict[str, Any] | None = None
    if use_adapted_model:
        from .adaptation import predict

        learned_output = predict(image_paths[0])

    # Specific honesty guard only for RGB queries demanding exact water/built-up localization without multispectral bands
    if (
        not is_multispectral
        and task != "optical_sar_analysis"
        and any(term in query_text for term in ("exact water", "exact built", "locate", "highlight where", "bounding box"))
    ):
        return {
            "answer": (
                "Unsupported query: exact object or polygon localization requires a trained grounding "
                "model or multispectral NIR/SWIR bands. The current RGB raster baseline reports "
                "scene-level spectral composition and tonal proxy maps."
            ),
            "evidence": [{
                "evidence_id": "ev_unsupported_02",
                "type": "statistic",
                "geometry": None,
                "label": "Capability boundary",
                "source_tool": "capability_guard",
                "confidence": 1.0,
                "safe_display": {"supported_scope": "scene-level spectral statistics and pixel differences"},
            }],
            "visual_outputs": visuals,
            "metadata": metadata,
            "metrics": spectral_context,
            "analysis_mode": "unsupported_capability",
            "confidence_score": 0.0,
            "stage_timings": stage_timings,
        }

    if is_multispectral:
        answer = (
            f"Sentinel-2 multispectral scene ({metadata[0]['width']}×{metadata[0]['height']} px, "
            f"{metadata[0]['bands']} bands, {metadata[0]['crs'] or 'unknown CRS'}): "
            f"mean NDVI={spectral_context['ndvi_mean']:.3f}, mean NDWI={spectral_context['ndwi_mean']:.3f}. "
            f"Estimated spectral cover — water {spectral_context['water_fraction']:.1%}, "
            f"vegetation {spectral_context['vegetation_fraction']:.1%}, "
            f"built-up/impervious {spectral_context['built_up_fraction']:.1%}, "
            f"bare/cloud/other {spectral_context['bare_or_cloud_fraction']:.1%}."
        )
    elif "vegetation" in query_text or "land-cover" in query_text or "land cover" in query_text:
        answer = (
            f"The measured scene-level signal is {scene} (RGB ExG proxy={spectral_context['exg_mean']:+.3f}). "
            f"Coarse tonal breakdown: vegetation-like {spectral_context['vegetation_proxy_fraction']:.1%}, "
            f"water/shadow-like {spectral_context['water_shadow_proxy_fraction']:.1%}, "
            f"bright/built-like {spectral_context['bright_built_proxy_fraction']:.1%}, "
            f"open/bare {spectral_context['open_bare_proxy_fraction']:.1%}."
        )
    else:
        answer = (
            f"The uploaded remote-sensing image exhibits a {scene} appearance at "
            f"{metadata[0]['width']}×{metadata[0]['height']} pixels "
            f"(RGB ExG proxy={spectral_context['exg_mean']:+.3f}, mean luminance={spectral_context['luminance_mean']:.2f})."
        )

    if learned_output:
        top_pred = learned_output["predictions"][0]
        answer = f"{answer} Adapted spectral classifier top class: {top_pred['label']} ({top_pred['score']:.2f})."

    evidence = [{
        "evidence_id": "ev_real_scene_01",
        "type": "statistic",
        "geometry": None,
        "label": f"Measured scene statistics: {scene}",
        "source_tool": tool,
        "confidence": 0.78 if is_multispectral else 0.68,
        "safe_display": {"mean_rgb": means, **spectral_context},
    }]
    if learned_output:
        evidence.insert(0, {
            "evidence_id": "ev_adapted_model_01",
            "type": "statistic",
            "geometry": None,
            "label": "Adapted BigEarthNet spectral prediction",
            "source_tool": "bigearthnet_spectral_adapter",
            "confidence": float(learned_output["predictions"][0]["score"]),
            "safe_display": learned_output,
        })

    return {
        "answer": answer,
        "evidence": evidence,
        "visual_outputs": visuals,
        "metadata": metadata,
        "metrics": spectral_context,
        "analysis_mode": "real_multispectral_analysis" if is_multispectral else "real_pixel_statistics",
        "confidence_score": 0.78 if is_multispectral else 0.68,
        "stage_timings": stage_timings,
    }
