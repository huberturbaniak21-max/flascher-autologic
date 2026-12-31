import csv
from datetime import datetime
from pathlib import Path

from autologic_ms4x.domain.models import Parameter


class ParameterLogger:
    """Tracks selected synthetic channels and optionally stores CSV samples."""

    def __init__(self):
        self.rows: list[dict[str, str | float]] = []
        self.minimum: dict[str, float] = {}
        self.maximum: dict[str, float] = {}

    def capture(
        self,
        parameters: list[Parameter],
        selected: set[str],
        ecu_type: str,
        *,
        recording: bool,
    ) -> None:
        chosen = [item for item in parameters if item.key in selected]
        for item in chosen:
            self.minimum[item.key] = min(self.minimum.get(item.key, item.value), item.value)
            self.maximum[item.key] = max(self.maximum.get(item.key, item.value), item.value)

        if not recording or not chosen:
            return

        row: dict[str, str | float] = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "ecu_type": ecu_type,
            "source": "SIMULATOR",
        }
        row.update({item.key: item.value for item in chosen})
        self.rows.append(row)

    def clear(self) -> None:
        self.rows.clear()
        self.minimum.clear()
        self.maximum.clear()

    def export_csv(self, path: str | Path) -> None:
        if not self.rows:
            raise ValueError("Brak danych do eksportu.")
        keys = sorted({key for row in self.rows for key in row if key not in {"timestamp", "ecu_type", "source"}})
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["timestamp", "ecu_type", "source", *keys],
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(self.rows)
