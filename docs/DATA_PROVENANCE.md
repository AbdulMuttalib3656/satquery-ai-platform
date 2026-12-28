# Data Provenance

Only open public satellite imagery and annotations are used. No proprietary or restricted evaluation data is included.

| Asset / Dataset | Source | License / Usage | Local Role |
| --- | --- | --- | --- |
| Sentinel-2 L2A NYC (`S2A_18TWL_20260918_1_L2A`) | AWS Open Data / Element 84 Earth Search | Public Sentinel Data | Multispectral demo + ESA SCL water validation |
| Landsat 8 OLI Murchison pair (2025-08-19 / 2026-08-30) | NASA Earth Observatory | Public domain | Bi-temporal change demo |
| Landsat 8 OLI Pennsylvania (2020-11-09) | NASA Earth Observatory | Public domain | Single-image RGB vegetation demo |
| BigEarthNet official S1/S2/reference sample | BigEarthNet / TU Berlin | Public research sample | Optical + SAR fusion demo + spatial-block adapter experiment |
| CDVQA (`Val_questions.json`) | Public CDVQA benchmark | Research evaluation | Task routing benchmark (16,441 real queries) |
| VRSBench (`EVAL_Cap`, `EVAL_referring`, `EVAL_vqa`) | Public VRSBench benchmark | Research evaluation | Task routing & capability-guard benchmarks |

## Notes

- Raw multi-hundred-MB dataset downloads (`data/raw/`, `data/processed/`) and runtime job uploads (`data/generated/`) are gitignored.
- Only lightweight public demo imagery (`frontend/demo-assets/`), the tiny NumPy adapter checkpoint (`models/checkpoints/bigearthnet_adapter.npz`), and measured benchmark outputs (`evaluation/results/`) are tracked.
