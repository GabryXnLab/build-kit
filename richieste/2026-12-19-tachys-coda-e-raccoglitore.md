---
progetto: tachys (orchestratore del ciclo Rust degli agenti; repo privato)
urgenza: quando-possibile
stato: aperta
---
# `locale/`: `gx-cargo` → `tachys cargo`, timer di `pulisci-target.py` → `tachys gc`

Fasi F2-F3 di `docs/strategia-ciclo-rust.md` §5. tachys è un binario Rust (`tachys prova|cargo|gc|tempi|core`); qui
servono solo i due punti di aggancio della macchina, che stanno in `locale/installa.sh`.

## Cosa si chiede

1. **Coda**: `~/.local/bin/cargo` → script di una riga `exec tachys cargo "$@"` al posto di `gx-cargo`. Stesso
   contratto (compila sotto slot, esegue i test fuori, `GX_CARGO_SLOT=1` passa diretto), più: priorità alta al ciclo
   interno (check/test/build dev), bassa a `--release`/`--target`/`install` (non prende l'ultimo slot, cede a
   un'alta in attesa, `nice 10` + ioprio idle), slot = `max(2, core_reali/2)` (2 su nexus-core, `TACHYS_SLOT` lo
   forza), job dati dagli slot occupati. Stessi file di lock (`$XDG_RUNTIME_DIR/gx-cargo/slot-N`): durante la
   transizione `GX_CARGO_SLOTS` e `TACHYS_SLOT` vanno messi uguali, o i due conteggi non si vedono a vicenda.
   Attese in `~/.cache/tachys/coda.jsonl`.
2. **Raccoglitore**: il timer chiama anche `tachys gc` (default su `~/repos` e `~/ci/cache/cargo-target`): toglie
   le varianti vecchie dello stesso crate (stesso nome, hash diverso) in `deps/` ed `examples/` con fingerprint
   collegati, tiene la più recente, le fresche (12 h), le hardlinkate e quelle usate dall'ultima `tachys prova`;
   `--tetto-gb` per target. Dry-run del 2026-12-19: kosmos 6,3 GB → -2,1 GB. `pulisci-target.py` resta per la
   soglia di disco critica.
3. Facoltativo: in `gx-cc-lld`, se `TACHYS_LINK_LOG` è impostata, una riga `inizio fine` per link: tempo di link
   esatto (oggi tachys lo campiona da `/proc`). La variabile non entra nel fingerprint.

Installazione del binario: `cargo install --path ~/repos/tachys/crates/tachys` (o il rilascio in `~/.local/bin`).
Verifica: `tachys core` → `core_reali=4 slot=2`; `tachys gc --dry-run`.
