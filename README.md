# NanoPi NEO3 (RK3328) — selección de firmware y base de proyecto

> Carpeta analizada: `01_SD card images` (Google Drive oficial de FriendlyElec,
> ID `18L2912H3rKcxkUfK6lQXpA4xNrsCiURM`).
> 8 imágenes `.img.gz` + `sha256sum.txt` oficial.

## 1. Hardware real del NEO3 (no confundir con NEO3 **Plus**)

| Dato | Valor | Implicación |
|---|---|---|
| SoC | Rockchip RK3328, 4× Cortex-A53 | Sin NPU, sin PCIe |
| RAM | 1 GB o 2 GB DDR4 | 1 GB limita Docker/OMV |
| Red | 1× GbE (RTL8211E) | No es router clásico sin VLAN o USB-GbE |
| USB | 1× USB 3.0 Type-A + 2× USB2.0 en header | USB3 sirve para SSD de datos |
| Almacenamiento | **solo microSD** | Desgaste de tarjeta = riesgo nº1 |
| Video | **ninguno** | Todo es headless |
| Debug | UART 3 pines a **1 500 000 bps** | ¡No es 115200! |
| GPIO | header 26 pines, 3.3 V | **No tolerante a 5 V** |
| Alimentación | 5 V/1 A (Type-C o GPIO) | Usar 5 V/3 A; 1 A es marginal con SSD |
| RTC | RTC en el PMIC RK805, **sin pila** | Se pierde la hora al cortar; para campo, DS3231 I2C |

## 2. Comparativa de las 8 imágenes

Tamaños medidos del `.gz` real (no del `.img` descomprimido).

| Imagen | Base | Kernel | .gz | Para qué sirve | Veredicto |
|---|---|---|---|---|---|
| `alpine-linux-6.6` | Alpine (musl, apk) | 6.6 | 98 MB | Appliance mínimo, contenedores | Excelente si dominas musl; ecosistema menor |
| `buildroot-4.19` | Buildroot + Qt5/Wayland | 4.19 | 260 MB | Firmware a medida de producto | Kernel EOL; solo si mantienes tu BSP |
| `debian-trixie-core-6.6` | Debian 13 | 6.6 | 564 MB | Servidor general, Docker, Python/C | **Mejor base general** |
| `friendlycore-focal-qt5-4.19` | Ubuntu 20.04 + Qt5 | 4.19 | 1 106 MB | Legado con GUI Qt | **Descartar en NEO3**: sin salida de video |
| `friendlywrt-25.12` | OpenWrt 25.12 | 6.6 | 193 MB | Router/firewall/VPN, LuCI | **Mejor opción de red** |
| `friendlywrt-25.12-docker` | OpenWrt + Docker | 6.6 | 271 MB | Router + contenedores | Solo con 2 GB |
| `openmediavault-6.6` | Debian + OMV | 6.6 | 721 MB | NAS (SMB/NFS) | Buena para NAS; 2 GB recomendado |
| `ubuntu-noble-core-6.6` | Ubuntu 24.04 LTS | 6.6 | 662 MB | Servidor general | Igual de válida que Debian |

### Recomendación

1. **Base para proyecto de ingeniería: `debian-trixie-core-6.6`.**
   Debian 13 estable, `apt`, systemd, toolchain completa, Docker instalable,
   mínimo consumo, y es la que mejor envejece para software propio (Python/C/Node).
2. **Si el objetivo es red (router, firewall, WireGuard, DNS): `friendlywrt-25.12`.**
   OpenWrt + LuCI + `opkg`, consume muy poca RAM y ya trae el stack de red.
3. **Si el objetivo es NAS: `openmediavault-6.6`**, con SSD por USB3 y 2 GB de RAM.
4. **Si quieres un appliance inmutable/minimal: `alpine-linux-6.6`.**
5. **No uses** `friendlycore-focal-qt5` (sin pantalla en NEO3, Ubuntu 20.04 y kernel 4.19 EOL)
   ni `buildroot-4.19` para un diseño nuevo (kernel 4.19 terminó soporte en ene-2025).

### Riesgo de kernel a tener en cuenta

El kernel **6.6 LTS termina soporte en diciembre de 2026**. Para un producto con
vida útil > 1 año, presupuesta migrar a mainline 6.12+ o a un BSP actualizado.
No es bloqueante para un prototipo, sí para certificar un diseño.

