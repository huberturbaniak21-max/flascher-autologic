"""Read TunerPro ADX logger definitions without executing arbitrary XML code."""

from __future__ import annotations

import ast
import math
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias


Number: TypeAlias = int | float


@dataclass(frozen=True)
class AdxCommand:
    identifier: str
    title: str
    baud: int | None
    data: bytes


@dataclass(frozen=True)
class AdxListen:
    identifier: str
    title: str
    baud: int | None
    header: bytes
    packet_size: int
    timeout_ms: int


@dataclass(frozen=True)
class AdxExchange:
    request: AdxCommand
    response: AdxListen


@dataclass(frozen=True)
class AdxValue:
    identifier: str
    id_hash: str
    title: str
    units: str
    packet_offset: int
    size_bits: int
    signed: bool
    little_endian: bool
    floating_point: bool
    equation: str
    native_names: tuple[str, ...]
    link_hashes: tuple[tuple[str, str], ...]
    lookup_hash: str | None


@dataclass(frozen=True)
class AdxBitmask:
    identifier: str
    title: str
    packet_offset: int
    operand: int
    result: int


@dataclass(frozen=True)
class AdxDecoded:
    identifier: str
    title: str
    units: str
    value: float


@dataclass(frozen=True)
class AdxDefinition:
    path: Path
    description: str
    initial_baud: int
    parity: str
    connect: AdxExchange
    monitor: AdxExchange
    disconnect: AdxExchange
    values: tuple[AdxValue, ...]
    bitmasks: tuple[AdxBitmask, ...]
    lookup_tables: dict[str, tuple[tuple[float, float], ...]]

    @classmethod
    def load(cls, path: str | Path) -> AdxDefinition:
        source = Path(path)
        try:
            root = ET.parse(source).getroot()
        except (OSError, ET.ParseError) as error:
            raise ValueError(f"Nie można odczytać definicji ADX: {error}") from error
        if _local_name(root.tag).casefold() != "adxformat":
            raise ValueError("Wybrany plik nie jest definicją TunerPro ADX.")
        header = _child(root, "ADXHEADER")
        defaults = _child(header, "DEFAULTS")
        if header is None:
            raise ValueError("ADX nie zawiera sekcji ADXHEADER.")
        initial_baud = _int_text(header, "baud", 9600)
        parity_code = _int_text(header, "parity", 2)
        parity = {0: "N", 1: "O", 2: "E", 3: "M", 4: "S"}.get(parity_code)
        if parity is None:
            raise ValueError(f"Nieobsługiwana parzystość ADX: {parity_code}.")

        sends: dict[str, AdxCommand] = {}
        for element in _children(root, "ADXCSENDCOMMAND"):
            identifier = _attribute(element, "id")
            if not identifier:
                continue
            data_node = _child(element, "bytestring")
            data_text = "".join(data_node.text.split()) if data_node is not None and data_node.text else ""
            if len(data_text) % 2:
                raise ValueError(f"ADX polecenie {identifier} zawiera nieparzystą liczbę znaków hex.")
            try:
                data = bytes.fromhex(data_text)
            except ValueError as error:
                raise ValueError(f"Nieprawidłowe bajty polecenia ADX {identifier}.") from error
            sends[identifier.casefold()] = AdxCommand(
                identifier,
                _attribute(element, "title") or identifier,
                _optional_int_text(element, "baud"),
                data,
            )

        listens: dict[str, AdxListen] = {}
        for element in _children(root, "ADXCLISTENPACKET"):
            identifier = _attribute(element, "id")
            if not identifier:
                continue
            header_node = _child(element, "headerstring")
            header_text = header_node.text.strip() if header_node is not None and header_node.text else ""
            try:
                response_header = bytes.fromhex(header_text)
            except ValueError as error:
                raise ValueError(f"Nieprawidłowy nagłówek odpowiedzi ADX {identifier}.") from error
            listens[identifier.casefold()] = AdxListen(
                identifier,
                _attribute(element, "title") or identifier,
                _optional_int_text(element, "baud"),
                response_header,
                _int_text(element, "packetsize", 0),
                _int_text(element, "listentimeout", 400),
            )

        macros = {(_attribute(item, "id") or "").casefold(): item for item in _children(root, "ADXMACRO")}

        def exchange(macro_id: str | None) -> AdxExchange:
            if not macro_id:
                raise ValueError("ADX nie wskazuje macro polecenia.")
            macro = macros.get(macro_id.casefold())
            if macro is None:
                raise ValueError(f"W ADX brakuje macro {macro_id}.")
            request: AdxCommand | None = None
            response: AdxListen | None = None
            for step in _children(macro, "NODE"):
                command_id = _attribute(step, "commandID") or ""
                if request is None and command_id.casefold() in sends:
                    request = sends[command_id.casefold()]
                elif request is not None and command_id.casefold() in listens:
                    response = listens[command_id.casefold()]
                    break
            if request is None or response is None:
                raise ValueError(f"ADX macro {macro_id} nie definiuje pary send/listen.")
            return AdxExchange(request, response)

        values = []
        default_bits = _int_attr(defaults, "datasizeinbits", 8)
        default_signed = _bool_attr(defaults, "signed", False)
        default_little = _bool_attr(defaults, "lsbfirst", False)
        default_float = _bool_attr(defaults, "float", False)
        for element in _children(root, "ADXVALUE"):
            math_node = _child(element, "MATH")
            identifier = _attribute(element, "id")
            id_hash = _normalize_hash(_attribute(element, "idhash"))
            if not identifier or not id_hash:
                continue
            native_names = []
            links = []
            for variable in _children(math_node, "VAR") if math_node is not None else []:
                variable_name = _attribute(variable, "varID") or "X"
                if (_attribute(variable, "type") or "native").casefold() == "link":
                    link_hash = _normalize_hash(_attribute(variable, "linkIDHash"))
                    if link_hash:
                        links.append((variable_name, link_hash))
                else:
                    native_names.append(variable_name)
            flags_node = _child(element, "flags")
            flag_bits = _int_value(flags_node, 0)
            values.append(
                AdxValue(
                    identifier,
                    id_hash,
                    _attribute(element, "title") or identifier,
                    _text(element, "units") or "",
                    _int_text(element, "packetoffset", 0),
                    _int_text(element, "sizeinbits", default_bits),
                    _bool_attr(element, "signed", default_signed),
                    bool(flag_bits & 0x02) or _bool_attr(element, "lsbfirst", default_little),
                    _bool_attr(element, "float", default_float),
                    _attribute(math_node, "equation") or "X",
                    tuple(native_names),
                    tuple(links),
                    _normalize_hash(_attribute(math_node, "lookupidhash")),
                )
            )

        bitmasks = []
        for element in _children(root, "ADXBITMASK"):
            offset = _child(element, "packetoffset")
            if offset is None:
                continue
            identifier = _attribute(element, "id")
            if identifier:
                bitmasks.append(
                    AdxBitmask(
                        identifier,
                        _attribute(element, "title") or identifier,
                        _int_value(offset, 0),
                        _int_text(element, "operand", 0),
                        _int_text(element, "result", 0),
                    )
                )

        lookup_tables: dict[str, tuple[tuple[float, float], ...]] = {}
        for element in _children(root, "ADXLOOKUPTABLE"):
            identifier = _normalize_hash(_attribute(element, "idhash"))
            if not identifier:
                continue
            entries = []
            for entry in _children(element, "tableentry"):
                input_value = _float_attr(entry, "input")
                output_value = _float_attr(entry, "output")
                if input_value is not None and output_value is not None:
                    entries.append((input_value, output_value))
            lookup_tables[identifier] = tuple(sorted(entries))

        return cls(
            path=source,
            description=_text(header, "desc") or "",
            initial_baud=initial_baud,
            parity=parity,
            connect=exchange(_text(header, "connectcmd")),
            monitor=exchange(_text(header, "monitorcmd")),
            disconnect=exchange(_text(header, "disconnectcmd")),
            values=tuple(sorted(values, key=lambda value: (value.packet_offset, value.title.casefold()))),
            bitmasks=tuple(bitmasks),
            lookup_tables=lookup_tables,
        )

    def decode_payload(self, payload: bytes) -> list[AdxDecoded]:
        cache: dict[str, float] = {}
        by_hash = {value.id_hash: value for value in self.values}

        def decode(value: AdxValue, stack: set[str]) -> float:
            if value.id_hash in cache:
                return cache[value.id_hash]
            if value.id_hash in stack:
                raise ValueError(f"Cykliczne odwołanie ADX w kanale {value.title}.")
            stack.add(value.id_hash)
            try:
                variables: dict[str, Number] = {}
                for name in value.native_names:
                    variables[name] = _native_value(value, payload)
                for name, link_hash in value.link_hashes:
                    linked = by_hash.get(link_hash)
                    if linked is None:
                        raise ValueError(f"ADX nie zawiera wartości powiązanej {link_hash}.")
                    variables[name] = decode(linked, stack)
                if not variables:
                    variables["X"] = _native_value(value, payload)
                result = float(_evaluate(value.equation, variables))
                if value.lookup_hash and value.lookup_hash in self.lookup_tables:
                    result = _interpolate(self.lookup_tables[value.lookup_hash], result)
                cache[value.id_hash] = result
                return result
            finally:
                stack.remove(value.id_hash)

        decoded = []
        for value in self.values:
            try:
                decoded.append(AdxDecoded(value.identifier, value.title, value.units, decode(value, set())))
            except (ValueError, OverflowError, ZeroDivisionError, struct.error):
                continue
        for bitmask in self.bitmasks:
            if 0 <= bitmask.packet_offset < len(payload):
                decoded.append(
                    AdxDecoded(
                        bitmask.identifier,
                        bitmask.title,
                        "on/off",
                        float((payload[bitmask.packet_offset] & bitmask.operand) == bitmask.result),
                    )
                )
        return decoded


