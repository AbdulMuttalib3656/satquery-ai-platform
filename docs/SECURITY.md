# Security Controls

1. **Upload Validation (`backend/security.py`)**:
   - Strict extension allowlist: `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`.
   - File header magic-byte verification (rejects disguised executables or malformed payloads).
   - 25 MB hard upload cap (`FILE_TOO_LARGE`).
   - Empty-file rejection and null-byte filtering.
   - SHA-256 checksum prefix recorded per uploaded raster.
2. **Filename Sanitization & Path Containment**:
   - `sanitize_filename()` strips directory segments and special characters.
   - `safe_join()` resolves paths against the job/artifact root and asserts containment via `Path.relative_to()`, rejecting POSIX/Windows traversal, absolute paths, drive prefixes, and null bytes.
3. **Capability Boundary Guard**:
   - Refuses unsupported instance-level queries (object counting, exact geolocation) with `confidence = 0.0` and `analysis_mode = "unsupported_capability"` instead of fabricating answers.
4. **Safe Execution Traces**:
   - Exposes only structured, non-secret parameters (`task`, `modality`, `analysis_mode`, stage timings).
