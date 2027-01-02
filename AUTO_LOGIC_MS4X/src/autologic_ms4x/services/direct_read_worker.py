from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from autologic_ms4x.services.ms4x_direct import (
    EcuIdentity,
    MS4xReadOnlySession,
    ReadCancelled,
    ReadProgress,
)
from autologic_ms4x.services.official_definitions import detect_firmware_version
from autologic_ms4x.services.ds2 import available_serial_ports, prioritize_serial_ports


class DirectReadWorker(QThread):
    progress = Signal(object)
    port_selected = Signal(str)
    identity_ready = Signal(object)
    completed = Signal(object, str, str)
    failed = Signal(str)

    def __init__(self, port_name: str | list[str], parent=None):
        super().__init__(parent)
        self.port_names = [port_name] if isinstance(port_name, str) else list(dict.fromkeys(port_name))
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        failures: list[str] = []
        for port_name in self.port_names:
            if self._cancel.is_set():
                self.failed.emit("Odczyt przerwany przez użytkownika.")
                return
            session = MS4xReadOnlySession(port_name)
            try:
                self.progress.emit(ReadProgress("connect", f"Sprawdzam {port_name} · DS2 9600 8E1"))
                session.connect()
                self.progress.emit(ReadProgress("identify", f"Odczytuję identyfikację przez {port_name}"))
                identity = session.identify()
            except Exception as error:
                failures.append(f"{port_name}: {error}")
                session.close()
                continue

            self.port_selected.emit(port_name)
            self.identity_ready.emit(identity)
            try:
                self.progress.emit(ReadProgress("read", "Rozpoczynam pełny odczyt tylko do odczytu"))
                result = session.read_full(
                    identity,
                    on_progress=self.progress.emit,
                    is_cancelled=self._cancel.is_set,
                )
                binary_path, report_path = self._save_result(result.identity, result.image, result.read_bytes)
                self.completed.emit(result.identity, str(binary_path), str(report_path))
                return
            except ReadCancelled as error:
                self.failed.emit(str(error))
                return
            except Exception as error:
                self.failed.emit(f"Odczyt ECU nie powiódł się przez {port_name}: {error}")
                return
            finally:
                session.close()
        detail = " | ".join(failures) if failures else "Nie wykryto portu szeregowego."
        self.failed.emit(f"Odczyt ECU nie powiódł się na wykrytych portach: {detail}")


    @staticmethod
    def _save_result(identity: EcuIdentity, image: bytes, read_bytes: int) -> tuple[Path, Path]:
        configured_dir = os.environ.get("AUTO_LOGIC_MS4X_DATA_DIR")
        if configured_dir:
            data_dir = Path(configured_dir).expanduser()
        else:
            data_dir = Path.home() / "Documents" / "AUTO_LOGIC_MS4X"
        backup_dir = data_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
        stem = f"{identity.ecu}_{identity.software_number or 'SW_unknown'}_{stamp}"
        binary_path = backup_dir / f"{stem}_full.bin"
        report_path = backup_dir / f"{stem}_report.json"
        binary_path.write_bytes(image)
        manifest = {
            "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "identity": asdict(identity),
            "firmware_version_from_identity_or_official_xdf_field": detect_firmware_version(
                identity.ecu, image, software_number=identity.software_number
            ),
            "read_bytes_from_ecu": read_bytes,
            "image_size": len(image),
            "image_sha256": hashlib.sha256(image).hexdigest(),
            "layout": "MS4x 512 KiB full read; unmapped gaps filled with FF",
            "read_only": True,
        }
        report_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return binary_path, report_path


class DirectIdentifyWorker(QThread):
    """Read ECU identity through the same DS2 transport as the full reader."""

    completed = Signal(object)
    port_selected = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        port_name: str | list[str],
        parent=None,
        *,
        port_provider=None,
        session_factory=None,
        retry_delay_seconds: float = 0.25,
    ):
        super().__init__(parent)
        self.port_names = [port_name] if isinstance(port_name, str) else list(dict.fromkeys(port_name))
        self.port_provider = port_provider or available_serial_ports
        self.session_factory = session_factory or MS4xReadOnlySession
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)

    def run(self) -> None:
        failures: list[str] = []
        candidates = list(self.port_names)
        for scan in range(2):
            for port_name in candidates:
                session = self.session_factory(port_name)
                try:
                    session.connect()
                    identity = session.identify()
                    self.port_selected.emit(port_name)
                    self.completed.emit(identity)
                    return
                except Exception as error:
                    failures.append(f"{port_name}: {error}")
                finally:
                    session.close()
            if scan == 0:
                # A K+DCAN unplug/replug can create a new COM number or leave
                # the adapter/ECU in a stale session. Re-enumerate and reopen
                # every candidate once before reporting a final failure.
                try:
                    refreshed = [name for name, _description in prioritize_serial_ports(self.port_provider())]
                except Exception:
                    refreshed = []
                candidates = list(dict.fromkeys([*refreshed, *self.port_names]))
                if self.retry_delay_seconds:
                    time.sleep(self.retry_delay_seconds)
        detail = " | ".join(failures) if failures else "Nie wykryto portu szeregowego."
        self.failed.emit(f"Identyfikacja DS2 nie powiodła się na wykrytych portach: {detail}")


class DtcReadWorker(QThread):
    """Read raw DTC response from the live-tested MS43 DS2 path."""

    completed = Signal(object, str, object)
    port_selected = Signal(str)
    failed = Signal(str)

    def __init__(self, port_name: str | list[str], parent=None, *, session_factory=None):
        super().__init__(parent)
        self.port_names = [port_name] if isinstance(port_name, str) else list(dict.fromkeys(port_name))
        self.session_factory = session_factory or MS4xReadOnlySession

    def run(self) -> None:
        failures: list[str] = []
        for port_name in self.port_names:
            session = self.session_factory(port_name)
            try:
                session.connect()
                identity = session.identify()
                if identity.ecu != "MS43":
                    raise ValueError(
                        "Odczyt DTC 04 01 jest obecnie włączony tylko dla MS43; MS42 pozostaje zablokowany."
                    )
                raw_response = session.read_dtc_raw()
                self.port_selected.emit(port_name)
                self.completed.emit(identity, port_name, raw_response)
                return
            except Exception as error:
                failures.append(f"{port_name}: {error}")
            finally:
                session.close()
        detail = " | ".join(failures) if failures else "Nie wykryto portu szeregowego."
        self.failed.emit(f"Odczyt DTC nie powiódł się na wykrytych portach: {detail}")