def _native_value(value: AdxValue, payload: bytes) -> Number:
    if value.size_bits <= 0 or value.size_bits % 8:
        raise ValueError(f"Nieobsługiwany rozmiar ADX dla {value.title}.")
    byte_count = value.size_bits // 8
    start, end = value.packet_offset, value.packet_offset + byte_count
    if start < 0 or end > len(payload):
        raise ValueError(f"Pakiet ADX jest za krótki dla {value.title}.")
    data = payload[start:end]
    endian = "little" if value.little_endian else "big"
    if value.floating_point:
        if value.size_bits == 32:
            return struct.unpack("<f" if value.little_endian else ">f", data)[0]
        if value.size_bits == 64:
            return struct.unpack("<d" if value.little_endian else ">d", data)[0]
        raise ValueError(f"Nieobsługiwany float ADX {value.size_bits} bit.")
    return int.from_bytes(data, byteorder=endian, signed=value.signed)


def _evaluate(equation: str, values: dict[str, Number]) -> Number:
    node = ast.parse(equation, mode="eval").body
    functions = {
        "abs": abs,
        "sqrt": math.sqrt,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "asin": math.asin,
        "acos": math.acos,
        "atan": math.atan,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "floor": math.floor,
        "ceil": math.ceil,
        "min": min,
        "max": max,
    }

    def evaluate(current: ast.AST) -> Number:
        if isinstance(current, ast.Constant) and isinstance(current.value, (int, float)):
            return current.value
        if isinstance(current, ast.Name):
            if current.id in values:
                return values[current.id]
            if current.id == "pi":
                return math.pi
            if current.id == "e":
                return math.e
            raise ValueError(f"Nieznana zmienna w ADX: {current.id}.")
        if isinstance(current, ast.UnaryOp) and isinstance(current.op, (ast.UAdd, ast.USub)):
            operand = evaluate(current.operand)
            return operand if isinstance(current.op, ast.UAdd) else -operand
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
        if isinstance(current, ast.Call) and isinstance(current.func, ast.Name) and current.func.id in functions:
            if current.keywords:
                raise ValueError("ADX nie obsługuje nazwanych argumentów funkcji.")
            return functions[current.func.id](*(evaluate(argument) for argument in current.args))
        raise ValueError(f"Nieobsługiwane wyrażenie ADX: {equation}")

    return evaluate(node)


