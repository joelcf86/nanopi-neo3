"""Modelos de configuración del gateway NEXO-3."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Function = Literal["holding", "input", "coil", "discrete"]
RegType = Literal["uint16", "int16", "uint32", "int32", "float32", "uint64", "int64", "float64"]
WordOrder = Literal["big", "little"]

WORD_COUNT: dict[str, int] = {
    "uint16": 1, "int16": 1,
    "uint32": 2, "int32": 2, "float32": 2,
    "uint64": 4, "int64": 4, "float64": 4,
}


@dataclass(frozen=True)
class Point:
    name: str
    function: Function
    address: int
    type: RegType = "uint16"
    scale: float = 1.0
    offset: float = 0.0
    unit: str = ""
    precision: int | None = None
    deadband: float = 0.0
    word_order: WordOrder = "big"
    byte_order: WordOrder = "big"

    @property
    def word_count(self) -> int:
        return WORD_COUNT[self.type]

    @property
    def is_bit(self) -> bool:
        return self.function in ("coil", "discrete")


@dataclass
class Device:
    name: str
    transport: Literal["tcp", "rtu"]
    points: list[Point]
    unit: int = 1
    host: str = "127.0.0.1"
    port: int = 502
    serial_port: str = "/dev/ttyS1"
    baudrate: int = 19200
    parity: str = "N"
    stopbits: int = 1
    bytesize: int = 8
    timeout: float = 0.8
    max_gap: int = 8


@dataclass
class GatewaySettings:
    name: str = "nexo-01"
    data_dir: str = "/data/nexo"
    log_level: str = "INFO"
    heartbeat_s: float = 60.0
    publish_mode: Literal["batch", "point"] = "batch"


@dataclass
class MqttSettings:
    host: str = "127.0.0.1"
    port: int = 1883
    username: str | None = None
    password: str | None = None
    tls: bool = False
    ca_file: str | None = None
    base_topic: str = "nexo"
    qos: int = 1
    retain: bool = False
    client_id: str | None = None
    keepalive: int = 30
    publish_timeout_s: float = 5.0
    max_inflight: int = 50


@dataclass
class PollSettings:
    interval_ms: int = 1000
    retries: int = 2
    retry_backoff_ms: int = 250
    reconnect_backoff_s: float = 5.0


@dataclass
class MetricsSettings:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 9101


@dataclass
class AppConfig:
    gateway: GatewaySettings = field(default_factory=GatewaySettings)
    mqtt: MqttSettings = field(default_factory=MqttSettings)
    poll: PollSettings = field(default_factory=PollSettings)
    metrics: MetricsSettings = field(default_factory=MetricsSettings)
    devices: list[Device] = field(default_factory=list)
