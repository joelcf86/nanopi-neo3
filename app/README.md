# NEXO-3 · gateway Modbus ↔ MQTT

Servicio de adquisición para el NanoPi NEO3: lee PLC/variadores por **Modbus TCP**
o **Modbus RTU (RS-485)**, normaliza los valores y los publica en **MQTT** con
buffer persistente (store-and-forward) para no perder datos si cae la red.

```
 ┌──────────┐  Modbus TCP   ┌─────────────────────────────┐   MQTT/TLS   ┌───────────┐
 │ PLC / HMI├──────────────►│  NEXO-3 (NanoPi NEO3)       │─────────────►│ Broker    │
 └──────────┘               │                             │              │ (Mosquitto│
 ┌──────────┐  RS-485/RTU   │  poller → decode → outbox   │              │  /EMQX)   │
 │ Variador ├──────────────►│         (SQLite WAL)        │              └─────┬─────┘
 └──────────┘               │  /metrics /healthz (HTTP)   │                    │
                            └─────────────────────────────┘              ┌─────▼─────┐
                                                                         │ SCADA/ERP │
                                                                         │ Node-RED  │
                                                                         └───────────┘
```

## 1. Por qué este diseño

| Decisión | Motivo |
|---|---|
| Python 3.11+ y `asyncio` | Disponible en Debian 13; suficiente para 1–5 k puntos/s |
| `pymodbus` 3.7.4 + `paho-mqtt` 2.1.0 | Versiones fijadas y probadas; APIs estables |
| Config en **TOML** (`tomllib`, stdlib) | Sin dependencias extra (nada de PyYAML) |
| **SQLite WAL** como outbox | Escritura atómica, sobrevive cortes de luz, sin broker extra |
| Agrupación de lecturas (`max_gap`) | 1 trama por bloque contiguo en vez de 1 por punto |
| QoS 1 + `wait_for_publish` | El mensaje solo se borra de la cola con PUBACK del broker |
| `sd_notify` + `WatchdogSec` | systemd reinicia el proceso si se cuelga |
| rootfs read-only + datos aparte | La microSD no se corrompe por escrituras (en la imagen del fabricante el root ya es overlayfs) |

## 2. Instalación en el NEO3

**Vía recomendada (probada en placa):**

```bash
# desde el repo, copiar el proyecto
tar -czf - app tools | ssh pi@10.1.12.49 'tar -C /tmp -xzf -'

# en la placa
cd /tmp && sudo bash tools/deploy-neo3.sh          # o ... /etc/nexo/config.toml
sudo systemctl start nexo-gateway
bash tools/hil-neo3.sh                             # prueba HIL completa
```

`tools/deploy-neo3.sh` crea el usuario `nexo`, instala `/opt/nexo` + venv,
valida la config, instala la unidad con el drop-in del layout real
(`ReadWritePaths=/var/lib/nexo`) y habilita el servicio sin arrancarlo.

**Instalación manual equivalente:**

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip mosquitto mosquitto-clients sqlite3
sudo useradd --system --home /opt/nexo --shell /usr/sbin/nologin \
     --groups dialout nexo
sudo mkdir -p /opt/nexo /etc/nexo
sudo install -d -m 0750 -o nexo -g nexo /var/lib/nexo
sudo cp -r app/gateway app/requirements.txt /opt/nexo/
sudo python3 -m venv /opt/nexo/.venv
sudo /opt/nexo/.venv/bin/pip install -r /opt/nexo/requirements.txt

sudo cp app/config.example.toml /etc/nexo/config.toml
sudo chown -R nexo:nexo /opt/nexo /var/lib/nexo
sudo chown root:nexo /etc/nexo/config.toml && sudo chmod 640 /etc/nexo/config.toml

# validar sin arrancar
sudo -u nexo /opt/nexo/.venv/bin/python -m gateway.main -c /etc/nexo/config.toml --check

sudo install -m 0644 app/systemd/nexo-gateway.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/nexo-gateway.service.d
printf '[Service]\nReadWritePaths=\nReadWritePaths=/var/lib/nexo\n' | \
  sudo tee /etc/systemd/system/nexo-gateway.service.d/10-board.conf
sudo systemctl daemon-reload
sudo systemctl enable --now nexo-gateway
```

> **Datos en `/var/lib/nexo`, no en `/data`.** La imagen del fabricante no monta
> `/data` (el root ya es overlayfs con `upperdir=/data/root`); `data.mount` y
> `nexo-rootfs-ro.service` de `firmware/` **no aplican** en esa imagen. En una
> instalación limpia con partición de datos propia sí se usa `/data/nexo`.

Para RS-485 el usuario `nexo` debe estar en `dialout` (ya lo añade la unidad vía
`SupplementaryGroups=dialout`).

## 3. Configuración (`/etc/nexo/config.toml`)

Secciones: `[gateway]`, `[mqtt]`, `[poll]`, `[metrics]` y una o más `[[devices]]`.
Cada dispositivo tiene `[[devices.points]]`. Ejemplo completo en
[`config.example.toml`](config.example.toml).

### Puntos

| Campo | Valores | Nota |
|---|---|---|
| `function` | `holding`, `input`, `coil`, `discrete` | FC 3, 4, 1, 2 |
| `type` | `uint16`, `int16`, `uint32`, `int32`, `float32`, `uint64`, `int64`, `float64` | ancho automático |
| `address` | 0–65535 | **0-based** (dirección PDU, no "40001") |
| `scale` / `offset` | float | `valor = crudo * scale + offset` |
| `precision` | int | redondeo decimal |
| `deadband` | float | no publica si el cambio es menor |
| `word_order` | `big` / `little` | probar `little` si un float sale absurdo |
| `byte_order` | `big` / `little` | ídem para el orden de bytes dentro de la palabra |

### Transporte

```toml
[[devices]]                 # Modbus TCP
name = "plc1"
transport = "tcp"
host = "192.168.10.10"
port = 502
unit = 1

