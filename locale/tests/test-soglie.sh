#!/usr/bin/env bash
# installa.sh non scrive soglie di disco a mano: le legge da igiene/soglie.env (IGIENE_SOGLIE), con un ripiego avvisato.
# shellcheck disable=SC2016,SC2015  # i $ fra apici singoli sono testo da cercare; A && B || fail è voluto
set -u
f=$(dirname "$0")/../installa.sh
fail() { echo "FALLITA: $*"; exit 1; }
! grep -nE -- '--(soglia|critica)-gb +[0-9]' "$f" || fail "soglia scritta a mano in installa.sh"
grep -q -- '--soglia-gb $soglia_gb --critica-gb $critica_gb' "$f" || fail "ExecStart senza le soglie lette"
# il blocco delle soglie, eseguito da solo, prende i valori dal file indicato e ripiega con un avviso se manca
blocco=$(sed -n '/^soglie=\${IGIENE_SOGLIE/,/^soglia_gb=/p' "$f")
[ -n "$blocco" ] || fail "blocco delle soglie non trovato"
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
printf 'IGIENE_L2_GB=31\nIGIENE_L4_GB=9\n' > "$t/soglie.env"
o=$(IGIENE_SOGLIE=$t/soglie.env bash -c "set -euo pipefail; $blocco"$'\necho $soglia_gb $critica_gb')
[ "$o" = "31 9" ] || fail "soglie lette: $o"
o=$(IGIENE_SOGLIE=$t/manca bash -c "set -euo pipefail; $blocco"$'\necho $soglia_gb $critica_gb' 2>"$t/err")
[ "$o" = "15 12" ] && grep -q avviso "$t/err" || fail "ripiego: $o"
echo "test-soglie: OK"
