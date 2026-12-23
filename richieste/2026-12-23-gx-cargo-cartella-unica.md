---
data: 2026-12-23
stato: fatta
---
# `gx-cargo`: una sola cartella dei lock per macchina

`locale/gx-cargo` mette i lock in `${XDG_RUNTIME_DIR:-/tmp}/gx-cargo`: chi parte senza quella variabile (servizi, runner, cron)
usa una seconda coda e non vede gli slot dell'altra. Il numero di slot, inoltre, non coincide con quello di `tachys`.

Serve: una cartella che non dipenda dall'ambiente di chi chiama (stessa regola in `tachys`, da cambiare insieme) e un solo valore
per gli slot. Prova: con e senza `XDG_RUNTIME_DIR`, due invocazioni contemporanee con un solo slot si mettono in fila.

Fatto il 2026-12-23: `/run/user/<uid>/gx-cargo`, altrimenti `/tmp/gx-cargo-<uid>`; slot `max(2, core fisici / 2)`. Prova:
`locale/tests/test-coda.sh`. Finché esiste, conta anche la vecchia `/tmp/gx-cargo`: si toglie quando nessuno la usa più.
