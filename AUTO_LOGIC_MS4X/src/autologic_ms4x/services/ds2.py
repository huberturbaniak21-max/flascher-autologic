"""Read-only DS2 logger transport driven by an explicitly loaded ADX file."""

from __future__ import annotations

import time

import serial
from serial.tools import list_ports

from autologic_ms4x.services.adx import AdxDefinition, AdxExchange, AdxListen


def available_serial_ports() -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for port in list_ports.comports():
        parts = [port.description or port.device]
        if port.vid is not None and port.pid is not None:
            parts.append(f"VID {port.vid:04X}:PID {port.pid:04X}")
            if port.vid == 0x0403:
                parts.insert(0, "FTDI")
        if port.serial_number:
            parts.append(f"SN {port.serial_number}")
        result.append((port.device, " · ".join(parts)))
    return prioritize_serial_ports(result)


def prioritize_serial_ports(
    ports: list[tuple[str, str]], selected: str | None = None
) -> list[tuple[str, str]]:
    """Order discovered ports by likely USB diagnostic-adapter descriptors.

    Port numbers are deliberately not part of the decision. Unknown USB serial
    adapters remain available after recognizable FTDI/K+DCAN devices.
    """

    def rank(item: tuple[str, str]) -> tuple[int, str]:
        _device, description = item
        text = description.casefold()
        if any(token in text for token in ("ftdi", "k+dcan", "k-dcan")):
            return (0, text)
        if any(token in text for token in ("usb", "ch340", "cp210", "pl2303")):
            return (1, text)
        return (2, text)

    ordered = sorted(ports, key=rank)
    if selected:
        ordered.sort(key=lambda item: (item[0] != selected, rank(item)))
    return ordered


class Ds2Session:
    """DS2 request/response transport used only for ADX logger macros."""

    def __init__(self, definition: AdxDefinition, port_name: str):
        self.definition = definition
        self.port_name = port_name
        self.port: serial.Serial | None = None
        self.connected = False
        self.active_baud = definition.initial_baud

    def connect(self) -> None:
        if self.connected:
            return
        parity = {
            "N": serial.PARITY_NONE,
            "O": serial.PARITY_ODD,
            "E": serial.PARITY_EVEN,
            "M": serial.PARITY_MARK,
            "S": serial.PARITY_SPACE,
        }[self.definition.parity]
        self.port = serial.Serial(
            port=self.port_name,
            baudrate=self.definition.initial_baud,
            bytesize=serial.EIGHTBITS,
            parity=parity,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.05,
            write_timeout=0.5,
        )
        try:
            self._execute(self.definition.connect)
            self.active_baud = self.definition.monitor.request.baud or self.definition.initial_baud
            self.port.baudrate = self.active_baud
            self.connected = True
        except Exception:
            self.port.close()
            self.port = None
            raise

    def poll_payload(self) -> bytes:
        if not self.connected or self.port is None:
            raise RuntimeError("Sesja DS2 nie jest połączona.")
        frame = self._execute(self.definition.monitor)
        header_len = len(self.definition.monitor.response.header)
        if len(frame) < header_len + 1:
            raise ValueError("Nieprawidłowa długość odpowiedzi DS2.")
        payload = frame[header_len:-1]
        expected = self.definition.monitor.response.packet_size
        if expected > 0 and len(payload) != expected:
            raise ValueError(f"Odpowiedź DS2 ma {len(payload)} bajtów payloadu; ADX oczekuje {expected}.")
        return payload

    def disconnect(self) -> None:
        port = self.port
        if port is None:
            self.connected = False
            return
        try:
            if self.connected and port.is_open:
                self._execute(self.definition.disconnect)
                port.baudrate = self.definition.initial_baud
        finally:
            self.connected = False
            if port.is_open:
                port.close()
            self.port = None

    def _execute(self, exchange: AdxExchange) -> bytes:
        if self.port is None or not self.port.is_open:
            raise RuntimeError("Port szeregowy nie jest otwarty.")
        if exchange.request.baud:
            self.port.baudrate = exchange.request.baud
        self.port.reset_input_buffer()
        self.port.reset_output_buffer()
        self.port.write(exchange.request.data)
        self.port.flush()
        frame = self._read_matching_frame(exchange.request.data, exchange.response)
        if exchange.response.baud:
            self.port.baudrate = exchange.response.baud
        return frame

    def _read_matching_frame(self, request: bytes, expected: AdxListen) -> bytes:
        if self.port is None:
            raise RuntimeError("Port szeregowy nie jest otwarty.")
        deadline = time.monotonic() + expected.timeout_ms / 1000
        while time.monotonic() <= deadline:
            first = self._read_byte(deadline)
            second = self._read_byte(deadline)
            if first is None or second is None:
                break
            length = second
            if length < 3:
                continue
            remainder = self._read_exact(length - 2, deadline)
            if remainder is None:
                break
            candidate = bytes((first, second)) + remainder
            if not _valid_checksum(candidate):
                continue
            if candidate == request:
                continue
            if not candidate.startswith(expected.header):
                continue
            return candidate
        raise TimeoutError(f"Brak prawidłowej odpowiedzi DS2 '{expected.title}' na {self.port_name}.")

    def _read_byte(self, deadline: float) -> int | None:
        if self.port is None:
            return None
        while time.monotonic() <= deadline:
            byte = self.port.read(1)
            if byte:
                return byte[0]
        return None

    def _read_exact(self, count: int, deadline: float) -> bytes | None:
        if self.port is None:
            return None
        buffer = bytearray()
        while len(buffer) < count and time.monotonic() <= deadline:
            part = self.port.read(count - len(buffer))
            if part:
                buffer.extend(part)
        return bytes(buffer) if len(buffer) == count else None


def _valid_checksum(frame: bytes) -> bool:
    checksum = 0
    for value in frame:
        checksum ^= value
    return checksum == 0
