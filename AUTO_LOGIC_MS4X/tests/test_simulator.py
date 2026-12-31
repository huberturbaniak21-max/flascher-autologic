from autologic_ms4x.domain.models import EcuType
from autologic_ms4x.ecu.simulator import SimulatorAdapter


def test_simulator_identifies_itself_as_simulation():
    adapter = SimulatorAdapter(EcuType.MS43, seed=1)
    assert adapter.is_simulation is True
    assert adapter.ecu_type == EcuType.MS43


def test_simulator_returns_parameter_set():
    adapter = SimulatorAdapter(seed=1)
    values = adapter.read_parameters()
    assert {item.key for item in values} == {
        "rpm", "coolant", "load", "throttle", "maf", "voltage"
    }


def test_simulator_dtcs_are_explicitly_demo_data():
    adapter = SimulatorAdapter()
    dtcs = adapter.read_dtcs()
    assert dtcs
    assert all(item.source == "SIMULATOR" for item in dtcs)


def test_adaptation_only_accepts_demo_actions():
    adapter = SimulatorAdapter()
    adapter.execute_adaptation("demo_throttle_reset")
    try:
        adapter.execute_adaptation("real_ecu_reset")
    except ValueError:
        pass
    else:
        raise AssertionError("Unknown operation should be rejected")
