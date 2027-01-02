"""XDF-backed local BIN editing for documented configuration switches."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from autologic_ms4x.services.xdf import (
    EnumChoice,
    XdfConstant,
    XdfDefinition,
    XdfPatch,
    XdfPatchEntry,
    load_xdf,
    verify_image_size,
)


@dataclass(frozen=True)
class SwitchState:
    constant: XdfConstant
    raw_value: int
    displayed_value: float
    selected_option: EnumChoice | None


class QuickModsWorkspace:
    """Edit selected XDF configuration fields in a local working copy only."""

    def __init__(self) -> None:
        self.definition: XdfDefinition | None = None
        self.patch_definition: XdfDefinition | None = None
        self.bin_path: Path | None = None
        self._image: bytearray | None = None
        self._original_sha256: str | None = None
        self._edits: list[dict[str, object]] = []

    @property
    def ready(self) -> bool:
        return self.definition is not None and self._image is not None and self.bin_path is not None

    @property
    def edits(self) -> tuple[dict[str, object], ...]:
        return tuple(self._edits)

    @property
    def image_size(self) -> int | None:
        return len(self._image) if self._image is not None else None

    def current_image(self) -> bytes | None:
        """Return an immutable snapshot of the current local working image."""
        return bytes(self._image) if self._image is not None else None

    @property
    def original_sha256(self) -> str | None:
        return self._original_sha256

    def load_definition(self, path: str | Path) -> XdfDefinition:
        definition = load_xdf(path)
        if self._image is not None:
            verify_image_size(definition, self._image)
            for item in definition.quick_mods:
                definition.read_raw(self._image, item)
        self.definition = definition
        # A manually selected main XDF does not prove that the previously
        # loaded patchlist targets this firmware. The automatic matcher loads
        # the matching patchlist explicitly after loading its exact XDF.
        self.patch_definition = None
        self._edits.clear()
        return definition

    def load_patch_definition(self, path: str | Path) -> XdfDefinition:
        definition = load_xdf(path)
        if not definition.patches:
            raise ValueError("Definicja nie zawiera żadnych wpisów XDFPATCH.")
        if self._image is not None:
            verify_image_size(definition, self._image)
        self.patch_definition = definition
        return definition

    @property
    def patches(self) -> tuple[XdfPatch, ...]:
        return self.patch_definition.patches if self.patch_definition else ()

    def clear_definition(self) -> None:
        self.definition = None
        self.patch_definition = None
        self._edits.clear()

    def load_bin(self, path: str | Path) -> bytes:
        source = Path(path)
        try:
            image = source.read_bytes()
        except OSError as error:
            raise ValueError(f"Nie można otworzyć BIN: {error}") from error
        if not image:
            raise ValueError("Plik BIN jest pusty.")
        if self.definition is not None:
            verify_image_size(self.definition, image)
            for item in self.definition.quick_mods:
                self.definition.read_raw(image, item)
        if self.patch_definition is not None:
            verify_image_size(self.patch_definition, image)
        self.bin_path = source.resolve()
        self._image = bytearray(image)
        import hashlib

        self._original_sha256 = hashlib.sha256(image).hexdigest()
        self._edits.clear()
        return image

    def switches(self) -> tuple[SwitchState, ...]:
        if not self.ready:
            return ()
        assert self.definition is not None and self._image is not None
        result = []
        for constant in self.definition.quick_mods:
            raw_value = self.definition.read_raw(self._image, constant)
            selected = next((choice for choice in constant.choices if choice.raw_value == raw_value), None)
            result.append(
                SwitchState(
                    constant=constant,
                    raw_value=raw_value,
                    displayed_value=self.definition.decode(constant, raw_value),
                    selected_option=selected,
                )
            )
        return tuple(result)

    def apply_switch(self, key: str, raw_value: int) -> SwitchState:
        if not self.ready:
            raise ValueError("Najpierw wczytaj BIN i pasujący XDF.")
        assert self.definition is not None and self._image is not None
        constant = next(
            (item for item in self.definition.quick_mods if item.title.casefold() == key.casefold()),
            None,
        )
        if constant is None:
            raise ValueError(f"XDF nie zawiera zweryfikowanego przełącznika {key}.")

        old_raw = self.definition.read_raw(self._image, constant)
        new_raw = self.definition.encode_identity_switch(constant, raw_value)
        if old_raw == new_raw:
            return SwitchState(
                constant,
                old_raw,
                self.definition.decode(constant, old_raw),
                next((choice for choice in constant.choices if choice.raw_value == old_raw), None),
            )

        self.definition.write_raw(self._image, constant, new_raw)
        old_option = next((choice for choice in constant.choices if choice.raw_value == old_raw), None)
        new_option = next((choice for choice in constant.choices if choice.raw_value == new_raw), None)
        self._edits.append(
            {
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "key": constant.title,
                "address": f"0x{self.definition.base_offset + constant.address:X}",
                "before_raw": old_raw,
                "before_description": old_option.description if old_option else "wartość nieopisana w XDF",
                "after_raw": new_raw,
                "after_description": new_option.description if new_option else "",
                "xdf": self.definition.path.name,
                "source_sha256": self._original_sha256,
            }
        )
        return SwitchState(constant, new_raw, self.definition.decode(constant, new_raw), new_option)

    def patch_status(self, key: str) -> str:
        patch = self._find_patch(key)
        if not self.ready or self._image is None:
            raise ValueError("Najpierw wczytaj pełny BIN i dokładną definicję patcha.")
        states = [self._entry_status(entry) for entry in patch.entries]
        if all(state == "patch" for state in states):
            return "enabled"
        if all(state == "base" for state in states):
            return "disabled"
        if all(state in {"base", "patch"} for state in states):
            return "partial"
        return "conflict"

    def apply_patch(self, key: str, enabled: bool) -> str:
        if not self.ready or self._image is None:
            raise ValueError("Najpierw wczytaj pełny BIN i dokładną definicję patcha.")
        patch = self._find_patch(key)
        state = self.patch_status(key)
        if state in {"partial", "conflict"}:
            raise ValueError(
                "Bajty tego patcha są częściowo zmienione albo nie pasują do XDF. Zmiana została zablokowana."
            )
        if enabled and state == "enabled":
            return state
        if not enabled and state == "disabled":
            return state
        # Validate every entry before changing the working image. A malformed
        # or incomplete patch must never leave a half-applied local BIN.
        for entry in patch.entries:
            if entry.base_data is None:
                raise ValueError("Patch nie ma w XDF potwierdzonych bajtów bazowych; zmiana jest zablokowana.")
            end = entry.address + len(entry.patch_data)
            if entry.address < 0 or end > len(self._image):
                raise ValueError("Adres patcha wychodzi poza plik BIN.")
        for entry in patch.entries:
            assert entry.base_data is not None
            before = bytes(self._image[entry.address : entry.address + len(entry.patch_data)])
            after = entry.patch_data if enabled else entry.base_data
            self._image[entry.address : entry.address + len(after)] = after
            self._edits.append(
                {
                    "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "key": patch.title,
                    "entry": entry.name,
                    "address": f"0x{entry.address:X}",
                    "before_hex": before.hex().upper(),
                    "after_hex": after.hex().upper(),
                    "enabled": bool(enabled),
                    "xdf": self.patch_definition.path.name if self.patch_definition else None,
                    "source_sha256": self._original_sha256,
                }
            )
        return "enabled" if enabled else "disabled"

    def _find_patch(self, key: str) -> XdfPatch:
        if self.patch_definition is None:
            raise ValueError("Nie wczytano patchlisty XDF dla tego firmware.")
        patch = next(
            (item for item in self.patch_definition.patches if item.title.casefold() == key.casefold()),
            None,
        )
        if patch is None:
            raise ValueError(f"Patchlist XDF nie zawiera wpisu {key}.")
        return patch

    def _entry_status(self, entry: XdfPatchEntry) -> str:
        if self._image is None or entry.base_data is None:
            return "conflict"
        current = bytes(self._image[entry.address : entry.address + len(entry.patch_data)])
        if len(current) != len(entry.patch_data):
            return "conflict"
        if current == entry.patch_data:
            return "patch"
        if current == entry.base_data:
            return "base"
        return "conflict"

    def save_copy(
        self,
        destination: str | Path,
        *,
        overwrite: bool = False,
        image_override: bytes | None = None,
        checksum_report: dict[str, object] | None = None,
    ) -> Path:
        if not self.ready:
            raise ValueError("Nie ma gotowego obrazu BIN do zapisania.")
        assert self._image is not None and self.bin_path is not None
        image_to_save = bytes(self._image) if image_override is None else bytes(image_override)
        if len(image_to_save) != len(self._image):
            raise ValueError("Wynik checksum ma inny rozmiar niż obraz roboczy BIN.")
        target = Path(destination).resolve()
        if target == self.bin_path:
            raise ValueError("Zapis do pliku źródłowego jest zablokowany. Wybierz nową nazwę BIN.")
        if target.exists() and not overwrite:
            raise FileExistsError(f"Plik już istnieje: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)

        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=f".{target.name}.", suffix=".tmp", dir=target.parent, delete=False
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(image_to_save)
                handle.flush()
                os.fsync(handle.fileno())
            if target.exists() and not overwrite:
                raise FileExistsError(f"Plik już istnieje: {target}")
            os.replace(temp_path, target)
            temp_path = None
        finally:
            if temp_path is not None:
                try:
                    temp_path.unlink()
                except OSError:
                    pass

        if self._edits or checksum_report:
            report_path = target.with_suffix(target.suffix + ".changes.json")
            report = {
                "report_type": "AUTO_LOGIC_MS4X_LOCAL_BIN_EDITS",
                "report_version": 1,
                "source_bin": self.bin_path.name,
                "source_sha256": self._original_sha256,
                "xdf": self.definition.path.name if self.definition else None,
                "saved_bin": target.name,
                "ecu_write_performed": False,
                "edits": self._edits,
                "checksum": checksum_report,
            }
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return target
