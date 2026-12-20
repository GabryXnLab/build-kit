---
progetto: agent-skills (programma coerenza-agentica, voce C-08)
urgenza: quando-possibile
stato: aperta
---
# `~/.cargo/config.toml` generato: `[profile.dev] debug = "line-tables-only"`

Misura su ohos (iris 35de9ff2, cargo 1.99.1, -j4): la `target/debug` pulita passa da 8925 MB a 5349 MB (−40 %), la rebuild
dopo una modifica da 9357 a 5763 MB. I tempi (887 s → 226 s pulita, 40 s → 7 s rebuild) sono gonfiati dal carico diverso
dei due casi: da rimisurare a parità. Dati e cautele: `agent-skills/handoff/coerenza-agentica/MISURE.md` §C-08.

## Cosa chiedo
In `locale/installa.sh` (heredoc del config.toml, righe 55-63 al 2026-12-19) aggiungere `[profile.dev] debug = "line-tables-only"`,
con la possibilità di toglierlo per un progetto che debugga con variabili locali (livello facoltativo). Non è stata provata
una potatura automatica del registry con cargo stable (`cargo config` e `-Z gc` richiedono il nightly): non chiedo `[cache]`.
