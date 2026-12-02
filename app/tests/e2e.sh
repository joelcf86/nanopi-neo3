#!/usr/bin/env bash
# Prueba end-to-end (SIL): simulador Modbus TCP -> gateway -> mosquitto -> suscriptor.
# Uso:  bash tests/e2e.sh
# Requiere: mosquitto, mosquitto_sub y el venv con requirements.txt instalado.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

PY="${PY:-python3}"
MQTT_HOST=127.0.0.1
MQTT_PORT=11883
MODBUS_PORT=15020
TOPIC="nexo/nexo-e2e/plc1"
TMP="$(mktemp -d)"
PIDS=()

cleanup() {
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
  if [ "${KEEP:-0}" = "1" ]; then
    echo "logs en $TMP"
  else
    rm -rf "$TMP"
  fi
}
trap cleanup EXIT

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
die() {
  printf '\n\033[1;31mFALLO: %s\033[0m\n' "$*" >&2
  [ -f "$TMP/gw.log" ] && tail -30 "$TMP/gw.log" >&2
  [ -f "$TMP/sim.log" ] && tail -10 "$TMP/sim.log" >&2
  exit 1
}

wait_port() {
  local host=$1 port=$2 tries=${3:-100}
  for _ in $(seq 1 "$tries"); do
    if (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null; then exec 3>&- 3<&-; return 0; fi
    sleep 0.1
  done
  return 1
}

require_free_port() {
  local host=$1 port=$2
  if (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null; then
    exec 3>&- 3<&-
    die "el puerto $port ya está ocupado (¿otra instancia en ejecución?)"
  fi
}

say "0/5  entorno"
command -v mosquitto >/dev/null || die "falta mosquitto"
command -v mosquitto_sub >/dev/null || die "falta mosquitto_sub"
"$PY" -c 'import pymodbus, paho.mqtt' || die "faltan dependencias python"
require_free_port "$MQTT_HOST" "$MQTT_PORT"
require_free_port 127.0.0.1 "$MODBUS_PORT"
require_free_port 127.0.0.1 19101
rm -rf /tmp/nexo-e2e

say "1/5  broker MQTT (:$MQTT_PORT)"
cat >"$TMP/mosquitto.conf" <<EOF
listener $MQTT_PORT $MQTT_HOST
allow_anonymous true
persistence false
EOF
mosquitto -c "$TMP/mosquitto.conf" >"$TMP/mosquitto.log" 2>&1 &
PIDS+=($!)
wait_port "$MQTT_HOST" "$MQTT_PORT" || { cat "$TMP/mosquitto.log"; die "mosquitto no abrió el puerto"; }

say "2/5  simulador Modbus TCP (:$MODBUS_PORT)"
"$PY" tests/sim_modbus.py --host 127.0.0.1 --port "$MODBUS_PORT" >"$TMP/sim.log" 2>&1 &
PIDS+=($!)
wait_port 127.0.0.1 "$MODBUS_PORT" || { cat "$TMP/sim.log"; die "simulador Modbus no arrancó"; }

say "3/5  suscriptor MQTT en '$TOPIC'"
mosquitto_sub -h "$MQTT_HOST" -p "$MQTT_PORT" -t "$TOPIC" -C 1 -W 25 >"$TMP/msg.json" &
SUB_PID=$!
PIDS+=($SUB_PID)

say "4/5  gateway"
"$PY" -m gateway.main -c tests/config.e2e.toml >"$TMP/gw.log" 2>&1 &
GW_PID=$!
PIDS+=($GW_PID)

if ! wait "$SUB_PID"; then
  tail -40 "$TMP/gw.log" || true
  die "no llegó ningún mensaje MQTT en 25 s"
fi

say "5/5  validación del payload"
cat "$TMP/msg.json"
echo
"$PY" - "$TMP/msg.json" <<'PY'
import json, sys

raw = open(sys.argv[1], encoding="utf-8").read().strip()
doc = json.loads(raw)

assert doc["gw"] == "nexo-e2e", doc
assert doc["device"] == "plc1", doc
assert doc["quality"] == "good", doc
v = doc["values"]
assert 22.9 <= v["temp_motor"] <= 25.0, v
assert 10.12 <= v["presion"] <= 10.23, v
assert isinstance(v["contador"], int) and v["contador"] >= 1000, v
assert 12.4 <= v["caudal"] <= 13.0, v
assert v["marcha"] in (True, False), v
assert v["fallo"] in (True, False), v
print("OK  payload válido:", json.dumps(v, ensure_ascii=False))
PY

say "healthz y métricas"
if command -v curl >/dev/null; then
  curl -fsS "http://127.0.0.1:19101/healthz" || die "healthz no responde"
  curl -fsS "http://127.0.0.1:19101/metrics" | grep -q 'nexo_polls_total' || die "faltan métricas"
  echo "OK  /healthz y /metrics"
fi

say "store-and-forward: corte de broker"
kill "${PIDS[0]}" 2>/dev/null || true   # mosquitto
sleep 5
QUEUED=$("$PY" - <<'PY'
import sqlite3
c = sqlite3.connect("/tmp/nexo-e2e/outbox.sqlite")
print(c.execute("select count(*) from outbox").fetchone()[0])
PY
)
echo "mensajes retenidos con el broker caído: $QUEUED"
[ "$QUEUED" -ge 1 ] || die "el buffer no retuvo mensajes con el broker caído"

say "recuperación: se levanta el broker de nuevo"
mosquitto -c "$TMP/mosquitto.conf" >"$TMP/mosquitto2.log" 2>&1 &
PIDS+=($!)
wait_port "$MQTT_HOST" "$MQTT_PORT" || die "mosquitto no volvió a arrancar"
for _ in $(seq 1 60); do
  LEFT=$("$PY" - <<'PY'
import sqlite3
c = sqlite3.connect("/tmp/nexo-e2e/outbox.sqlite")
print(c.execute("select count(*) from outbox").fetchone()[0])
PY
)
  [ "$LEFT" -eq 0 ] && break
  sleep 0.5
done
echo "mensajes pendientes tras reconectar: $LEFT"
[ "$LEFT" -eq 0 ] || die "el buffer no drenó tras reconectar"

say "TODO OK"
