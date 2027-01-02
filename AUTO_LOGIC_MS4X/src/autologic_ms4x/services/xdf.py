"""Read and safely edit scalar settings described by a TunerPro XDF.

Only addresses, storage layout, and display equations found in the selected XDF
are used. This module never communicates with an ECU.
"""

from __future__ import annotations

import ast
import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias


Number: TypeAlias = int | float
_ENUM_LINE = re.compile(r"^\s*(-?\d+)\s*:\s*(.*?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class EnumChoice:
    raw_value: int
    description: str


@dataclass(frozen=True)
class XdfConstant:
    key: str
    title: str
    description: str
    units: str
    address: int
    size_bits: int
    little_endian: bool
    signed: bool
    equation: str
    category: str
    choices: tuple[EnumChoice, ...]

    @property
    def byte_count(self) -> int:
        return self.size_bits // 8


@dataclass(frozen=True)
class XdfPatchEntry:
    name: str
    address: int
    patch_data: bytes
    base_data: bytes | None


@dataclass(frozen=True)
class XdfPatch:
    key: str
    title: str
    description: str
    entries: tuple[XdfPatchEntry, ...]


@dataclass(frozen=True)
class XdfDefinition:
    path: Path
    title: str
    base_offset: int
    expected_size: int | None
    constants: tuple[XdfConstant, ...]
    patches: tuple[XdfPatch, ...] = ()

    @property
    def quick_mods(self) -> tuple[XdfConstant, ...]:
        return tuple(
            item
            for item in self.constants
            if item.title.casefold().startswith("c_conf_") and item.choices
        )

    def find_constant(self, key: str) -> XdfConstant | None:
        wanted = key.casefold()
        return next((item for item in self.constants if item.key.casefold() == wanted), None)

    def read_raw(self, image: bytes | bytearray, constant: XdfConstant) -> int:
        offset = self.base_offset + constant.address
        end = offset + constant.byte_count
        if offset < 0 or end > len(image):
            raise ValueError(
                f"XDF adres poza plikiem BIN: {constant.title} @ 0x{offset:X}, rozmiar {len(image)} B."
            )
        return int.from_bytes(
            image[offset:end],
            byteorder="little" if constant.little_endian else "big",
            signed=constant.signed,
        )

    def write_raw(self, image: bytearray, constant: XdfConstant, value: int) -> None:
        offset = self.base_offset + constant.address
        end = offset + constant.byte_count
        if offset < 0 or end > len(image):
            raise ValueError(
                f"XDF adres poza plikiem BIN: {constant.title} @ 0x{offset:X}, rozmiar {len(image)} B."
            )
        image[offset:end] = int(value).to_bytes(
            constant.byte_count,
            byteorder="little" if constant.little_endian else "big",
            signed=constant.signed,
        )

    def decode(self, constant: XdfConstant, raw_value: int) -> float:
        return float(_evaluate(constant.equation, {"X": raw_value}))

    def encode_identity_switch(self, constant: XdfConstant, value: int) -> int:
        """Return the raw value for a switch only when the XDF equation is identity."""
        slope, intercept = _affine(constant.equation)
        if abs(slope - 1.0) > 1e-12 or abs(intercept) > 1e-12:
            raise ValueError(
                f"Przełącznik {constant.title} ma nieliniowe lub przeskalowane równanie XDF; edycja zablokowana."
            )
        if not any(choice.raw_value == value for choice in constant.choices):
            raise ValueError(f"Wartość {value} nie występuje w opcjach XDF dla {constant.title}.")
        bits = constant.size_bits
        if constant.signed:
            minimum, maximum = -(2 ** (bits - 1)), 2 ** (bits - 1) - 1
        else:
            minimum, maximum = 0, 2**bits - 1
        if not minimum <= value <= maximum:
            raise ValueError(f"Wartość {value} przekracza zakres pola {constant.title}.")
        return value


def load_xdf(path: str | Path) -> XdfDefinition:
    source = Path(path)
    try:
        root = ET.parse(source).getroot()
    except (OSError, ET.ParseError) as error:
        raise ValueError(f"Nie można odczytać definicji XDF: {error}") from error

    if _local_name(root.tag).casefold() != "xdfformat":
        raise ValueError("Wybrany plik nie jest definicją TunerPro XDF.")

    header = _child(root, "XDFHEADER")
    if header is None:
        raise ValueError("XDF nie zawiera sekcji XDFHEADER.")

    title = _child_text(header, "deftitle") or source.stem
    defaults = _child(header, "DEFAULTS")
    default_bits = _parse_int(_attribute(defaults, "datasizeinbits"), 8)
    default_type_flags = _parse_int(_attribute(defaults, "mmedtypeflags"), 0)
    default_little = _parse_bool(_attribute(defaults, "lsbfirst"), bool(default_type_flags & 0x02))
    default_signed = _parse_bool(_attribute(defaults, "signed"), False)

    base_element = _child(header, "BASEOFFSET")
    base_offset = _parse_int(_attribute(base_element, "offset"), 0)
    subtract = _parse_int(_attribute(base_element, "subtract"), 0)
    base_offset -= subtract

    region_sizes = []
    for region in _children(header, "REGION"):
        size = _parse_int(_attribute(region, "size"), 0)
        if size > 0:
            region_sizes.append(size)
    expected_size = max(region_sizes) if region_sizes else None

    categories = {
        _parse_int(_attribute(item, "index"), -1): _attribute(item, "name") or ""
        for item in _children(header, "CATEGORY")
    }

    constants: list[XdfConstant] = []
    for element in _children(root, "XDFCONSTANT"):
        embedded = _child(element, "EMBEDDEDDATA")
        math = _child(element, "MATH")
        if embedded is None:
            continue
        address_text = _attribute(embedded, "mmedaddress")
        if not address_text:
            continue

        size_bits = _parse_int(_attribute(embedded, "mmedelementsizebits"), default_bits)
        if size_bits <= 0 or size_bits % 8 or size_bits > 64:
            continue

        type_flags = _parse_int(_attribute(embedded, "mmedtypeflags"), default_type_flags)
        little_endian = bool(type_flags & 0x02) if _attribute(embedded, "mmedtypeflags") is not None else default_little
        signed = bool(type_flags & 0x04) if _attribute(embedded, "mmedtypeflags") is not None else default_signed
        description = _child_text(element, "description") or _child_text(element, "desc") or ""
        choices = tuple(
            EnumChoice(int(match.group(1)), match.group(2))
            for match in _ENUM_LINE.finditer(description.replace("\r", ""))
            if match.group(2)
        )
        title_text = _child_text(element, "title") or _attribute(element, "uniqueid") or "Parametr"
        category_member = _child(element, "CATEGORYMEM")
        category = categories.get(_parse_int(_attribute(category_member, "category"), -1), "")
        constants.append(
            XdfConstant(
                key=title_text,
                title=title_text,
                description=description,
                units=_child_text(element, "units") or "",
                address=_parse_int(address_text, -1),
                size_bits=size_bits,
                little_endian=little_endian,
                signed=signed,
                equation=_attribute(math, "equation") or "X",
                category=category,
                choices=choices,
            )
        )

    patches: list[XdfPatch] = []
    for element in _children(root, "XDFPATCH"):
        patch_entries: list[XdfPatchEntry] = []
        for entry in _children(element, "XDFPATCHENTRY"):
            try:
                address = _parse_int(_attribute(entry, "address"), -1)
                size = _parse_int(_attribute(entry, "datasize"), 0)
                patch_data = bytes.fromhex(_attribute(entry, "patchdata") or "")
                base_text = _attribute(entry, "basedata")
                base_data = bytes.fromhex(base_text) if base_text else None
            except ValueError:
                continue
            if address < 0 or size <= 0 or len(patch_data) < size:
                continue
            if base_data is not None and len(base_data) < size:
                continue
            patch_entries.append(
                XdfPatchEntry(
                    name=_attribute(entry, "name") or "Wpis patcha",
                    address=address,
                    patch_data=patch_data[:size],
                    base_data=base_data[:size] if base_data is not None else None,
                )
            )
        if patch_entries:
            title_text = _child_text(element, "title") or _attribute(element, "uniqueid") or "Patch XDF"
            patches.append(
                XdfPatch(
                    key=title_text,
                    title=title_text,
                    description=_child_text(element, "description") or "",
                    entries=tuple(patch_entries),
                )
            )

    if not constants:
        raise ValueError("XDF nie zawiera obsługiwanych stałych skalarnych.")
    return XdfDefinition(source, title, base_offset, expected_size, tuple(constants), tuple(patches))


def verify_image_size(definition: XdfDefinition, image: bytes | bytearray) -> None:
    if definition.expected_size is not None and len(image) != definition.expected_size:
        raise ValueError(
            f"Rozmiar BIN nie pasuje do XDF: plik ma {len(image):,} B, "
            f"a definicja opisuje {definition.expected_size:,} B."
        )


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _evaluate(equation: str, values: dict[str, Number]) -> Number:
    node = ast.parse(equation, mode="eval").body

    def evaluate(current: ast.AST) -> Number:
        if isinstance(current, ast.Constant) and isinstance(current.value, (int, float)):
            return current.value
        if isinstance(current, ast.Name) and current.id in values:
            return values[current.id]
        if isinstance(current, ast.UnaryOp) and isinstance(current.op, (ast.UAdd, ast.USub)):
            value = evaluate(current.operand)
            return value if isinstance(current.op, ast.UAdd) else -value
        if isinstance(current, ast.BinOp):
            left, right = evaluate(current.left), evaluate(current.right)
            if isinstance(current.op, ast.Add):
                return left + right
            if isinstance(current.op, ast.Sub):
                return left - right
            if isinstance(current.op, ast.Mult):
                return left * right
            if isinstance(current.op, ast.Div):
                return left / right
            if isinstance(current.op, ast.Pow):
                return left**right
            if isinstance(current.op, ast.Mod):
                return left % right
        raise ValueError(f"Równanie XDF nie należy do bezpiecznego podzbioru: {equation}")

    return evaluate(node)


def _affine(equation: str) -> tuple[float, float]:
    """Convert the supported one-variable equation to y=a*x+b."""
    node = ast.parse(equation, mode="eval").body

    def convert(current: ast.AST) -> tuple[float, float]:
        if isinstance(current, ast.Name) and current.id == "X":
            return 1.0, 0.0
        if isinstance(current, ast.Constant) and isinstance(current.value, (int, float)):
            return 0.0, float(current.value)
        if isinstance(current, ast.UnaryOp) and isinstance(current.op, (ast.UAdd, ast.USub)):
            a, b = convert(current.operand)
            return (a, b) if isinstance(current.op, ast.UAdd) else (-a, -b)
        if isinstance(current, ast.BinOp):
            la, lb = convert(current.left)
            ra, rb = convert(current.right)
            if isinstance(current.op, ast.Add):
                return la + ra, lb + rb
            if isinstance(current.op, ast.Sub):
                return la - ra, lb - rb
            if isinstance(current.op, ast.Mult):
                if la and ra:
                    raise ValueError("Iloczyn dwóch zmiennych nie jest liniowy.")
                return la * rb + ra * lb, lb * rb
            if isinstance(current.op, ast.Div) and ra == 0 and rb != 0:
                return la / rb, lb / rb
        raise ValueError(f"Równanie XDF nie jest liniowe: {equation}")

    return convert(node)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(parent: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(parent) if _local_name(child.tag).casefold() == name.casefold()]


def _child(parent: ET.Element | None, name: str) -> ET.Element | None:
    if parent is None:
        return None
    return next((child for child in list(parent) if _local_name(child.tag).casefold() == name.casefold()), None)


def _child_text(parent: ET.Element | None, name: str) -> str | None:
    child = _child(parent, name)
    return child.text.strip() if child is not None and child.text else None


def _attribute(element: ET.Element | None, name: str) -> str | None:
    if element is None:
        return None
    for key, value in element.attrib.items():
        if _local_name(key).casefold() == name.casefold():
            return value
    return None


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    return int(value.strip(), 0)


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().casefold() in {"1", "true", "yes"}
