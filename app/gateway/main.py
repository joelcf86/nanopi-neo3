"""NEXO-3: gateway Modbus -> MQTT con buffer local. Punto de entrada."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import signal
import sys
import time
from pathlib import Path
from typing import Any

from . import sdnotify
from .buffer import Outbox
from .config import ConfigError, load_config
from .metrics import Metrics, serve
from .modbus import DevicePoller
from .models import AppConfig
from .mqtt import Publisher

log = logging.getLogger("gateway")

_TOPIC_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def topic_part(text: str) -> str:
    return _TOPIC_SAFE.sub("_", text).strip("_") or "x"


def build_payload(cfg: AppConfig, device: str, values: dict[str, Any], quality: str) -> list[tuple[str, str]]:
    """Devuelve [(topic, json)] según el modo de publicación."""
    base = cfg.mqtt.base_topic
    gw = topic_part(cfg.gateway.name)
    dev = topic_part(device)
    ts = round(time.time(), 3)
    out: list[tuple[str, str]] = []

    if cfg.gateway.publish_mode == "point":
        for name, value in values.items():
            topic = f"{base}/{gw}/{dev}/{topic_part(name)}"
            body = {"ts": ts, "gw": cfg.gateway.name, "device": device,
                    "point": name, "value": value, "quality": quality}
            out.append((topic, json.dumps(body, separators=(",", ":"))))
    else:
        topic = f"{base}/{gw}/{dev}"
        body = {"ts": ts, "gw": cfg.gateway.name, "device": device,
                "quality": quality, "values": values}
        out.append((topic, json.dumps(body, separators=(",", ":"), ensure_ascii=False)))
    return out


async def amain(cfg: AppConfig) -> int:
    data_dir = Path(cfg.gateway.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    metrics = Metrics()
    outbox = Outbox(data_dir / "outbox.sqlite")
    publisher = Publisher(cfg.mqtt, cfg.gateway.name, outbox, metrics)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # pragma: no cover (Windows)
            pass

    async def on_data(device: str, values: dict[str, Any], quality: str) -> None:
        for topic, payload in build_payload(cfg, device, values, quality):
            await asyncio.to_thread(outbox.enqueue, topic, payload, cfg.mqtt.qos)
        metrics.set("nexo_outbox_size", await asyncio.to_thread(outbox.size))
        publisher.wake()

    pollers = [DevicePoller(d, cfg.poll, cfg.gateway, metrics, on_data) for d in cfg.devices]
    tasks = [asyncio.create_task(p.run(stop), name=f"poll-{p.dev.name}") for p in pollers]

    publisher.start()
    tasks.append(asyncio.create_task(publisher.run(), name="mqtt-drain"))

    def health() -> tuple[bool, str]:
        connected = bool(publisher._client.is_connected())  # noqa: SLF001
        size = outbox.size()
        online = sum(1 for p in pollers if p._online)  # noqa: SLF001
        ok = connected
        return ok, (f"mqtt={'up' if connected else 'down'} devices={online}/{len(pollers)} "
                    f"outbox={size}")

    srv = serve(metrics, cfg.metrics.host, cfg.metrics.port, health) if cfg.metrics.enabled else None

    async def watchdog_loop() -> None:
        while not stop.is_set():
            sdnotify.watchdog()
            metrics.set("nexo_outbox_size", await asyncio.to_thread(outbox.size))
            try:
                await asyncio.wait_for(stop.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                pass

    tasks.append(asyncio.create_task(watchdog_loop(), name="watchdog"))

    log.info("NEXO-3 '%s' iniciado con %d dispositivo(s)", cfg.gateway.name, len(pollers))
    sdnotify.ready()
    await stop.wait()

    log.info("deteniendo...")
    sdnotify.stopping()
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    publisher.stop()
    await asyncio.to_thread(outbox.checkpoint)
    outbox.close()
    if srv is not None:
        srv.shutdown()
    for p in pollers:
        p.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="NEXO-3 gateway Modbus -> MQTT")
    ap.add_argument("-c", "--config", default="/etc/nexo/config.toml")
    ap.add_argument("--check", action="store_true", help="valida la configuración y sale")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"config: {exc}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=getattr(logging, cfg.gateway.log_level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )

    if args.check:
        total = sum(len(d.points) for d in cfg.devices)
        print(f"OK  gateway={cfg.gateway.name}  devices={len(cfg.devices)}  puntos={total}")
        for d in cfg.devices:
            print(f"  - {d.name}: {d.transport} unit={d.unit} puntos={len(d.points)}")
        return 0

    try:
        return asyncio.run(amain(cfg))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
