"""XDF-backed local BIN editing for documented configuration switches."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from autologic_ms4x.services.xdf import EnumChoice, XdfConstant, XdfDefinition, load_xdf, verify_image_size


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
        self._edits.clear()
        return definition

    def clear_definition(self) -> None:
        self.definition = None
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

    def save_copy(self, destination: str | Path, *, overwrite: bool = False) -> Path:
        if not self.ready:
            raise ValueError("Nie ma gotowego obrazu BIN do zapisania.")
        assert self._image is not None and self.bin_path is not None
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
                handle.write(self._image)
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

        if self._edits:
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
            }
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return target
