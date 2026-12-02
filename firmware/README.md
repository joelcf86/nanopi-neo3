# Firmware del NEO3 · capa de sistema

Esta carpeta convierte la imagen Debian 13 core de FriendlyElec en un appliance
industrial: arranque reproducible, rootfs inmutable, partición de datos aparte,
watchdog y OTA A/B.

> Todo esto se instala **en el NEO3** después de grabar la imagen base.
> Ver `README.md` de la raíz para elegir y grabar la imagen.
>
> **Estado real de la placa (2026-12-01).** La imagen instalada en `10.1.12.49`
> es Debian 13 con XFCE y rootfs **overlayfs** (`upperdir=/data/root` sobre la
> partición `userdata`), y **no existe `/data`** en el sistema arrancado. Para esa
> imagen:
> - usa `tools/deploy-neo3.sh` (datos en `/var/lib/nexo`, ya adaptado);
> - **no** instales `data.mount` ni `nexo-rootfs-ro.service` (el root ya es
>   overlay inmutable y remontarlo en `ro` rompería el sistema);
> - `nexo-tmpfs`, `nexo-firstboot` y el watchdog sí son aplicables.
>
> El resto de esta guía describe una instalación limpia con partición de datos
> propia (la recomendada para producto).

## 1. Esquema de particiones

### Prototipo (1 sola rootfs)

| # | Tipo | Etiqueta | Tamaño | Uso |
|---|---|---|---|---|
| 1 | FAT32 | `boot` | 128 MB | kernel, dtb, extlinux, U-Boot |
| 2 | ext4 | `rootfs` | 4 GB | sistema (se pone read-only) |
| 3 | ext4 | `NEXO-DATA` | resto | outbox SQLite, mosquitto, logs de auditoría |

### Producción (OTA A/B)

| # | Tipo | Etiqueta | Uso |
|---|---|---|---|
| 1 | FAT32 | `boot` | kernel/dtb/extlinux + estado RAUC |
| 2 | ext4 | `rootfs-a` | sistema A |
| 3 | ext4 | `rootfs-b` | sistema B |
| 4 | ext4 | `NEXO-DATA` | datos persistentes (nunca se actualiza) |

Crear la partición de datos (ejemplo, **destruye** lo que haya en esa partición):

```bash
sudo mkfs.ext4 -L NEXO-DATA /dev/mmcblk0p3     # o p4 en el esquema A/B
sudo mount /dev/disk/by-label/NEXO-DATA /mnt
sudo mkdir -p /mnt/nexo
```

## 2. Instalación (orden)

```bash
sudo install -m 0755 firstboot.sh rootfs-ro.sh rootfs-rw.sh /opt/nexo/firmware/
sudo install -m 0755 rauc/uboot-ab-backend.sh /usr/lib/rauc/

sudo install -m 0644 data.mount                      /etc/systemd/system/
sudo install -m 0644 nexo-firstboot.service          /etc/systemd/system/
sudo install -m 0644 nexo-tmpfs.service              /etc/systemd/system/
sudo install -m 0644 nexo-rootfs-ro.service          /etc/systemd/system/
sudo install -m 0644 90-nexo-watchdog.conf           /etc/systemd/system/system.conf.d/
sudo install -m 0644 journald.conf                   /etc/systemd/journald.conf.d/nexo.conf
sudo install -m 0644 mosquitto-nexo.conf             /etc/mosquitto/conf.d/nexo.conf
sudo install -m 0644 rauc/system.conf                /etc/rauc/system.conf

sudo systemctl daemon-reload
sudo systemctl enable data.mount nexo-firstboot.service nexo-tmpfs.service nexo-rootfs-ro.service
sudo systemctl restart systemd-journald
sudo reboot
```

Tras el reinicio:

```bash
systemctl status data.mount nexo-firstboot nexo-tmpfs nexo-rootfs-ro nexo-gateway
findmnt / /data /var/log
wdctl                      # watchdog activo, timeout 30 s
cat /data/.firstboot-done
```

