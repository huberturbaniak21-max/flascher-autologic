import math
import random
from datetime import datetime

from autologic_ms4x.domain.models import (
    Adaptation,
    Dtc,
    EcuIdentity,
    EcuType,
    FeatureSupport,
    Parameter,
)
from autologic_ms4x.ecu.base import EcuAdapter


SIMULATED_CHANNELS = (
    ("sim_01", "Kanał symulowany 01", "j.u."),
    ("sim_02", "Kanał symulowany 02", "j.u."),
    ("sim_03", "Kanał symulowany 03", "j.u."),
    ("sim_04", "Kanał symulowany 04", "j.u."),
    ("sim_05", "Kanał symulowany 05", "j.u."),
    ("sim_06", "Kanał symulowany 06", "j.u."),
)


class SimulatorAdapter(EcuAdapter):
    """Offline-only synthetic data provider; it never opens a transport."""

    def __init__(self, ecu_type: EcuType = EcuType.MS43, seed: int | None = None):
        if ecu_type not in (EcuType.MS42, EcuType.MS43):
            raise ValueError("Symulator wymaga jawnego wyboru MS42 albo MS43.")
        self._ecu_type = ecu_type
        self._rng = random.Random(seed)
        self._tick = 0
        self._dtcs = [
            Dtc("SIM-DTC-001", "Syntetyczny wpis testowy 01", "Demo"),
            Dtc("SIM-DTC-002", "Syntetyczny wpis testowy 02", "Demo"),
        ]

    @property
    def ecu_type(self) -> EcuType:
        return self._ecu_type

    @property
    def is_simulation(self) -> bool:
        return True

    def read_parameters(self) -> list[Parameter]:
        self._tick += 1
        now = datetime.now().astimezone()
        values = [
            50 + math.sin(self._tick / 5) * 12 + self._rng.uniform(-1.0, 1.0),
            35 + math.sin(self._tick / 7) * 9,
            72 + math.cos(self._tick / 6) * 14 + self._rng.uniform(-1.5, 1.5),
            20 + math.sin(self._tick / 9) * 7,
            55 + math.cos(self._tick / 8) * 11,
            42 + math.sin(self._tick / 4) * 5 + self._rng.uniform(-0.5, 0.5),
        ]
        return [
            Parameter(key, label, unit, round(value, 2), now, source="SIMULATOR")
            for (key, label, unit), value in zip(SIMULATED_CHANNELS, values, strict=True)
        ]

    def read_dtcs(self) -> list[Dtc]:
        return list(self._dtcs)

    def clear_dtcs(self) -> None:
        """Clear synthetic records held in this simulator instance only."""
        self._dtcs.clear()

    def read_identity(self) -> EcuIdentity:
        return EcuIdentity(ecu_type=self._ecu_type)

    def read_io_status(self) -> dict[str, str] | None:
        return None

    def list_adaptations(self) -> list[Adaptation]:
        # No MS42/MS43 adaptation procedure has been verified for this app.
        return []

    def list_feature_support(self) -> list[FeatureSupport]:
        return [
            FeatureSupport(
                key="live_logger",
                label="Logger parametrów",
                ecu_type=self._ecu_type,
                status="SIMULATOR_ONLY",
                evidence="Wyłącznie syntetyczne kanały; brak mapowania do ECU.",
            ),
            FeatureSupport(
                key="dtc_read",
                label="Odczyt DTC",
                ecu_type=self._ecu_type,
                status="SIMULATOR_ONLY",
                evidence="Wyłącznie syntetyczne wpisy SIM-DTC.",
            ),
            FeatureSupport(
                key="dtc_clear",
                label="Kasowanie DTC",
                ecu_type=self._ecu_type,
                status="SIMULATOR_ONLY",
                evidence="Czyści pamięć demonstracyjną w tej instancji symulatora.",
            ),
            FeatureSupport(
                key="identity",
                label="Identyfikacja ECU",
                ecu_type=self._ecu_type,
                status="UNAVAILABLE",
                evidence="Symulator nie zawiera rzeczywistych numerów HW/SW.",
            ),
            FeatureSupport(
                key="io_status",
                label="Statusy wejść/wyjść",
                ecu_type=self._ecu_type,
                status="UNAVAILABLE",
                evidence="Brak zweryfikowanego mapowania dla rzeczywistego ECU.",
            ),
            FeatureSupport(
                key="adaptations",
                label="Adaptacje serwisowe",
                ecu_type=self._ecu_type,
                status="UNVERIFIED",
                evidence="Brak zweryfikowanych procedur MS42/MS43; nic nie jest wykonywane.",
            ),
            FeatureSupport(
                key="ds2_kline",
                label="DS2/K-line",
                ecu_type=self._ecu_type,
                status="NOT_IMPLEMENTED",
                evidence="Brak warstwy transportowej.",
            ),
            FeatureSupport(
                key="k_dcan",
                label="K+DCAN",
                ecu_type=self._ecu_type,
                status="NOT_IMPLEMENTED",
                evidence="Brak warstwy transportowej.",
            ),
        ]

    def execute_adaptation(self, adaptation_key: str) -> None:
        raise ValueError("Brak zweryfikowanych adaptacji. Operacja jest zablokowana.")
