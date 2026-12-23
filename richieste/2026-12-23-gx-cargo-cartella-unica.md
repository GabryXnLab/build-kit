---
data: 2026-12-23
stato: aperta
---
# `gx-cargo`: una sola cartella dei lock per macchina

`locale/gx-cargo` mette i lock in `${XDG_RUNTIME_DIR:-/tmp}/gx-cargo`: chi parte senza quella variabile (servizi, runner, cron)
usa una seconda coda e non vede gli slot dell'altra. Il numero di slot, inoltre, non coincide con quello di `tachys`.

Serve: una cartella che non dipenda dall'ambiente di chi chiama (stessa regola in `tachys`, da cambiare insieme) e un solo valore
per gli slot. Prova: con e senza `XDG_RUNTIME_DIR`, due invocazioni contemporanee con un solo slot si mettono in fila.