## 3. Credenciales por defecto (cámbialas antes de dar Internet)

| Imagen | Usuario / clave | Acceso |
|---|---|---|
| Debian / Ubuntu core | `pi` / `pi` (root deshabilitado, usa `sudo`) | SSH, DHCP |
| FriendlyCore | `pi`/`pi`, `root`/`fa` | SSH |
| FriendlyWrt | `root` / `password` | LuCI `http://192.168.2.1` |
| OpenMediaVault | web `admin` / `openmediavault` | `http://IP` |

Hostname por defecto: `NanoPi-NEO3` (se resuelve por mDNS/NetBIOS; si no,
mira la tabla DHCP del router).

## 4. Grabado de la microSD

- GUI: Rufus o balenaEtcher (sirven con `.img.gz` directamente).
- Script incluido: `tools/flash-sd.ps1` (verifica SHA-256, exige confirmación,
  limpia la tabla de particiones y escribe descomprimiendo al vuelo).
- Requisitos: tarjeta **Class 10 / A1-A2, 8 GB mínimo**, idealmente High Endurance.

```powershell
# Ver qué discos hay (la microSD debe aparecer como USB/SD, no como disco 0)
Get-Disk | Format-Table Number,FriendlyName,Size,BusType,IsBoot

# Grabar (ejemplo: disco 3)
.\tools\flash-sd.ps1 -Image .\img\rk3328-sd-debian-trixie-core-6.6-arm64-20260615.img.gz -DiskNumber 3
```

## 5. Primer arranque

1. Inserta la tarjeta, conecta Ethernet y alimenta con **5 V/3 A**.
2. Espera 2–3 min (primer arranque expande la partición).
3. Busca la IP: `ping NanoPi-NEO3` o en el router.
4. `ssh pi@IP` (clave `pi`) → `sudo passwd pi`, `sudo apt update`.
5. Opcional: consola serie en el header de 3 pines a **1 500 000 8N1**.

## 6. Problemas típicos

| Síntoma | Causa probable |
|---|---|
| No arranca / LED sin actividad | Fuente < 2 A, cable USB-C malo, o cargador PD que tarda |
| Se reinicia bajo carga | Caída de 5 V al conectar SSD USB3 → fuente y condensadores |
| Throttling térmico | Sin disipador; el RK3328 baja frecuencia > ~80 °C |
| Se corrompe la SD | Apagados en caliente / desgaste → rootfs read-only + logs en RAM |
| Consola serie basura | Estás a 115200; son **1 500 000 bps** |

## 7. Verificación técnica realizada

| Comprobación | Resultado |
|---|---|
| Archivos y tamaños | 8 `.img.gz` confirmados vía `Content-Range` (98 MB – 1 106 MB, 3.8 GB total) |
| Integridad | `sha256sum.txt` oficial descargado; **pendiente** verificar binarios (Drive bloqueó la descarga por cuota) |
| Soporte mainline Linux | **No existe `rk3328-nanopi-neo3.dts`** en `torvalds/linux` (revisado nov-2026). Sí existen R2S/R2C/R2S-Plus |
| Soporte BSP FriendlyElec | El árbol público no tenía DTS de NEO3, pero **la imagen instalada sí aplica un dtbo de NEO3** (`androidboot.dtbo_idx=1`) sobre la base R2S |
| Consola de arranque | `stdout-path = "serial2:1500000n8"` → confirma **1 500 000 bps** |
| Header 26 pines | Con el dtbo del fabricante: `uart1` (`/dev/ttyS1`) e `i2c0` **habilitados**; `spi0` **disabled** e `i2s1` sin habilitar (verificado por SSH) |

### Consecuencias

1. **El NEO3 depende del BSP del fabricante.** No hay imagen mainline/Armbian oficial
   para NEO3; el kernel 6.6 viene de FriendlyElec.
2. Para el header de 26 pines hace falta un DTS/overlay propio **para SPI0/I2S**;
   `uart1` e `i2c0` ya vienen habilitados por el dtbo del fabricante.
   **Está resuelto en este repo:** `dts/rk3328-nanopi-neo3.dts` (placa completa)
   y `dts/rk3328-nanopi-neo3-io.dts` (overlay). Ambos compilan con `dtc`
   (ver `dts/README.md`).
