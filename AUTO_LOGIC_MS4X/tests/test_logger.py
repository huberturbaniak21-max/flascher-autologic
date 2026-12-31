from datetime import datetime, timezone

from autologic_ms4x.domain.models import Parameter
from autologic_ms4x.services.logger import ParameterLogger


def parameter(key: str, value: float) -> Parameter:
    return Parameter(key, f"Kanał {key}", "j.u.", value, datetime.now(timezone.utc))


def test_logger_tracks_selected_min_max_without_recording_rows():
    logger = ParameterLogger()
    logger.capture([parameter("sim_01", 4), parameter("sim_02", 90)], {"sim_01"}, "MS42", recording=False)
    logger.capture([parameter("sim_01", 8)], {"sim_01"}, "MS42", recording=False)

    assert logger.minimum == {"sim_01": 4}
    assert logger.maximum == {"sim_01": 8}
    assert logger.rows == []


def test_logger_records_only_selected_channels_and_exports_csv(tmp_path):
    logger = ParameterLogger()
    logger.capture(
        [parameter("sim_01", 4), parameter("sim_02", 90)],
        {"sim_01"},
        "MS43",
        recording=True,
    )
    logger.capture([parameter("sim_01", 8)], {"sim_01"}, "MS43", recording=True)

    target = tmp_path / "session.csv"
    logger.export_csv(target)
    content = target.read_text(encoding="utf-8-sig")

    assert "timestamp,ecu_type,source,sim_01" in content
    assert "MS43" in content
    assert "SIMULATOR" in content
    assert "4" in content and "8" in content
    assert "sim_02" not in content


def test_logger_uses_parameter_sample_timestamp():
    logger = ParameterLogger()
    timestamp = datetime(2026, 12, 31, 12, 34, 56, 789000, tzinfo=timezone.utc)
    item = Parameter("sim_01", "Kanał sim_01", "j.u.", 4, timestamp)

    logger.capture([item], {"sim_01"}, "MS42", recording=True)

    assert logger.rows[0]["timestamp"] == timestamp.isoformat(timespec="milliseconds")


def test_logger_refuses_to_export_empty_session(tmp_path):
    logger = ParameterLogger()
    try:
        logger.export_csv(tmp_path / "empty.csv")
    except ValueError as error:
        assert "Brak danych" in str(error)
    else:
        raise AssertionError("Empty session should not be exported")
