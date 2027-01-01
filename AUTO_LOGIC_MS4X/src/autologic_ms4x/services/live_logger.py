from __future__ import annotations

import threading
import time
from datetime import datetime

from PySide6.QtCore import QThread, Signal

from autologic_ms4x.domain.models import Parameter
from autologic_ms4x.services.adx import AdxDefinition
from autologic_ms4x.services.ds2 import Ds2Session


class LiveLoggerWorker(QThread):
    sample_ready = Signal(object)
    status_changed = Signal(str)
    failed = Signal(str)

    def __init__(self, definition: AdxDefinition, port_name: str, ecu_type: str, parent=None):
        super().__init__(parent)
        self.definition = definition
        self.port_name = port_name
        self.ecu_type = ecu_type
        self._stop_requested = threading.Event()
        self._session: Ds2Session | None = None

    def request_stop(self) -> None:
        self._stop_requested.set()

    def run(self) -> None:
        session = Ds2Session(self.definition, self.port_name)
        self._session = session
        try:
            self.status_changed.emit(
                f"Łączę przez {self.port_name} / {self.definition.initial_baud} baud, "
                f"ADX: {self.definition.path.name}."
            )
            session.connect()
            self.status_changed.emit(f"Połączono z ECU przez DS2 na {self.port_name}.")
            while not self._stop_requested.is_set():
                timestamp = datetime.now().astimezone()
                payload = session.poll_payload()
                decoded = self.definition.decode_payload(payload)
                values = [
                    Parameter(
                        key=item.identifier,
                        label=item.title,
                        unit=item.units,
                        value=item.value,
                        timestamp=timestamp,
                        source="ECU",
                    )
                    for item in decoded
                ]
                self.sample_ready.emit(values)
                time.sleep(0.01)
        except Exception as error:
            if not self._stop_requested.is_set():
                self.failed.emit(str(error))
        finally:
            try:
                session.disconnect()
            except Exception as error:
                if not self._stop_requested.is_set():
                    self.failed.emit(f"Błąd zamykania DS2: {error}")
            self._session = None
            self.status_changed.emit("Rozłączono z ECU.")
