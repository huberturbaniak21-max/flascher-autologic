from __future__ import annotations

import threading
import time
from datetime import datetime

from PySide6.QtCore import QThread, Signal

from autologic_ms4x.domain.models import Parameter
from autologic_ms4x.services.adx import AdxDefinition
from autologic_ms4x.services.ds2 import Ds2Session
from autologic_ms4x.services.ms4x_direct import MS4xReadOnlySession


class LiveLoggerWorker(QThread):
    sample_ready = Signal(object)
    status_changed = Signal(str)
    failed = Signal(str)
    port_selected = Signal(str)

    def __init__(self, definition: AdxDefinition, port_name: str | list[str], ecu_type: str, parent=None):
        super().__init__(parent)
        self.definition = definition
        self.port_names = [port_name] if isinstance(port_name, str) else list(dict.fromkeys(port_name))
        self.ecu_type = ecu_type
        self._stop_requested = threading.Event()
        self._session: Ds2Session | None = None

    def request_stop(self) -> None:
        self._stop_requested.set()

    def run(self) -> None:
        failures: list[str] = []
        try:
            for port_name in self.port_names:
                if self._stop_requested.is_set():
                    return
                self.status_changed.emit(f"Weryfikuję ECU przez {port_name} przed uruchomieniem loggera…")
                probe = MS4xReadOnlySession(port_name)
                try:
                    probe.connect()
                    identity = probe.identify()
                except Exception as error:
                    failures.append(f"{port_name}: identyfikacja ECU nie powiodła się ({error})")
                    continue
                finally:
                    probe.close()
                if identity.ecu != self.ecu_type:
                    failures.append(f"{port_name}: wykryto {identity.ecu}, oczekiwano {self.ecu_type}")
                    continue

                session = Ds2Session(self.definition, port_name)
                self._session = session
                try:
                    self.status_changed.emit(
                        f"Łączę przez {port_name} / {self.definition.initial_baud} baud, "
                        f"ADX: {self.definition.path.name}."
                    )
                    session.connect()
                except Exception as error:
                    failures.append(f"{port_name}: ECU odpowiedziało, ale ADX nie połączył sesji ({error})")
                    try:
                        session.disconnect()
                    except Exception:
                        pass
                    self._session = None
                    continue

                self.port_selected.emit(port_name)
                self.status_changed.emit(f"Połączono z ECU przez DS2 na {port_name}.")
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
                return
            if not self._stop_requested.is_set():
                raise RuntimeError("Nie znaleziono odpowiadającego ECU. " + " | ".join(failures))
        except Exception as error:
            if not self._stop_requested.is_set():
                self.failed.emit(str(error))
        finally:
            session = self._session
            if session is not None:
                try:
                    session.disconnect()
                except Exception as error:
                    if not self._stop_requested.is_set():
                        self.failed.emit(f"Błąd zamykania DS2: {error}")
            self._session = None
            self.status_changed.emit("Rozłączono z ECU.")
