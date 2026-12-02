"""Carga y validación de config.toml (stdlib tomllib, sin dependencias)."""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from .models import (
    AppConfig, Device, GatewaySettings, MetricsSettings, MqttSettings,
    Point, PollSettings,
)

VALID_FUNCTIONS = {"holding", "input", "coil", "discrete"}
VALID_TYPES = {"uint16", "int16", "uint32", "int32", "float32", "uint64", "int64", "float64"}


class ConfigError(ValueError):
    pass


def _req(d: dict[str, Any], key: str, where: str) -> Any:
    if key not in d:
        raise ConfigError(f"falta '{key}' en {where}")
    return d[key]


def _point(raw: dict[str, Any], where: str) -> Point:
    name = _req(raw, "name", where)
    function = raw.get("function", "holding")
    if function not in VALID_FUNCTIONS:
        raise ConfigError(f"{where}: función '{function}' inválida")
    rtype = raw.get("type", "uint16")
    if rtype not in VALID_TYPES:
        raise ConfigError(f"{where}: tipo '{rtype}' inválido")
    address = int(_req(raw, "address", where))
    if address < 0 or address > 65535:
        raise ConfigError(f"{where}: dirección fuera de rango")
    return Point(
        name=str(name),
        function=function,
        address=address,
        type=rtype,
        scale=float(raw.get("scale", 1.0)),
        offset=float(raw.get("offset", 0.0)),
        unit=str(raw.get("unit", "")),
        precision=raw.get("precision"),
        deadband=float(raw.get("deadband", 0.0)),
        word_order=raw.get("word_order", "big"),
        byte_order=raw.get("byte_order", "big"),
    )


def _device(raw: dict[str, Any], idx: int) -> Device:
    where = f"devices[{idx}]"
    name = str(_req(raw, "name", where))
    transport = raw.get("transport", "tcp")
    if transport not in ("tcp", "rtu"):
        raise ConfigError(f"{where}: transport debe ser tcp o rtu")

    pts_raw = _req(raw, "points", where)
    if not isinstance(pts_raw, list) or not pts_raw:
        raise ConfigError(f"{where}: 'points' debe ser una lista no vacía")
    points = [_point(p, f"{where}.points[{i}]") for i, p in enumerate(pts_raw)]

    seen: set[str] = set()
    for p in points:
        if p.name in seen:
            raise ConfigError(f"{where}: punto duplicado '{p.name}'")
        seen.add(p.name)

    dev = Device(
        name=name,
        transport=transport,
        points=points,
        unit=int(raw.get("unit", 1)),
        host=str(raw.get("host", "127.0.0.1")),
        port=int(raw.get("port", 502)),
        serial_port=str(raw.get("serial_port", "/dev/ttyS1")),
        baudrate=int(raw.get("baudrate", 19200)),
        parity=str(raw.get("parity", "N")).upper(),
        stopbits=int(raw.get("stopbits", 1)),
        bytesize=int(raw.get("bytesize", 8)),
        timeout=float(raw.get("timeout_s", 0.8)),
        max_gap=int(raw.get("max_gap", 8)),
    )
    if not 0 <= dev.unit <= 247:
        raise ConfigError(f"{where}: unit fuera de rango (0..247)")
    if dev.transport == "rtu" and dev.parity not in ("N", "E", "O"):
        raise ConfigError(f"{where}: parity debe ser N, E u O")
    return dev


def load_config(path: str | Path) -> AppConfig:
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"no existe el archivo {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"TOML inválido en {path}: {exc}") from exc

    g = raw.get("gateway", {})
    m = raw.get("mqtt", {})
    p = raw.get("poll", {})
    met = raw.get("metrics", {})

    devices_raw = raw.get("devices", [])
    if not isinstance(devices_raw, list) or not devices_raw:
        raise ConfigError("se necesita al menos un [[devices]]")
    devices = [_device(d, i) for i, d in enumerate(devices_raw)]

    names = [d.name for d in devices]
    if len(names) != len(set(names)):
        raise ConfigError("nombres de dispositivo duplicados")

    cfg = AppConfig(
        gateway=GatewaySettings(
            name=str(g.get("name", "nexo-01")),
            data_dir=str(g.get("data_dir", "/data/nexo")),
            log_level=str(g.get("log_level", "INFO")).upper(),
            heartbeat_s=float(g.get("heartbeat_s", 60.0)),
            publish_mode=g.get("publish_mode", "batch"),
        ),
        mqtt=MqttSettings(
            host=str(m.get("host", "127.0.0.1")),
            port=int(m.get("port", 1883)),
            username=m.get("username"),
            password=m.get("password"),
            tls=bool(m.get("tls", False)),
            ca_file=m.get("ca_file"),
            base_topic=str(m.get("base_topic", "nexo")).strip("/"),
            qos=int(m.get("qos", 1)),
            retain=bool(m.get("retain", False)),
            client_id=m.get("client_id"),
            keepalive=int(m.get("keepalive", 30)),
            publish_timeout_s=float(m.get("publish_timeout_s", 5.0)),
            max_inflight=int(m.get("max_inflight", 50)),
        ),
        poll=PollSettings(
            interval_ms=int(p.get("interval_ms", 1000)),
            retries=int(p.get("retries", 2)),
            retry_backoff_ms=int(p.get("retry_backoff_ms", 250)),
            reconnect_backoff_s=float(p.get("reconnect_backoff_s", 5.0)),
        ),
        metrics=MetricsSettings(
            enabled=bool(met.get("enabled", True)),
            host=str(met.get("host", "127.0.0.1")),
            port=int(met.get("port", 9101)),
        ),
        devices=devices,
    )
    if cfg.gateway.publish_mode not in ("batch", "point"):
        raise ConfigError("gateway.publish_mode debe ser batch o point")
    if cfg.mqtt.qos not in (0, 1, 2):
        raise ConfigError("mqtt.qos debe ser 0, 1 o 2")
    if cfg.poll.interval_ms < 50:
        raise ConfigError("poll.interval_ms demasiado bajo (mínimo 50)")
    return cfg
