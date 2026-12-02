#!/bin/bash
# Descarga resiliente de las imagenes oficiales (Google Drive) para NanoPi NEO3.
# Uso:  bash download.sh [destino]
# Pensado para ejecutarse en WSL. Reanudable: vuelve a lanzarlo si se corta.
set -u
D="${1:-$(cd "$(dirname "$0")/.." && pwd)/img}"
mkdir -p "$D"; cd "$D" || exit 1

declare -A IDS=(
 [alpine]=1c8DzdQ6AQG7h-kbXkJoQb8uKoKM2pDuA
 [buildroot]=10r75EH26zezsKVCCFbcDBsrFX2WLlwKM
 [debian]=1bYk7frWCN1xiGI6YA-cQC1occtxLVEW2
 [friendlycore]=1H9U9_rzpz7sHosPnbLg4A7kWXKNSn7ql
 [friendlywrt]=1SR7owq39XRBGap9HcLBvyG7pfnOnjJBM
 [friendlywrt-docker]=1qv29rhagwQy3swmWbIPZQt4sRYo2-TT1
 [omv]=1xN5LS8y492AVqnQZ35ywQFdXmsQTBFV7
 [ubuntu]=1KNCxWf4jmRP90hN4ChRWLtZVXmRbA1Ga
)
url() { echo "https://drive.usercontent.google.com/download?id=${IDS[$1]}&export=download&confirm=t"; }

hdr() {
  local i h
  for i in $(seq 1 20); do
    h=$(curl -sL --max-time 60 -r 0-0 -D - -o /dev/null "$(url "$1")")
    echo "$h" | grep -qi '^content-range:' && { echo "$h"; return 0; }
    sleep 3
  done
  return 1
}
size_of() { hdr "$1" | grep -i '^content-range:' | tr -d '\r' | sed 's|.*/||'; }
name_of() { hdr "$1" | grep -i '^content-disposition:' | tr -d '\r' | sed 's/.*filename="\([^"]*\)".*/\1/'; }

CHUNK=$((4*1024*1024))

get() {
  local k="$1" u fn size off end got try code tmp want
  u=$(url "$k")
  size=$(size_of "$k") || { echo "[$k] cabecera no disponible"; return 1; }
  fn=$(name_of "$k"); [ -z "$fn" ] && fn="rk3328-$k.img.gz"
  echo "[$k] $fn  $((size/1048576)) MB"
  [ -f "$fn" ] || : > "$fn"
  off=$(stat -c%s "$fn")
  if [ $((off % CHUNK)) -ne 0 ]; then echo "[$k] parcial invalido, reinicio"; : > "$fn"; off=0; fi
  tmp=$(mktemp /tmp/dl.XXXXXXXX)
  while [ "$off" -lt "$size" ]; do
    end=$((off+CHUNK-1)); [ "$end" -ge "$size" ] && end=$((size-1))
    want=$((end-off+1)); got=0
    for try in $(seq 1 25); do
      code=$(curl -sL --max-time 300 -r "$off-$end" -o "$tmp" -w '%{http_code}' "$u")
      got=$(stat -c%s "$tmp" 2>/dev/null || echo 0)
      { [ "$code" = "206" ] || [ "$code" = "200" ]; } && [ "$got" -eq "$want" ] && break
      got=0; sleep $(( (RANDOM % 4) + 2 ))
    done
    if [ "$got" -ne "$want" ]; then echo "[$k] fallo persistente en offset $off"; rm -f "$tmp"; return 1; fi
    cat "$tmp" >> "$fn"; off=$((end+1))
    printf '\r  %-20s %3d%%  %4d/%4d MB' "$k" $((off*100/size)) $((off/1048576)) $((size/1048576))
  done
  rm -f "$tmp"; echo; echo "[$k] OK $(du -h "$fn" | cut -f1)"
}

for k in debian ubuntu alpine friendlywrt friendlywrt-docker omv buildroot friendlycore; do
  get "$k"
done

if [ ! -f "$D/sha256sum.txt" ]; then
  cp "$(cd "$(dirname "$0")/.." && pwd)/img/sha256sum.txt" "$D/" 2>/dev/null || true
fi
[ -f "$D/sha256sum.txt" ] && { echo "--- SHA256 ---"; cd "$D" && sha256sum -c sha256sum.txt; }
