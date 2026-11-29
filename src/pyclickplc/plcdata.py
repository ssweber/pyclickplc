"""Read / write Click PLC 'Read Data from PLC' CSV dump files.

The Click Programming Software can export a full snapshot of PLC memory
via PLC > Read Data from PLC... > All > Save, and reload it via
PLC > Write Data into PLC > File Select.  This module handles both
directions.
"""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from pathlib import Path

from ._cp1252 import txt_byte_to_char, txt_char_to_byte
from .addresses import format_address_display, parse_address
from .banks import BANKS, DataType, is_valid_address

__all__ = ["PlcDataReadError", "read_plc_data", "write_plc_data"]

_SECTION_START = re.compile(r"^<(\w+)=START>$")
_SECTION_END = re.compile(r"^</(\w+)=END>$")

# Section order matches Click Programming Software export
_SECTION_ORDER: tuple[str, ...] = (
    "X",
    "Y",
    "C",
    "T",
    "CT",
    "DS",
    "DD",
    "DH",
    "DF",
    "TD",
    "CTD",
    "TXT",
)

# X/Y layout: base unit row covers 1-16 + 21-36, expansion rows cover 1-16
_XY_HEADER_OFFSETS = list(range(1, 17)) + list(range(21, 37))
_XY_BASE_OFFSETS = _XY_HEADER_OFFSETS  # 32 columns for first row
_XY_EXPANSION_OFFSETS = list(range(1, 17))  # 16 columns for expansion rows
_XY_ROW_STARTS = (1, 101, 201, 301, 401, 501, 601, 701, 801)

# Standard banks: 10 addresses per row
_STD_STRIDE = 10
_STD_HEADER_OFFSETS = list(range(1, _STD_STRIDE + 1))

# CLICK writes this in a DF cell when it can't display the value. read_plc_data reads it as a
# NaN. write_plc_data refuses a NaN or an infinity, because CLICK's editor can't enter one. A
# PLC can still hold one, because a program or a Modbus write can put it there.
_DF_ERROR = "Err-Format"

# CLICK writes a DF value in fixed point with 8 decimals, and with no more than 40 digits in all.
# So it writes 3e38 with one decimal. For a large value, CLICK writes 19 or 20 significant digits
# and then zeros. No rule is known that says which. Near 1e30, CLICK changes from 20 digits to 19
# between the float32 values 0x7154FFFF (20 digits) and 0x71550000 (19 digits). But no single
# limit on the first 20 digits fits every value. CLICK writes 20 digits for 1.0548e35 and
# 1.0548e38, and 19 for 1.0546e25. For 1.07e30, CLICK's last digit is neither the exact value
# rounded up nor the exact value rounded down.
#
# This code writes 20 significant digits when the first 20 digits, read as an integer, are less
# than _DF_KEPT_LIMIT. Otherwise it writes 19. It rounds half to even. The limit lies between the
# first 20 digits of 0x7154FFFF and those of 0x71550000. The result matches CLICK for 70 of the 74
# large values whose CLICK text is known. The four that differ are 1.0546e25, 1.0548e35,
# 1.0548e38 and 1.07e30. Most of the 74 lie near 1.05e30. Where the result differs from CLICK's
# text in the last digits, it still reads back as the same float32.
_DF_DECIMALS = 8
_DF_MAX_DIGITS = 40
_DF_KEPT_LIMIT = 10_547_249 * 10**12

# CLICK writes a TXT byte that is a space, a control character or above 0x7E as "$" and the
# byte in uppercase hex, without leading zeros. A space becomes "$20", a carriage return "$D"
# and 0xC8 "$C8". CLICK writes every other character as itself, without quotes. So '"' is
# written as '"', and "$" as a lone "$". A TXT cell holds one character, so a cell that holds
# "$" and hex digits is a code. CLICK also writes "," as itself, and the comma splits the row
# into one cell too many.
_TXT_ESCAPE = re.compile(r"\$([0-9A-Fa-f]{1,2})")

# Defaults per data type (used by skip_default)
_DEFAULTS: dict[DataType, bool | int | float | str] = {
    DataType.BIT: False,
    DataType.INT: 0,
    DataType.INT2: 0,
    DataType.HEX: 0,
    DataType.FLOAT: 0.0,
    DataType.TXT: "",
}


def _parse_value(raw: str, data_type: DataType) -> bool | int | float | str:
    """Convert a raw CSV cell to a native Python value."""
    if data_type == DataType.BIT:
        return raw.strip() == "1"
    if data_type in (DataType.INT, DataType.INT2):
        return int(raw)
    if data_type == DataType.FLOAT:
        return math.nan if raw == _DF_ERROR else float(raw)
    if data_type == DataType.HEX:
        return int(raw, 16)
    if data_type == DataType.TXT:
        escaped = _TXT_ESCAPE.fullmatch(raw)
        return txt_byte_to_char(int(escaped.group(1), 16)) if escaped else raw
    return raw  # pragma: no cover


