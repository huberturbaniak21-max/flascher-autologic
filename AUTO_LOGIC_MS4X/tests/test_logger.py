from datetime import datetime, timezone
from autologic_ms4x.domain.models import Parameter
from autologic_ms4x.services.logger import ParameterLogger


def test_logger_tracks_values_and_exports_csv(tmp_path):
    logger = ParameterLogger()
    now = datetime.now(timezone.utc)
    logger.add([
        Parameter("rpm", "RPM", "rpm", 800, now),
        Parameter("coolant", "Coolant", "C", 90, now),
    ], {"rpm"})
    logger.add([Parameter("rpm", "RPM", "rpm", 1000, now)], {"rpm"})
    assert logger.minimum["rpm"] == 800
    assert logger.maximum["rpm"] == 1000
    target = tmp_path / "log.csv"
    logger.export_csv(target)
    content = target.read_text(encoding="utf-8-sig")
    assert "timestamp,rpm" in content
    assert "800" in content and "1000" in content