3. Ese DTS es, en sí, un entregable de ingeniería valioso: se puede upstreamear
   a Linux y a U-Boot.
4. El `rk3328-sd-*` es un nombre genérico: la misma imagen sirve a la familia RK3328
   (NEO3/R2S/R2C). No asumas que todos los periféricos del NEO3 están activos.

## 8. Estado del proyecto

El proyecto se entrega en cuatro capas: **software**, **firmware de sistema**,
**kernel** y **hardware**.

| Capa | Entregable | Estado |
|---|---|---|
| Software | Gateway Modbus→MQTT (`app/`), buffer SQLite, métricas, systemd | **Probado en silicio (NEO3 real): HIL OK** |
| Sistema | `firmware/` firstboot, `/data`, watchdog, journald, RAUC A/B | Escrito y adaptado al overlay real; deploy automatizado con `tools/deploy-neo3.sh` |
| Kernel | DTS de placa + overlay de I/O (`dts/`) | **Compila con dtc**; `uart1`/`i2c0` ya activos vía dtbo del fabricante |
| Hardware | BOM, esquema del HAT, plan de validación (`hardware/`) | Diseño y plan listos; pendiente fabricar |

### Verificado en el NEO3 real (10.1.12.49, 2026-12-01)

| Ensayo | Resultado |
|---|---|
| Servicio systemd `Type=notify` | `active (running)`, READY en 2 s, `NRestarts=0` |
| Memoria / CPU | 22 MB RSS, ~2.6 % de un núcleo, 1.296 GHz, 57 °C |
| Modbus TCP (simulador) | 3 bloques agrupados, 1 Hz, 0 errores en 60 s |
| Payload MQTT | `{"temp_motor":24.6,"presion":10.19,"contador":1016,"caudal":12.6,...}` `quality=good` |
| `/healthz` y `/metrics` | `mqtt=up devices=1/1 outbox=0`, Prometheus OK |
| Store-and-forward | broker caído 8 s → **9 mensajes retenidos** → drenado a **0** |
| I2C0 | bus operativo a 200 kHz; **0x51 = memoria tipo 24Cxx vacía** (no es RTC); 0x68 libre para el DS3231 del HAT |
| RTC | `/dev/rtc0` = **rk808-rtc** (PMIC, sin pila) |
| SPI0 | `disabled` en el DTB del fabricante → hace falta nuestro overlay |
| Docker / pip / mosquitto | no venían; instalados pip, mosquitto, sqlite3, i2c-tools |
| Scripts del repo | `tools/deploy-neo3.sh` y `tools/hil-neo3.sh` ejecutados tal cual: OK |

### Diferencias con el plan inicial (importante)

| Supuesto | Realidad en la placa | Adaptación |
|---|---|---|
| Imagen "core" sin escritorio | Debian 13.3 con **XFCE + xrdp + lightdm** | Sirve para validar; para producción conviene la core |
| `/data` en partición propia | No existe: `rootfs` es **overlayfs** con `upperdir=/data/root` en `p9` | datos en `/var/lib/nexo` (persisten en la capa superior) |
| Rootfs hay que ponerlo read-only | Ya es overlay inmutable en la práctica | **no** aplicar `nexo-rootfs-ro.service` en esta imagen |
| DTB del R2S sin NEO3 | El bootloader aplica un **dtbo de NEO3** (`dtbo_idx=1`) | `uart1`+`i2c0` funcionan sin tocar nada |
| Arranque por extlinux | Particiones `resource`/`dtbo`/`kernel`, sin `/boot` | cambiar DTB exige repack de `resource.img`/`dtbo` |

### Lo que falta y por qué

1. **PLC/dispositivo real**: el gateway quedó probado contra simulador. Falta la
   IP, puerto y mapa de registros del equipo de campo para la config definitiva.
2. **Validar RS-485 en banco**: `/dev/ttyS1` existe, pero falta el HAT y medir
   1200 m / 32 nodos con osciloscopio (ver `hardware/test-plan.md`).
3. **SPI0**: requiere añadir/repack del `dtbo` del fabricante (o kernel propio).
4. **Fabricar el HAT**: BOM y esquema listos; falta PCB y ensayos EMC/ESD.
5. **Imagen core para producción**: la de escritorio funciona, pero XFCE/xrdp
   consumen RAM y superficie de ataque innecesarias.
