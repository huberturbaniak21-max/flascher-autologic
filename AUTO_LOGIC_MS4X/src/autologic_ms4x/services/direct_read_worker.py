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
    identity_ready = Signal(object)
    completed = Signal(object, str, str)
    failed = Signal(str)

    def __init__(self, port_name: str, parent=None):
        super().__init__(parent)
        self.port_name = port_name
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        session = MS4xReadOnlySession(self.port_name)
        try:
            self.progress.emit(ReadProgress("connect", f"Otwieram {self.port_name} · DS2 9600 8E1"))
            session.connect()
            self.progress.emit(ReadProgress("identify", "Odczytuję identyfikację sterownika"))
            identity = session.identify()
            self.identity_ready.emit(identity)
            self.progress.emit(ReadProgress("read", "Rozpoczynam pełny odczyt tylko do odczytu"))
            result = session.read_full(
                identity,
                on_progress=self.progress.emit,
                is_cancelled=self._cancel.is_set,
            )
            binary_path, report_path = self._save_result(result.identity, result.image, result.read_bytes)
            self.completed.emit(result.identity, str(binary_path), str(report_path))
        except ReadCancelled as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Odczyt ECU nie powiódł się: {error}")
        finally:
            session.close()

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
            "firmware_version_from_official_xdf_field": detect_firmware_version(identity.ecu, image),
            "read_bytes_from_ecu": read_bytes,
            "image_size": len(image),
            "image_sha256": hashlib.sha256(image).hexdigest(),
            "layout": "MS4x 512 KiB full read; unmapped gaps filled with FF",
            "read_only": True,
        }
        report_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        return binary_path, report_path
