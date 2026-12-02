#!/bin/sh
# Backend RAUC "custom" para el NEO3 (U-Boot + extlinux, sin fw_env).
#
# Interfaz que espera RAUC:
#   uboot-ab-backend.sh get-primary
#   uboot-ab-backend.sh set-primary <A|B>
#   uboot-ab-backend.sh get-state <A|B>
#   uboot-ab-backend.sh set-state <A|B> <good|bad>
#
# Estado en la partición de arranque (FAT), que U-Boot lee:
#   /boot/rauc/primary     -> "A" o "B"
#   /boot/rauc/state-A     -> "good" o "bad"
#
# El extlinux.conf se genera a partir de plantillas y del slot primario.
set -eu

BOOT="${BOOT:-/boot}"
STATE="$BOOT/rauc"
mkdir -p "$STATE"

get_primary() {
    cat "$STATE/primary" 2>/dev/null || echo "A"
}

set_primary() {
    slot="$1"
    case "$slot" in A|B) ;; *) echo "slot inválido: $slot" >&2; exit 1 ;; esac
    echo "$slot" > "$STATE/primary"
    part="mmcblk0p$([ "$slot" = A ] && echo 2 || echo 3)"
    cat > "$BOOT/extlinux/extlinux.conf" <<EOF
DEFAULT nexo
LABEL nexo
  LINUX /Image
  FDT /rk3328-nanopi-neo3.dtb
  APPEND root=/dev/$part rootwait ro console=ttyS2,1500000n8
EOF
    sync
}

get_state() {
    cat "$STATE/state-$1" 2>/dev/null || echo "good"
}

set_state() {
    echo "$2" > "$STATE/state-$1"
    sync
}

cmd="${1:-}"
shift || true
case "$cmd" in
    get-primary) get_primary ;;
    set-primary) set_primary "$1" ;;
    get-state)   get_state "$1" ;;
    set-state)   set_state "$1" "$2" ;;
    *) echo "uso: $0 {get-primary|set-primary|get-state|set-state}" >&2; exit 2 ;;
esac
