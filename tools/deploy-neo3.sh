#!/usr/bin/env bash
# Despliega el gateway NEXO-3 en un NanoPi NEO3 (ejecutar EN la placa).
#
#   sudo bash tools/deploy-neo3.sh [config.toml]
#
# - crea el usuario de sistema `nexo`
# - instala el codigo en /opt/nexo y el venv con las dependencias
# - instala /etc/nexo/config.toml (el indicado, o el de ejemplo)
# - instala la unidad systemd con un drop-in adaptado al layout real
# - valida la configuracion y deja el servicio habilitado (sin arrancar)
#
# Variables:
#   DATA_DIR=/var/lib/nexo     datos persistentes (outbox SQLite)
#   START=1                    arranca el servicio al terminar
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "ejecutar con: sudo bash $0" >&2; exit 1; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="${DATA_DIR:-/var/lib/nexo}"
START="${START:-0}"

echo "== usuario y directorios"
id nexo >/dev/null 2>&1 || useradd --system --home /opt/nexo \
  --shell /usr/sbin/nologin --groups dialout nexo
install -d -m 0755 /opt/nexo /etc/nexo
install -d -m 0750 -o nexo -g nexo "$DATA_DIR"

echo "== codigo"
rm -rf /opt/nexo/gateway /opt/nexo/tests
cp -r "$HERE/app/gateway" /opt/nexo/
cp -r "$HERE/app/tests" /opt/nexo/
install -m 0644 "$HERE/app/requirements.txt" /opt/nexo/requirements.txt
chown -R nexo:nexo /opt/nexo

echo "== venv y dependencias"
[ -x /opt/nexo/.venv/bin/python ] || python3 -m venv /opt/nexo/.venv
/opt/nexo/.venv/bin/pip install -q --upgrade pip
/opt/nexo/.venv/bin/pip install -q -r /opt/nexo/requirements.txt
/opt/nexo/.venv/bin/python -c \
  'import pymodbus, paho.mqtt; print("  pymodbus", pymodbus.__version__, "| paho", paho.mqtt.__version__)'

echo "== configuracion"
if [ $# -ge 1 ]; then
  install -m 0640 -o root -g nexo "$1" /etc/nexo/config.toml
elif [ ! -f /etc/nexo/config.toml ]; then
  install -m 0640 -o root -g nexo "$HERE/app/config.example.toml" /etc/nexo/config.toml
  echo "  instalado el ejemplo: edita /etc/nexo/config.toml antes de arrancar"
fi

echo "== unidad systemd"
install -m 0644 "$HERE/app/systemd/nexo-gateway.service" /etc/systemd/system/
install -d -m 0755 /etc/systemd/system/nexo-gateway.service.d
cat > /etc/systemd/system/nexo-gateway.service.d/10-board.conf <<EOF
[Service]
# Layout real del NEO3: rootfs overlay, sin /data separado.
ReadWritePaths=
ReadWritePaths=$DATA_DIR
EOF
systemctl daemon-reload

echo "== validacion"
(cd /opt/nexo && sudo -u nexo /opt/nexo/.venv/bin/python -m gateway.main \
   -c /etc/nexo/config.toml --check)
systemctl enable nexo-gateway >/dev/null 2>&1

if [ "$START" = "1" ]; then
  systemctl restart nexo-gateway
  sleep 3
  systemctl --no-pager --lines=10 status nexo-gateway || true
else
  echo
  echo "listo. Arranca con:  sudo systemctl start nexo-gateway"
fi
echo "logs:  journalctl -u nexo-gateway -f"
echo "salud: curl -s http://127.0.0.1:9101/healthz"
