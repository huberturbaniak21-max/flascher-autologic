from abc import ABC, abstractmethod

from autologic_ms4x.domain.models import (
    Adaptation,
    Dtc,
    EcuIdentity,
    EcuType,
    FeatureSupport,
    Parameter,
)


class EcuAdapter(ABC):
    """Safe boundary for ECU data providers.

    This project currently ships only a simulator. A future real adapter must
    implement and document each ECU-specific operation before it is exposed.
    """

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

    @abstractmethod
    def read_identity(self) -> EcuIdentity:
        raise NotImplementedError

    @abstractmethod
    def read_io_status(self) -> dict[str, str] | None:
        raise NotImplementedError

    @abstractmethod
    def list_adaptations(self) -> list[Adaptation]:
        raise NotImplementedError

    @abstractmethod
    def list_feature_support(self) -> list[FeatureSupport]:
        raise NotImplementedError

    def clear_dtcs(self) -> None:
        raise NotImplementedError("Kasowanie DTC nie jest dostępne w tym adapterze.")

    def execute_adaptation(self, adaptation_key: str) -> None:
        raise NotImplementedError("Adaptacja nie jest dostępna w tym adapterze.")
