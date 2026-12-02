"""Publicador MQTT con store-and-forward y LWT."""
from __future__ import annotations

import asyncio
import logging
import uuid

import paho.mqtt.client as mqtt

from .buffer import Outbox, Row
from .metrics import Metrics
from .models import MqttSettings

log = logging.getLogger(__name__)


class Publisher:
    def __init__(self, cfg: MqttSettings, gw_name: str, outbox: Outbox, metrics: Metrics) -> None:
        self.cfg = cfg
        self.gw_name = gw_name
        self.outbox = outbox
        self.metrics = metrics
        self.status_topic = f"{cfg.base_topic}/{gw_name}/status"
        self._stop = False
        self._wake: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=cfg.client_id or f"{gw_name}-{uuid.uuid4().hex[:8]}",
            clean_session=True,
        )
        if cfg.username:
            self._client.username_pw_set(cfg.username, cfg.password)
        if cfg.tls:
            self._client.tls_set(ca_certs=cfg.ca_file)
        self._client.will_set(self.status_topic, "offline", qos=1, retain=True)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect

    # ------------------------------------------------------------------ callbacks
    @staticmethod
    def _rc_value(reason_code) -> int:
        """paho v2 entrega un ReasonCode; se normaliza a int."""
        return int(getattr(reason_code, "value", reason_code) or 0)

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if self._rc_value(reason_code) == 0:
            log.info("MQTT conectado a %s:%s", self.cfg.host, self.cfg.port)
            self.metrics.set("nexo_mqtt_connected", 1)
            client.publish(self.status_topic, "online", qos=1, retain=True)
            self.wake()
        else:
            log.error("MQTT rechazó la conexión: %s", reason_code)
            self.metrics.set("nexo_mqtt_connected", 0)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        log.warning("MQTT desconectado (%s); se reintentará", reason_code)
        self.metrics.set("nexo_mqtt_connected", 0)

    # --------------------------------------------------------------------- ciclo
    def start(self) -> None:
        self._wake = asyncio.Event()
        self._client.connect_async(self.cfg.host, self.cfg.port, keepalive=self.cfg.keepalive)
        self._client.loop_start()

    def stop(self) -> None:
        self._stop = True
        try:
            if self._client.is_connected():
                self._client.publish(self.status_topic, "offline", qos=1, retain=True).wait_for_publish(2)
            self._client.disconnect()
        finally:
            self._client.loop_stop()

    def wake(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def _wait(self, seconds: float) -> None:
        assert self._wake is not None
        try:
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            self._wake.clear()

    def _publish_blocking(self, row: Row) -> bool:
        info = self._client.publish(row.topic, row.payload, qos=row.qos, retain=self.cfg.retain)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            return False
        if row.qos == 0:
            return True
        try:
            info.wait_for_publish(timeout=self.cfg.publish_timeout_s)
        except (RuntimeError, ValueError):
            pass
        return bool(info.is_published())

    async def run(self) -> None:
        log.info("store-and-forward activo (%d en cola)", await asyncio.to_thread(self.outbox.size))
        while not self._stop:
            if not self._client.is_connected():
                await self._wait(1.0)
                continue
            rows = await asyncio.to_thread(self.outbox.peek, self.cfg.max_inflight)
            if not rows:
                await self._wait(5.0)
                continue
            for row in rows:
                if self._stop:
                    return
                ok = await asyncio.to_thread(self._publish_blocking, row)
                if ok:
                    await asyncio.to_thread(self.outbox.ack, row.id)
                    self.metrics.inc("nexo_messages_published_total")
                else:
                    attempts = await asyncio.to_thread(self.outbox.nack, row.id)
                    self.metrics.inc("nexo_publish_errors_total")
                    delay = min(30.0, 2.0 ** min(attempts, 5))
                    log.warning("publicación fallida (intento %d); espero %.0f s", attempts, delay)
                    await self._wait(delay)
                    break
