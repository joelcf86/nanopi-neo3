#!/bin/bash
# Inspecciona una imagen (.img o .img.gz) sin flashearla.
# Uso (como root):  sudo bash inspect.sh /ruta/imagen.img[.gz]
# Reporta: tabla de particiones, U-Boot, kernel, DTBs, init, paquetes y herramientas.
set -u
[ $# -ge 1 ] || { echo "Uso: sudo bash inspect.sh <imagen.img|.img.gz>"; exit 1; }
SRC="$1"
[ -f "$SRC" ] || { echo "No existe: $SRC"; exit 1; }
[ "$(id -u)" -eq 0 ] || { echo "Ejecuta como root (sudo)."; exit 1; }

IMG="/tmp/inspect.$$.img"
cleanup() {
  for m in /mnt/insp_p*; do [ -d "$m" ] && umount "$m" 2>/dev/null; done
  [ -n "${LOOP:-}" ] && losetup -d "$LOOP" 2>/dev/null
  rm -f "$IMG"
}
trap cleanup EXIT

case "$SRC" in
  *.gz) echo "Descomprimiendo..."; zcat "$SRC" > "$IMG" ;;
  *)    cp --sparse=always "$SRC" "$IMG" ;;
esac

echo "=============================================================="
echo "IMAGEN: $(basename "$SRC")   ($(du -h "$IMG" | cut -f1) descomprimida)"
echo "=============================================================="
fdisk -l "$IMG"
echo
echo "--- U-Boot / idbloader ---"
dd if="$IMG" bs=1M count=32 status=none | strings -n 6 |
  grep -aiE 'U-Boot 20|U-Boot SPL|rk3328|nanopi' | sort -u | head -10
echo

LOOP=$(losetup -Pf --show "$IMG") || { echo "No se pudo crear loop"; exit 1; }
lsblk -o NAME,SIZE,FSTYPE,LABEL "$LOOP"
echo

i=0
for part in ${LOOP}p*; do
  [ -b "$part" ] || continue
  fst=$(blkid -o value -s TYPE "$part" 2>/dev/null); [ -z "$fst" ] && continue
  mp="/mnt/insp_p$i"; mkdir -p "$mp"
  if ! mount -t "$fst" -o ro "$part" "$mp" 2>/dev/null; then
    echo "[$part] $fst: no montable"; i=$((i+1)); continue
  fi
  echo "=== [$part] $fst ==="
  ls -A "$mp" | tr '\n' ' ' | cut -c1-300; echo
  [ -f "$mp/etc/os-release" ] && { echo "--- os-release ---"; sed 's/^/  /' "$mp/etc/os-release"; }
  [ -f "$mp/etc/openwrt_release" ] && { echo "--- openwrt_release ---"; sed 's/^/  /' "$mp/etc/openwrt_release"; }
  [ -f "$mp/etc/alpine-release" ] && echo "alpine: $(cat "$mp/etc/alpine-release")"
  [ -d "$mp/lib/modules" ] && { echo "--- kernels ---"; ls "$mp/lib/modules" | sed 's/^/  /'; }
  [ -f "$mp/var/lib/dpkg/status" ] && echo "dpkg: $(grep -c '^Package:' "$mp/var/lib/dpkg/status") paquetes"
  [ -f "$mp/lib/apk/db/installed" ] && echo "apk: $(grep -c '^P:' "$mp/lib/apk/db/installed") paquetes"
  [ -f "$mp/usr/lib/opkg/status" ] && echo "opkg: $(grep -c '^Package:' "$mp/usr/lib/opkg/status") paquetes"
  echo "--- DTBs rk3328 ---"
  find "$mp/boot" "$mp/usr/lib" "$mp/lib/firmware" -maxdepth 4 -iname '*rk3328*.dtb' 2>/dev/null |
    sed "s|$mp||" | head -20 | sed 's/^/  /'
  echo "--- coincidencias NEO3 ---"
  find "$mp" -maxdepth 6 -iname '*neo3*' 2>/dev/null | sed "s|$mp||" | head -20 | sed 's/^/  /'
  echo "--- /boot ---"
  ls "$mp/boot" 2>/dev/null | head -20 | sed 's/^/  /'
  for f in extlinux/extlinux.conf armbianEnv.txt uEnv.txt boot.cmd boot.ini; do
    [ -f "$mp/boot/$f" ] && { echo "--- /boot/$f ---"; head -25 "$mp/boot/$f" | sed 's/^/  /'; }
  done
  echo "--- servicios/herramientas ---"
  for t in docker dockerd python3 node mosquitto grafana-server influxd nginx uhttpd dropbear sshd; do
    find "$mp/usr/bin" "$mp/usr/sbin" "$mp/bin" "$mp/sbin" -maxdepth 1 -name "$t" 2>/dev/null | grep -q . && echo "  $t: SI"
  done
  echo
  umount "$mp"; i=$((i+1))
done
