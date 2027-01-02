"""Offline checksum validation for two exact MS4x firmware profiles.

Only complete 512 KiB images identified as MS42 0110C6 or MS43 430069 are
supported. The service never opens a serial port or writes to an ECU.
"""

from __future__ import annotations

from dataclasses import dataclass


FULL_IMAGE_SIZE = 0x80000


class ChecksumError(ValueError):
    """The image cannot be safely checked or corrected by a known profile."""


@dataclass(frozen=True)
class ChecksumEntry:
    name: str
    offset: int
    stored: int
    calculated: int
    width: int

    @property
    def valid(self) -> bool:
        return self.stored == self.calculated


@dataclass(frozen=True)
class ChecksumReport:
    ecu: str | None
    firmware: str | None
    entries: tuple[ChecksumEntry, ...]
    supported: bool
    reason: str = ""

    @property
    def valid(self) -> bool:
        return self.supported and bool(self.entries) and all(entry.valid for entry in self.entries)


@dataclass(frozen=True)
class ChecksumCorrection:
    image: bytes
    before: ChecksumReport
    after: ChecksumReport
    changed_offsets: tuple[int, ...]


_MS42_CRC = ((0x4FEE0, ("at", 0x4800C)), (0x50306, ("at", 0x50032)))
_MS43_CRC = ((0x73FE0, ("ptr", 0x6ED5A)), (0x6FDE0, ("ptr", 0x6ED42)))
_MS43_SUM32 = ((0x6FDAE, 0x6FDB2, 0x6FDBE), (0x72FFC, 0x6FDB8, 0x6FDCE))


def _norm(value: str | None) -> str:
    return "".join(char for char in (value or "").upper() if char.isalnum())


def _detect_profile(
    image: bytes, ecu: str | None, software_number: str | None
) -> tuple[str, str] | None:
    requested = (ecu or "").strip().upper()
    sw = _norm(software_number)
    # DS2's software_number field is usually a BMW part number (for example
    # 90015602), not the six-byte firmware marker stored in the BIN. Only use
    # it as a cross-check when it actually contains a known MS42/MS43 marker.
    reported_version = next(
        (
            version
            for version in (
                "0110AD", "0110C6", "0110C7", "0110CA",
                "430037", "430055", "430056", "430064", "430066", "430069",
            )
            if version in sw
        ),
        None,
    )
    if requested not in {"", "MS42", "MS43"}:
        return None
    if requested in {"", "MS42"} and image[0x48008:0x4800E] == b"0110C6":
        if reported_version is None or reported_version == "0110C6":
            return "MS42", "0110C6"
    if requested in {"", "MS43"} and (
        image[0x6FFBA:0x6FFC0] == b"430069"
        and image[0x70042:0x70048] == b"430069"
    ):
        if reported_version is None or reported_version == "430069":
            return "MS43", "430069"
    return None


def _file_offset(physical: int, ecu: str) -> int:
    # C166 internal/system page is not part of the external flash image.
    if 0xC000 <= physical <= 0xFFFF:
        raise ChecksumError(f"Wskaźnik checksum prowadzi do obszaru systemowego 0x{physical:05X}.")
    if ecu == "MS43" and 0x40000 <= physical < 0x44000:
        raise ChecksumError(f"Wskaźnik checksum prowadzi do RAM 0x{physical:05X}.")
    limit = 0x100000 if ecu == "MS43" else FULL_IMAGE_SIZE
    if physical < 0 or physical >= limit:
        raise ChecksumError(f"Wskaźnik checksum poza pamięcią flash: 0x{physical:05X}.")
    return physical & 0x7FFFF


def _u16(image: bytes | bytearray, offset: int) -> int:
    if offset < 0 or offset + 2 > len(image):
        raise ChecksumError("Wskaźnik checksum wychodzi poza plik BIN.")
    return int.from_bytes(image[offset : offset + 2], "little")


def _u32(image: bytes | bytearray, offset: int) -> int:
    if offset < 0 or offset + 4 > len(image):
        raise ChecksumError("Wskaźnik checksum wychodzi poza plik BIN.")
    return int.from_bytes(image[offset : offset + 4], "little")


def _crc16_arc(data: bytes, initial: int) -> int:
    crc = initial & 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def _crc_blocks(image: bytes | bytearray, ecu: str, descriptor: int) -> tuple[tuple[int, int], ...]:
    if descriptor < 0 or descriptor + 4 > len(image):
        raise ChecksumError("Opis checksum wychodzi poza plik BIN.")
    block_count = image[descriptor + 2]
    if block_count < 1 or block_count > 32:
        raise ChecksumError(f"Nieprawidłowa liczba bloków checksum: {block_count}.")
    if descriptor + 4 + block_count * 8 > len(image):
        raise ChecksumError("Lista bloków checksum wychodzi poza plik BIN.")
    blocks: list[tuple[int, int]] = []
    for index in range(block_count):
        record = descriptor + 4 + index * 8
        start = _file_offset(_u32(image, record), ecu)
        end = _file_offset(_u32(image, record + 4), ecu)
        if end < start:
            raise ChecksumError("Nieprawidłowy zakres bloku checksum.")
        blocks.append((start, end))
    return tuple(blocks)


