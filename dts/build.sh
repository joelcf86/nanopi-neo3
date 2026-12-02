#!/usr/bin/env bash
# Compila el DTS del NanoPi NEO3 y el overlay de I/O.
# Descarga una copia fijada de rk3328.dtsi + dt-bindings (no se versionan).
# Requiere: dtc (apt install device-tree-compiler), curl.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Commit de linux.git contra el que se compila (reproducible).
SHA="${SHA:-3ca11da6e8a7b578c28dcecc31237791955c62fc}"
BASE="https://raw.githubusercontent.com/torvalds/linux/$SHA"
CACHE="$HERE/.cache"
OUT="$HERE/build"

command -v dtc >/dev/null || { echo "falta dtc: apt install device-tree-compiler" >&2; exit 1; }
command -v cpp >/dev/null || { echo "falta cpp (gcc)" >&2; exit 1; }

fetch() {
  local rel=$1 dst="$CACHE/$1"
  [ -s "$dst" ] && return 0
  mkdir -p "$(dirname "$dst")"
  echo "  -> $rel"
  curl -fsSL --retry 3 --retry-delay 2 "$BASE/$rel" -o "$dst"
}

echo "== incluyendo fuentes del kernel ($SHA)"
fetch arch/arm64/boot/dts/rockchip/rk3328.dtsi
for h in \
  clock/rk3328-cru.h \
  gpio/gpio.h \
  interrupt-controller/arm-gic.h \
  interrupt-controller/irq.h \
  pinctrl/rockchip.h \
  power/rk3328-power.h \
  soc/rockchip,boot-mode.h \
  thermal/thermal.h
do
  fetch "include/dt-bindings/$h"
done

mkdir -p "$OUT"
echo "== DTB completo"
cpp -nostdinc -I "$CACHE/include" -I "$CACHE/arch/arm64/boot/dts/rockchip" -undef -x assembler-with-cpp -P "$HERE/rk3328-nanopi-neo3.dts" -o "$OUT/.neo3.pre.dts"
dtc -I dts -O dtb -o "$OUT/rk3328-nanopi-neo3.dtb" "$OUT/.neo3.pre.dts"

echo "== overlay de I/O"
cpp -nostdinc -I "$CACHE/include" -I "$CACHE/arch/arm64/boot/dts/rockchip" -undef -x assembler-with-cpp -P "$HERE/rk3328-nanopi-neo3-io.dts" -o "$OUT/.neo3-io.pre.dts"
dtc -@ -I dts -O dtb -o "$OUT/rk3328-nanopi-neo3-io.dtbo" "$OUT/.neo3-io.pre.dts"

echo "== OK"
ls -l "$OUT"
