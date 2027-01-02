from autologic_ms4x.services.checksum import ChecksumError, correct_checksums, inspect_checksums


def _put32(image: bytearray, offset: int, value: int) -> None:
    image[offset : offset + 4] = value.to_bytes(4, "little")


def _descriptor(image: bytearray, offset: int, start: int, end_inclusive: int) -> None:
    image[offset + 2] = 1
    _put32(image, offset + 4, start)
    _put32(image, offset + 8, end_inclusive)


def _ms42_image() -> bytes:
    image = bytearray(b"\xFF" * 0x80000)
    image[0x48008:0x4800E] = b"0110C6"
    image[0x50032:0x50034] = b"\x78\x56"
    _descriptor(image, 0x4FEE0, 0x48000, 0x4801F)
    _descriptor(image, 0x50306, 0x50020, 0x5003F)
    return bytes(image)


def _ms43_image() -> bytes:
    image = bytearray(b"\xFF" * 0x80000)
    image[0x6FFBA:0x6FFC0] = b"430069"
    image[0x70042:0x70048] = b"430069"
    _put32(image, 0x6ED5A, 0x10000)
    _put32(image, 0x6ED42, 0x10002)
    image[0x10000:0x10004] = b"\x34\x12\x78\x56"
    image[0x6FDB2:0x6FDB4] = b"\x10\x00"
    image[0x6FDB8:0x6FDBA] = b"\x20\x00"
    for location, start, end in (
        (0x6FDBE, 0x10000, 0x10010),
        (0x6FDC6, 0x10020, 0x10030),
        (0x6FDCE, 0x70010, 0x70020),
        (0x6FDD6, 0x70030, 0x70040),
    ):
        _put32(image, location, start)
        _put32(image, location + 4, end)
    _descriptor(image, 0x6FDE0, 0x6FDAE, 0x6FDB1)
    _descriptor(image, 0x73FE0, 0x72FFC, 0x72FFF)
    return bytes(image)


def test_ms42_0110c6_checksum_correction_is_verified_and_idempotent():
    original = _ms42_image()
    before = inspect_checksums(original)
    assert before.supported
    assert not before.valid

    corrected = correct_checksums(original)
    assert corrected.after.valid
    assert len(corrected.after.entries) == 2
    assert corrected.image != original
    assert correct_checksums(corrected.image).changed_offsets == ()
    assert original == _ms42_image()


def test_ms43_430069_updates_add32_before_crc_and_changes_only_checksum_fields():
    original = _ms43_image()
    correction = correct_checksums(original)

    assert correction.after.valid
    assert len(correction.after.entries) == 4
    allowed = {0x6FDAE, 0x6FDAF, 0x6FDB0, 0x6FDB1, 0x72FFC, 0x72FFD, 0x72FFE, 0x72FFF,
               0x73FE0, 0x73FE1, 0x6FDE0, 0x6FDE1}
    assert set(correction.changed_offsets) <= allowed
    assert correct_checksums(correction.image).changed_offsets == ()


def test_checksum_profile_uses_bin_firmware_marker_not_ds2_part_number():
    image = _ms43_image()
    report = inspect_checksums(image, ecu="MS43", software_number="90015602")

    assert report.supported
    assert report.firmware == "430069"

    with pytest.raises(ChecksumError, match="Nie rozpoznano dokładnego profilu"):
        correct_checksums(image, ecu="MS43", software_number="430056")


def test_partial_or_unknown_firmware_is_not_corrected():
    partial = inspect_checksums(b"\xFF" * 0x10000)
    assert not partial.supported
    assert "512 KiB" in partial.reason

    unknown = bytearray(_ms43_image())
    unknown[0x70042:0x70048] = b"430066"
    with pytest.raises(ChecksumError, match="Nie rozpoznano dokładnego profilu"):
        correct_checksums(bytes(unknown))


import pytest
