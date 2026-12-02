"""Poller Modbus TCP/RTU con agrupación de lecturas y detección de cambio."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient
from pymodbus.exceptions import ModbusException

from .decode import decode_bits, decode_registers
from .metrics import Metrics
from .models import Device, GatewaySettings, Point, PollSettings

log = logging.getLogger(__name__)

PublishFn = Callable[[str, dict[str, Any], str], Awaitable[None]]


@dataclass
class Block:
    function: str
    start: int
    count: int
    points: list[Point] = field(default_factory=list)


def build_blocks(points: list[Point], max_gap: int) -> list[Block]:
    """Agrupa puntos contiguos para minimizar el número de tramas Modbus."""
    by_fn: dict[str, list[Point]] = defaultdict(list)
    for p in points:
        by_fn[p.function].append(p)

    blocks: list[Block] = []
    for fn, pts in by_fn.items():
        pts = sorted(pts, key=lambda p: p.address)
        limit = 2000 if fn in ("coil", "discrete") else 125
        cur: Block | None = None
        for p in pts:
            width = 1 if p.is_bit else p.word_count
            if cur is None:
                cur = Block(fn, p.address, width, [p])
                continue
            cur_end = cur.start + cur.count
            if p.address - cur_end <= max_gap and (p.address + width - cur.start) <= limit:
                cur.count = max(cur.count, p.address + width - cur.start)
                cur.points.append(p)
            else:
                blocks.append(cur)
                cur = Block(fn, p.address, width, [p])
        if cur is not None:
            blocks.append(cur)
    return blocks


class DevicePoller:
    def __init__(
        self,
        dev: Device,
        poll: PollSettings,
        gw: GatewaySettings,
        metrics: Metrics,
        publish: PublishFn,
    ) -> None:
        self.dev = dev
        self.poll = poll
        self.gw = gw
        self.metrics = metrics
        self.publish = publish
        self.blocks = build_blocks(dev.points, dev.max_gap)
        self._client: AsyncModbusTcpClient | AsyncModbusSerialClient | None = None
        self._last: dict[str, Any] = {}
        self._last_pub = 0.0
        self._last_bad = 0.0
        self._online = False

    # ------------------------------------------------------------------ cliente
    def _make_client(self) -> None:
        d = self.dev
        if d.transport == "tcp":
            self._client = AsyncModbusTcpClient(d.host, port=d.port, timeout=d.timeout)
        else:
            self._client = AsyncModbusSerialClient(
                port=d.serial_port,
                baudrate=d.baudrate,
                bytesize=d.bytesize,
                parity=d.parity,
                stopbits=d.stopbits,
                timeout=d.timeout,
            )

    async def _ensure_connected(self) -> None:
        if self._client is None:
            self._make_client()
        assert self._client is not None
        if not self._client.connected:
            ok = await self._client.connect()
            if not ok:
                raise ConnectionError(f"{self.dev.name}: no se pudo conectar")

    # ------------------------------------------------------------------ lectura
    async def _read_block(self, b: Block) -> dict[str, Any]:
        assert self._client is not None
        last_exc: Exception | None = None
        for attempt in range(self.poll.retries + 1):
            try:
                if b.function == "coil":
                    rr = await self._client.read_coils(b.start, count=b.count, slave=self.dev.unit)
                elif b.function == "discrete":
                    rr = await self._client.read_discrete_inputs(b.start, count=b.count, slave=self.dev.unit)
                elif b.function == "input":
                    rr = await self._client.read_input_registers(b.start, count=b.count, slave=self.dev.unit)
                else:
                    rr = await self._client.read_holding_registers(b.start, count=b.count, slave=self.dev.unit)
                if rr.isError():
                    raise ModbusException(str(rr))
                return self._decode(b, rr)
            except Exception as exc:  # noqa: BLE001 - se reintenta
                last_exc = exc
                if attempt < self.poll.retries:
                    await asyncio.sleep(self.poll.retry_backoff_ms / 1000.0)
                    try:
                        await self._ensure_connected()
                    except Exception:  # noqa: BLE001
                        pass
        raise last_exc or ModbusException("lectura fallida")

    def _decode(self, b: Block, rr) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if b.function in ("coil", "discrete"):
            bits = list(rr.bits)
            for p in b.points:
                idx = p.address - b.start
                out[p.name] = decode_bits(bits[idx:idx + 1], p)
        else:
            regs = list(rr.registers)
            for p in b.points:
                idx = p.address - b.start
                out[p.name] = decode_registers(regs[idx:idx + p.word_count], p)
        return out

    # ------------------------------------------------------------- publicación
    def _should_publish(self, values: dict[str, Any]) -> bool:
        now = time.monotonic()
        changed = False
        for p in self.dev.points:
            if p.name not in values:
                continue
            new = float(values[p.name])
            prev = self._last.get(p.name)
            if prev is None or abs(new - float(prev)) >= max(p.deadband, 1e-12):
                changed = True
                break
        if changed or (now - self._last_pub) >= self.gw.heartbeat_s:
            self._last.update(values)
            self._last_pub = now
            return True
        return False

    def _mark_online(self, online: bool) -> None:
        if online != self._online:
            self._online = online
            log.info("%s: %s", self.dev.name, "online" if online else "offline")
        self.metrics.set(f'nexo_device_online{{device="{self.dev.name}"}}', 1 if online else 0)

    # ------------------------------------------------------------------- bucle
    async def run(self, stop: asyncio.Event) -> None:
        interval = self.poll.interval_ms / 1000.0
        backoff = self.poll.reconnect_backoff_s
        log.info("%s: %d bloques, intervalo %.0f ms", self.dev.name, len(self.blocks), interval * 1000)
        while not stop.is_set():
            t0 = time.monotonic()
            try:
                await self._ensure_connected()
                values: dict[str, Any] = {}
                for b in self.blocks:
                    values.update(await self._read_block(b))

                self.metrics.inc(f'nexo_polls_total{{device="{self.dev.name}"}}')
                self.metrics.set(
                    f'nexo_last_poll_timestamp_seconds{{device="{self.dev.name}"}}', time.time()
                )
                self._mark_online(True)

                if self._should_publish(values):
                    await self.publish(self.dev.name, values, "good")
                    self.metrics.inc(
                        f'nexo_points_published_total{{device="{self.dev.name}"}}', len(values)
                    )
                backoff = self.poll.reconnect_backoff_s
            except Exception as exc:  # noqa: BLE001
                self.metrics.inc(f'nexo_poll_errors_total{{device="{self.dev.name}"}}')
                self._mark_online(False)
                now = time.monotonic()
                if now - self._last_bad >= self.gw.heartbeat_s:
                    self._last_bad = now
                    await self.publish(self.dev.name, {"error": str(exc)}, "bad")
                log.warning("%s: %s (reintento en %.0f s)", self.dev.name, exc, backoff)
                try:
                    if self._client is not None:
                        self._client.close()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    await asyncio.wait_for(stop.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 2, 60.0)
                continue

            elapsed = time.monotonic() - t0
            try:
                await asyncio.wait_for(stop.wait(), timeout=max(0.0, interval - elapsed))
            except asyncio.TimeoutError:
                pass

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001
                pass
