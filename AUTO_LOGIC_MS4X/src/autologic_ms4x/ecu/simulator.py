import math
import random
from datetime import datetime
from autologic_ms4x.domain.models import Dtc, EcuType, Parameter
from autologic_ms4x.ecu.base import EcuAdapter


class SimulatorAdapter(EcuAdapter):
    """Deterministic-shape demo data. Never communicates with a vehicle."""

    def __init__(self, ecu_type: EcuType = EcuType.MS43, seed: int | None = None):
        self._ecu_type = ecu_type
        self._rng = random.Random(seed)
        self._tick = 0
        self._dtcs = [
            Dtc("P0171", "Przykładowy opis: mieszanka zbyt uboga, bank 1", "Zapisany"),
            Dtc("P0300", "Przykładowy opis: wykryto losowe wypadanie zapłonów", "Sporadyczny"),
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
        wobble = math.sin(self._tick / 5)
        values = [
            ("rpm", "Obroty silnika", "obr/min", 850 + wobble * 80 + self._rng.uniform(-8, 8)),
            ("coolant", "Temperatura płynu", "°C", 88 + wobble * 1.8),
            ("load", "Obciążenie", "%", 18 + wobble * 4 + self._rng.uniform(-1, 1)),
            ("throttle", "Położenie przepustnicy", "%", 7 + wobble * 1.2),
            ("maf", "Przepływ powietrza", "g/s", 4.2 + wobble * 0.4),
            ("voltage", "Napięcie instalacji", "V", 14.1 + self._rng.uniform(-0.15, 0.15)),
        ]
        return [Parameter(k, label, unit, round(value, 2), now)
                for k, label, unit, value in values]

    def read_dtcs(self) -> list[Dtc]:
        return list(self._dtcs)

    def execute_adaptation(self, adaptation_key: str) -> None:
        allowed = {"demo_throttle_reset", "demo_idle_reset"}
        if adaptation_key not in allowed:
            raise ValueError("Nieznana operacja symulacyjna.")
        # Deliberately only a no-op in memory. No ECU command is sent.
