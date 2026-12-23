#!/usr/bin/env bash
# Semaforo di gx-cargo con un cargo finto e lock isolati. Non compila niente.
set -euo pipefail
qui=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
rossi=0
check() { if eval "$2"; then echo "ok   $1"; else echo "ROSSO $1"; rossi=1; fi; }
mkdir -p "$T/bin" "$T/finto" "$T/home"
# Il cargo vero è un binario (uno script verrebbe scartato): `bash build` esegue il file `build` della cartella corrente.
ln -s "$(readlink -f "$(command -v bash)")" "$T/bin/cargo"
cat >"$T/build" <<'S'
echo "$$" >>"$T/avvii"
mkdir "$T/dentro" 2>/dev/null || echo insieme >>"$T/errori"
sleep "${DORME:-0}"
rmdir "$T/dentro" 2>/dev/null || true
S
cd "$T"
export T HOME=$T/home PATH=$T/bin:$PATH
unset GX_CARGO_SLOT GX_CARGO_SLOTS TACHYS_SLOT CARGO_BUILD_JOBS XDG_RUNTIME_DIR GX_CARGO_ATTESA GX_LINK_SLOTS

# Cartella: `flock` finto che annota il file dietro il descrittore, senza prendere i lock della macchina.
cat >"$T/finto/flock" <<'S'
#!/bin/sh
readlink "/proc/self/fd/$2" >>"$T/percorsi"
S
chmod +x "$T/finto/flock"
for x in "" /nessuna "$T"; do
  GX_CARGO_ATTESA=0 XDG_RUNTIME_DIR=$x PATH=$T/finto:$PATH "$qui/gx-cargo" build || true
  XDG_RUNTIME_DIR=$x PATH=$T/finto:$PATH timeout 5 sh -c '. "$0"; :' "$qui/gx-link-slot" || true
done
grep -v '^/tmp/gx-cargo/' "$T/percorsi" | xargs -n1 dirname | sort -u >"$T/cartelle"
utente=/run/user/$(id -u)
if [ -d "$utente" ] && [ -O "$utente" ]; then giusta=$utente/gx-cargo; else giusta=/tmp/gx-cargo-$(id -u); fi
check "una cartella sola, con qualunque XDG_RUNTIME_DIR" '[ "$(cat "$T/cartelle")" = "$giusta" ]'
check "slot e link annotati" '[ "$(grep -c /slot-1 "$T/percorsi")" -ge 3 ] && [ "$(grep -c /link-1 "$T/percorsi")" = 3 ]'

export GX_CARGO_DIR=$T/lock
mkdir -p "$GX_CARGO_DIR"
# Con e senza XDG_RUNTIME_DIR, un solo slot: in fila.
rm -f "$T/avvii" "$T/errori"
DORME=1 GX_CARGO_SLOTS=1 XDG_RUNTIME_DIR=$T "$qui/gx-cargo" build & a=$!
DORME=1 GX_CARGO_SLOTS=1 "$qui/gx-cargo" build & b=$!
wait "$a"; wait "$b"
check "un solo slot: uno alla volta" '[ "$(wc -l <"$T/avvii")" = 2 ] && [ ! -e "$T/errori" ]'

# quanti slot conta: si occupano i primi N e si guarda se passa
passa() { # N, poi assegnazioni d'ambiente
  local n=$1 i rc=0; shift
  ( for i in $(seq 1 "$n"); do exec {fd}>"$GX_CARGO_DIR/slot-$i"; flock -n "$fd"; done
    env GX_CARGO_ATTESA=0 "$@" "$qui/gx-cargo" build 2>/dev/null ) || rc=$?
  [ "$rc" = 0 ]
}
core=$(for c in /sys/devices/system/cpu/cpu[0-9]*/topology; do
  echo "$(cat "$c/physical_package_id") $(cat "$c/core_id")"; done 2>/dev/null | sort -u | wc -l)
[ "$core" -gt 0 ] || core=$(nproc --all)
attesi=$((core / 2)); [ "$attesi" -ge 2 ] || attesi=2
check "predefinito: max(2, core/2) slot" 'passa $((attesi - 1)) && ! passa "$attesi"'
check "GX_CARGO_SLOTS" 'passa 2 GX_CARGO_SLOTS=3 && ! passa 3 GX_CARGO_SLOTS=3'
check "TACHYS_SLOT prima di GX_CARGO_SLOTS" 'passa 3 GX_CARGO_SLOTS=3 TACHYS_SLOT=4'
check "GX_CARGO_SLOTS=0 spegne" 'passa "$attesi" GX_CARGO_SLOTS=0'

# Transizione: la cartella di chi ha la regola vecchia, finché esiste.
vecchia=$GX_CARGO_DIR-vecchia; mkdir "$vecchia"
exec 5>"$vecchia/slot-1"; flock -n 5
check "slot tenuto da un vecchio: occupato" '! passa 0 GX_CARGO_SLOTS=1'
exec 5>&-
check "liberato dal vecchio: passa" 'passa 0 GX_CARGO_SLOTS=1'
DORME=2 GX_CARGO_SLOTS=1 "$qui/gx-cargo" build & a=$!
for _ in $(seq 100); do [ -d "$T/dentro" ] && break; sleep 0.05; done
check "chi compila è visto anche dai vecchi" '! flock -n "$vecchia/slot-1" true'
wait "$a"
check "a fine build i vecchi passano" 'flock -n "$vecchia/slot-1" true'

# Morte con lo slot in mano
DORME=5 GX_CARGO_SLOTS=1 "$qui/gx-cargo" build & a=$!
for _ in $(seq 100); do [ -d "$T/dentro" ] && break; sleep 0.05; done
kill -9 "$a"; wait "$a" 2>/dev/null || true
check "SIGKILL libera lo slot" 'passa 0 GX_CARGO_SLOTS=1'
exit "$rossi"
