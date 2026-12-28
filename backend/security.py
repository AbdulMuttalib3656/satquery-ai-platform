from __future__ import annotations

import hashlib
import re
from pathlib import Path


SUPPORTED_EXTENSIONS = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".tif": (b"II*\x00", b"MM\x00*"),
    ".tiff": (b"II*\x00", b"MM\x00*"),
}

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters while keeping extension."""
    base = Path(filename.replace("\\", "/")).name.strip()
    if not base or base in {".", ".."}:
        raise ValueError("Unsupported file: invalid filename.")
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned:
        raise ValueError("Unsupported file: invalid filename.")
    return cleaned


def safe_join(base: str | Path, *parts: str) -> str:
    """Join path segments strictly under base, rejecting traversal on POSIX/Windows."""
    if not base:
        raise ValueError("Invalid path: base directory is required.")
    raw_base = str(base)
    if any(seg in {"..", ""} for seg in Path(raw_base).parts) and not parts:
        raise ValueError("Invalid path: traversal is not allowed.")
    if not parts:
        resolved = Path(raw_base).resolve()
        if ".." in raw_base.replace("\\", "/").split("/"):
            raise ValueError("Invalid path: traversal is not allowed.")
        return str(resolved)

    base_path = Path(raw_base).resolve()
    for part in parts:
        if "\x00" in part:
            raise ValueError("Invalid path: null byte not allowed.")
        normalized = part.replace("\\", "/")
        if normalized.startswith("/") or ".." in normalized.split("/"):
            raise ValueError("Invalid path: traversal is not allowed.")
        if re.match(r"^[A-Za-z]:", part):
            raise ValueError("Invalid path: absolute path not allowed.")

    candidate = (base_path.joinpath(*parts)).resolve()
    try:
        candidate.relative_to(base_path)
    except ValueError as exc:
        raise ValueError("Invalid path: traversal is not allowed.") from exc
    return str(candidate)


def validate_upload(file_bytes: bytes, filename: str) -> dict[str, object]:
    if not filename or not filename.strip():
        raise ValueError("Unsupported file: missing filename.")
    if "\x00" in filename:
        raise ValueError("Invalid filename: null byte detected.")

    safe_name = sanitize_filename(filename)
    suffix = Path(safe_name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix or 'unknown'}")

    if len(file_bytes) <= 0:
        raise ValueError("Invalid content: empty file.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("FILE_TOO_LARGE")

    header = file_bytes[:8]
    valid = any(header.startswith(signature) for signature in SUPPORTED_EXTENSIONS[suffix])
    if not valid:
        raise ValueError("INVALID_CONTENT")

    sha256 = hashlib.sha256(file_bytes).hexdigest()
    return {
        "filename": safe_name,
        "suffix": suffix,
        "size_bytes": len(file_bytes),
        "sha256": sha256[:16],
    }
