"""Verified MS4X ADX catalog and safe, on-demand downloads."""

from __future__ import annotations

import hashlib
import os
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from autologic_ms4x.services.adx import AdxDefinition


MS4X_LOGGER_PAGE = "https://www.ms4x.net/index.php/Logger_Definition_Files"
MS4X_DOWNLOAD_BASE = "https://www.ms4x.net/index.php"
MAX_ADX_DOWNLOAD_BYTES = 2_000_000
_ALLOWED_HOSTS = {"ms4x.net", "www.ms4x.net"}


@dataclass(frozen=True)
class AdxCatalogEntry:
    key: str
    ecu_family: str
    engine: str
    version: str
    file_name: str
    patch_requirement: str

    @property
    def label(self) -> str:
        return f"{self.ecu_family} · {self.engine} · ADX {self.version}"

    @property
    def wiki_file_url(self) -> str:
        title = f"Special:Redirect/file/{self.file_name}"
        return f"{MS4X_DOWNLOAD_BASE}?{urlencode({'title': title})}"


@dataclass(frozen=True)
class DownloadedAdx:
    entry: AdxCatalogEntry
    path: Path
    sha256: str
    size_bytes: int
    from_cache: bool


@dataclass(frozen=True)
class AdxFamilyResult:
    ecu_family: str
    available: tuple[DownloadedAdx, ...]
    failures: tuple[tuple[str, str], ...]
    common_protocol: bool = False


ADX_CATALOG: tuple[AdxCatalogEntry, ...] = (
    AdxCatalogEntry(
        "ms42_m54tub25_v1_7",
        "MS42",
        "M54TUB25 (nazwa pliku MS4X: M52TUB25)",
        "v1.7",
        "Siemens_MS42_Extended_Log_v1.7_M52TUB25.adx",
        "Wymaga rozszerzonego loggera MS4X, patchlist v1.7 w ECU.",
    ),
    AdxCatalogEntry(
        "ms42_m52tub28_v1_7",
        "MS42",
        "M52TUB28",
        "v1.7",
        "Siemens_MS42_Extended_Log_v1.7_M52TUB28.adx",
        "Wymaga rozszerzonego loggera MS4X, patchlist v1.7 w ECU.",
    ),
    AdxCatalogEntry(
        "ms43_m54b22_v2_9",
        "MS43",
        "M54B22",
        "v2.9",
        "Siemens_MS43_Extended_Log_v2.9_M54B22.adx",
        "Wymaga rozszerzonego loggera MS4X, patchlist v2.9 w ECU.",
    ),
    AdxCatalogEntry(
        "ms43_m54b25_v2_9",
        "MS43",
        "M54B25",
        "v2.9",
        "Siemens_MS43_Extended_Log_v2.9_M54B25.adx",
        "Wymaga rozszerzonego loggera MS4X, patchlist v2.9 w ECU.",
    ),
    AdxCatalogEntry(
        "ms43_m54b30_v2_9",
        "MS43",
        "M54B30",
        "v2.9",
        "Siemens_MS43_Extended_Log_v2.9_M54B30.adx",
        "Wymaga rozszerzonego loggera MS4X, patchlist v2.9 w ECU.",
    ),
)


def catalog_entries(ecu_family: str | None = None) -> tuple[AdxCatalogEntry, ...]:
    if ecu_family is None:
        return ADX_CATALOG
    family = ecu_family.strip().upper()
    return tuple(entry for entry in ADX_CATALOG if entry.ecu_family == family)


def supported_extended_adx_version(ecu_family: str, software_number: str | None) -> str | None:
    """Return an ADX generation only for firmware compatibility stated by MS4X."""
    normalized = "".join(char for char in (software_number or "").upper() if char.isalnum())
    family = ecu_family.strip().upper()
    if family == "MS42" and any(version in normalized for version in ("0110C6", "0110C7")):
        return "v1.7"
    if family == "MS43" and "430069" in normalized:
        return "v2.9"
    return None


def get_catalog_entry(key: str) -> AdxCatalogEntry:
    for entry in ADX_CATALOG:
        if entry.key == key:
            return entry
    raise ValueError("Nieznana definicja loggera MS4X.")


def default_adx_cache_directory() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / ".local" / "share"
    return base / "AUTO_LOGIC MS4X" / "definitions" / "adx"


