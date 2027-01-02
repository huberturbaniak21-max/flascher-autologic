from collections import deque
from types import SimpleNamespace

import pytest

from autologic_ms4x.services import ms4x_direct
from autologic_ms4x.services.ms4x_direct import (
    Ds2ProtocolError,
    MS4xReadOnlySession,
    _read_regions,
    build_frame,
    validate_frame,
)
from autologic_ms4x.services.direct_read_worker import DtcReadWorker
from autologic_ms4x.services.official_definitions import detect_firmware_version
from autologic_ms4x.services.official_definitions import bundled_xdf_path, detect_identity_firmware
from autologic_ms4x.services.quickmods import QuickModsWorkspace


class FakeSerial:
    def __init__(self, *, port, baudrate, **_kwargs):
        self.port = port
        self.baudrate = baudrate
        self.timeout = 0.05
        self.is_open = True
        self.dtr = False
        self.rts = False
        self.break_calls = 0
        self.rx = deque()

    def reset_input_buffer(self):
        self.rx.clear()

    def reset_output_buffer(self):
        return None

    def send_break(self, duration=0.025):
        self.break_calls += 1
        return None

    def flush(self):
        return None

    def close(self):
        self.is_open = False

    def write(self, request):
        payload = request[2:-1]
        command = payload[0]
        if command == 0x00:
            data = b"7545150A43006900C600000000012345601234"
            data = data.ljust(42, b" ")
            response_payload = b"\xA0" + data
        elif command == 0x0D:
            response_payload = b"\xA0" + bytes(54) + bytes.fromhex("00 12 34")
        elif command == 0x06:
            address = int.from_bytes(payload[1:5], "big")
            size = payload[5]
            data = bytes((address + offset) & 0xFF for offset in range(size))
            if address == 0x1234 and size == 8:
                data = b"11143069"
            response_payload = b"\xA0" + data
        elif command == 0x91:
            response_payload = b"\xA0"
        elif command == 0x04:
            assert payload == b"\x04\x01"
            response_payload = bytes.fromhex("A0 12 0B B1 01 28 49 12")
        else:
            raise AssertionError(f"Unexpected command 0x{command:02X}")
        response = build_frame(0x12, response_payload)
        self.rx.extend(request + response)
        return len(request)

    def read(self, size):
        out = bytearray()
        while self.rx and len(out) < size:
            out.append(self.rx.popleft())
        return bytes(out)


def test_ds2_frame_is_xor_checked_and_length_checked():
    frame = build_frame(0x12, b"\x00")
    assert frame == bytes.fromhex("12 04 00 16")
    assert validate_frame(frame) == b"\x00"
    with pytest.raises(Ds2ProtocolError, match="XOR"):
        validate_frame(frame[:-1] + b"\x17")
    with pytest.raises(Ds2ProtocolError, match="długość"):
        validate_frame(frame + b"\x00")


def test_read_regions_are_specific_to_ms42_and_ms43():
    assert _read_regions("MS43") == (
        (0x00000, 0x0C000, 0x00000),
        (0x90000, 0x60000, 0x10000),
        (0x70000, 0x10000, 0x70000),
    )
    assert _read_regions("MS42") == (
        (0x00000, 0x0C000, 0x00000),
        (0x11000, 0x2F000, 0x11000),
        (0x48000, 0x08000, 0x48000),
        (0x50000, 0x30000, 0x50000),
    )


def test_direct_session_identifies_and_reads_ms43_layout(monkeypatch):
    monkeypatch.setattr(ms4x_direct.time, "sleep", lambda _delay: None)
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    session.connect()
    try:
        identity = session.identify()
        assert identity.ecu == "MS43"
        assert identity.dispatch_id == "11143069"
        assert identity.hardware_number == "7545150"

        result = session.read_full(identity)
        assert result.read_bytes == 0x7C000
        assert len(result.image) == 0x80000
        assert result.image[0] == 0
        assert result.image[0x100] == 0
        assert result.image[0xC000:0x10000] == b"\xFF" * 0x4000
        assert result.image[0x10000] == 0
        assert result.image[0x70000] == 0
        assert session.baudrate == 9600
    finally:
        session.close()


def test_dtc_read_sends_only_documented_request_and_returns_raw_payload(monkeypatch):
    monkeypatch.setattr(ms4x_direct.time, "sleep", lambda _delay: None)
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    session.connect()
    try:
        identity = session.identify()
        assert identity.ecu == "MS43"
        assert session.read_dtc_raw() == bytes.fromhex("12 0B B1 01 28 49 12")
    finally:
        session.close()


def test_dtc_request_rejects_every_non_read_subcommand():
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    with pytest.raises(ValueError, match="tylko potwierdzona komenda odczytu DTC"):
        session._request(b"\x04\x02")


