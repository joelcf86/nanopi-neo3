# DTS del NanoPi NEO3

## El problema

El NanoPi NEO3 **no tiene DTS en Linux mainline** (revisado nov-2026, `torvalds/linux`).
El BSP de FriendlyElec tampoco publica uno: las imágenes RK3328 arrancan con el DTB
de la familia R2 y el bootloader **aplica encima un DTBO de NEO3**.

Eso se confirmó en la placa real (`10.1.12.49`, 2026-12-01):

| Evidencia | Valor |
|---|---|
| `/proc/device-tree/model` | `FriendlyElec NanoPi NEO3` |
| `/proc/device-tree/compatible` | `friendlyelec,nanopi-neo3`, `rockchip,rk3328` |
| `cmdline` | `androidboot.dtbo_idx=1` → se aplica el overlay 1 de la partición `dtbo` (p4) |
| `uart1` (`serial@ff120000`) | `status=okay` → `/dev/ttyS1` existe |
| `i2c0` (`i2c@ff150000`) | `status=okay`, 200 kHz → `/dev/i2c-0` existe |
| `spi0` (`spi@ff190000`) | **`status=disabled`** → no hay `/dev/spidev*` |
| `uart1` pinctrl | **solo `uart1_xfer`** (TX/RX), sin RTS/CTS ni propiedades `rs485-*` |

Consecuencias prácticas:

- **UART1 (RS-485) e I2C0 ya funcionan** con la imagen del fabricante: no hay que
  tocar el DTB para el gateway básico. El HAT debe usar un transceptor con
  **auto-dirección** (DE/RE unidos), porque el kernel no controla RTS.
- **SPI0 está apagado** y `i2s1` sin habilitar: para eso sí hace falta DTS propio.
- El DTBO del fabricante tampoco declara LEDs/botón del R2S, así que la base R2
  no aporta hardware fantasma, pero sí arrastra nodos innecesarios.

Este directorio contiene el DTS completo de placa (para kernel propio) y un
overlay que enciende lo que falta sobre el DTB del fabricante.

## Contenido

| Archivo | Qué es |
|---|---|
| `rk3328-nanopi-neo3.dts` | DTS completo de placa (para kernel mainline/BSP con dtb propio) |
| `rk3328-nanopi-neo3-io.dts` | Overlay `/plugin/`: uart1, i2c0 y spi0 (+ DS3231 en 0x68) |
| `build.sh` | Compila ambos con `cpp` + `dtc` usando fuentes del kernel fijadas por commit |

## Compilar

```bash
sudo apt install -y device-tree-compiler gcc   # dtc + cpp
cd dts
./build.sh
```

`build.sh` descarga a `dts/.cache/` (no versionado) una copia **fijada** de:

- commit `3ca11da6e8a7b578c28dcecc31237791955c62fc` de `torvalds/linux`
- `arch/arm64/boot/dts/rockchip/rk3328.dtsi`
- los 8 `dt-bindings/*.h` que necesita

y produce en `dts/build/`:

| Artefacto | Tamaño | SHA-256 |
|---|---|---|
| `rk3328-nanopi-neo3.dtb` | 37 056 B | `34a9f191a174792b9fc94899f04e948ec015945ab154c95ad24b00d40aecdecb` |
| `rk3328-nanopi-neo3-io.dtbo` | 1 334 B | `8e329f1e4fba525616cffbe5a6c603f68fd9fdeae449385ae419554c9deb7050` |

Verificado con `dtc 1.7.2`: el DTB completo compila sin warnings propios (solo
aparece el warning preexistente de `rk3328.dtsi` sobre `/vop/port`) y el overlay
compila con `-@` sin avisos.

> **El `compatible` importa.** El firmware del fabricante declara
> `friendlyelec,nanopi-neo3`. Si el overlay declara otro (`friendlyarm,...`),
> `fdt apply` lo rechaza y systemd no lo carga. Los dos `.dts` de este repo ya
> usan el valor real, verificado en placa.

## Instalar

### Imagen del fabricante (la que hay hoy en el NEO3)

Esta imagen **no tiene `/boot`, ni `extlinux.conf`, ni `uEnv.txt`**. El arranque
usa las particiones `uboot` (p1-3), `misc` (p4 base), `dtbo` (p4 overlays),
`resource` (p5), `kernel` (p6) y `boot` (p7). No hay ningún archivo suelto que
editar: cambiar el DTB exige **repackear `resource.img`/`dtbo`** con las
herramientas de Rockchip (`resource_tool`, `mkdtboimg.py`) o compilar kernel
propio. Por eso, en esta imagen:

- uart1 + i2c0: ya activos, **no hay que hacer nada**;
- spi0: **no se puede habilitar sin repack**; queda pendiente para producción.

### Opción A — reemplazar el DTB (recomendado si compilas kernel)

```bash
# en una imagen con /boot y extlinux
sudo cp /boot/rk3328-nanopi-r2s.dtb /boot/rk3328-nanopi-r2s.dtb.bak
sudo cp rk3328-nanopi-neo3.dtb /boot/
# apuntar el bootloader al nuevo dtb
grep -rn "fdt" /boot/extlinux/extlinux.conf /boot/uEnv.txt 2>/dev/null
sudo reboot
```

### Opción B — overlay sobre el DTB del fabricante (sin recompilar kernel)

Con `u-boot` + `extlinux`:

```bash
sudo cp rk3328-nanopi-neo3-io.dtbo /boot/
# /boot/extlinux/extlinux.conf:
#   fdtoverlays /rk3328-nanopi-neo3-io.dtbo
sudo reboot
```

Con `uEnv.txt` (FriendlyElec usa `fdtfile=`), aplica el overlay desde U-Boot:

