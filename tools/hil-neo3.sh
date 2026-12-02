#!/usr/bin/env bash
# Prueba HIL del gateway en el NEO3 (ejecutar EN la placa).
#
#   bash tools/hil-neo3.sh
#
# Levanta un simulador Modbus local + mosquitto, arranca el gateway, valida el
# payload, comprueba /healthz y /metrics, corta el broker para verificar el
# store-and-forward y lo reinicia para verificar el drenaje.
# Deja el gateway detenido al terminar.
set -uo pipefail

APP=/opt/nexo
PY=$APP/.venv/bin/python
DB=${DATA_DIR:-/var/lib/nexo}/outbox.sqlite
PORT=${PORT:-15020}
TOPIC_PREFIX=${TOPIC_PREFIX:-nexo}
GW=${GW:-$(awk -F'"' '/^name/ {print $2; exit}' /etc/nexo/config.toml 2>/dev/null || echo nexo-01)}
TOPIC="$TOPIC_PREFIX/$GW/plc1"
PASS="${SUDO_PASS:-pi}"

S() { printf '%s\n' "$PASS" | sudo -S -p '' "$@" 2>/dev/null; }
say() { printf '\n\033[1;36m===== %s =====\033[0m\n' "$*"; }
count() { S sqlite3 "$DB" 'select count(*) from outbox' 2>/dev/null || echo "?"; }

cleanup() {
  pkill -f sim_modbus.py 2>/dev/null || true
  S systemctl stop nexo-gateway 2>/dev/null || true
}
trap cleanup EXIT

say "1/7 broker"
S systemctl enable --now mosquitto
S systemctl is-active mosquitto

say "2/7 simulador Modbus en 127.0.0.1:$PORT"
cd "$APP" || exit 1
pkill -f sim_modbus.py 2>/dev/null || true
nohup "$PY" "$APP/tests/sim_modbus.py" --host 127.0.0.1 --port "$PORT" >/tmp/sim.log 2>&1 &
sleep 2
cat /tmp/sim.log

say "3/7 gateway"
S systemctl start nexo-gateway
sleep 8
S systemctl is-active nexo-gateway
S journalctl -u nexo-gateway -n 8 --no-pager | tail -8

say "4/7 mensajes MQTT"
timeout 20 mosquitto_sub -h 127.0.0.1 -t "$TOPIC_PREFIX/#" -v -C 2 > /tmp/mqtt.txt 2>&1
cat /tmp/mqtt.txt
grep -q '"quality":"good"' /tmp/mqtt.txt || { echo "FALLO: no llego payload good" >&2; exit 1; }
grep -q "\"device\":\"plc1\"\|^$TOPIC " /tmp/mqtt.txt || echo "AVISO: revisar el topic del batch"

say "5/7 health y metricas"
curl -s --max-time 3 http://127.0.0.1:9101/healthz; echo
curl -s --max-time 3 http://127.0.0.1:9101/metrics | grep -E 'nexo_(polls|messages|outbox|mqtt)' || true

say "6/7 store-and-forward"
S systemctl stop mosquitto
sleep 6
BEFORE=$(count); echo "outbox con broker caido: $BEFORE"
S systemctl start mosquitto
for _ in $(seq 1 30); do
  LEFT=$(count)
  [ "$LEFT" = "0" ] && break
  sleep 1
done
echo "outbox tras reconectar: $LEFT"
[ "$BEFORE" -ge 1 ] 2>/dev/null || { echo "FALLO: no se retuvieron mensajes" >&2; exit 1; }
[ "$LEFT" = "0" ] || { echo "FALLO: no dreno la cola" >&2; exit 1; }

say "7/7 SoC"
echo "temp_mC=$(cat /sys/class/thermal/thermal_zone0/temp) freq_kHz=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq)"
S systemctl show nexo-gateway -p MemoryCurrent -p NRestarts
free -m | head -2

say "HIL OK"