def test_dtc_worker_blocks_ms42_before_sending_dtc_request():
    calls = []

    class IdentifiedMs42Session:
        def __init__(self, _port):
            pass

        def connect(self):
            calls.append("connect")

        def identify(self):
            return SimpleNamespace(ecu="MS42")

        def read_dtc_raw(self):
            calls.append("read_dtc_raw")
            raise AssertionError("MS42 DTC request should remain blocked")

        def close(self):
            calls.append("close")

    failures = []
    worker = DtcReadWorker("COM_TEST", session_factory=IdentifiedMs42Session)
    worker.failed.connect(failures.append)
    worker.run()

    assert calls == ["connect", "close"]
    assert failures and "tylko dla MS43" in failures[0]


def test_identification_retries_documented_baud_and_restores_default(monkeypatch):
    monkeypatch.setattr(ms4x_direct.time, "sleep", lambda _delay: None)
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    session.connect()
    original_exchange = session._exchange
    requests = []

    def ecu_at_38400_only(payload, *, timeout):
        requests.append((session.baudrate, payload[0]))
        if payload[0] != 0x91 and session.baudrate != 38400:
            raise TimeoutError("Timeout podczas odczytu nagłówka DS2.")
        return original_exchange(payload, timeout=timeout)

    session._exchange = ecu_at_38400_only
    try:
        identity = session.identify()
        assert identity.ecu == "MS43"
        assert (38400, 0x00) in requests
        assert (38400, 0x91) in requests
        assert session.baudrate == 9600
    finally:
        session.close()


def test_cancelled_full_read_still_attempts_default_baud_restore(monkeypatch):
    monkeypatch.setattr(ms4x_direct.time, "sleep", lambda _delay: None)
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    session.connect()
    try:
        identity = session.identify()
        with pytest.raises(ms4x_direct.ReadCancelled):
            session.read_full(identity, is_cancelled=lambda: True)
        assert session.baudrate == 9600
    finally:
        session.close()


def test_default_direct_session_does_not_send_unverified_wake_break(monkeypatch):
    monkeypatch.setattr(ms4x_direct.time, "sleep", lambda _delay: None)
    created = []

    def factory(**kwargs):
        port = FakeSerial(**kwargs)
        created.append(port)
        return port

    session = MS4xReadOnlySession("COM_TEST", port_factory=factory)
    session.connect()
    try:
        assert session.identify().ecu == "MS43"
        assert created[0].break_calls == 0
    finally:
        session.close()


def test_read_only_transport_rejects_programming_commands():
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    with pytest.raises(ValueError, match="nieodczytową"):
        session._request(bytes.fromhex("07 06 00 00 00 00"))


def test_identification_timeout_explains_adapter_echo_without_ecu_response():
    session = MS4xReadOnlySession("COM_TEST", port_factory=FakeSerial)
    session.connect()

    def timeout(*_args, **_kwargs):
        raise TimeoutError("Timeout podczas odczytu nagłówka DS2.")

    session._exchange = timeout
    with pytest.raises(Ds2ProtocolError, match="Interfejs USB i port COM działają, ale ECU nie odesłało ramki"):
        session._request(b"\x00")
    session.close()


def test_ms43_version_matches_official_xdf_version_field():
    image = bytearray(b"\xFF" * 0x80000)
    image[0x70042:0x70048] = b"430069"
    assert detect_firmware_version("MS43", bytes(image)) == "430069"
    assert detect_firmware_version("MS42", bytes(image)) is None
    image[0x70042:0x70048] = b"ABCDEF"
    assert detect_firmware_version("MS43", bytes(image)) is None


def test_ms42_xdf_requires_identity_reported_0110c6():
    image = b"\xFF" * 0x80000
    assert detect_firmware_version("MS42", image) is None
    assert detect_firmware_version("MS42", image, software_number="0110C6\x00\x00") == "0110C6"
    assert detect_firmware_version("MS42", image, software_number="0110AD") is None
    assert bundled_xdf_path("MS42", "0110C6") is not None


def test_exact_identity_software_ids_can_preload_bundled_xdf_but_part_numbers_cannot():
    assert detect_identity_firmware("MS43", "7545150A430069\x00") == "430069"
    assert detect_identity_firmware("MS43", "90015602") is None
    assert detect_identity_firmware("MS42", "0110C6") == "0110C6"
    assert detect_identity_firmware("MS42", "0110AD") is None


def test_bundled_ms43_430069_xdf_loads_with_expected_quick_mods(tmp_path):
    image = bytearray(b"\xFF" * 0x80000)
    image[0x70042:0x70048] = b"430069"
    bin_path = tmp_path / "ms43-430069.bin"
    bin_path.write_bytes(image)

    xdf_path = bundled_xdf_path("MS43", detect_firmware_version("MS43", image))
    assert xdf_path is not None
    workspace = QuickModsWorkspace()
    workspace.load_bin(bin_path)
    definition = workspace.load_definition(xdf_path)

    assert definition.expected_size == 0x80000
    assert len(workspace.switches()) == 21
