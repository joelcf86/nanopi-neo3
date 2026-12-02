# Plan de validación · gateway industrial NEXO-3

Criterio general: **ningún ensayo se da por bueno sin registro** (fecha, equipo,
instrumento, configuración, resultado y firma). Los ensayos marcados `SIL` se
ejecutaron con simuladores; los `HIL` requieren el NEO3 físico y, salvo SYS/IO,
también el HAT montado. Los HIL de software (SYS, IO, MQTT) ya se ejecutaron en
la placa el 2026-12-01 (ver §5).

## 1. Resumen

| ID | Ensayo | Tipo | Criterio de aceptación | Estado |
|---|---|---|---|---|
| PWR-01 | Consumo en reposo y plena carga | HIL | ≤ 5.5 W a 25 °C con GbE activo | Pendiente |
| PWR-02 | Hueco de tensión (brownout) 4.5 V/100 ms | HIL | Sin reinicio ni corrupción de `/data` | Pendiente |
| PWR-03 | Transitorios de 24 V (IEC 61000-4-4/4-5) | HIL | Sin daño; recuperación automática | Pendiente |
| EMC-01 | Emisión radiada pre-scan 30–1000 MHz | HIL | Margen ≥ 6 dB bajo EN 55032 clase B | Pendiente |
| ESD-01 | Descarga ±8 kV contacto en caja y borneras | HIL | Sin reinicio; sin latch-up | Pendiente |
| RS485-01 | 1200 m, 32 esclavos, 19 200 8N1 | HIL | 0 tramas perdidas en 100 000 lecturas | Pendiente |
| RS485-02 | Terminación y reflejos (diagrama de ojo) | HIL | Overshoot < 20 %; sin ringing > 3 periodos | Pendiente |
| MOD-01 | Conformidad Modbus (FC 1/2/3/4) | SIL | Coincide con el tester de referencia | **OK (SIL)** |
| MOD-02 | Timeout, reintentos y calidad `bad` | SIL | 3 intentos; publica `bad`; se recupera solo | **OK (SIL)** |
| MOD-03 | Agrupación de lecturas (max_gap) | SIL | 1 trama por bloque contiguo; ≤ 125 registros | **OK (SIL)** |
| MQTT-01 | Broker caído con store-and-forward | SIL/HIL | 0 mensajes perdidos; drena al volver | **OK (SIL 5 msg · HIL 9 msg)** |
| MQTT-02 | QoS 1, LWT y reconexión | SIL | `offline` publicado; `online` al reconectar | **OK (SIL)** |
| MQTT-03 | Rotación de certificados TLS | HIL | Recarga sin reiniciar el gateway | Pendiente |
| SD-01 | 100 cortes de energía aleatorios | HIL | `fsck` limpio; outbox íntegro; arranque OK | Pendiente |
| SD-02 | Desgaste 30 días con rootfs ro | HIL | < 1 GB escritos/mes en la SD | Pendiente |
| WDT-01 | Proceso colgado (SIGSTOP) | HIL | systemd reinicia en < 30 s | Pendiente |
| WDT-02 | Kernel colgado (echo c > sysrq) | HIL | Watchdog hardware reinicia en < 2 min | Pendiente |
| THERM-01 | 60 °C ambiente, carga sostenida | HIL | Sin throttling por debajo de 80 °C de SoC | Pendiente |
| OTA-01 | Actualización A/B y rollback | HIL | Arranca del slot nuevo; rollback si falla | Pendiente |
| SEC-01 | Escaneo de puertos y credenciales por defecto | HIL | Solo 22/1883/9101 en LAN; sin `pi/pi` | Pendiente |
| REL-01 | Soak 72 h con 4 dispositivos | SIL/HIL | 0 reinicios; RSS estable (±5 %) | Pendiente |
| SYS-01 | Despliegue y arranque del servicio en placa | HIL | `Type=notify` READY, `NRestarts=0` | **OK** |
| SYS-02 | Soak corto (60 s) a 1 Hz | HIL | RSS estable, 0 errores en journal | **OK (60 s)** |
| IO-01 | Bus I2C0 y mapa de direcciones | HIL | Bus operativo; direcciones conocidas | **OK (0x51 = memoria, no RTC)** |
| IO-02 | SPI0 disponible | HIL | `/dev/spidev0.0` presente | **FALLO: disabled en el DTBO** |

## 2. Procedimientos clave

### RS485-01 · bus largo

1. 1200 m de cable trenzado 120 Ω, 32 esclavos Modbus RTU a 19 200 8N1.
2. Terminación 120 Ω solo en los dos extremos; bias en el maestro.
3. 100 000 lecturas de 10 registros con `pymodbus` y contador de errores.
4. **Aceptación:** 0 timeouts, 0 CRC, latencia p95 < 50 ms.

### MQTT-01 · store-and-forward

1. Gateway publicando a 1 Hz contra un broker local.
2. `systemctl stop mosquitto` durante 1 h.
3. Verificar `select count(*) from outbox` creciente y `nexo_outbox_size`.
4. Arrancar el broker y medir el tiempo de drenaje.
5. **Aceptación:** 0 pérdidas, drenaje < 60 s para 3600 mensajes.

### SD-01 · cortes de energía

1. Script que corta 24 V con relé en intervalos aleatorios (2–30 s).
2. Tras cada corte: arranque, `fsck -n`, `sqlite3 ... 'pragma integrity_check'`.
3. **Aceptación:** 100/100 arranques, 0 errores de integridad.

