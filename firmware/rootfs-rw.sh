#!/usr/bin/env bash
# NEXO-3 · vuelve a modo lectura/escritura para mantenimiento (apt, edición).
set -euo pipefail
mount -o remount,rw /
for d in /var/cache /var/log /var/tmp /tmp; do
  mountpoint -q "$d" && umount "$d" || true
done
for d in /var/lib/systemd /var/lib/mosquitto; do
  mountpoint -q "$d" && umount "$d" || true
done
echo "rootfs en rw. Recuerda: systemctl start nexo-rootfs-ro para volver a ro."
