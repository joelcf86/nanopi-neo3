# Proyecto de grado ingeniería sobre NanoPi NEO3

Tres rutas posibles. La **A** es la recomendada si el objetivo es un equipo propio,
medible y defendible técnicamente. La **B** encaja con tu toolchain (ESP-IDF/MPLAB).
La **C** es la más rápida de poner en producción.

---

## Restricciones de diseño que manda el hardware

| Restricción | Consecuencia de diseño |
|---|---|
| Solo microSD para arrancar | El boot **debe** vivir en SD. La raíz sí puede ir en SSD USB3. |
| Sin video | Aprovisionamiento por red o UART (1 500 000 bps). |
| 1× GbE | Router solo con VLAN trunk o un segundo GbE por USB3. |
| Sin RTC con pila | NTP obligatorio, o RTC I2C DS3231 si opera aislado. |
| 5 V/1 A nominal | Fuente 5 V/3 A y bulk caps; el SSD USB3 da picos. |
| GPIO 3.3 V | Nunca 5 V directo: optoacoplador o level shifter. |
| Sin NPU/PCIe | Nada de IA local ni NVMe. |
| RK3328 throttlea | Disipador y monitorización térmica. |

---

## Hallazgo clave: soporte de placa

No existe DTS de NEO3 ni en mainline ni en el BSP del fabricante. Las imágenes
`rk3328-sd-*` usan la familia `friendlyarm,nanopi-r2s` / `friendlyelec,nanopi-r2`,
y esos DTS **no habilitan** `uart1`, `spi`, `i2s` ni el `i2c0` completo del header
de 26 pines. Consecuencia: cualquier proyecto que use GPIO/SPI/I2C/UART del header
requiere un **DTS propio + overlay**, y conviene upstreamearlo.

Esto no es un problema: es el primer entregable técnico real del proyecto
(`dts/rk3328-nanopi-neo3.dts` + overlay, compilados con `dtc` y verificados
contra `rk3328.dtsi`). Añade ~1–2 semanas y da un resultado publicable.

---

## Opción A — Gateway industrial Modbus/RS-485 ↔ MQTT/OPC UA (recomendada)

**Qué resuelve:** conectar PLCs, variadores, medidores y tu LOGO! a un broker MQTT,
a OPC UA o a una base de datos, con buffer local si se cae la red y actualización
remota segura. Es un producto vendible y un TFG/TFM defendible.

### Arquitectura

```
  Campo (RS-485 / Modbus RTU)            NEO3                        Norte
 ┌───────────────┐        ┌────────────────────────────┐      ┌──────────────┐
 │ PLC / LOGO!   │◄──────►│ pymodbus (maestro)         │      │ Mosquitto    │
 │ Variador      │  120Ω  │  ├─ normalización          │─────►│  MQTT QoS1   │
 │ Medidor       │        │  ├─ SQLite WAL (buffer)    │      │ OPC UA       │
 └───────────────┘        │  └─ store-and-forward      │      │ S7 (snap7)   │
                          │ systemd + watchdog + A/B   │      │ Influx/Grafana│
                          └────────────────────────────┘      └──────────────┘
```

### Hardware (BOM orientativa)

| Bloque | Componente | Nota |
|---|---|---|
| Cómputo | NEO3 2 GB | 1 GB sirve, 2 GB da margen |
| Boot | microSD 32 GB High Endurance | SanDisk Max Endurance / Samsung PRO Endurance |
| Datos | SSD USB3 128 GB o stick USB3 | Raíz o `/data`; mejora vida útil |
| Entrada 24 V | Fusible rearmable 0.5 A + SMBJ33A + MOSFET de polaridad inversa + filtro π | Protección básica obligatoria |
| Aislación | DC/DC aislado 24→5 V 3 A (Mean Well SKA20C-05 / Traco TMR 3-0511) | 1.5 kV, rompe bucles de tierra |
| RS-485 | ADM2587E (aislado) o MAX13487E + ISO7741 | + TVS SM712, 120 Ω conmutable, bias 680 Ω |
| RTC | DS3231 + CR1220 en I2C0 (pines 3/5) | Deriva < 2 ppm |
| Supervisión | ADS1115 (divisor 24 V y 5 V) | Detecta caída y hace shutdown seguro |
| Hold-up | Supercap 5.5 V 1 F + diodo ideal | > 2 s para cerrar SQLite |
| I/O | 2× DI optoacopladas 24 V, 1× DO MOSFET/relé | Aislamiento galvánico |
| Mecánica | Carril DIN, bornes 3.5 mm, PCB 4 capas | Creepage ≥ 8 mm en zona aislada |

### Software

- Base **Debian 13 core**.
- **Rootfs read-only** (overlay temporal en tmpfs) + `/data` en SSD, `noatime`.
- Logs en tmpfs con flush periódico → menos desgaste de SD.
- Servicios systemd con `ProtectSystem=strict`, `NoNewPrivileges`, `PrivateTmp`,
  `Restart=always`, `WatchdogSec`.