def download_adx(
    key: str,
    cache_directory: str | Path | None = None,
    *,
    opener: Callable[..., object] | None = None,
) -> DownloadedAdx:
    entry = get_catalog_entry(key)
    if Path(entry.file_name).name != entry.file_name or not entry.file_name.lower().endswith(".adx"):
        raise ValueError("Nieprawidłowa nazwa pliku ADX w katalogu MS4X.")

    cache = Path(cache_directory) if cache_directory is not None else default_adx_cache_directory()
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / entry.file_name
    request = Request(
        entry.wiki_file_url,
        headers={
            "User-Agent": "AUTO_LOGIC-MS4X-Flasher/0.4 (official-definition-download)",
            "Accept": "application/xml, application/octet-stream;q=0.9, */*;q=0.1",
        },
    )
    open_url = opener or urlopen
    try:
        with open_url(request, timeout=20) as response:
            final_url = response.geturl()
            parsed_url = urlsplit(final_url)
            if parsed_url.scheme != "https" or (parsed_url.hostname or "").casefold() not in _ALLOWED_HOSTS:
                raise ValueError("MS4X przekierował pobieranie poza zaufaną domenę HTTPS.")
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_ADX_DOWNLOAD_BYTES:
                raise ValueError("Plik ADX z MS4X przekracza dozwolony rozmiar.")
            data = response.read(MAX_ADX_DOWNLOAD_BYTES + 1)
    except ValueError:
        raise
    except Exception as error:
        raise ValueError(f"Nie udało się pobrać definicji ADX z MS4X: {error}") from error

    if not data:
        raise ValueError("MS4X zwrócił pusty plik ADX.")
    if len(data) > MAX_ADX_DOWNLOAD_BYTES:
        raise ValueError("Plik ADX z MS4X przekracza dozwolony rozmiar.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError("Odpowiedź MS4X nie zawiera poprawnego pliku XML ADX.") from error
    if root.tag.rsplit("}", 1)[-1].casefold() != "adxformat":
        raise ValueError("Odpowiedź MS4X nie jest definicją TunerPro ADX.")

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".ms4x-adx-", suffix=".download", dir=cache, delete=False
        ) as temporary:
            temporary.write(data)
            temporary_path = Path(temporary.name)
        parsed_definition = AdxDefinition.load(temporary_path)
        if not parsed_definition.values:
            raise ValueError("ADX z MS4X nie zawiera kanałów do logowania.")
        os.replace(temporary_path, target)
        temporary_path = None
    except (OSError, ValueError) as error:
        if isinstance(error, ValueError):
            raise
        raise ValueError(f"Nie można zapisać definicji ADX do pamięci aplikacji: {error}") from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return DownloadedAdx(
        entry=entry,
        path=target,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        from_cache=False,
    )


def load_cached_adx(
    key: str, cache_directory: str | Path | None = None
) -> DownloadedAdx:
    entry = get_catalog_entry(key)
    cache = Path(cache_directory) if cache_directory is not None else default_adx_cache_directory()
    path = cache / entry.file_name
    if not path.is_file():
        raise FileNotFoundError("Nie ma jeszcze tej definicji w pamięci aplikacji. Pobierz ją z MS4X przy dostępie do internetu.")
    definition = AdxDefinition.load(path)
    if not definition.values:
        raise ValueError("Zapisany w pamięci plik ADX nie zawiera kanałów do logowania.")
    data = path.read_bytes()
    if len(data) > MAX_ADX_DOWNLOAD_BYTES:
        raise ValueError("Zapisany plik ADX przekracza dozwolony rozmiar.")
    return DownloadedAdx(
        entry=entry,
        path=path,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        from_cache=True,
    )


def ensure_family_adx(ecu_family: str) -> AdxFamilyResult:
    """Cache every official ADX candidate for a detected ECU family.

    The application cannot safely infer every engine variant from OSID. It
    therefore downloads the verified family catalog and compares parsed DS2
    frames, channels, equations, and lookup tables before enabling automatic
    shared-profile selection.
    """
    family = ecu_family.strip().upper()
    entries = catalog_entries(family)
    if not entries:
        raise ValueError(f"Brak zweryfikowanych definicji ADX dla {family}.")
    available: list[DownloadedAdx] = []
    failures: list[tuple[str, str]] = []
    for entry in entries:
        try:
            result = load_cached_adx(entry.key)
        except (OSError, ValueError):
            try:
                result = download_adx(entry.key)
            except Exception as error:
                failures.append((entry.label, str(error)))
                continue
        available.append(result)
    complete = len(available) == len(entries) and not failures
    return AdxFamilyResult(
        family,
        tuple(available),
        tuple(failures),
        common_protocol=complete and profiles_share_protocol(available),
    )


def profiles_share_protocol(profiles: tuple[DownloadedAdx, ...] | list[DownloadedAdx]) -> bool:
    """Check whether a family’s engine-specific files decode the same DS2 stream.

    The label on an ADX may name an engine variant even when the actual request,
    channel offsets and conversion equations are identical. In that case the
    application can select one verified family definition without guessing the
    vehicle engine. If any parsed protocol or channel differs, leave selection
    to the user.
    """
    if len(profiles) < 2:
        return False
    try:
        definitions = [AdxDefinition.load(profile.path) for profile in profiles]
    except (AttributeError, OSError, ValueError):
        return False

    def signature(definition: AdxDefinition) -> tuple[object, ...]:
        return (
            definition.initial_baud,
            definition.parity,
            definition.connect,
            definition.monitor,
            definition.disconnect,
            definition.values,
            definition.bitmasks,
            tuple(sorted(definition.lookup_tables.items())),
        )

    first = signature(definitions[0])
    return all(signature(definition) == first for definition in definitions[1:])
