from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


def _percentile_stretch(arr: np.ndarray, low: float = 2.0, high: float = 98.0) -> np.ndarray:
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return np.zeros_like(arr, dtype=np.float32)
    p_low, p_high = np.percentile(finite, [low, high])
    if p_high <= p_low + 1e-6:
        return np.zeros_like(arr, dtype=np.float32)
    return np.clip((arr - p_low) / (p_high - p_low), 0.0, 1.0).astype(np.float32)


def _apply_colormap(norm: np.ndarray, stops: list[tuple[float, tuple[int, int, int]]]) -> np.ndarray:
    out = np.zeros((*norm.shape, 3), dtype=np.float32)
    clipped = np.clip(norm, 0.0, 1.0)
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        mask = (clipped >= t0) & (clipped <= t1 if idx == len(stops) - 2 else clipped < t1)
        if not np.any(mask):
            continue
        alpha = (clipped[mask] - t0) / max(t1 - t0, 1e-6)
        for ch in range(3):
            out[..., ch][mask] = c0[ch] * (1.0 - alpha) + c1[ch] * alpha
    return np.uint8(np.clip(out, 0, 255))


def _save_png(rgb: np.ndarray, path: Path, max_side: int = 960) -> tuple[int, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(np.uint8(np.clip(rgb, 0, 255)), mode="RGB")
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
    img.save(path, format="PNG", optimize=True)
    return img.size


def _box_filter(arr: np.ndarray, radius: int = 1) -> np.ndarray:
    """Fast pure-numpy box filter for SAR speckle suppression."""
    pad = radius
    padded = np.pad(arr.astype(np.float32), pad, mode="edge")
    size = 2 * radius + 1
    out = np.zeros_like(arr, dtype=np.float32)
    for dy in range(size):
        for dx in range(size):
            out += padded[dy : dy + arr.shape[0], dx : dx + arr.shape[1]]
    return out / float(size * size)


def extract_change_hotspots(
    mask: np.ndarray,
    diff_map: np.ndarray,
    max_hotspots: int = 5,
    grid_size: int = 48,
) -> list[dict[str, Any]]:
    """Extract distinct spatial change hotspots via 4-connected BFS on a downsampled grid."""
    h, w = mask.shape
    gh = min(grid_size, h)
    gw = min(grid_size, w)
    # Downsample mask & diff by pooling
    row_edges = np.linspace(0, h, gh + 1, dtype=int)
    col_edges = np.linspace(0, w, gw + 1, dtype=int)
    grid_mask = np.zeros((gh, gw), dtype=bool)
    grid_diff = np.zeros((gh, gw), dtype=np.float32)
    for r in range(gh):
        r0, r1 = row_edges[r], max(row_edges[r] + 1, row_edges[r + 1])
        for c in range(gw):
            c0, c1 = col_edges[c], max(col_edges[c] + 1, col_edges[c + 1])
            patch_m = mask[r0:r1, c0:c1]
            patch_d = diff_map[r0:r1, c0:c1]
            frac = float(patch_m.mean())
            if frac >= 0.25:
                grid_mask[r, c] = True
                grid_diff[r, c] = float(patch_d.mean())

    visited = np.zeros_like(grid_mask, dtype=bool)
    components: list[dict[str, Any]] = []
    for r in range(gh):
        for c in range(gw):
            if not grid_mask[r, c] or visited[r, c]:
                continue
            queue: deque[tuple[int, int]] = deque([(r, c)])
            visited[r, c] = True
            cells: list[tuple[int, int]] = []
            while queue:
                cr, cc = queue.popleft()
                cells.append((cr, cc))
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nr, nc = cr + dr, cc + dc
                    if 0 <= nr < gh and 0 <= nc < gw and grid_mask[nr, nc] and not visited[nr, nc]:
                        visited[nr, nc] = True
                        queue.append((nr, nc))
            if len(cells) < 2:
                continue
            rows = [cell[0] for cell in cells]
            cols = [cell[1] for cell in cells]
            x0 = float(min(cols) / gw)
            y0 = float(min(rows) / gh)
            x1 = float((max(cols) + 1) / gw)
            y1 = float((max(rows) + 1) / gh)
            area_frac = float(len(cells) / (gh * gw))
            intensity = float(np.mean([grid_diff[cr, cc] for cr, cc in cells]))
            cx = float((x0 + x1) / 2.0)
            cy = float((y0 + y1) / 2.0)
            severity = "high" if area_frac >= 0.04 or intensity >= 40.0 else "medium" if area_frac >= 0.015 or intensity >= 24.0 else "low"
            components.append({
                "id": f"hotspot_{len(components) + 1:02d}",
                "bbox": [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)],
                "centroid": [round(cx, 4), round(cy, 4)],
                "area_fraction": round(area_frac, 4),
                "mean_delta": round(intensity, 2),
                "severity": severity,
                "cell_count": len(cells),
            })

    components.sort(key=lambda item: (item["area_fraction"], item["mean_delta"]), reverse=True)
    top = components[:max_hotspots]
    for idx, item in enumerate(top, start=1):
        item["id"] = f"hotspot_{idx:02d}"
    return top


