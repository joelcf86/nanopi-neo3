import struct

import pytest

from gateway.decode import decode_bits, decode_registers, words_to_bytes
from gateway.models import Point


def P(**kw):
    base = dict(name="x", function="holding", address=0)
    base.update(kw)
    return Point(**base)


def test_uint16():
    assert decode_registers([0x00FA], P(type="uint16")) == 250


def test_int16_negativo():
    assert decode_registers([0xFFF6], P(type="int16")) == -10


def test_escala_y_precision():
    assert decode_registers([235], P(type="int16", scale=0.1, precision=1)) == 23.5


def test_float32_big():
    w = struct.unpack(">HH", struct.pack(">f", 23.5))
    assert decode_registers(list(w), P(type="float32")) == pytest.approx(23.5)


def test_float32_word_order_little():
    w = struct.unpack(">HH", struct.pack(">f", 23.5))
    assert decode_registers(list(reversed(w)), P(type="float32", word_order="little")) == pytest.approx(23.5)


def test_byte_order_little():
    assert decode_registers([0x00FA], P(type="uint16", byte_order="little")) == 0xFA00


def test_uint32():
    assert decode_registers([0x0001, 0x0002], P(type="uint32")) == 0x00010002


def test_palabras_insuficientes():
    with pytest.raises(ValueError):
        decode_registers([1], P(type="float32"))


def test_bits():
    assert decode_bits([True], P(function="coil")) is True
    assert decode_bits([False], P(function="discrete")) is False


def test_words_to_bytes():
    assert words_to_bytes([0x1234, 0x5678], "big", "big") == bytes.fromhex("12345678")
    assert words_to_bytes([0x1234, 0x5678], "little", "big") == bytes.fromhex("56781234")