class PlcDataReadError(ValueError):
    """Raised when ``read_plc_data`` can't tell what some TXT addresses in the file hold.

    ``read_plc_data`` reads the whole file before it raises this error.

    Attributes:
        values: Every other address in the file, as ``read_plc_data`` would return them.
        addresses: The TXT addresses whose value ``read_plc_data`` can't tell, in file order.
    """

    def __init__(
        self, values: dict[str, bool | int | float | str], addresses: tuple[str, ...]
    ) -> None:
        self.values = values
        self.addresses = addresses
        shown = ", ".join(addresses[:10])
        if len(addresses) > 10:
            shown += f" and {len(addresses) - 10} more"
        super().__init__(
            f"read_plc_data can't tell what {shown} hold. CLICK writes a TXT comma without "
            "quotes, so a row with a comma and an empty address can be read in more than one "
            "way. Check these addresses in CLICK. The error's values attribute holds every "
            "other address."
        )

    def __reduce__(self) -> tuple[type[PlcDataReadError], tuple[object, ...]]:
        return (type(self), (self.values, self.addresses))


# Marks a TXT cell whose value read_plc_data can't tell.
_UNKNOWN = object()


def _read_txt_cells(pieces: list[str], count: int) -> list[object] | None:
    """Return the *count* TXT cells that CLICK wrote as *pieces*, or None if no list fits.

    *pieces* is the row split at every comma. CLICK writes a TXT comma without quotes, so a
    comma cell splits into two empty pieces. An empty cell is one empty piece, and any other
    cell is one piece. When the pieces fit more than one list of cells, a cell that differs
    between the lists is ``_UNKNOWN``.
    """
    end = len(pieces)

    def steps(i: int) -> list[tuple[int, str]]:
        # Each way to read one cell from piece i, as (index of the piece after the cell, cell).
        if i >= end:
            return []
        if pieces[i]:
            return [(i + 1, pieces[i])]
        if i + 1 < end and pieces[i + 1] == "":
            return [(i + 1, ""), (i + 2, ",")]
        return [(i + 1, "")]

    # done[j] holds each piece index from which cells j..count-1 can use up every piece.
    done: list[set[int]] = [set() for _ in range(count + 1)]
    done[count].add(end)
    for j in range(count - 1, -1, -1):
        done[j] = {i for i in range(end + 1) if any(n in done[j + 1] for n, _ in steps(i))}
    if 0 not in done[0]:
        return None

    cells: list[object] = []
    starts = {0}
    for j in range(count):
        found: set[str] = set()
        after: set[int] = set()
        for i in starts:
            for n, cell in steps(i):
                if n in done[j + 1]:
                    found.add(cell)
                    after.add(n)
        cells.append(found.pop() if len(found) == 1 else _UNKNOWN)
        starts = after
    return cells


