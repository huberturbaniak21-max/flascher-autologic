import json
from datetime import datetime
from pathlib import Path
from typing import Any

from autologic_ms4x.ecu.base import EcuAdapter


def capture_diagnostic_snapshot(adapter: EcuAdapter) -> dict[str, Any]:
    identity = adapter.read_identity()
    return {
        "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ecu_type": adapter.ecu_type.value,
        "source": "SIMULATOR" if adapter.is_simulation else "ECU",
        "identity": {
            "hardware_number": identity.hardware_number,
            "software_number": identity.software_number,
            "software_version": identity.software_version,
            "note": identity.note,
        },
        "dtcs": [
            {
                "code": item.code,
                "description": item.description,
                "status": item.status,
                "source": item.source,
            }
            for item in adapter.read_dtcs()
        ],
        "io_status": adapter.read_io_status(),
        "feature_support": [
            {
                "key": item.key,
                "label": item.label,
                "ecu_type": item.ecu_type.value,
                "status": item.status,
                "evidence": item.evidence,
            }
            for item in adapter.list_feature_support()
        ],
    }


class DiagnosticHistory:
    def __init__(self):
        self.snapshots: list[dict[str, Any]] = []

    def capture(self, adapter: EcuAdapter) -> dict[str, Any]:
        snapshot = capture_diagnostic_snapshot(adapter)
        self.snapshots.append(snapshot)
        return snapshot

    def clear(self) -> None:
        self.snapshots.clear()

    def history_rows(self) -> list[dict[str, str]]:
        """Return a newest-first, display-ready history of every DTC snapshot."""
        rows: list[dict[str, str]] = []
        for snapshot in reversed(self.snapshots):
            dtcs = snapshot["dtcs"] or [
                {
                    "code": "—",
                    "description": "Brak kodów błędów",
                    "status": "Brak",
                    "source": snapshot["source"],
                }
            ]
            for dtc in dtcs:
                rows.append(
                    {
                        "captured_at": snapshot["captured_at"],
                        "ecu_type": snapshot["ecu_type"],
                        "code": dtc["code"],
                        "description": dtc["description"],
                        "status": dtc["status"],
                        "source": dtc["source"],
                    }
                )
        return rows

    def export_json(self, path: str | Path) -> None:
        if not self.snapshots:
            raise ValueError("Brak odczytów diagnostycznych do zapisania.")
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        report = {
            "report_type": "AUTO_LOGIC_MS4X_DIAGNOSTIC_HISTORY",
            "report_version": 1,
            "note": "Raport zawiera dane symulatora offline; nie jest raportem z rzeczywistego ECU.",
            "snapshots": self.snapshots,
        }
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