def generate_change_overlays(
    t1_rgb: np.ndarray,
    t2_rgb: np.ndarray,
    diff_map: np.ndarray,
    mask: np.ndarray,
    hotspots: list[dict[str, Any]],
    out_dir: Path,
) -> list[dict[str, Any]]:
    """Generate change magnitude heatmap (with hotspot boxes) and T2 overlay mask."""
    del t1_rgb  # reserved for future side-by-side composite
    norm_diff = _percentile_stretch(diff_map, 5.0, 99.0)
    heatmap_stops = [
        (0.0, (15, 22, 30)),
        (0.28, (30, 62, 92)),
        (0.55, (210, 153, 34)),
        (0.80, (229, 102, 54)),
        (1.0, (240, 225, 195)),
    ]
    heatmap_rgb = _apply_colormap(norm_diff, heatmap_stops)

    heatmap_img = Image.fromarray(heatmap_rgb, mode="RGB")
    draw = ImageDraw.Draw(heatmap_img)
    w, h = heatmap_img.size
    for hs in hotspots:
        x0, y0, x1, y1 = hs["bbox"]
        px0, py0, px1, py1 = int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)
        color = (229, 83, 75) if hs["severity"] == "high" else (210, 153, 34) if hs["severity"] == "medium" else (57, 160, 237)
        draw.rectangle([px0, py0, px1, py1], outline=color, width=max(2, w // 280))
        tag = f"#{hs['id'].split('_')[-1]} {hs['area_fraction'] * 100:.1f}%"
        draw.rectangle([px0, max(0, py0 - 16), min(w, px0 + len(tag) * 7 + 8), max(16, py0)], fill=color)
        draw.text((px0 + 4, max(1, py0 - 14)), tag, fill=(15, 20, 25))
    heatmap_path = out_dir / "change_heatmap.png"
    _save_png(np.asarray(heatmap_img), heatmap_path)

    base = np.clip(t2_rgb, 0, 255).astype(np.float32)
    overlay = base.copy()
    accent = np.array([229, 83, 75], dtype=np.float32)
    overlay[mask] = overlay[mask] * 0.42 + accent * 0.58
    mask_path = out_dir / "change_mask.png"
    _save_png(overlay, mask_path)

    return [
        {
            "id": "vis_change_heatmap",
            "type": "raster_overlay",
            "filename": "change_heatmap.png",
            "legend": "Spectral change magnitude (slate=stable, amber=moderate, red/white=strong)",
            "metadata": {"hotspots_drawn": len(hotspots)},
        },
        {
            "id": "vis_change_mask",
            "type": "raster_overlay",
            "filename": "change_mask.png",
            "legend": "Detected change mask overlaid on T2 observation",
            "metadata": {"changed_fraction": round(float(mask.mean()), 4)},
        },
    ]


def generate_multispectral_overlays(
    red: np.ndarray,
    green: np.ndarray,
    blue: np.ndarray,
    nir: np.ndarray,
    ndvi: np.ndarray,
    ndwi: np.ndarray,
    landcover: np.ndarray,
    out_dir: Path,
) -> list[dict[str, Any]]:
    """Generate true-color, NDVI, NDWI, and 4-class spectral land-cover maps."""
    tc_r = _percentile_stretch(red)
    tc_g = _percentile_stretch(green)
    tc_b = _percentile_stretch(blue)
    true_color = np.stack([tc_r, tc_g, tc_b], axis=-1) * 255.0
    _save_png(true_color, out_dir / "true_color.png")

    ndvi_norm = np.clip((ndvi + 0.25) / 1.0, 0.0, 1.0)
    ndvi_stops = [
        (0.0, (24, 52, 86)),
        (0.25, (105, 114, 122)),
        (0.45, (194, 168, 120)),
        (0.68, (108, 178, 92)),
        (1.0, (22, 108, 52)),
    ]
    _save_png(_apply_colormap(ndvi_norm, ndvi_stops), out_dir / "ndvi_map.png")

    ndwi_norm = np.clip((ndwi + 0.45) / 0.9, 0.0, 1.0)
    ndwi_stops = [
        (0.0, (66, 56, 48)),
        (0.45, (112, 118, 120)),
        (0.62, (74, 144, 196)),
        (1.0, (14, 68, 138)),
    ]
    _save_png(_apply_colormap(ndwi_norm, ndwi_stops), out_dir / "ndwi_map.png")

    # Land-cover class palette: 0=other/bare, 1=water, 2=vegetation, 3=built-up/impervious
    palette = np.array(
        [
            [148, 134, 112],  # bare / bright / cloud
            [36, 118, 190],   # water
            [56, 158, 78],    # vegetation
            [196, 108, 72],   # built-up / impervious
        ],
        dtype=np.uint8,
    )
    lc_rgb = palette[np.clip(landcover, 0, 3)]
    _save_png(lc_rgb, out_dir / "landcover_map.png")

    # Unused parameter guard for static linters
    _ = nir

    return [
        {
            "id": "vis_true_color",
            "type": "image",
            "filename": "true_color.png",
            "legend": "Sentinel-2 natural-color composite (B04/B03/B02, 2–98% stretch)",
            "metadata": {"bands": ["B04", "B03", "B02"]},
        },
        {
            "id": "vis_ndvi",
            "type": "raster_overlay",
            "filename": "ndvi_map.png",
            "legend": "NDVI = (B08 − B04) / (B08 + B04): blue=water/low, tan=urban/bare, green=vegetation",
            "metadata": {"index": "NDVI", "range": [-0.25, 0.75]},
        },
        {
            "id": "vis_ndwi",
            "type": "raster_overlay",
            "filename": "ndwi_map.png",
            "legend": "NDWI = (B03 − B08) / (B03 + B08): blue=surface water",
            "metadata": {"index": "NDWI", "range": [-0.45, 0.45]},
        },
        {
            "id": "vis_landcover",
            "type": "raster_overlay",
            "filename": "landcover_map.png",
            "legend": "Spectral classification: blue=water, green=vegetation, copper=built-up, tan=bare/cloud",
            "metadata": {"classes": ["bare_cloud", "water", "vegetation", "built_up"]},
        },
    ]


def generate_rgb_overlays(rgb: np.ndarray, exg: np.ndarray, landcover: np.ndarray, out_dir: Path) -> list[dict[str, Any]]:
    """Generate RGB Excess-Green vegetation proxy and coarse tonal land-cover overlay."""
    exg_norm = _percentile_stretch(exg, 2.0, 98.0)
    stops = [
        (0.0, (46, 56, 72)),
        (0.35, (124, 118, 108)),
        (0.65, (142, 182, 104)),
        (1.0, (34, 128, 62)),
    ]
    _save_png(_apply_colormap(exg_norm, stops), out_dir / "spectral_index_map.png")

    palette = np.array(
        [
            [154, 140, 118],  # bare / open
            [42, 106, 174],   # dark / shadow / water-like
            [56, 158, 78],    # vegetation-like
            [196, 124, 80],   # bright / built-like
        ],
        dtype=np.uint8,
    )
    lc_rgb = palette[np.clip(landcover, 0, 3)]
    blended = np.clip(rgb * 0.35 + lc_rgb.astype(np.float32) * 0.65, 0, 255)
    _save_png(blended, out_dir / "landcover_proxy.png")

    return [
        {
            "id": "vis_rgb_index",
            "type": "raster_overlay",
            "filename": "spectral_index_map.png",
            "legend": "RGB Excess-Green proxy (2G−R−B)/(R+G+B); visual cue only, not NIR NDVI",
            "metadata": {"index": "ExG_proxy"},
        },
        {
            "id": "vis_landcover_proxy",
            "type": "raster_overlay",
            "filename": "landcover_proxy.png",
            "legend": "Coarse tonal map: blue=water/shadow, green=vegetation, copper=bright/built, tan=open",
            "metadata": {"classes": ["open_bare", "water_shadow", "vegetation", "bright_built"]},
        },
    ]


def generate_optical_sar_overlays(
    optical_rgb: np.ndarray,
    sar_gray: np.ndarray,
    out_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate speckle-suppressed SAR backscatter map and cross-modal fusion composite."""
    sar_smooth = _box_filter(sar_gray, radius=1)
    sar_norm = _percentile_stretch(sar_smooth, 2.0, 98.0)
    sar_rgb = np.stack([sar_norm, sar_norm, sar_norm], axis=-1) * 255.0
    _save_png(sar_rgb, out_dir / "sar_backscatter.png")

    opt_norm = optical_rgb.astype(np.float32) / 255.0
    r_ch = opt_norm[..., 0]
    g_ch = opt_norm[..., 1]
    b_ch = opt_norm[..., 2]
    opt_luma = 0.299 * r_ch + 0.587 * g_ch + 0.114 * b_ch
    exg = (2.0 * g_ch - r_ch - b_ch) / (r_ch + g_ch + b_ch + 1e-5)
    veg_mask = np.clip((exg + 0.05) * 3.0, 0.0, 1.0)
    water_proxy = np.clip((0.35 - sar_norm) / 0.35, 0.0, 1.0) * np.clip((0.55 - opt_luma) / 0.55, 0.0, 1.0)
    built_proxy = np.clip((sar_norm - 0.60) / 0.40, 0.0, 1.0)

    fusion_rgb = np.stack(
        [
            np.clip(opt_luma * 0.35 + built_proxy * 0.85, 0.0, 1.0),
            np.clip(opt_luma * 0.30 + veg_mask * 0.72, 0.0, 1.0),
            np.clip(opt_luma * 0.30 + water_proxy * 0.90, 0.0, 1.0),
        ],
        axis=-1,
    ) * 255.0
    _save_png(fusion_rgb, out_dir / "fusion_overlay.png")

    # Cross-modal correlation and statistics
    opt_flat = opt_luma.reshape(-1)
    sar_flat = sar_smooth.reshape(-1)
    if opt_flat.std() > 1e-5 and sar_flat.std() > 1e-5:
        corr = float(np.corrcoef(opt_flat, sar_flat)[0, 1])
    else:
        corr = 0.0
    speckle_cv = float(sar_gray.std() / (sar_gray.mean() + 1e-5))
    metrics = {
        "sar_mean_intensity": round(float(sar_gray.mean()), 2),
        "sar_std_intensity": round(float(sar_gray.std()), 2),
        "speckle_cv": round(speckle_cv, 3),
        "cross_modal_correlation": round(corr, 3),
        "built_up_candidate_fraction": round(float((sar_norm >= 0.68).mean()), 4),
        "water_candidate_fraction": round(float(((sar_norm <= 0.28) & (opt_luma <= 0.48)).mean()), 4),
        "vegetation_proxy_fraction": round(float((exg >= 0.08).mean()), 4),
        "aligned_shape": [int(optical_rgb.shape[0]), int(optical_rgb.shape[1])],
    }

    visuals = [
        {
            "id": "vis_sar_backscatter",
            "type": "raster_overlay",
            "filename": "sar_backscatter.png",
            "legend": "Speckle-filtered SAR intensity (3×3 box filter, 2–98% stretch)",
            "metadata": {"speckle_cv": metrics["speckle_cv"]},
        },
        {
            "id": "vis_optical_sar_fusion",
            "type": "raster_overlay",
            "filename": "fusion_overlay.png",
            "legend": "Cross-modal composite: red=high-SAR built-up proxy, green=optical vegetation, blue=smooth/water proxy",
            "metadata": {"cross_modal_correlation": metrics["cross_modal_correlation"]},
        },
    ]
    return visuals, metrics