def _interpolate(entries: tuple[tuple[float, float], ...], value: float) -> float:
    if not entries:
        return value
    if value <= entries[0][0]:
        return entries[0][1]
    if value >= entries[-1][0]:
        return entries[-1][1]
    for (x0, y0), (x1, y1) in zip(entries, entries[1:]):
        if x0 <= value <= x1:
            return y1 if x1 == x0 else y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return entries[-1][1]


def _normalize_hash(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().upper()
    if normalized.startswith("0X"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("0") or "0"
    return "0X" + normalized


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(parent: ET.Element | None, name: str) -> list[ET.Element]:
    if parent is None:
        return []
    return [child for child in list(parent) if _local_name(child.tag).casefold() == name.casefold()]


def _child(parent: ET.Element | None, name: str) -> ET.Element | None:
    return next(iter(_children(parent, name)), None)


def _attribute(element: ET.Element | None, name: str) -> str | None:
    if element is None:
        return None
    for key, value in element.attrib.items():
        if _local_name(key).casefold() == name.casefold():
            return value
    return None


def _text(parent: ET.Element | None, name: str) -> str | None:
    element = _child(parent, name)
    return element.text.strip() if element is not None and element.text else None


def _parse_int(value: str | None, default: int = 0) -> int:
    if not value:
        return default
    return int(value.strip(), 0)


def _int_text(parent: ET.Element | None, name: str, default: int = 0) -> int:
    return _parse_int(_text(parent, name), default)


def _int_attr(parent: ET.Element | None, name: str, default: int = 0) -> int:
    return _parse_int(_attribute(parent, name), default)


def _optional_int_text(parent: ET.Element | None, name: str) -> int | None:
    value = _text(parent, name)
    return _parse_int(value) if value else None


def _int_value(element: ET.Element | None, default: int) -> int:
    return _parse_int(element.text if element is not None else None, default)


def _bool_attr(parent: ET.Element | None, name: str, default: bool) -> bool:
    value = _attribute(parent, name)
    if value is None:
        return default
    return value.strip().casefold() in {"1", "true", "yes"}


def _float_attr(parent: ET.Element, name: str) -> float | None:
    value = _attribute(parent, name)
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None