## 3. Qué hace cada pieza

| Pieza | Efecto |
|---|---|
| `data.mount` | Monta `/data` por etiqueta; el gateway no arranca sin ella |
| `nexo-firstboot.service` | Hostname `nexo-XXXX` desde la MAC, machine-id, claves SSH, NTP, directorios, habilita servicios. Idempotente (flag en `/data`) |
| `nexo-tmpfs.service` | tmpfs en `/tmp`, `/var/tmp`, `/var/log`, `/var/cache` **antes** de journald |
| `nexo-rootfs-ro.service` | Bind de `/var/lib/systemd` y `/var/lib/mosquitto` a `/data`, luego `mount -o remount,ro /`. **Solo instalación limpia**; en la imagen overlay actual no se usa |
| `90-nexo-watchdog.conf` | systemd usa el watchdog hardware del RK3328 (30 s) |
| `journald.conf` | Logs en RAM, 32 MB, sin escrituras a la microSD |
| `mosquitto-nexo.conf` | Broker sin anónimos, persistencia en `/data/mosquitto` |
| `rauc/*` | Actualización A/B firmada |

### Mantenimiento con rootfs read-only

```bash
sudo /opt/nexo/firmware/rootfs-rw.sh      # remonta rw y quita los tmpfs
sudo apt update && sudo apt install ...
sudo /opt/nexo/firmware/rootfs-ro.sh ro   # vuelve a ro
```

## 4. OTA A/B con RAUC

```bash
# en el PC de desarrollo
rauc bundle --cert=dev.cert.pem --key=dev.key.pem rootfs-a/ nexo-1.0.0.raucb
# en el NEO3
rauc install nexo-1.0.0.raucb
rauc status
reboot
```

El bundle contiene la rootfs completa del slot inactivo. `uboot-ab-backend.sh`
reescribe `extlinux.conf` para arrancar del slot nuevo y RAUC marca el slot como
`good` solo si el sistema arranca y `rauc status mark-good` se ejecuta (añadir esa
llamada al final de `firstboot.sh` o a un `nexo-health.service` que compruebe
`/healthz`).

**Limitación honesta:** el U-Boot de FriendlyElec no expone `fw_env`, por eso el
backend es `custom` y usa ficheros en la partición FAT. Si actualizas U-Boot a
mainline con `CONFIG_ENV_IS_IN_MMC`, puedes cambiar a `bootloader=uboot` y
`fw_setenv`, que es más robusto.

## 5. Alternativa: overlayfs en initramfs

El modo de esta carpeta (tmpfs + remount ro) es simple y suficiente para un
gateway, pero no permite "deshacer" cambios de configuración: si algo escribe en
`/etc`, falla. La variante de producción completa es un rootfs **overlayfs**:

1. `initramfs-tools` hook en `/etc/initramfs-tools/hooks/overlayroot` que copia
   `overlayroot.sh` al initramfs.
2. En el hook `init-premount`, montar `lowerdir=/` + `upperdir=tmpfs` y hacer
   `switch_root` al overlay.
3. `/data` sigue montándose aparte y persistente.

Ventaja: `/` es inmutable pero cualquier escritura funciona (va a RAM) y se
descarta al reiniciar. Es el mismo enfoque de Ubuntu Core / balenaOS.

## 6. Verificación antes de entregar

```bash
# 1. reinicio limpio 10 veces seguidas sin errores
for i in $(seq 10); do sudo reboot; done

# 2. corte de energía 20 veces con `echo b > /proc/sysrq-trigger`
#    -> fsck limpio, outbox íntegro, gateway arranca

# 3. watchdog: matar el gateway con SIGSTOP y ver que systemd lo reinicia
sudo systemctl kill -s STOP nexo-gateway   # el watchdog debe disparar en <30 s

# 4. desgaste de SD: 30 días de operación, `smartctl`/`mmc extcsd` y comparar
#    escrituras; con rootfs ro + logs en RAM debe ser < 1 GB/mes
```
