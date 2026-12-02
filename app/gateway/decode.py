"""Decodificación de registros Modbus a valores de ingeniería."""
from __future__ import annotations

import struct
from typing import Sequence

from .models import Point

_FMT = {
    "uint16": ">H", "int16": ">h",
    "uint32": ">I", "int32": ">i", "float32": ">f",
    "uint64": ">Q", "int64": ">q", "float64": ">d",
}


def words_to_bytes(words: Sequence[int], word_order: str, byte_order: str) -> bytes:
    ws = list(words)
    if word_order == "little":
        ws.reverse()
    out = bytearray()
    for w in ws:
        b = int(w & 0xFFFF).to_bytes(2, "big")
        if byte_order == "little":
            b = bytes((b[1], b[0]))
        out += b
    return bytes(out)


def decode_registers(words: Sequence[int], p: Point) -> float | int:
    """Decodifica `word_count` registros de 16 bits según el punto."""
    if len(words) != p.word_count:
        raise ValueError(f"{p.name}: se esperaban {p.word_count} registros, llegaron {len(words)}")
    raw = words_to_bytes(words, p.word_order, p.byte_order)
    value = struct.unpack(_FMT[p.type], raw)[0]
    if p.scale == 1.0 and p.offset == 0.0 and p.precision is None and not isinstance(value, float):
        return int(value)
    result = float(value) * p.scale + p.offset
    if p.precision is not None:
        result = round(result, p.precision)
    return result


def decode_bits(bits: Sequence[bool], p: Point) -> bool:
    return bool(bits[0])