- **Watchdog hardware** `/dev/watchdog` + `RuntimeWatchdogSec=15s`.
- **OTA A/B** con RAUC (bundles firmados, rollback automático) o SWUpdate.
- **Store-and-forward** en SQLite WAL: si no hay red, encola; al volver, publica.
- Aprovisionamiento: cloud-init NoCloud o `firstboot.sh` con claves SSH, hostname,
  IP estática y certificados.
- Opcional: Node-RED para lógica/dashboard y `snap7` para hablar S7 con LOGO!.

### Plan de validación (lo que lo hace "de ingeniería")

| Ensayo | Criterio |
|---|---|
| Funcional Modbus | 32 esclavos, 9 600–115 200 bps, 10 000 registros/min, p95 < 100 ms |
| Corte de energía | 1 000 ciclos en fases aleatorias; 0 corrupciones; hold-up > 2 s |
| Red | Caída de enlace y 5 % de pérdida; 0 datos perdidos (QoS1 + buffer) |
| Térmico | −20…+70 °C, 24 h; registrar throttling y temperatura de junction |
| EMC pre-compliance | ESD ±8 kV contacto / ±15 kV aire (IEC 61000-4-2), EFT ±2 kV (4-4), surge 1 kV (4-5) |
| Soak | 72 h continuas; RSS estable, sin fugas, sin reinicios |
| Watchdog | `echo c > /proc/sysrq-trigger` → reinicio < 20 s |
| Seguridad | Sin claves por defecto, solo SSH con clave, nftables, OTA firmada |

### Hitos

1. **M0** Selección de imagen + grabado + primer arranque (hoy).
2. **M1** Base reproducible: provisión, rootfs RO, watchdog, backup.
3. **M2** DTS/overlay del NEO3 (`uart1`, `spi`, `i2c0`, `i2s`) + validación en banco.
4. **M3** Gateway Modbus→MQTT con configuración por TOML (`tomllib`, sin PyYAML).
5. **M4** Buffer SQLite + store-and-forward + métricas.
6. **M5** OTA A/B firmada + rollback probado.
7. **M6** HAT v1 en KiCad (protección, RS-485 aislado, RTC, ADC).
8. **M7** Ensayos, informe y manual.

---

## Opción B — Nodo de adquisición con coprocesador ESP32-S3

Ideal si quieres **tiempo real determinista** y ya usas ESP-IDF.

- NEO3 = conectividad, almacenamiento, OTA, dashboard.
- ESP32-S3 = muestreo, PWM, contadores, I/O duro, Wi-Fi/BLE de respaldo.
- Enlace UART/SPI con trama binaria: `SOF | len | seq | payload | CRC16 | EOF`
  (COBS para delimitar). Protocolo versionado y con ACK/retransmisión.
- Ventaja: el Linux nunca toca el lazo de control; si el NEO3 se cae, el ESP32
  mantiene el proceso y guarda en su flash.
- Validación: jitter del lazo < 1 ms, pérdida de tramas < 1e-9, OTA coordinada
  de ambos procesadores.

Encaja directamente con tu instalación de ESP-IDF y con MPLAB X si prefieres un
PIC en lugar del ESP32 para la parte crítica.

---

## Opción C — Appliance de red (la más rápida)

- Base **FriendlyWrt 25.12**.
- WireGuard + VLAN (router-on-a-stick) + AdGuard/Pi-hole + ntopng.
- Segundo GbE por adaptador USB3 (RTL8153) si necesitas WAN/LAN separadas.
- Añadir UPS mini-USB y watchdog.
- Listo en una tarde; menos "producto propio", más "infraestructura".

---

## Recomendación

- Si buscas **proyecto de ingeniería con hardware y firmware propio**: **A**.
- Si buscas **aprovechar ESP-IDF y separar tiempo real**: **A + B** (el HAT lleva el ESP32).
- Si buscas **resultado funcionando ya**: **C**.

En los tres casos, la base de software es la misma decisión:
**Debian 13 core** para A/B y **FriendlyWrt** para C.

---

## Estado de los hitos (2026-11-30)

| Hito | Entregable | Estado |
|---|---|---|
| M0 | Imagen elegida y comparada; grabado | Imagen elegida. **Bloqueado**: Drive por cuota, sin microSD |
| M1 | Base reproducible (firstboot, rootfs RO, watchdog, `/data`) | Escrito en `firmware/`; unidades verificadas con `systemd-analyze` |
| M2 | DTS/overlay del NEO3 | **Hecho**: compila con `dtc` (37 KB dtb + 1.5 KB overlay); falta banco |
| M3 | Gateway Modbus→MQTT (TOML) | **Hecho**: 17 tests + e2e |
| M4 | Buffer SQLite + store-and-forward + métricas | **Hecho**: probado con corte y recuperación de broker |
| M5 | OTA A/B firmada | Config RAUC + backend escritos; falta probar en placa |
| M6 | HAT v1 | BOM + esquema + plan de ensayos; falta PCB |
| M7 | Ensayos, informe y manual | Plan de validación listo (`hardware/test-plan.md`) |

Lo que **no** se puede cerrar sin hardware físico: grabado/arranque, validación del
pinmux con osciloscopio, ensayos EMC/ESD/térmicos y OTA real. Todo lo demás está
implementado y verificado en laboratorio con simuladores.
