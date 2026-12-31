import json

from autologic_ms4x.domain.models import EcuType
from autologic_ms4x.ecu.simulator import SimulatorAdapter
from autologic_ms4x.services.diagnostics import DiagnosticHistory, capture_diagnostic_snapshot


def test_snapshot_is_labelled_as_simulator_and_contains_no_real_identity():
    snapshot = capture_diagnostic_snapshot(SimulatorAdapter(EcuType.MS43))

    assert snapshot["source"] == "SIMULATOR"
    assert snapshot["ecu_type"] == "MS43"
    assert snapshot["identity"]["hardware_number"] is None
    assert snapshot["identity"]["software_number"] is None
    assert all(item["code"].startswith("SIM-DTC-") for item in snapshot["dtcs"])
    assert snapshot["io_status"] is None


def test_report_saves_history_as_explicit_offline_json(tmp_path):
    history = DiagnosticHistory()
    adapter = SimulatorAdapter(EcuType.MS42)
    history.capture(adapter)
    adapter.clear_dtcs()
    history.capture(adapter)

    target = tmp_path / "diagnostics.json"
    history.export_json(target)
    report = json.loads(target.read_text(encoding="utf-8"))

    assert report["report_type"] == "AUTO_LOGIC_MS4X_DIAGNOSTIC_HISTORY"
    assert "symulatora offline" in report["note"]
    assert len(report["snapshots"]) == 2
    assert report["snapshots"][0]["ecu_type"] == "MS42"
    assert len(report["snapshots"][0]["dtcs"]) == 2
    assert report["snapshots"][1]["dtcs"] == []


def test_history_rows_show_newest_snapshot_and_empty_dtc_reads():
    history = DiagnosticHistory()
    adapter = SimulatorAdapter(EcuType.MS42)
    history.capture(adapter)
    adapter.clear_dtcs()
    history.capture(adapter)

    rows = history.history_rows()

    assert rows[0]["description"] == "Brak kodów błędów"
    assert rows[0]["ecu_type"] == "MS42"
    assert rows[0]["source"] == "SIMULATOR"
    assert rows[1]["code"] == "SIM-DTC-001"
    assert rows[2]["code"] == "SIM-DTC-002"


def test_empty_diagnostic_history_cannot_be_exported(tmp_path):
    history = DiagnosticHistory()

    try:
        history.export_json(tmp_path / "empty.json")
    except ValueError as error:
        assert "Brak odczytów" in str(error)
    else:
        raise AssertionError("Empty report should not be exported")
