import csv
from pathlib import Path
from datetime import datetime
from autologic_ms4x.domain.models import Parameter


class ParameterLogger:
    def __init__(self):
        self.rows: list[dict] = []
        self.minimum: dict[str, float] = {}
        self.maximum: dict[str, float] = {}

    def add(self, parameters: list[Parameter], selected: set[str]) -> None:
        row = {"timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds")}
        for item in parameters:
            if item.key not in selected:
                continue
            row[item.key] = item.value
            self.minimum[item.key] = min(self.minimum.get(item.key, item.value), item.value)
            self.maximum[item.key] = max(self.maximum.get(item.key, item.value), item.value)
        if len(row) > 1:
            self.rows.append(row)

    def clear(self) -> None:
        self.rows.clear()
        self.minimum.clear()
        self.maximum.clear()

    def export_csv(self, path: str | Path) -> None:
        if not self.rows:
            raise ValueError("Brak danych do eksportu.")
        keys = sorted({key for row in self.rows for key in row if key != "timestamp"})
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=["timestamp", *keys], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(self.rows)
