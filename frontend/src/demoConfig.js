export const DEMOS = {
  urban: {
    id: "urban",
    label: "NYC Multispectral",
    sensor: "Sentinel-2 L2A · 4-Band",
    date: "2026-09-18",
    thumb: "./demo-assets/sentinel2-urban-true-color.png",
    query: "Describe the major land-cover elements visible in this multispectral scene.",
    files: [["./demo-assets/sentinel2-urban-multispectral.tif", "sentinel2-urban-multispectral.tif"]],
    preview: "./demo-assets/sentinel2-urban-true-color.png",
    metadata: [{
      modality: "optical",
      acquisition_time: "2026-09-18T16:02:00.453000Z",
      source: "AWS Open Data / Earth Search / Sentinel-2 L2A / New York City, USA",
      location: "New York City, USA",
      sensor: "Sentinel-2A",
      product: "S2A_18TWL_20260918_1_L2A",
      bands: "B02/B03/B04/B08 (10 m)",
    }],
  },
  change: {
    id: "change",
    label: "Murchison Change Pair",
    sensor: "Landsat 8 OLI · T1 → T2",
    date: "2025-08 → 2026-08",
    thumb: "./demo-assets/change-after.jpg",
    query: "What changed between these two dates, and where did the change occur?",
    files: [
      ["./demo-assets/change-before.jpg", "western-australia-2025.jpg"],
      ["./demo-assets/change-after.jpg", "western-australia-2026.jpg"],
    ],
    metadata: [
      { modality: "optical", acquisition_time: "2025-08-19T00:00:00Z", source: "NASA Earth Observatory / Landsat 8 OLI / Western Australia" },
      { modality: "optical", acquisition_time: "2026-08-30T00:00:00Z", source: "NASA Earth Observatory / Landsat 8 OLI / Western Australia" },
    ],
  },
  sar: {
    id: "sar",
    label: "Optical + SAR Fusion",
    sensor: "Sentinel-2 + Sentinel-1",
    date: "2018-05-02",
    thumb: "./demo-assets/optical.png",
    query: "Use the optical and SAR images together to identify built-up and water-covered regions.",
    files: [
      ["./demo-assets/optical.png", "optical.png"],
      ["./demo-assets/sar.png", "sar.png"],
    ],
    metadata: [
      { modality: "optical", acquisition_time: "2018-05-02T00:00:00Z", source: "BigEarthNet official sample / Sentinel-2" },
      { modality: "sar", acquisition_time: "2018-05-02T00:00:00Z", source: "BigEarthNet official sample / Sentinel-1 SAR" },
    ],
  },
  vegetation: {
    id: "vegetation",
    label: "Pennsylvania Canopy",
    sensor: "Landsat 8 OLI · RGB",
    date: "2020-11-09",
    thumb: "./demo-assets/nasa-pennsylvania.jpg",
    query: "What land-cover patterns and vegetation-dominated areas are visible?",
    files: [["./demo-assets/nasa-pennsylvania.jpg", "nasa-pennsylvania.jpg"]],
    metadata: [{
      modality: "optical",
      acquisition_time: "2020-11-09T00:00:00Z",
      source: "NASA Earth Observatory / Landsat 8 OLI / Pennsylvania",
    }],
  },
};

export function getDemo(name) {
  return DEMOS[name] || null;
}
