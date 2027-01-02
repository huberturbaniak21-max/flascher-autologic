from autologic_ms4x.services.quickmods import QuickModsWorkspace
from autologic_ms4x.services.xdf import load_xdf, verify_image_size


XDF = """<?xml version="1.0"?>
<XDFFORMAT version="1.80">
  <XDFHEADER>
    <deftitle>Siemens MS42 0110C6 test</deftitle>
    <BASEOFFSET offset="0x10" subtract="0" />
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" />
    <REGION type="0xFFFFFFFF" startaddress="0" size="0x20" name="Binary File" />
    <CATEGORY index="0x34" name="Config Switches" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0xA1">
    <title>c_conf_cat</title>
    <description>Lambda sensor configuration&#13;&#10;0: Automatic variant learning&#13;&#10;1: Dual bank</description>
    <CATEGORYMEM index="0" category="0x34" />
    <EMBEDDEDDATA mmedaddress="0x2" mmedelementsizebits="8" mmedtypeflags="0x02" />
    <MATH equation="X"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFPATCH uniqueid="0xB1">
    <title>[PATCH] Test patch</title>
    <description>Local test patch</description>
    <XDFPATCHENTRY name="first" address="0x18" datasize="0x2" patchdata="AABB" basedata="0102" />
    <XDFPATCHENTRY name="second" address="0x1A" datasize="0x1" patchdata="CC" basedata="03" />
  </XDFPATCH>
</XDFFORMAT>
"""


def write_xdf(tmp_path):
    path = tmp_path / "ms42-test.xdf"
    path.write_text(XDF, encoding="utf-8")
    return path


def test_xdf_reads_offset_enum_options_and_size(tmp_path):
    definition = load_xdf(write_xdf(tmp_path))
    image = bytearray(0x20)
    image[0x12] = 1

    assert definition.title == "Siemens MS42 0110C6 test"
    assert definition.base_offset == 0x10
    assert definition.expected_size == 0x20
    assert definition.quick_mods[0].title == "c_conf_cat"
    assert definition.quick_mods[0].category == "Config Switches"
    assert [choice.raw_value for choice in definition.quick_mods[0].choices] == [0, 1]
    assert definition.read_raw(image, definition.quick_mods[0]) == 1
    verify_image_size(definition, image)


def test_quickmods_change_only_new_local_copy(tmp_path):
    xdf_path = write_xdf(tmp_path)
    source = tmp_path / "original.bin"
    original = bytearray(0x20)
    original[0x12] = 0
    source.write_bytes(original)

    workspace = QuickModsWorkspace()
    workspace.load_bin(source)
    workspace.load_definition(xdf_path)
    changed = workspace.apply_switch("c_conf_cat", 1)
    output = tmp_path / "new.bin"
    workspace.save_copy(output)

    assert changed.raw_value == 1
    assert source.read_bytes() == bytes(original)
    assert output.read_bytes()[0x12] == 1
    assert output.with_suffix(".bin.changes.json").exists()


def test_quickmods_reject_value_not_declared_in_xdf(tmp_path):
    workspace = QuickModsWorkspace()
    source = tmp_path / "original.bin"
    source.write_bytes(bytes(0x20))
    workspace.load_bin(source)
    workspace.load_definition(write_xdf(tmp_path))

    try:
        workspace.apply_switch("c_conf_cat", 2)
    except ValueError as error:
        assert "nie występuje w opcjach XDF" in str(error)
    else:
        raise AssertionError("Values outside the loaded XDF must be rejected")


def test_xdf_rejects_mismatched_bin_size(tmp_path):
    definition = load_xdf(write_xdf(tmp_path))

    try:
        verify_image_size(definition, bytes(0x10))
    except ValueError as error:
        assert "Rozmiar BIN nie pasuje" in str(error)
    else:
        raise AssertionError("A BIN with the wrong size must be rejected")


def test_xdf_parses_patch_bytes_and_known_base_bytes(tmp_path):
    definition = load_xdf(write_xdf(tmp_path))

    assert len(definition.patches) == 1
    patch = definition.patches[0]
    assert patch.title == "[PATCH] Test patch"
    assert [(entry.address, entry.patch_data, entry.base_data) for entry in patch.entries] == [
        (0x18, b"\xAA\xBB", b"\x01\x02"),
        (0x1A, b"\xCC", b"\x03"),
    ]


def test_patch_changes_only_working_copy_and_can_be_reversed(tmp_path):
    source = tmp_path / "original.bin"
    original = bytearray(0x20)
    original[0x18:0x1A] = b"\x01\x02"
    original[0x1A] = 0x03
    source.write_bytes(original)

    workspace = QuickModsWorkspace()
    workspace.load_bin(source)
    definition_path = write_xdf(tmp_path)
    workspace.load_definition(definition_path)
    workspace.load_patch_definition(definition_path)

    assert workspace.patch_status("[PATCH] Test patch") == "disabled"
    assert workspace.apply_patch("[PATCH] Test patch", True) == "enabled"
    assert workspace.current_image()[0x18:0x1B] == b"\xAA\xBB\xCC"
    assert workspace.apply_patch("[PATCH] Test patch", False) == "disabled"
    assert workspace.current_image() == bytes(original)
    assert source.read_bytes() == bytes(original)


def test_conflicting_patch_is_rejected_without_partial_changes(tmp_path):
    source = tmp_path / "conflict.bin"
    image = bytearray(0x20)
    image[0x18:0x1A] = b"\x01\x02"
    image[0x1A] = 0x99
    source.write_bytes(image)

    workspace = QuickModsWorkspace()
    workspace.load_bin(source)
    definition_path = write_xdf(tmp_path)
    workspace.load_definition(definition_path)
    workspace.load_patch_definition(definition_path)

    try:
        workspace.apply_patch("[PATCH] Test patch", True)
    except ValueError as error:
        assert "częściowo zmienione" in str(error)
    else:
        raise AssertionError("A patch with conflicting base bytes must be blocked")
    assert workspace.current_image() == bytes(image)


def test_loading_a_different_main_xdf_drops_the_old_patchlist(tmp_path):
    source = tmp_path / "original.bin"
    source.write_bytes(bytes(0x20))
    definition_path = write_xdf(tmp_path)
    workspace = QuickModsWorkspace()
    workspace.load_bin(source)
    workspace.load_definition(definition_path)
    workspace.load_patch_definition(definition_path)

    workspace.load_definition(definition_path)

    assert workspace.patch_definition is None