def _crc_initial(image: bytes | bytearray, ecu: str, method: tuple[str, int]) -> int:
    kind, location = method
    if kind == "at":
        offset = location
    else:
        offset = _file_offset(_u32(image, location), ecu)
    return _u16(image, offset)


def _calculate_crc(image: bytes | bytearray, ecu: str, descriptor: int, method: tuple[str, int]) -> int:
    blocks = _crc_blocks(image, ecu, descriptor)
    data = b"".join(bytes(image[start : end + 1]) for start, end in blocks)
    return _crc16_arc(data, _crc_initial(image, ecu, method))


def _sum32_entries(image: bytes | bytearray) -> tuple[ChecksumEntry, ...]:
    result: list[ChecksumEntry] = []
    for stored_at, seed_at, pointer_table in _MS43_SUM32:
        total = _u32(image, seed_at)
        for index in range(2):
            record = pointer_table + index * 8
            start = _file_offset(_u32(image, record), "MS43")
            end_phys = _u32(image, record + 4)
            end = _file_offset(end_phys, "MS43")
            if end <= start or start % 2 or end % 2:
                raise ChecksumError("Nieprawidłowy zakres sumy 32-bitowej.")
            for offset in range(start, end, 2):
                total += _u16(image, offset)
        result.append(
            ChecksumEntry(
                name=f"ADD32 @ 0x{stored_at:05X}",
                offset=stored_at,
                stored=_u32(image, stored_at),
                calculated=total & 0xFFFFFFFF,
                width=4,
            )
        )
    return tuple(result)


def inspect_checksums(
    image: bytes, *, ecu: str | None = None, software_number: str | None = None
) -> ChecksumReport:
    """Inspect supported runtime checksum fields without changing the image."""
    if len(image) != FULL_IMAGE_SIZE:
        return ChecksumReport(
            ecu, None, (), False,
            f"Wymagany jest pełny BIN 512 KiB; plik ma {len(image):,} B.",
        )
    profile = _detect_profile(image, ecu, software_number)
    if profile is None:
        return ChecksumReport(
            ecu, None, (), False,
            "Nie rozpoznano dokładnego profilu MS42 0110C6 ani MS43 430069. Korekta została pominięta.",
        )
    family, firmware = profile
    try:
        entries: list[ChecksumEntry] = []
        if family == "MS43":
            entries.extend(_sum32_entries(image))
            crc_definitions = _MS43_CRC
        else:
            crc_definitions = _MS42_CRC
        for descriptor, method in crc_definitions:
            calculated = _calculate_crc(image, family, descriptor, method)
            entries.append(
                ChecksumEntry(
                    name=f"CRC16 @ 0x{descriptor:05X}",
                    offset=descriptor,
                    stored=_u16(image, descriptor),
                    calculated=calculated,
                    width=2,
                )
            )
    except ChecksumError as error:
        return ChecksumReport(family, firmware, (), False, str(error))
    return ChecksumReport(family, firmware, tuple(entries), True)


def correct_checksums(
    image: bytes, *, ecu: str | None = None, software_number: str | None = None
) -> ChecksumCorrection:
    """Correct a supported image in memory, then verify every supported field."""
    before = inspect_checksums(image, ecu=ecu, software_number=software_number)
    if not before.supported:
        raise ChecksumError(before.reason)
    corrected = bytearray(image)
    if before.ecu == "MS43":
        # MS43 CRC ranges include ADD32 storage fields, so update ADD32 first.
        for entry in _sum32_entries(corrected):
            corrected[entry.offset : entry.offset + entry.width] = entry.calculated.to_bytes(entry.width, "little")
        crc_definitions = _MS43_CRC
    else:
        crc_definitions = _MS42_CRC
    for descriptor, method in crc_definitions:
        value = _calculate_crc(corrected, before.ecu or "", descriptor, method)
        corrected[descriptor : descriptor + 2] = value.to_bytes(2, "little")

    output = bytes(corrected)
    after = inspect_checksums(output, ecu=before.ecu, software_number=before.firmware)
    if not after.valid:
        raise ChecksumError(f"Weryfikacja po korekcie nie powiodła się: {after.reason or 'checksum nadal się nie zgadza'}.")
    allowed = {
        offset
        for entry in before.entries
        for offset in range(entry.offset, entry.offset + entry.width)
    }
    changed = tuple(index for index, (old, new) in enumerate(zip(image, output)) if old != new)
    if any(index not in allowed for index in changed):
        raise ChecksumError("Wewnętrzna kontrola wykryła zmianę bajtu poza polami checksum.")
    return ChecksumCorrection(output, before, after, changed)