def read_plc_data(
    path: str | Path,
    *,
    skip_default: bool = False,
) -> dict[str, bool | int | float | str]:
    """Parse a Click PLC 'Read Data from PLC' CSV dump.

    Args:
        path: Path to the CSV file exported from Click Programming Software
              via PLC > Read Data from PLC... > All > Save.
        skip_default: If *True*, omit addresses whose value equals the bank
              default (``False`` for bits, ``0`` for ints, ``0.0`` for floats,
              ``""`` for text).

    Returns:
        Dict mapping normalized address strings (e.g. ``"X001"``, ``"DS1"``)
        to native Python values (``bool`` for bits, ``int`` for INT/INT2/HEX,
        ``float`` for FLOAT, ``str`` for TXT). CLICK shows ``Err-Format`` for
        a DF value it can't display. This function returns ``float("nan")`` for it. A TXT
        cell that CLICK writes as ``$`` and a hex code (``$20``) becomes that character
        (``" "``).

        CLICK writes a TXT comma without quotes, so a TXT row that holds a comma has a
        cell too many. This function rejoins the cells. If the row also holds an empty
        address, the row may fit more than one reading. Then each address whose value
        differs between the readings is unknown. An unknown address may hold a comma,
        nothing, or a character that the comma moved.

    Raises:
        PlcDataReadError: Some TXT addresses are unknown. The error names them and holds
            the values of the other addresses. It is a ``ValueError``.
        ValueError: A row has more or fewer cells than the header has addresses
            for it, and no reading of TXT commas explains the difference. The message names
            the row's first address.
    """
    text = Path(path).read_text()
    lines = text.splitlines()

    result: dict[str, bool | int | float | str] = {}
    unknown: list[str] = []
    bank_name: str | None = None
    col_offsets: list[int] = []
    data_type: DataType | None = None

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Section start
        m = _SECTION_START.match(line)
        if m:
            bank_name = m.group(1)
            cfg = BANKS.get(bank_name)
            data_type = cfg.data_type if cfg else None
            col_offsets = []
            continue

        # Section end
        if _SECTION_END.match(line):
            bank_name = None
            col_offsets = []
            data_type = None
            continue

        if bank_name is None or data_type is None:
            continue

        # Strip the single trailing comma that the format always appends
        parts = line[:-1].split(",") if line.endswith(",") else line.split(",")

        # Header row
        if parts[0] == "Address":
            col_offsets = [int(x) for x in parts[1:] if x.strip()]
            continue

        # Data row: its first address, then one cell per header offset
        try:
            prefix, start_num = parse_address(parts[0])
        except ValueError:
            continue
        pieces = [part.strip() for part in parts[1:]]
        values: list[object] = list(pieces)
        addr_nums = [
            start_num + offset - 1
            for offset in col_offsets
            if is_valid_address(prefix, start_num + offset - 1)
        ]
        if data_type == DataType.TXT:
            cells = _read_txt_cells(pieces, len(addr_nums))
            if cells is not None:
                values = cells
        if len(values) != len(addr_nums):
            row = format_address_display(prefix, start_num)
            raise ValueError(f"{row} row has {len(values)} cells, not {len(addr_nums)}.")

        for addr_num, raw in zip(addr_nums, values, strict=True):
            addr = format_address_display(prefix, addr_num)
            if raw is _UNKNOWN:
                unknown.append(addr)
                continue
            raw = str(raw)
            if not raw:
                if data_type == DataType.TXT:
                    value: bool | int | float | str = ""
                else:
                    continue
            else:
                value = _parse_value(raw, data_type)

            if skip_default and value == _DEFAULTS.get(data_type):
                continue

            result[addr] = value

    if unknown:
        raise PlcDataReadError(result, tuple(unknown))
    return result


def _show(value: object) -> str:
    """Return ``repr(value)`` for an error message, cut to 40 characters.

    An integer of more than 133 bits is described by its size. If ``repr`` raises ValueError
    or OverflowError, the text is the type name.
    """
    if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > 133:
        return f"an integer of {value.bit_length()} bits"
    try:
        text = repr(value)
    except (ValueError, OverflowError):
        text = type(value).__name__
    return text if len(text) <= 40 else text[:37] + "..."


def _format_float(value: bool | int | float | str, addr: str) -> str:
    """Return the text that CLICK writes in a DF cell for *value*.

    CLICK rounds the value to a float32 and writes it in fixed point.
    """
    try:
        number = float(value)
    except OverflowError:
        raise ValueError(f"{addr} value {_show(value)} is outside the float32 range.") from None
    except (TypeError, ValueError):
        raise ValueError(f"{addr} value {_show(value)} is not a float32.") from None
    if not math.isfinite(number):
        raise ValueError(f"{addr} value {number}: CLICK can't enter a NaN or an infinity.")
    try:
        (single,) = struct.unpack("<f", struct.pack("<f", number))
    except OverflowError:
        raise ValueError(f"{addr} value {number} is outside the float32 range.") from None
    exact = Decimal(single)
    decimals = min(_DF_DECIMALS, _DF_MAX_DIGITS - len(str(int(abs(exact)))))
    with localcontext() as ctx:
        ctx.prec = _DF_MAX_DIGITS + _DF_DECIMALS
        exponent = -_DF_DECIMALS
        while abs(exact).scaleb(-exponent) >= _DF_KEPT_LIMIT:
            exponent += 1
        rounded = exact.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_EVEN)
    return f"{rounded:.{decimals}f}"


def _format_text(value: bool | int | float | str, addr: str) -> str:
    """Return the text that CLICK writes in a TXT cell for *value*.

    That is the character itself, or ``$`` and the hex of the TXT byte for the character.
    """
    if value == "" or value == "\x00":
        return ""
    if not isinstance(value, str) or len(value) != 1 or (code := txt_char_to_byte(value)) is None:
        raise ValueError(f"{addr} value {_show(value)} is not a single character that cp1252 has.")
    if value == ",":
        raise ValueError(
            f"{addr} value ',': write_plc_data does not write a TXT comma, because nobody has "
            f"tested whether CLICK's Write Data into PLC reads one. Give {addr} another character."
        )
    if code <= 0x20 or code >= 0x7F:
        return f"${code:X}"
    return value


