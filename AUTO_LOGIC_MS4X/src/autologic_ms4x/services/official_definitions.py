"""Bundled official 512 KiB MS4x XDF files and exact firmware matching."""

from __future__ import annotations

from pathlib import Path


MS43_VERSION_OFFSET = 0x70042
MS43_XDF_FILES = {
    "430037": "Siemens_MS43_MS430037_ENG_512K_v1.16.xdf",
    "430055": "Siemens_MS43_MS430055_ENG_512K_v1.16.xdf",
    "430056": "Siemens_MS43_MS430056_ENG_512K_v1.16.xdf",
    "430064": "Siemens_MS43_MS430064_ENG_512K_v1.16.xdf",
    "430066": "Siemens_MS43_MS430066_ENG_512K_v1.16.xdf",
    "430069": "Siemens_MS43_MS430069_ENG_512K_v1.16.xdf",
}


def detect_firmware_version(ecu: str, image: bytes) -> str | None:
    """Return an OSID only when the exact marker is present at the XDF field.

    The six-byte MS43 software version is defined by the official MS4X
    512 KiB XDFs at base offset 0x70000 plus table offset 0x42.
    """
    if ecu != "MS43" or len(image) != 0x80000:
        return None
    marker = image[MS43_VERSION_OFFSET : MS43_VERSION_OFFSET + 6]
    try:
        version = marker.decode("ascii")
    except UnicodeDecodeError:
        return None
    return version if version in MS43_XDF_FILES else None


def bundled_xdf_path(ecu: str, version: str | None) -> Path | None:
    if ecu != "MS43" or version not in MS43_XDF_FILES:
        return None
    path = Path(__file__).parent.parent / "assets" / "definitions" / MS43_XDF_FILES[version]
    return path if path.is_file() else None
