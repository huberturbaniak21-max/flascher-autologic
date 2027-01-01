"""Read-only DS2 ECU identification probe ported from the user's Web Serial build."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import serial


DS2_ID_REQUEST = bytes.fromhex("12 04 00 16")
DS2_ADDRESS = 0x12
KNOWN_FIRMWARE = (
    ("MS43", "430037"),
    ("MS43", "430055"),
    ("MS43", "430056"),
    ("MS43", "430064"),
    ("MS43", "430066"),
    ("MS43", "430069"),
    ("MS42", "0110AD"),
    ("MS42", "0110C6"),
    ("MS42", "0110C7"),
    ("MS42", "0110CA"),
)
KNOWN_ECU_NUMBERS = {
    "7511570": "MS43",
    "7519308": "MS43",
    "7545150": "MS43",
    "7551615": "MS43",
}


class Ds2IdentityError(RuntimeError):
    """Base error for a read-only ECU-ID probe."""


class Ds2InterfaceEcho(Ds2IdentityError):
    """The serial adapter echoed the request but no ECU response followed."""


@dataclass(frozen=True)
class Ds2Identity:
    address: int
    acknowledgement: int
    raw_frame: bytes
    fields: tuple[str, ...]
    ecu_family: str | None
    ecu_number: str | None
    firmware_version: str | None

    @property
    def accepted(self) -> bool:
        return self.acknowledgement == 0xA0


def _xor(data: bytes) -> int:
    value = 0
    for byte in data:
        value ^= byte
    return value


def find_ds2_frame(data: bytes) -> bytes | None:
    """Find the first complete, XOR-valid DME frame in a serial read window."""
    for start in range(max(0, len(data) - 3)):
        if data[start] != DS2_ADDRESS:
            continue
        length = data[start + 1]
        end = start + length
        if length < 4 or end > len(data):
            continue
        frame = data[start:end]
        if _xor(frame[:-1]) == frame[-1]:
            return frame
    return None


def decode_identity_response(received: bytes) -> Ds2Identity:
    """Decode the response fields using the same rules as the Web Serial UI."""
    response = received
    if response.startswith(DS2_ID_REQUEST):
        response = response[len(DS2_ID_REQUEST) :]
    frame = find_ds2_frame(response)
    if frame is None:
        if received.startswith(DS2_ID_REQUEST):
            raise Ds2InterfaceEcho(
                "Kabel odpowiedział echem, ale ECU nie odesłało ramki DS2. Sprawdź aktywną linię K, "
                "zapłon oraz zasilanie sterownika."
            )
        if not received:
            raise Ds2IdentityError("Brak odpowiedzi na zapytanie identyfikacyjne DS2.")
        raise Ds2IdentityError(
            f"Odebrano dane bez poprawnej ramki DS2 (XOR/LEN): {received.hex(' ').upper()}"
        )

    if frame[1] != len(frame):
        raise Ds2IdentityError("Pole długości odpowiedzi DS2 nie zgadza się z ramką.")
    payload = frame[3:-1]
    chunks: list[bytes] = []
    current = bytearray()
    for byte in payload:
        if byte == 0:
            if current:
                chunks.append(bytes(current))
                current.clear()
        else:
            current.append(byte)
    if current:
        chunks.append(bytes(current))
    fields = tuple(chunk.decode("ascii", errors="replace") for chunk in chunks)
    joined = "".join(fields).upper()
    normalized = "".join(char for char in joined if char.isalnum())
    firmware = next((version for _family, version in KNOWN_FIRMWARE if version in normalized), None)
    firmware_family = next(
        (family for family, version in KNOWN_FIRMWARE if version == firmware), None
    )
    first_field = fields[0] if fields else ""
    ecu_number = first_field[:7] if len(first_field) >= 7 and first_field[:7].isdigit() else None
    ecu_family = firmware_family or KNOWN_ECU_NUMBERS.get(ecu_number or "")
    return Ds2Identity(
        address=frame[0],
        acknowledgement=frame[2],
        raw_frame=frame,
        fields=fields,
        ecu_family=ecu_family,
        ecu_number=ecu_number,
        firmware_version=firmware,
    )


def identify_ecu(
    port_name: str,
    *,
    port_factory: Callable[..., serial.Serial] | None = None,
    timeout: float = 1.1,
) -> Ds2Identity:
    """Send the browser build's confirmed 9600 8E1 ECU-ID request once."""
    factory = port_factory or serial.Serial
    received = bytearray()
    with factory(
        port=port_name,
        baudrate=9600,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_EVEN,
        stopbits=serial.STOPBITS_ONE,
        timeout=0.05,
        write_timeout=1.0,
    ) as port:
        port.dtr = False
        port.rts = False
        port.write(DS2_ID_REQUEST)
        port.flush()
        deadline = time.monotonic() + timeout
        last_byte_at: float | None = None
        while time.monotonic() < deadline:
            chunk = port.read(256)
            if chunk:
                received.extend(chunk)
                last_byte_at = time.monotonic()
            elif last_byte_at is not None and time.monotonic() - last_byte_at >= 0.32:
                break
    return decode_identity_response(bytes(received))
