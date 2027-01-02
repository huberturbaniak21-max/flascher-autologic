from __future__ import annotations

import hashlib
import json
import os
import threading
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

    def __init__(self, port_name: str | list[str], parent=None):
        super().__init__(parent)
        self.port_names = [port_name] if isinstance(port_name, str) else list(dict.fromkeys(port_name))

    def run(self) -> None:
        failures: list[str] = []
        for port_name in self.port_names:
            session = MS4xReadOnlySession(port_name)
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
        detail = " | ".join(failures) if failures else "Nie wykryto portu szeregowego."
        self.failed.emit(f"Identyfikacja DS2 nie powiodła się na wykrytych portach: {detail}")
