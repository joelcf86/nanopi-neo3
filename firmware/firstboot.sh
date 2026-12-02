#!/usr/bin/env bash
# NEXO-3 · aprovisionamiento de primer arranque (idempotente).
# Se ejecuta una sola vez por nexo-firstboot.service; deja /data/.firstboot-done.
set -euo pipefail

FLAG=/data/.firstboot-done
LOG=/data/firstboot.log

exec > >(tee -a "$LOG") 2>&1
echo "== firstboot $(date -Is)"

[ -e "$FLAG" ] && { echo "ya aprovisionado"; exit 0; }

mountpoint -q /data || { echo "ERROR: /data no está montado"; exit 1; }

# --- 1. hostname derivado de la MAC (no hay EEPROM de serie en el NEO3) ------
IFACE=$(ip -o link show | awk -F': ' '$2 != "lo" {print $2; exit}')
MAC=$(cat "/sys/class/net/$IFACE/address" 2>/dev/null || echo "00:00:00:00:00:00")
SUFFIX=$(echo "$MAC" | tr -d ':' | tail -c 5)
HOST="nexo-${SUFFIX}"
if [ "$(hostname)" != "$HOST" ]; then
  echo "$HOST" > /etc/hostname
  hostnamectl set-hostname "$HOST" || true
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$HOST/" /etc/hosts
fi
echo "hostname=$HOST mac=$MAC iface=$IFACE"

# --- 2. identidad de máquina y claves SSH -----------------------------------
[ -s /etc/machine-id ] || systemd-machine-id-setup
ssh-keygen -A

# --- 3. zona horaria y NTP --------------------------------------------------
ln -sf /usr/share/zoneinfo/America/Bogota /etc/localtime
timedatectl set-ntp true || true

# --- 4. directorios de datos ------------------------------------------------
install -d -o nexo -g nexo -m 0750 /data/nexo
install -d -o mosquitto -g mosquitto -m 0750 /data/mosquitto
sqlite3 /data/nexo/outbox.sqlite "PRAGMA journal_mode=WAL;" >/dev/null || true

# --- 5. servicios -----------------------------------------------------------
systemctl enable mosquitto.service nexo-gateway.service nexo-rootfs-ro.service || true

# --- 6. limpieza ------------------------------------------------------------
apt-get -y autoremove >/dev/null 2>&1 || true
apt-get -y clean >/dev/null 2>&1 || true

date -Is > "$FLAG"
sync
echo "== firstboot OK"