### WDT-01 · watchdog de servicio

```bash
sudo systemctl kill -s STOP nexo-gateway
# systemd debe matar y reiniciar en < 30 s (WatchdogSec=30)
journalctl -u nexo-gateway -n 20
```

### OTA-01 · A/B

1. `rauc install nexo-1.1.0.raucb` sobre 1.0.0.
2. Reiniciar y comprobar `rauc status` (slot B primario, `good`).
3. Introducir un fallo deliberado en la imagen B y verificar rollback a A.

## 3. Instrumentos necesarios

| Instrumento | Uso |
|---|---|
| Osciloscopio 200 MHz + sonda diferencial | RS-485, rizado del buck |
| Analizador de espectro + antena bicono/log | EMC pre-scan |
| Generador de transitorios (EFT/surge) | IEC 61000-4-4/4-5 |
| Pistola ESD calibrada | IEC 61000-4-2 |
| Fuente programable 0–60 V | Brownout y transitorios |
| Cámara térmica | THERM-01 |
| Relé/contactor + script | SD-01 |
| Modbus tester (p. ej. Modbus Poll / `pymodbus` server) | MOD-01 |

## 4. Resultados SIL obtenidos (2026-11-30)

Entorno: WSL2 Ubuntu, Python 3.14.4, `pymodbus` 3.7.4, `paho-mqtt` 2.1.0,
`mosquitto` 2.x.

```
pytest ........................................ 17 passed
e2e ........................................... OK
  payload  {"temp_motor":23.0,"presion":10.13,"contador":1000,
            "caudal":12.5,"marcha":false,"fallo":true}
  healthz  mqtt=up devices=1/1 outbox=0
  broker caído ................................. 5 mensajes retenidos
  broker recuperado ............................ outbox drenado a 0
dtc (DTS completo) ............................. OK, 37 052 B
dtc (overlay I/O) .............................. OK, 1 535 B
systemd-analyze verify ......................... OK (5 unidades)
```

Esto valida la **lógica** (decodificación, agrupación, buffer, reconexión,
publicación). No valida hardware, EMC, ni el comportamiento del kernel del
fabricante con el header: eso son los ensayos HIL pendientes.

## 5. Resultados HIL en el NEO3 real (2026-12-01)

Placa: `NanoPi-NEO3`, Debian 13.3, kernel 6.6.134+ aarch64, 1.9 GiB RAM,
10.1.12.49. Gateway instalado con `tools/deploy-neo3.sh` (usuario `nexo`,
`/opt/nexo`, datos en `/var/lib/nexo`). Contraparte Modbus: simulador TCP en
`127.0.0.1:15020`; broker: `mosquitto` local.

| Ensayo | Medición | Resultado |
|---|---|---|
| SYS-01 arranque | `active (running)`, READY en ~2 s, `NRestarts=0` | OK |
| SYS-01 notificación | `Type=notify` + `sdnotify.py` (READY=1) | OK |
| SYS-02 memoria | 18.7 MB al arrancar → 22.3 MB tras 60 s (meseta) | OK |
| SYS-02 CPU | 1.54 s de CPU en 60 s ≈ **2.6 % de un núcleo** | OK |
| SYS-02 journal | 0 líneas `error/warning/traceback` en 60 s | OK |
| MOD-01..03 en ARM | 123 polls en 60 s a 1 Hz, 3 bloques, 0 errores | OK |
| Payload | `quality=good`, 6 puntos (int16, uint16, uint32, float32, coil, discrete) | OK |
| `/healthz` | `mqtt=up devices=1/1 outbox=0` | OK |
| `/metrics` | Prometheus, contadores de polls/mensajes/outbox | OK |
| MQTT-01 HIL | broker caído 8 s → `outbox=9` → reconexión → `outbox=0` | OK |
| IO-01 I2C0 | bus a 200 kHz; **0x51 = memoria 24Cxx vacía** (no RTC); 0x68 libre | OK |
| IO-02 SPI0 | `spi@ff190000 status=disabled`, sin `/dev/spidev*` | No conforme al plan |
| RTC | `/dev/rtc0` = `rk808-rtc`; arranca en 2016-01-21 hasta NTP | Requiere DS3231 del HAT |
| Térmica | 57.3 °C de SoC, 1.296 GHz, governor `conservative`, en reposo | OK (sin ensayo de 60 °C ambiente) |

**Diferencias con el plan que afectan a los ensayos:**

- `PWR-01 ≤ 5.5 W` no se puede medir aún: falta el HAT y una fuente instrumentada.
- `SD-02 < 1 GB/mes` cambia de base: la imagen real ya es **overlayfs** con las
  escrituras en la partición `userdata`; no se instala `nexo-rootfs-ro.service`.
- `WDT-01/02` y `OTA-01` no se ejecutaron: el watchdog y RAUC dependen de la
  imagen limpia, no de esta de escritorio.
- `RS485-01/02` siguen bloqueados por falta de HAT y de bus de 1200 m.

## 6. Criterio de liberación a piloto

- [ ] PWR, ESD y EMC sin no conformidades mayores
- [ ] RS485-01 y RS485-02 OK
- [ ] SD-01 100/100 y SD-02 < 1 GB/mes
- [ ] WDT-01/02 y OTA-01 OK
- [ ] Soak 72 h sin reinicios
- [ ] Manual de instalación y checklist de puesta en marcha firmados