```
fdt addr ${fdt_addr_r}
fdt resize 8192
fdt apply ${loadaddr}
```

> En el NEO3 actual esto **no aplica** (no hay U-Boot con `extlinux` editable,
> ver arriba). Es la vía para una imagen limpia con U-Boot mainline.

## Mapa de pines del header (26 pines, 3.3 V)

Extraído de `rk3328.dtsi` (pinctrl) y del pinout del NEO3. **No tolerante a 5 V.**

| Función | Señal | GPIO | Mux | Nodo/pinctrl | Estado en el DTBO del fabricante |
|---|---|---|---|---|---|
| UART1 (RS-485) | TX | GPIO3_A4 | 4 | `uart1_xfer` | **muxado** |
| UART1 | RX | GPIO3_A6 | 4 | `uart1_xfer` | **muxado** |
| UART1 | RTS (DE) | GPIO3_A5 | 4 | `uart1_rts` | no muxado |
| UART1 | CTS | GPIO3_A7 | 4 | `uart1_cts` | no muxado |
| I2C0 | SDA | GPIO2_D0 | 1 | `i2c0_xfer` | **muxado** |
| I2C0 | SCL | GPIO2_D1 | 1 | `i2c0_xfer` | **muxado** |
| SPI0 | CLK | GPIO3_A0 | 4 | `spi0m2_clk` | nodo `disabled` |
| SPI0 | MOSI | GPIO3_A1 | 4 | `spi0m2_tx` | nodo `disabled` |
| SPI0 | MISO | GPIO3_A2 | 4 | `spi0m2_rx` | nodo `disabled` |
| SPI0 | CS0 | GPIO3_B0 | 3 | `spi0m2_cs0` | nodo `disabled` |
| I2S1 | MCLK | GPIO2_B7 | 1 | `i2s1_mclk` | no habilitado |
| I2S1 | SCLK | GPIO2_C2 | 1 | `i2s1_sclk` | no habilitado |
| I2S1 | LRCK RX | GPIO2_C0 | 1 | `i2s1_lrckrx` | no habilitado |
| I2S1 | LRCK TX | GPIO2_C1 | 1 | `i2s1_lrcktx` | no habilitado |
| I2S1 | SDI | GPIO2_C3 | 1 | `i2s1_sdi` | no habilitado |
| I2S1 | SDO | GPIO2_C7 | 1 | `i2s1_sdo` | no habilitado |

> El **debug UART es UART2** (`serial2`), 3 pines, a **1 500 000 8N1**. No es 115200.
>
> El DTS completo muxa también RTS/CTS; el overlay **no**, para no reclamar pines
> que el fabricante deja como GPIO y que el header del NEO3 no documenta. El HAT
> NEXO-3 no los necesita (transceptor auto-dirección).

## Validación en hardware

### Ya verificado en la placa real (2026-12-01)

```bash
cat /proc/device-tree/model      # FriendlyElec NanoPi NEO3        ✔
ls -l /dev/ttyS1                 # existe (uart1 del header)       ✔
ls -l /dev/i2c-0                 # existe, bus a 200 kHz           ✔
i2cdetect -y 0                   # 0x51: memoria I2C vacía        ✔
ls /dev/spidev*                  # no existe (spi0 disabled)       ✘
cat /sys/class/rtc/rtc0/name     # rk808-rtc (PMIC, sin pila)      ⚠
```

No hay dispositivo en `0x68`: el DS3231 del HAT **todavía no está montado**.

El `0x51` se caracterizó a fondo: todas las celdas leen `0xFF`, y **cualquier
byte escrito se lee idéntico** (probado en 0x00, 0x01, 0x07, 0x0D, 0x0E, 0x0F;
el valor persiste entre lecturas). Un RTC real enmascara bits reservados y sus
registros de segundos incrementan solos; este no lo hace. Conclusión: es una
**memoria I2C tipo 24Cxx vacía** (EEPROM), no un PCF8563. No colisiona con el
DS3231 (0x68) y se dejó tal como estaba (`0xFF`).

### Pendiente (requiere HAT y instrumentos)

```bash
# loopback físico TX-RX en el HAT: eco correcto
stty -F /dev/ttyS1 19200 cs8 -cstopb -parenb raw

# RTC del HAT
i2cdetect -y 0            # debe aparecer 0x68
hwclock -r -f /dev/rtc1   # tras habilitar el nodo (overlay/DTS propio)

# spi0 (solo con DTB/overlay aplicado)
ls /dev/spidev0.0
# loopback MOSI-MISO con spidev_test -v

# RS-485 real: 1200 m, 9600/19200 8N1, 2 terminaciones de 120 Ω
```

Criterio de aceptación: 0 tramas perdidas en 100 000 lecturas Modbus RTU a
19 200 bps con 32 esclavos y 1200 m de bus (ver `hardware/test-plan.md`).

## Camino a upstream

1. Añadir a `Documentation/devicetree/bindings/arm/rockchip.yaml`:
   `friendlyelec,nanopi-neo3` con fallback `rockchip,rk3328` (el prefijo
   `friendlyelec` es el que usa el firmware real; si upstream prefiere el
   histórico `friendlyarm`, hay que aceptar ambos en el binding).
2. Enviar `rk3328-nanopi-neo3.dts` a `linux-rockchip@lists.infradead.org`
   (checkpatch limpio, `make dtbs_check`).
3. U-Boot: añadir el `.dts` a `arch/arm/dts/` y la entrada en
   `configs/nanopi-neo3-rk3328_defconfig`.
4. Mientras no se acepte, mantener el overlay como parche local versionado.

## Licencia

`GPL-2.0+ OR MIT`, igual que el resto de DTS de Rockchip.
