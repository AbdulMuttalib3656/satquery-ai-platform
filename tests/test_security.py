import pytest

from backend.security import safe_join, sanitize_filename, validate_upload


def test_validate_upload_rejects_unsupported_type():
    with pytest.raises(ValueError, match="Unsupported file type"):
        validate_upload(b"MZ\x90\x00", "payload.exe")


def test_validate_upload_rejects_spoofed_magic_bytes():
    with pytest.raises(ValueError, match="INVALID_CONTENT"):
        validate_upload(b"not-really-a-png-file", "image.png")


def test_validate_upload_accepts_valid_png_and_hashes():
    meta = validate_upload(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16, "Scene 01.png")
    assert meta["filename"] == "Scene_01.png"
    assert meta["suffix"] == ".png"
    assert isinstance(meta["sha256"], str) and len(meta["sha256"]) == 16


def test_safe_join_rejects_path_traversal(tmp_path):
    with pytest.raises(ValueError, match="traversal"):
        safe_join(str(tmp_path), "..", "secret.txt")
    with pytest.raises(ValueError, match="traversal"):
        safe_join(str(tmp_path), "../etc/passwd")
    with pytest.raises(ValueError, match="absolute path"):
        safe_join(str(tmp_path), "C:\\Windows\\System32\\cmd.exe")
    with pytest.raises(ValueError, match="null byte"):
        safe_join(str(tmp_path), "bad\x00.png")


def test_sanitize_filename_strips_directories():
    assert sanitize_filename("../../dir/my scene!.tif") == "my_scene_.tif"
