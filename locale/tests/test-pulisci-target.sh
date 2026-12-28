#!/usr/bin/env bash
# pulisci-target.py riconosce le target di cargo ≤ 1.99 (.fingerprint/, deps/) e ≥ 1.100 (build/<pacchetto>/<hash>/out/).
# 2026-12-28: con la 1.100 non vedeva più alcun profilo e liberava 0 GB col disco al 97 %.
# Uso: locale/tests/test-pulisci-target.sh [altro-pulisci-target.py]
set -euo pipefail
script=${1:-$(cd "$(dirname "$0")/.." && pwd)/pulisci-target.py}
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
h=0123456789abcdef
crea() { mkdir -p "$(dirname "$1")"; echo x > "$1"; chmod "${2:-644}" "$1"; }
for v in vecchia nuova viva; do
  t=$d/$v/target; crea "$t/.rustc_info.json"; crea "$t/debug/.cargo-lock"; crea "$t/debug/incremental/app-1/s"
  if [ "$v" = vecchia ]; then mkdir -p "$t/debug/.fingerprint"; crea "$t/debug/deps/it-$h" 755; crea "$t/debug/deps/libapp.rlib"
  else crea "$t/debug/build/app/$h/out/it-$h" 755; crea "$t/debug/build/app/$h/out/libapp.rlib"; fi
done
find "$d" -exec touch -d '3 hours ago' {} +
touch "$d/viva/target/debug/incremental/app-1" "$d/viva/target/debug/build/app/$h/out/it-$h"
gira() { python3 "$script" --radice "$d" --soglia-gb 0 --critica-gb 0; }
ko=0; ok() { if eval "$2"; then echo "ok $1"; else echo "KO $1"; ko=1; fi; }
gira
for v in vecchia nuova; do
  ok "$v: test e incrementali fermi tolti" "[ -z \"\$(find $d/$v -name 'it-*' -o -name app-1)\" ]"
  ok "$v: librerie conservate" "[ -n \"\$(find $d/$v -name libapp.rlib)\" ]"
done
ok "viva: niente tolto" "[ -n \"\$(find $d/viva -name 'it-*')\" ] && [ -d $d/viva/target/debug/incremental/app-1 ]"
find "$d/nuova" -exec touch -d '6 days ago' {} +
( exec 9>>"$d/nuova/target/debug/.cargo-lock"; flock 9; gira >/dev/null )
ok "nuova: lock preso, target intera conservata" "[ -d $d/nuova/target ]"
find "$d/nuova" -exec touch -d '6 days ago' {} +
gira >/dev/null
ok "nuova: target ferma da 6 giorni tolta" "[ ! -d $d/nuova/target ]"
exit $ko
