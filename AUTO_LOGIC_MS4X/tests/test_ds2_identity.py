from collections import deque

import pytest

from autologic_ms4x.services.ds2_identity import (
    DS2_ID_REQUEST,
    Ds2IdentityError,
    Ds2InterfaceEcho,
    decode_identity_response,
    find_ds2_frame,
    identify_ecu,
)
from autologic_ms4x.services.ms4x_direct import build_frame
from autologic_ms4x.services import ds2
from autologic_ms4x.services import direct_read_worker


def test_browser_build_identity_request_is_preserved_and_decodes_ms43():
    response = build_frame(0x12, b"\xA0" + b"7545150A430069\x00")
    identity = decode_identity_response(DS2_ID_REQUEST + response)

    assert identity.accepted
    assert identity.ecu_family == "MS43"
    assert identity.ecu_number == "7545150"
    assert identity.firmware_version == "430069"
    assert identity.raw_frame == response


def test_identity_probe_distinguishes_adapter_echo_from_missing_ecu():
    with pytest.raises(Ds2InterfaceEcho, match="Kabel odpowiedział echem"):
        decode_identity_response(DS2_ID_REQUEST)

    with pytest.raises(Ds2IdentityError, match="Brak odpowiedzi"):
        decode_identity_response(b"")


def test_identity_frame_finder_ignores_noise_and_bad_xor():
    valid = build_frame(0x12, b"\xA0" + b"7545150")
    corrupt = valid[:-1] + bytes((valid[-1] ^ 1,))
    assert find_ds2_frame(b"\x55\xAA" + corrupt + b"\x00" + valid) == valid
    assert find_ds2_frame(corrupt) is None


class FakePort:
    def __init__(self, *, port, baudrate, **_kwargs):
        self.port = port
        self.baudrate = baudrate
        self.rx = deque()
        self.dtr = True
        self.rts = True
        self.writes = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def write(self, data):
        self.writes.append(data)
        response = build_frame(0x12, b"\xA0" + b"7545150A430069\x00")
        self.rx.extend(data + response)
        return len(data)

    def flush(self):
        return None

    def read(self, size):
        result = bytearray()
        while self.rx and len(result) < size:
            result.append(self.rx.popleft())
        return bytes(result)


def test_identify_ecu_sends_single_browser_request_with_ds2_parameters():
    instances = []

    def factory(**kwargs):
        instance = FakePort(**kwargs)
        instances.append(instance)
        return instance

    identity = identify_ecu("COM_TEST", port_factory=factory)

    assert identity.ecu_family == "MS43"
    assert instances[0].writes == [DS2_ID_REQUEST]
    assert instances[0].baudrate == 9600
    assert instances[0].dtr is False
    assert instances[0].rts is False


def test_port_discovery_labels_ftdi_and_serial_number(monkeypatch):
    info = type(
        "PortInfo",
        (),
        {
            "device": "COM9",
            "description": "USB Serial Port (COM9)",
            "vid": 0x0403,
            "pid": 0x6001,
            "serial_number": "A6000001A",
        },
    )()
    monkeypatch.setattr(ds2.list_ports, "comports", lambda: [info])

    assert ds2.available_serial_ports() == [
        ("COM9", "FTDI · USB Serial Port (COM9) · VID 0403:PID 6001 · SN A6000001A")
    ]


def test_port_candidates_do_not_depend_on_com_number_and_prefer_usb_adapter():
    ports = [
        ("COM3", "Bluetooth Serial Port"),
        ("COM17", "FTDI · USB Serial Port · VID 0403:PID 6001"),
        ("COM8", "USB-SERIAL CH340"),
    ]

    assert [name for name, _ in ds2.prioritize_serial_ports(ports)] == ["COM17", "COM8", "COM3"]
    assert [name for name, _ in ds2.prioritize_serial_ports(ports, selected="COM8")] == [
        "COM8",
        "COM17",
        "COM3",
    ]


def test_auto_identification_tries_discovered_ports_until_ecu_answers(monkeypatch):
    opened = []
    closed = []
    identity = object()

    class FakeSession:
        def __init__(self, port_name):
            self.port_name = port_name
            opened.append(port_name)

        def connect(self):
            pass

        def identify(self):
            if self.port_name == "COM3":
                raise TimeoutError("brak ECU")
            return identity

        def close(self):
            closed.append(self.port_name)

    monkeypatch.setattr(direct_read_worker, "MS4xReadOnlySession", FakeSession)
    worker = direct_read_worker.DirectIdentifyWorker(["COM3", "COM17"])
    selected = []
    result = []
    worker.port_selected.connect(selected.append)
    worker.completed.connect(result.append)

    worker.run()

    assert opened == ["COM3", "COM17"]
    assert closed == ["COM3", "COM17"]
    assert selected == ["COM17"]
    assert result == [identity]


def test_direct_identification_rescans_after_disconnect_and_retries_new_com(monkeypatch):
    opened = []
    closed = []
    identity = object()

    class FakeSession:
        def __init__(self, port_name):
            self.port_name = port_name
            opened.append(port_name)

        def connect(self):
            pass

        def identify(self):
            if self.port_name == "COM3":
                raise TimeoutError("brak odpowiedzi po ponownym podłączeniu")
            return identity

        def close(self):
            closed.append(self.port_name)

    monkeypatch.setattr(direct_read_worker.time, "sleep", lambda _delay: None)
    worker = direct_read_worker.DirectIdentifyWorker(
        ["COM3"],
        port_provider=lambda: [("COM17", "FTDI K+DCAN")],
        session_factory=FakeSession,
        retry_delay_seconds=0,
    )
    selected = []
    result = []
    worker.port_selected.connect(selected.append)
    worker.completed.connect(result.append)

    worker.run()

    assert opened == ["COM3", "COM17"]
    assert closed == ["COM3", "COM17"]
    assert selected == ["COM17"]
    assert result == [identity]


def test_full_read_does_not_probe_other_ports_after_ecu_identity(monkeypatch):
    opened = []

    class FakeSession:
        def __init__(self, port_name):
            self.port_name = port_name
            opened.append(port_name)

        def connect(self):
            pass

        def identify(self):
            return object()

        def read_full(self, *_args, **_kwargs):
            raise RuntimeError("odczyt przerwany")

        def close(self):
            pass

    monkeypatch.setattr(direct_read_worker, "MS4xReadOnlySession", FakeSession)
    worker = direct_read_worker.DirectReadWorker(["COM17", "COM8"])
    failures = []
    worker.failed.connect(failures.append)

    worker.run()

    assert opened == ["COM17"]
    assert failures == ["Odczyt ECU nie powiódł się przez COM17: odczyt przerwany"]
