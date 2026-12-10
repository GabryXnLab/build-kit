---
progetto: dokime (repo Rust nuovo, privato)
urgenza: quando-possibile
stato: aperta
---
# Contratti di build in forma neutra, fuori dallo YAML di Actions (a partire dal Rust)

Il progetto che chiede è privato: questo file non ne riporta il contenuto. Piano e dettagli in
`~/repos/dokime/handoff/nucleo/README.md` (vincolo 3) e `ARCHITETTURA.md` lì accanto. **Niente da fare in build-kit
prima che quel piano chiuda la sua F2**: questa richiesta dice cosa servirà, così la forma neutra nasce qui, dove
stanno i contratti, e non come copia altrove.

- Serve per: poter eseguire gli stessi contratti di build anche con un esecutore diverso da GitHub Actions, senza
  riscriverli. build-kit resta **il proprietario dei contratti**; chi li esegue non li copia.
- Oggi: i contratti sono i workflow riusabili (YAML di Actions), con la logica nei `run:` e l'orchestrazione in
  `needs`, `if`, `matrix` con `fromJSON`, `workflow_call` annidati. Le azioni composite (`setup`, `x86-64`,
  `nix-env`, `notify`, `summary`) dipendono da Actions solo per l'ABI dei file d'ambiente (`GITHUB_ENV`,
  `GITHUB_OUTPUT`, `GITHUB_STEP_SUMMARY`, `::add-mask::`): un esecutore che implementa quell'ABI le fa girare
  invariate. `summary` legge le durate dall'API dei job di GitHub: con un altro esecutore le riceve da lui.
- Cosa esce e quando: niente esce da build-kit. Entra, dopo la F2 del richiedente, una descrizione per contratto fuori
  dallo YAML, **cominciando dal Rust** (`check`/`test`/`clippy`, la stessa CI chiesta da
  `richieste/2026-11-28-atlas-workflow-rust.md`), poi Gradle/Android, Flutter, Expo, desktop, Nix.
- Contratto atteso (da concordare; la proposta di formato sta nel piano del richiedente):
  1. un file per contratto (TOML), accanto alle azioni, con **input** tipizzati (nome, tipo, default; gli stessi di
     oggi), **passi** come script del repo (le azioni composite restano la fonte), **output**, **cache** (percorso,
     chiave, tetto), **artefatti** (percorsi, conservazione), **segreti per nome** e per passo, `needs` e `run_if`
     (`success|failure|always`) al posto di `if: always()`, matrice prodotta da uno script e non da `fromJSON`;
  2. gli script non chiamano l'API di GitHub per funzionare (le notifiche restano best-effort come oggi);
  3. dal file si **genera** il workflow riusabile di Actions: lo YAML diventa un prodotto, non la fonte (dove vive il
     generatore si decide insieme);
  4. chi esegue legge i contratti a `rev` o tag fissato, mai `@main`; gli input nuovi hanno sempre un default (regola
     già di build-kit).
- Cosa NON fare adesso: niente modifiche ai workflow riusabili né alle azioni; nessun file nuovo prima della F2 del
  richiedente; niente cache remota (spenta dal 2026-12-02, resta spenta).
- Riferimenti: qui `CLAUDE.md` §«Come si scrive una build», `setup/action.yml`,
  `richieste/2026-11-28-atlas-workflow-rust.md`; nel repo del richiedente `docs/ricerca/00-stato-attuale.md` §2, §4, §9.
