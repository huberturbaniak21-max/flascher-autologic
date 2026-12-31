from abc import ABC, abstractmethod
from autologic_ms4x.domain.models import Dtc, EcuType, Parameter


class EcuAdapter(ABC):
    """Contract for a future, ECU-specific transport implementation."""

    @property
    @abstractmethod
    def ecu_type(self) -> EcuType:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_simulation(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def read_parameters(self) -> list[Parameter]:
        raise NotImplementedError

    @abstractmethod
    def read_dtcs(self) -> list[Dtc]:
        raise NotImplementedError

    def clear_dtcs(self) -> None:
        raise NotImplementedError("Kasowanie DTC nie jest dostępne w tym adapterze.")

    def execute_adaptation(self, adaptation_key: str) -> None:
        raise NotImplementedError("Adaptacja nie jest dostępna w tym adapterze.")
