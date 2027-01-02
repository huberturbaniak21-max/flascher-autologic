from __future__ import annotations

from autologic_ms4x.services.official_definitions import (
    MS43_XDF_FILES,
    bundled_patchlist_path,
    bundled_xdf_path,
    detect_firmware_version,
)
from autologic_ms4x.services.quickmods import QuickModsWorkspace
from autologic_ms4x.services.xdf import load_xdf


def test_bundled_xdf_profiles_cover_every_official_ms43_version():
    assert set(MS43_XDF_FILES) == {
        "430037",
        "430055",
        "430056",
        "430064",
        "430066",
        "430069",
    }
    for version in MS43_XDF_FILES:
        path = bundled_xdf_path("MS43", version)
        assert path is not None and path.is_file()
        definition = load_xdf(path)
        assert definition.expected_size == 0x80000
        assert definition.quick_mods


def test_ms43_version_marker_selects_only_its_matching_profile():
    for version in MS43_XDF_FILES:
        image = bytearray(0x80000)
        image[0x70042:0x70048] = version.encode("ascii")
        assert detect_firmware_version("MS43", image) == version

    image = bytearray(0x80000)
    image[0x70042:0x70048] = b"430070"
    assert detect_firmware_version("MS43", image) is None


def test_ms42_only_selects_confirmed_official_0110c6_xdf():
    assert bundled_xdf_path("MS42", "0110C6") is not None
    assert detect_firmware_version("MS42", bytes(0x80000), software_number="0110C6") == "0110C6"
    assert detect_firmware_version("MS42", bytes(0x80000), software_number="0110AD") is None
    assert bundled_xdf_path("MS42", "0110CA") is None


def test_patchlists_are_scoped_to_official_compatible_profiles():
    ms42 = bundled_patchlist_path("MS42", "0110C6")
    ms43 = bundled_patchlist_path("MS43", "430069")
    assert ms42 is not None and ms42.is_file()
    assert ms43 is not None and ms43.is_file()
    assert bundled_patchlist_path("MS43", "430066") is None
    assert bundled_patchlist_path("MS42", "0110AD") is None
    assert bundled_patchlist_path("MS42", "0110C7") == ms42
    assert any(patch.title == "[PATCH] Immobilizer Bypass" for patch in load_xdf(ms42).patches)
    assert any(patch.title == "[PATCH] Immobilizer Bypass" for patch in load_xdf(ms43).patches)


def test_official_ews_patchlists_only_change_a_local_image_and_are_reversible(tmp_path):
    for ecu, version in (("MS42", "0110C6"), ("MS43", "430069")):
        xdf_path = bundled_xdf_path(ecu, version)
        patchlist_path = bundled_patchlist_path(ecu, version)
        assert xdf_path is not None and patchlist_path is not None
        patch = next(
            item for item in load_xdf(patchlist_path).patches
            if item.title == "[PATCH] Immobilizer Bypass"
        )
        original = bytearray(0x80000)
        for entry in patch.entries:
            assert entry.base_data is not None
            original[entry.address : entry.address + len(entry.base_data)] = entry.base_data
        source = tmp_path / f"{ecu}_{version}.bin"
        source.write_bytes(original)

        workspace = QuickModsWorkspace()
        workspace.load_bin(source)
        workspace.load_definition(xdf_path)
        workspace.load_patch_definition(patchlist_path)
        assert workspace.patch_status(patch.title) == "disabled"
        assert workspace.apply_patch(patch.title, True) == "enabled"
        assert workspace.patch_status(patch.title) == "enabled"
        assert workspace.apply_patch(patch.title, False) == "disabled"
        assert workspace.current_image() == bytes(original)
        assert source.read_bytes() == bytes(original)
