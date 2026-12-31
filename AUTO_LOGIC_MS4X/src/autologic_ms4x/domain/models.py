from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class EcuType(str, Enum):
    MS42 = "MS42"
    MS43 = "MS43"
    UNKNOWN = "Nieustalony"


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    unit: str
    value: float
    timestamp: datetime


@dataclass(frozen=True)
class Dtc:
    code: str
    description: str
    status: str
    source: str = "SIMULATOR"


@dataclass(frozen=True)
class Adaptation:
    key: str
    label: str
    ecu_types: tuple[EcuType, ...]
    verified: bool = False
    description: str = ""