6. **Descarga oficial**: Drive seguía bloqueando por cuota al montar esto; el
   SHA-256 del manifiesto no se pudo verificar contra el binario.

## 9. Despliegue en el NEO3 (repetible)

Con la placa accesible por SSH:

```bash
# desde el repo, copiar el proyecto a la placa
tar -czf - app tools | ssh pi@10.1.12.49 'tar -C /tmp -xzf -'

# en la placa (una sola vez, como root)
cd /tmp                   # el tar deja /tmp/app y /tmp/tools
sudo bash tools/deploy-neo3.sh /etc/nexo/config.toml

# prueba HIL completa (simulador + broker + corte de red)
bash tools/hil-neo3.sh
```

Ambos scripts se ejecutaron **tal como se entregan** en el NEO3 real
(2026-12-01): `DEPLOY_EXIT=0` y `HIL OK` (payload `good`, `/healthz` correcto,
broker caído → 6 mensajes retenidos → drenado a 0, gateway parado al terminar).

## 10. Puesta en marcha rápida (imagen nueva)

```powershell
# 1. Grabar (Windows)
.\tools\flash-sd.ps1 -Image .\img\rk3328-sd-debian-trixie-core-6.6-arm64-20260615.img.gz -DiskNumber 3
```

```bash
# 2. Primer arranque (NEO3, por SSH)
ssh pi@IP            # clave: pi
sudo passwd pi && sudo apt update

# 3. Instalar el gateway
sudo apt install -y python3-venv python3-pip mosquitto mosquitto-clients sqlite3 i2c-tools
sudo bash tools/deploy-neo3.sh /etc/nexo/config.toml   # ver app/README.md §2

# 4. Instalar la capa de sistema
# ... seguir firmware/README.md (sección 2)

# 5. DTS/overlay del header
# ... seguir dts/README.md (sección "Instalar")
#     En la imagen del fabricante uart1/i2c0 ya están activos; SPI0 exige repack.
```

## 11. Estructura del repo

```
nanopi-neo3/
├─ README.md                    Este documento (firmware + estado)
├─ docs/
│  └─ proyecto-ingenieria.md    Propuesta A/B/C, BOM, hitos
├─ app/                         Gateway Modbus -> MQTT (Python)
│  ├─ gateway/                  Código (config, decode, modbus, mqtt, buffer...)
│  ├─ tests/                    Unitarios + simulador + e2e.sh
│  ├─ systemd/                  nexo-gateway.service (hardening + watchdog)
│  └─ README.md                 Instalación, topics, métricas, operación
├─ firmware/                    Capa de sistema del appliance
│  ├─ firstboot.sh              Aprovisionamiento idempotente
│  ├─ rootfs-ro.sh / rw.sh      Rootfs inmutable y mantenimiento
│  ├─ data.mount                Partición /data por etiqueta
│  ├─ *.service                 firstboot, tmpfs, rootfs-ro
│  ├─ rauc/                     OTA A/B firmada
│  └─ README.md                 Particiones, instalación, verificación
├─ dts/
│  ├─ rk3328-nanopi-neo3.dts    DTS completo (upstreameable)
│  ├─ rk3328-nanopi-neo3-io.dts Overlay para el kernel del fabricante
│  ├─ build.sh                  cpp + dtc con fuentes fijadas por commit
│  └─ README.md                 Pinout, compilación, validación, upstream
├─ hardware/
│  ├─ BOM.csv                   Lista de materiales del HAT
│  ├─ hat-schematic.md          Bloques, valores, layout, pinout
│  └─ test-plan.md              Ensayos SIL/HIL y criterios de aceptación
├─ img/sha256sum.txt            Manifiesto oficial de las 8 imágenes
└─ tools/
   ├─ flash-sd.ps1              Grabado seguro desde Windows
   ├─ verify.ps1                Verificación SHA-256
   ├─ download.sh               Descarga resiliente (WSL) desde Drive
   ├─ inspect.sh                Inspección forense de una imagen (WSL, root)
   ├─ deploy-neo3.sh            Instalación reproducible en la placa
   └─ hil-neo3.sh               Prueba HIL (simulador + broker + corte)
```

