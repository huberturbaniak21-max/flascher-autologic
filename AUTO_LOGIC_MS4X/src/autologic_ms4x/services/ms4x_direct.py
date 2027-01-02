"""Read-only DS2 identification and BIN read for Siemens MS42 / MS43.

This module intentionally has no ECU write, erase, seed/key, DTC-clear, or
adaptation operation. It sends only DS2 IDENT (0x00), hardware reference
(0x0D), memory read (0x06), and the volatile link-rate switch (0x91).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import serial


DS2_ADDRESS = 0x12
DS2_STATUS_OK = 0xA0
READ_BLOCK_SIZE = 123
FULL_IMAGE_SIZE = 0x80000


@dataclass(frozen=True)
class EcuIdentity:
    ecu: str
    dispatch_id: str
    hardware_number: str
    hardware_index: str
    software_number: str
    coding_index: str
    diagnostic_index: str
    bus_index: str
    bmw_number: str
    ecu_variant: str
    software_date: str
    raw: str


@dataclass(frozen=True)
class ReadProgress:
    stage: str
    message: str
    completed: int = 0
    total: int = 0


@dataclass(frozen=True)
class ReadResult:
    identity: EcuIdentity
    image: bytes
    read_bytes: int
    session_warnings: tuple[str, ...] = ()


class ReadCancelled(RuntimeError):
    pass


class Ds2ProtocolError(RuntimeError):
    pass


def build_frame(address: int, payload: bytes) -> bytes:
    """Build a DS2 frame: address, total length, payload and XOR checksum."""
    length = len(payload) + 3
    if not 0 <= address <= 0xFF or length > 0xFF:
        raise ValueError("Nieprawidłowa długość ramki DS2.")
    prefix = bytes((address, length)) + payload
    checksum = 0
    for byte in prefix:
        checksum ^= byte
    return prefix + bytes((checksum,))


def validate_frame(frame: bytes, expected_address: int = DS2_ADDRESS) -> bytes:
    """Validate frame length, target address and XOR; return its payload."""
    if len(frame) < 4:
        raise Ds2ProtocolError("Odpowiedź DS2 jest za krótka.")
    if frame[0] != expected_address:
        raise Ds2ProtocolError(f"Nieprawidłowy adres ECU: 0x{frame[0]:02X}.")
    if frame[1] != len(frame):
        raise Ds2ProtocolError(
            f"Nieprawidłowa długość DS2: nagłówek {frame[1]}, odebrano {len(frame)} bajtów."
        )
    checksum = 0
    for byte in frame:
        checksum ^= byte
    if checksum != 0:
        raise Ds2ProtocolError("Nieprawidłowa suma kontrolna XOR DS2.")
    return frame[2:-1]


def _decode_identity(payload: bytes, dispatch_id: str) -> EcuIdentity:
    if not payload or payload[0] != DS2_STATUS_OK:
        status = payload[0] if payload else None
        raise Ds2ProtocolError(f"ECU odrzuciło IDENT (status {status!r}).")
    data = payload[1:]
    if len(data) < 42:
        raise Ds2ProtocolError(f"IDENT zwrócił tylko {len(data)} bajtów danych; wymagane 42.")
    raw = data.decode("ascii", errors="replace")

    def field(start: int, size: int) -> str:
        return raw[start : start + size].rstrip("\x00 ")

    if dispatch_id.startswith("111430"):
        ecu = "MS43"
    elif dispatch_id.startswith("111011"):
        ecu = "MS42"
    else:
        raise Ds2ProtocolError(f"Nieobsługiwany sterownik MS4x (klucz {dispatch_id!r}).")

    return EcuIdentity(
        ecu=ecu,
        dispatch_id=dispatch_id,
        hardware_number=field(0, 7),
        hardware_index=field(7, 1),
        software_number=field(8, 8),
        coding_index=field(16, 2),
        diagnostic_index=field(18, 2),
        bus_index=field(20, 4),
        bmw_number=field(24, 7),
        ecu_variant=field(31, 2),
        software_date=field(34, 8),
        raw=raw,
    )


def _read_regions(ecu: str) -> tuple[tuple[int, int, int], ...]:
    """Return verified (ECU address, length, BIN offset) read regions."""
    if ecu == "MS43":
        return (
            (0x00000, 0x0C000, 0x00000),
            (0x90000, 0x60000, 0x10000),
            (0x70000, 0x10000, 0x70000),
        )
    if ecu == "MS42":
        return (
            (0x00000, 0x0C000, 0x00000),
            (0x11000, 0x2F000, 0x11000),
            (0x48000, 0x08000, 0x48000),
            (0x50000, 0x30000, 0x50000),
        )
    raise ValueError(f"Nieobsługiwany sterownik: {ecu}")


class MS4xReadOnlySession:
    """Direct FTDI/K+DCAN DS2 session limited to identification and reads."""

    def __init__(
        self,
        port_name: str,
        *,
        port_factory: Callable[..., serial.Serial] | None = None,
    ):
        self.port_name = port_name
        self._port_factory = port_factory or serial.Serial
        self.port: serial.Serial | None = None
        self.baudrate = 9600
        self.session_warnings: list[str] = []

    def connect(self) -> None:
        if self.port is not None and self.port.is_open:
            return
        self.port = self._port_factory(
            port=self.port_name,
            baudrate=9600,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.05,
            write_timeout=1.0,
        )
        self.baudrate = 9600
        self.session_warnings.clear()
        try:
            self.port.dtr = False
            self.port.rts = False
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        port = self.port
        self.port = None
        if port is not None and port.is_open:
            try:
                port.dtr = False
            finally:
                port.close()

    def identify(self) -> EcuIdentity:
        try:
            return self._identify_at_current_baud()
        except Ds2ProtocolError as initial_error:
            if self.baudrate != 9600 or "ECU nie odesłało ramki DS2" not in str(initial_error):
                raise

        # A previous interrupted read/logger session can leave the ECU on one
        # of MS4X's documented temporary rates. Probe only with read-only IDENT
        # requests, then ask the ECU to restore its default rate after a reply.
        assert self.port is not None
        fallback_errors: list[str] = []
        for fallback_baud in (38400, 125000):
            self.port.baudrate = fallback_baud
            self.baudrate = fallback_baud
            try:
                identity = self._identify_at_current_baud()
            except Exception as error:
                fallback_errors.append(f"{fallback_baud}: {error}")
                continue
            try:
                self._switch_baud(9600)
            except Exception as error:
                self.session_warnings.append(
                    f"ECU odpowiedziało przy {fallback_baud} baud, ale nie potwierdziło powrotu do 9600: {error}"
                )
            return identity

        self.port.baudrate = 9600
        self.baudrate = 9600
        detail = "; ".join(fallback_errors)
        raise Ds2ProtocolError(
            f"{initial_error} Próba identyfikacji przy znanych prędkościach DS2 również nie powiodła się: {detail}"
        ) from initial_error

    def _identify_at_current_baud(self) -> EcuIdentity:
        ident_payload = self._request(b"\x00")
        if not ident_payload or ident_payload[0] != DS2_STATUS_OK:
            raise Ds2ProtocolError("Brak poprawnej odpowiedzi na IDENT.")

        hardware = self._request(b"\x0D")
        if not hardware or hardware[0] != DS2_STATUS_OK or len(hardware) < 58:
            raise Ds2ProtocolError("Odpowiedź sprzętowa ECU jest niepełna.")

        # The dispatch pointer is carried in absolute frame bytes 57–59.
        pointer = int.from_bytes(hardware[55:58], "big")
        dispatch = self._read_memory(pointer, 8)
        try:
            dispatch_id = dispatch.decode("ascii").strip("\x00 ")
        except UnicodeDecodeError as error:
            raise Ds2ProtocolError("Klucz identyfikacyjny ECU nie jest tekstem ASCII.") from error
        return _decode_identity(ident_payload, dispatch_id)

    def read_full(
        self,
        identity: EcuIdentity,
        *,
        on_progress: Callable[[ReadProgress], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ReadResult:
        regions = _read_regions(identity.ecu)
        total = sum(length for _, length, _ in regions)
        image = bytearray(b"\xFF" * FULL_IMAGE_SIZE)
        completed = 0
        last_percent = -1

        # 38400 baud is the documented, bench-verified MS4x read speed.
        # This command changes only the transient DS2 link rate.
        self._switch_baud(38400)

        try:
            for region_index, (ecu_address, region_length, bin_offset) in enumerate(regions, start=1):
                if on_progress:
                    on_progress(ReadProgress("read", f"Czytam obszar {region_index}/{len(regions)} ECU 0x{ecu_address:05X}", completed, total))
                position = 0
                while position < region_length:
                    if is_cancelled and is_cancelled():
                        raise ReadCancelled("Odczyt przerwany przez użytkownika.")
                    chunk_size = min(READ_BLOCK_SIZE, region_length - position)
                    chunk = self._read_memory(ecu_address + position, chunk_size)
                    if len(chunk) != chunk_size:
                        raise Ds2ProtocolError(
                            f"ECU zwróciło {len(chunk)} bajtów, oczekiwano {chunk_size}."
                        )
                    start = bin_offset + position
                    image[start : start + chunk_size] = chunk
                    position += chunk_size
                    completed += chunk_size
                    if on_progress:
                        percent = completed * 100 // total
                        if percent != last_percent:
                            on_progress(
                                ReadProgress("read", f"Odczytano {completed:,} z {total:,} B", completed, total)
                            )
                            last_percent = percent
        finally:
            if self.baudrate != 9600:
                try:
                    self._switch_baud(9600)
                except Exception as error:
                    warning = f"Nie udało się potwierdzić powrotu DS2 do 9600 baud: {error}"
                    self.session_warnings.append(warning)
                    if on_progress:
                        on_progress(ReadProgress("warning", warning, completed, total))

        return ReadResult(
            identity=identity,
            image=bytes(image),
            read_bytes=total,
            session_warnings=tuple(self.session_warnings),
        )

    def _switch_baud(self, target_baud: int) -> None:
        if target_baud == self.baudrate:
            return
        command = {
            38400: bytes.fromhex("91 00 96 00 01"),
            9600: bytes.fromhex("91 00 25 80 01"),
        }.get(target_baud)
        if command is None:
            raise ValueError(f"Nieobsługiwana prędkość DS2: {target_baud}")
        response = self._exchange(command, timeout=1.5)
        if not response or response[0] != DS2_STATUS_OK:
            raise Ds2ProtocolError(f"ECU odrzuciło zmianę prędkości DS2 na {target_baud}.")
        time.sleep(0.05)
        if self.port is None:
            raise RuntimeError("Port szeregowy nie jest otwarty.")
        self.port.baudrate = target_baud
        self.baudrate = target_baud

    def _read_memory(self, address: int, size: int) -> bytes:
        if not 0 <= address <= 0xFFFFFFFF or not 1 <= size <= READ_BLOCK_SIZE:
            raise ValueError("Adres lub rozmiar odczytu poza zakresem.")
        request = b"\x06" + address.to_bytes(4, "big") + bytes((size,))
        response = self._request(request, timeout=5.0)
        if not response or response[0] != DS2_STATUS_OK:
            status = response[0] if response else None
            raise Ds2ProtocolError(f"ECU odmówiło odczytu pamięci (status {status!r}).")
        data = response[1:]
        if len(data) != size:
            raise Ds2ProtocolError(f"ECU zwróciło {len(data)} bajtów, oczekiwano {size}.")
        return data

    def read_dtc_raw(self) -> bytes:
        """Read the MS43 DS2 fault response without interpreting its records.

        The documented request is DS2 payload ``04 01``. Only the positive
        response payload is returned; the UI presents it as raw bytes because
        no verified MS42/MS43 record decoder is bundled.
        """
        response = self._request(b"\x04\x01", timeout=3.0)
        if not response or response[0] != DS2_STATUS_OK:
            status = response[0] if response else None
            raise Ds2ProtocolError(f"ECU odmówiło odczytu DTC (status {status!r}).")
        return response[1:]

    def _request(self, payload: bytes, *, timeout: float = 1.0) -> bytes:
        """Allow only documented read/session opcodes and the exact DTC read."""
        if not payload or payload[0] not in (0x00, 0x04, 0x0D, 0x06, 0x91):
            raise ValueError("Zablokowano nieodczytową komendę DS2.")
        if payload[0] == 0x04 and payload != b"\x04\x01":
            raise ValueError("Dla diagnostyki dozwolona jest tylko potwierdzona komenda odczytu DTC 04 01.")
        if payload[0] == 0x06 and len(payload) != 6:
            raise ValueError("Nieprawidłowy format komendy odczytu pamięci.")
        if payload[0] == 0x91 and len(payload) != 5:
            raise ValueError("Nieprawidłowy format komendy zmiany prędkości DS2.")
        last_error: Exception | None = None
        attempts = 3 if payload[0] in (0x00, 0x0D) else 8
        for attempt in range(attempts):
            if attempt:
                time.sleep(0.03 * attempt)
            try:
                return self._exchange(payload, timeout=timeout)
            except (TimeoutError, Ds2ProtocolError, serial.SerialException) as error:
                last_error = error
        if isinstance(last_error, TimeoutError) and "nagłówka DS2" in str(last_error):
            raise Ds2ProtocolError(
                "Interfejs USB i port COM działają, ale ECU nie odesłało ramki DS2 po zapytaniu. "
                "Sprawdź zasilanie i masę sterownika, zapłon/IGN, linię K oraz to, czy inny program nie trzyma sesji."
            ) from last_error
        raise Ds2ProtocolError(f"Brak prawidłowej odpowiedzi ECU: {last_error}") from last_error

    def _exchange(self, payload: bytes, *, timeout: float) -> bytes:
        port = self.port
        if port is None or not port.is_open:
            raise RuntimeError("Port szeregowy nie jest otwarty.")
        request = build_frame(DS2_ADDRESS, payload)
        port.reset_input_buffer()
        port.reset_output_buffer()
        port.dtr = True
        try:
            port.write(request)
            port.flush()
            # FTDI can retain bytes after the OS flush completes; hold TX
            # direction through the known 8E1 wire time plus the documented margin.
            time.sleep(len(request) * 11 / self.baudrate + 0.005)
        finally:
            port.dtr = False

        deadline = time.monotonic() + timeout
        echo = self._read_exact(len(request), deadline)
        if echo != request:
            raise Ds2ProtocolError("Echo FTDI/K-line nie zgadza się z wysłaną ramką DS2.")
        header = self._read_exact(2, deadline)
        if len(header) != 2:
            raise TimeoutError("Timeout podczas odczytu nagłówka DS2.")
        frame_length = header[1]
        if frame_length < 4:
            raise Ds2ProtocolError(f"Nieprawidłowa długość odpowiedzi DS2: {frame_length}.")
        tail = self._read_exact(frame_length - 2, deadline)
        if len(tail) != frame_length - 2:
            raise TimeoutError("Timeout podczas odczytu danych ECU.")
        return validate_frame(header + tail)

    def _read_exact(self, count: int, deadline: float) -> bytes:
        port = self.port
        if port is None:
            return b""
        result = bytearray()
        while len(result) < count and time.monotonic() < deadline:
            remaining = max(0.001, deadline - time.monotonic())
            port.timeout = min(0.05, remaining)
            chunk = port.read(count - len(result))
            if chunk:
                result.extend(chunk)
        return bytes(result)
