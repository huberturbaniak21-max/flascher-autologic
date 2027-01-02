"""Bundled official 512 KiB MS4x XDF files and exact firmware matching."""

from __future__ import annotations

from pathlib import Path


MS43_VERSION_OFFSET = 0x70042
MS42_XDF_FILES = {
    "0110C6": "Siemens_MS42_0110C6_ENG_512K_v1.3.xdf",
}
MS43_XDF_FILES = {
    "430037": "Siemens_MS43_MS430037_ENG_512K_v1.16.xdf",
    "430055": "Siemens_MS43_MS430055_ENG_512K_v1.16.xdf",
    "430056": "Siemens_MS43_MS430056_ENG_512K_v1.16.xdf",
    "430064": "Siemens_MS43_MS430064_ENG_512K_v1.16.xdf",
    "430066": "Siemens_MS43_MS430066_ENG_512K_v1.16.xdf",
    "430069": "Siemens_MS43_MS430069_ENG_512K_v1.16.xdf",
}
MS43_PATCHLIST_FILES = {
    "430069": "Siemens_MS43_MS430069_Community_Patchlist_v2.9.2.xdf",
}
MS42_PATCHLIST_FILES = {
    # The official MS4X wiki explicitly lists this patchlist for 0110C6 and
    # 0110C7. Quick Mods still needs a matching full XDF, which is bundled for
    # 0110C6 only; patch bytes are independently checked before use.
    "0110C6": "Siemens_MS42_0110C6_Community_Patchlist_v1.7.1.xdf",
    "0110C7": "Siemens_MS42_0110C6_Community_Patchlist_v1.7.1.xdf",
}


def detect_firmware_version(
    ecu: str, image: bytes, *, software_number: str | None = None
) -> str | None:
    """Return only a supported exact firmware identifier.

    The six-byte MS43 software version is defined by the official MS4X
    512 KiB XDFs at base offset 0x70000 plus table offset 0x42. MS42 uses
    the software number reported by the DS2 ECU identity because the bundled
    MS42 XDF supports only 0110C6.
    """
    if len(image) != 0x80000:
        return None
    if ecu == "MS42":
        # MS42 software ID comes from DS2 IDENT. The bundled XDF is published
        # for 0110C6 only; never infer older variants.
        normalized = "".join(char for char in (software_number or "").upper() if char.isalnum())
        return "0110C6" if normalized.startswith("0110C6") else None
    if ecu != "MS43":
        return None
    marker = image[MS43_VERSION_OFFSET : MS43_VERSION_OFFSET + 6]
    try:
        version = marker.decode("ascii")
    except UnicodeDecodeError:
        return None
    return version if version in MS43_XDF_FILES else None


def detect_identity_firmware(ecu: str, software_number: str | None) -> str | None:
    """Return a bundled XDF version from an exact DS2 software identifier.

    This is an early candidate only; the full BIN marker is checked again after
    a read before Quick Mods is enabled for that image.
    """
    normalized = "".join(char for char in (software_number or "").upper() if char.isalnum())
    mapping = MS42_XDF_FILES if ecu == "MS42" else MS43_XDF_FILES if ecu == "MS43" else {}
    matches = [version for version in mapping if version in normalized]
    return matches[0] if len(matches) == 1 else None


def bundled_xdf_path(ecu: str, version: str | None) -> Path | None:
    if ecu == "MS42":
        file_name = MS42_XDF_FILES.get(version or "")
    elif ecu == "MS43":
        file_name = MS43_XDF_FILES.get(version or "")
    else:
        file_name = None
    if file_name is None:
        return None
    path = Path(__file__).parent.parent / "assets" / "definitions" / file_name
    return path if path.is_file() else None


def bundled_patchlist_path(ecu: str, version: str | None) -> Path | None:
    mapping = MS42_PATCHLIST_FILES if ecu == "MS42" else MS43_PATCHLIST_FILES if ecu == "MS43" else {}
    file_name = mapping.get(version or "")
    if file_name is None:
        return None
    path = Path(__file__).parent.parent / "assets" / "definitions" / file_name
    return path if path.is_file() else None