[[devices]]                 # Modbus RTU sobre RS-485
name = "vfd1"
transport = "rtu"
serial_port = "/dev/ttyS1"  # UART1 del header (ver dts/)
baudrate = 19200
parity = "N"
stopbits = 1
unit = 2
```

## 4. Topics y payload

Con `publish_mode = "batch"` (por defecto):

```
nexo/<gateway>/<device>        → {"ts":...,"gw":...,"device":...,"quality":"good","values":{...}}
nexo/<gateway>/status          → "online" / "offline"   (retained, LWT)
```

Con `publish_mode = "point"`:

```
nexo/<gateway>/<device>/<punto> → {"ts":...,"value":...,"quality":"good",...}
```

`quality` es `good` o `bad` (con `values.error` cuando el dispositivo no responde).

## 5. Observabilidad

| Endpoint | Contenido |
|---|---|
| `http://IP:9101/healthz` | `200` si MQTT está conectado; `503` si no. Texto con estado |
| `http://IP:9101/metrics` | Formato Prometheus |

Métricas: `nexo_polls_total`, `nexo_poll_errors_total`,
`nexo_points_published_total`, `nexo_messages_published_total`,
`nexo_publish_errors_total`, `nexo_outbox_size`, `nexo_device_online`,
`nexo_last_poll_timestamp_seconds`, `nexo_mqtt_connected`, `nexo_uptime_seconds`.

## 6. Pruebas

```bash
# unitarias (decodificación, agrupación, outbox, config)
pip install pytest && pytest

# end-to-end: simulador Modbus + mosquitto + suscriptor
bash tests/e2e.sh
```

`tests/e2e.sh` levanta todo en local (puertos 11883/15020/19101), valida el JSON
publicado, comprueba `/healthz` y `/metrics`, **corta el broker** para verificar
que el outbox retiene mensajes y lo **reinicia** para verificar que drena.

Resultado de referencia en este repo:

```
17 passed                                    (pytest)
{"values":{"temp_motor":23.0,"presion":10.13,"contador":1000,
           "caudal":12.5,"marcha":false,"fallo":true}}   (e2e)
mqtt=up devices=1/1 outbox=0                  (/healthz)
mensajes retenidos con el broker caído: 5     (store-and-forward)
mensajes pendientes tras reconectar: 0        (drenaje)
```

En el **NEO3 real** (`10.1.12.49`, 2026-12-01) con `tools/hil-neo3.sh`:

```
active (running), Type=notify, NRestarts=0    (systemd)
22 MB RSS · 2.6 % de un núcleo · 57 °C
3 bloques Modbus, 123 polls en 60 s, 0 errores
{"quality":"good", ...} 6 puntos              (payload)
mqtt=up devices=1/1 outbox=0                  (/healthz)
broker caído 8 s → 9 retenidos → drenado a 0  (store-and-forward)
```

## 7. Operación

| Tarea | Comando |
|---|---|
| Estado | `systemctl status nexo-gateway` |
| Logs | `journalctl -u nexo-gateway -n 100 --no-pager` |
| Validar config tras editarla | `sudo -u nexo /opt/nexo/.venv/bin/python -m gateway.main -c /etc/nexo/config.toml --check` |
| Recargar | `sudo systemctl restart nexo-gateway` (no hay SIGHUP: el poller se reconstruye) |
| Ver cola | `sqlite3 /var/lib/nexo/outbox.sqlite 'select count(*) from outbox'` |
| Purgar cola vieja | `sqlite3 /var/lib/nexo/outbox.sqlite "delete from outbox where created < strftime('%s','now')-86400"` |

## 8. Límites conocidos

- **No es un PLC**: no ejecuta lógica de control ni lazos cerrados. Solo adquiere.
- Sin escritura Modbus (FC 5/6/15/16): es un gateway de solo lectura por diseño.
- Un dispositivo lento bloquea su propio bucle, no a los demás (una tarea por device).
- Si el broker está caído mucho tiempo, la cola crece hasta llenar `/data`:
  monitorizar `nexo_outbox_size` y definir retención (`purge_older_than`).
- `pymodbus` 3.7.x usa `slave=`; al subir a 3.8+ hay que migrar a `device_id=`.
