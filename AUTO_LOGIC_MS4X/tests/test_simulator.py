import pytest

from autologic_ms4x.domain.models import EcuType
from autologic_ms4x.ecu.simulator import SIMULATED_CHANNELS, SimulatorAdapter


@pytest.mark.parametrize("ecu_type", [EcuType.MS42, EcuType.MS43])
def test_simulator_is_offline_and_identifies_selected_profile(ecu_type):
    adapter = SimulatorAdapter(ecu_type, seed=1)

    assert adapter.is_simulation is True
    assert adapter.ecu_type == ecu_type


def test_simulator_returns_only_explicitly_synthetic_channels():
    adapter = SimulatorAdapter(EcuType.MS42, seed=1)
    values = adapter.read_parameters()

    assert {item.key for item in values} == {item[0] for item in SIMULATED_CHANNELS}
    assert all(item.source == "SIMULATOR" for item in values)
    assert all(item.label.startswith("Kanał symulowany") for item in values)


def test_simulated_dtcs_are_not_real_dtc_codes():
    adapter = SimulatorAdapter()
    dtcs = adapter.read_dtcs()

    assert dtcs
    assert all(item.source == "SIMULATOR" for item in dtcs)
    assert all(item.code.startswith("SIM-DTC-") for item in dtcs)


def test_clear_dtcs_changes_simulator_only():
    adapter = SimulatorAdapter(EcuType.MS42)
    other_adapter = SimulatorAdapter(EcuType.MS42)

    adapter.clear_dtcs()

    assert adapter.read_dtcs() == []
    assert len(other_adapter.read_dtcs()) == 2


def test_no_adaptation_procedure_is_exposed_or_executed():
    adapter = SimulatorAdapter()

    assert adapter.list_adaptations() == []
    with pytest.raises(ValueError, match="Brak zweryfikowanych adaptacji"):
        adapter.execute_adaptation("throttle_reset")


def test_feature_support_is_explicitly_bound_to_each_ecu_profile():
    for ecu_type in (EcuType.MS42, EcuType.MS43):
        adapter = SimulatorAdapter(ecu_type)
        support = adapter.list_feature_support()

        assert support
        assert {item.ecu_type for item in support} == {ecu_type}
        assert all(item.status != "VERIFIED" for item in support)


def test_unknown_ecu_type_is_rejected():
    with pytest.raises(ValueError, match="jawnego wyboru MS42 albo MS43"):
        SimulatorAdapter(EcuType.UNKNOWN)
