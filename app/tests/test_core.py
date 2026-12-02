import time

from gateway.buffer import Outbox
from gateway.models import Point
from gateway.modbus import build_blocks


def test_outbox_ciclo(tmp_path):
    ob = Outbox(tmp_path / "outbox.sqlite")
    assert ob.size() == 0
    a = ob.enqueue("t/1", '{"v":1}', 1)
    b = ob.enqueue("t/2", '{"v":2}', 1)
    assert (a, b) == (1, 2)
    assert ob.size() == 2
    rows = ob.peek(10)
    assert [r.id for r in rows] == [1, 2]
    ob.ack(a)
    assert ob.size() == 1
    assert ob.peek(10)[0].id == 2
    assert ob.nack(b) == 1
    assert ob.nack(b) == 2
    ob.close()


def test_outbox_purga(tmp_path):
    ob = Outbox(tmp_path / "o.sqlite")
    ob.enqueue("t", "{}", 0)
    assert ob.purge_older_than(3600) == 0   # nada tiene más de una hora
    assert ob.purge_older_than(0) == 1      # todo es anterior a ahora
    ob.close()


def test_agrupacion_contigua():
    pts = [Point(f"p{i}", "holding", i) for i in range(4)]
    blocks = build_blocks(pts, max_gap=0)
    assert len(blocks) == 1
    assert blocks[0].start == 0 and blocks[0].count == 4


def test_agrupacion_con_hueco():
    pts = [Point("a", "holding", 0), Point("b", "holding", 10)]
    blocks = build_blocks(pts, max_gap=4)
    assert len(blocks) == 2


def test_agrupacion_hueco_pequeno():
    pts = [Point("a", "holding", 0), Point("b", "holding", 6)]
    blocks = build_blocks(pts, max_gap=8)
    assert len(blocks) == 1
    assert blocks[0].count == 7


def test_float32_ocupa_dos():
    pts = [Point("f", "holding", 0, type="float32"), Point("g", "holding", 2)]
    blocks = build_blocks(pts, max_gap=0)
    assert len(blocks) == 1 and blocks[0].count == 3


def test_limite_125_registros():
    pts = [Point("a", "holding", 0), Point("b", "holding", 124), Point("c", "holding", 125)]
    blocks = build_blocks(pts, max_gap=200)
    assert len(blocks) == 2
