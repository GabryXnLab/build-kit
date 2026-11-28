---
progetto: atlas (repo Rust nuovo, privato)
urgenza: prossima
stato: aperta
---
# Workflow del repo nuovo `atlas` alla pari con gli altri progetti Rust

- Urgenza: prossima, serve a F1 del piano (prima `atlas-model`/`atlas-manifest`). Piano: `~/repos/atlas/docs/piano/PIANO.md` §9 F1.
  Il repo è privato: questo file non ne riporta il contenuto.
- Serve per: workspace Rust senza dipendenze da Iris (crate `atlas-*`, binario `atlas`) che Iris e Riftgate importano a rev
  fissata. Deve avere la CI come gli altri progetti Rust.
- Cosa chiede a build-kit: il workflow del repo, scritto seguendo la sezione «Come si scrive una build» di `CLAUDE.md`
  (thin wrapper, `build-kit/setup@main`, sccache con la cache S3, lld, semaforo `gx-cargo`, notifica d'esito), con: `cargo
  fmt --check`, `clippy -D warnings`, `cargo test --workspace`; runner scelto da `pick-runner`; nessuna build Android (il
  crate resta libreria + CLI). Se serve, la voce nella tabella `TARGETS` di `bin/ci-batch`.
- Criterio di fine: workflow verde su un commit del repo nuovo, cache remota usata (riga `cache_summary` nel log), runner
  nella allowlist corretta; `actionlint` pulito. Poi lo stack Rust condiviso lo include come gli altri.
- Dipendenze: il repo `atlas` deve esistere (creazione = pubblicazione verso l'esterno, la conferma è del proprietario).
