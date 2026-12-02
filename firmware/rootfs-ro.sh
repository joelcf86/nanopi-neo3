#!/usr/bin/env bash
# NEXO-3 · rootfs inmutable (modo simple, dos fases).
#
#   rootfs-ro.sh tmpfs   monta tmpfs en rutas volátiles (antes de journald)
#   rootfs-ro.sh ro      deja / en solo lectura (después de sysusers/tmpfiles)
#
# Mantenimiento: rootfs-rw.sh
set -euo pipefail

phase="${1:-}"

case "$phase" in
tmpfs)
  declare -A SIZES=(
    [/tmp]=64M
    [/var/tmp]=64M
    [/var/log]=48M
    [/var/cache]=64M
  )
  for d in "${!SIZES[@]}"; do
    mkdir -p "$d"
    if ! mountpoint -q "$d"; then
      mount -t tmpfs -o "nosuid,nodev,noexec,mode=1777,size=${SIZES[$d]}" tmpfs "$d"
      echo "tmpfs -> $d (${SIZES[$d]})"
    fi
  done
  ;;

ro)
  mountpoint -q /data || { echo "ERROR: /data no montado; no se pone / en ro" >&2; exit 1; }

  # Estado que debe sobrevivir reinicios y que systemd espera en /var/lib.
  mkdir -p /data/var-lib/systemd /data/var-lib/mosquitto
  for pair in "/var/lib/systemd:/data/var-lib/systemd" \
              "/var/lib/mosquitto:/data/var-lib/mosquitto"; do
    src=${pair%%:*}; dst=${pair##*:}
    mkdir -p "$src" "$dst"
    if ! mountpoint -q "$src"; then
      cp -an "$src/." "$dst/" 2>/dev/null || true
      mount --bind "$dst" "$src"
    fi
  done

  mount -o remount,ro /
  echo "rootfs en solo lectura"
  findmnt -no OPTIONS / || true
  ;;

*)
  echo "uso: $0 {tmpfs|ro}" >&2
  exit 2
  ;;
esac