def _format_value(value: bool | int | float | str, data_type: DataType, addr: str) -> str:
    """Format a native Python value as a CSV cell."""
    if data_type == DataType.BIT:
        return "1" if value else "0"
    if data_type in (DataType.INT, DataType.INT2):
        return str(int(value))
    if data_type == DataType.FLOAT:
        return _format_float(value, addr)
    if data_type == DataType.HEX:
        return format(int(value), "x")
    if data_type == DataType.TXT:
        return _format_text(value, addr)
    return str(value)  # pragma: no cover


def write_plc_data(
    path: str | Path,
    data: Mapping[str, bool | int | float | str],
    *,
    banks: Iterable[str] | None = None,
) -> None:
    """Write a Click PLC data CSV to load via PLC > Write Data into PLC > File Select.

    Warning:
        CLICK's Write Data into PLC writes every address of each memory type
        that is in the file. It clears an address that the file leaves blank.
        This function writes every address of each bank that it includes, with
        the bank's default where *data* has no value. To change some addresses
        and keep the rest, read the PLC's data first, then write it back with
        your changes.

    Args:
        path: Output file path.
        data: Dict mapping normalized address strings (e.g. ``"X001"``,
              ``"DS1"``) to native Python values — the same format
              :func:`read_plc_data` returns.
        banks: Bank names to include, written in the order given (e.g.
              ``["DS", "DF"]``).  *None* (default) writes every bank present
              in *data*, in CLICK's order.  For a full dump, with defaults
              where *data* has no value, pass all twelve in CLICK's order:
              ``["X", "Y", "C", "T", "CT", "DS", "DD", "DH", "DF", "TD",
              "CTD", "TXT"]``.

    Raises:
        ValueError: A DF value is not a number in the float32 range, or is a NaN or
            an infinity. Or a TXT value is not one character that cp1252 has, or is a
            comma. The message names the address. CLICK's editor can't enter a NaN or
            an infinity, though a program or a Modbus write can still put one in the
            PLC. Nobody has tested whether CLICK's Write Data into PLC reads a TXT comma.
            If this function raises, it writes nothing.
    """
    # CLICK's Write Data into PLC clears every TXT address that the file leaves blank, and
    # does not ask first. For C, DS, DF and TD, CLICK asks about each blank cell ("illegal
    # value"). Yes writes 0, and No cancels the write. CLICK leaves alone a bank that is not in
    # the file. Outside TXT, this function writes 0 for an unset address and never a blank
    # cell. So CLICK should not ask about a file that this function writes. That was not tried
    # for X, Y, T, CT, DD, DH or CTD.
    if banks is not None:
        selected = list(banks)
    else:
        # Infer banks from data keys
        selected = []
        seen: set[str] = set()
        for addr in data:
            try:
                bank, _ = parse_address(addr)
            except ValueError:
                continue
            if bank not in seen:
                seen.add(bank)
                selected.append(bank)
        # Sort to match canonical section order
        order = {name: i for i, name in enumerate(_SECTION_ORDER)}
        selected.sort(key=lambda b: order.get(b, len(order)))

    lines: list[str] = []

    for bank_name in selected:
        cfg = BANKS[bank_name]
        dt = cfg.data_type

        lines.append(f"<{bank_name}=START>")

        if bank_name in ("X", "Y"):
            hdr = ",".join(str(c) for c in _XY_HEADER_OFFSETS)
            lines.append(f"Address,{hdr},")

            for j, start in enumerate(_XY_ROW_STARTS):
                offsets = _XY_BASE_OFFSETS if j == 0 else _XY_EXPANSION_OFFSETS
                vals: list[str] = []
                for off in offsets:
                    addr = format_address_display(bank_name, start + off - 1)
                    vals.append(_format_value(data.get(addr, _DEFAULTS[dt]), dt, addr))
                lines.append(f"{bank_name}{start},{','.join(vals)},")
        else:
            hdr = ",".join(str(c) for c in _STD_HEADER_OFFSETS)
            lines.append(f"Address,{hdr},")

            for start in range(cfg.min_addr, cfg.max_addr + 1, _STD_STRIDE):
                vals = []
                for off in range(1, _STD_STRIDE + 1):
                    addr_num = start + off - 1
                    if addr_num > cfg.max_addr:
                        break
                    addr = format_address_display(bank_name, addr_num)
                    vals.append(_format_value(data.get(addr, _DEFAULTS[dt]), dt, addr))
                lines.append(f"{bank_name}{start},{','.join(vals)},")

        # CLICK follows every section, the last one too, with a blank line.
        lines.append(f"</{bank_name}=END>")
        lines.append("")

    # Every cell is ASCII once TXT is escaped. CLICK ends every line with CRLF.
    Path(path).write_bytes("".join(f"{line}\r\n" for line in lines).encode("ascii"))
