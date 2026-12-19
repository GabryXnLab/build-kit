# Strategia per il ciclo modifica → test verde in Rust (2026-12-19)

Obiettivo del proprietario: una piccola modifica in un progetto Rust deve arrivare a «test verdi» in secondi, senza
sprecare disco, CPU e RAM, anche con più autopiloti e subagenti insieme. Requisiti fissi: linguaggio sicuro,
efficiente, scalabile. Questo documento sostituisce l'approccio a toppe di novembre (`metodo-rust.md` della ricetta)
con una diagnosi misurata e un sistema nostro. Le voci «misura» sono state eseguite qui; le altre hanno la fonte.

## 1. Diagnosi misurata

**Hardware (letto dal vivo).** `nexus-core` ha oggi **4 core** aarch64 (Neoverse-N1) e 23 GB: dal 2026-12-02 è
tornato a 4 OCPU gratuite (`infra-wiki/Oracle Cloud/COSTI.md`). Le misure di novembre su cui si basano il metodo e
il semaforo erano su **16 core**: la capacità di compilazione è scesa di 4 volte senza che le regole cambiassero.
Carico durante le misure: 5-12 (due build release musl di Iris in corso). Il PC `ohos` (Ryzen 5 2400G, 8 thread,
14 GB, x86-64) era a carico 1: capacità gratuita inutilizzata, ma spento 01:00-08:00.

**Tempi, keryx** (28 k righe, 16 crate, 49 binari di test, clone pulito, `gx-cargo` + sccache + lld):

| Passo | Secondi |
|---|---|
| build fredda dei test (`test --workspace --no-run`, dipendenze da sccache) | 76 |
| modifica in una foglia (`keryx-cli`) → `test --workspace --no-run` | **1,5** |
| modifica in `keryx-core` (8 dipendenti) → `check -p keryx-core` | 9,4 |
| idem → `test -p keryx-core --lib --no-run` | 12,3 |
| idem → `check --workspace --all-targets` | 39 |
| idem → `test --workspace --no-run` | 31 |
| idem → `test --workspace` (compila + **esegue**) | 76 → **~44 s sono esecuzione** |

Tre cause, in ordine di peso:
1. **Esecuzione seriale dei test**: `cargo test` esegue i 49 binari uno dopo l'altro; nel caso misurato è il 58% del
   tempo. Nessuna regola attuale lo tocca (il semaforo agisce solo sulla compilazione).
2. **Ricompilazione a cascata**: una modifica in un crate «base» ricompila e rilinka tutti i dipendenti, anche se
   l'interfaccia non cambia. rustc non sa evitarlo (vedi §2, RDR).
3. **Contesa**: 4 slot × 2 job su 4 core; da novembre 13 h di attesa registrate in `~/.cache/gx-cargo/coda.tsv`
   (test 6,4 h, check 3,4 h).

La foglia a 1,5 s mostra che il problema non è Rust in sé: è *quanto* si ricompila ed esegue a ogni giro.

**Disco (misura).** Disco al 87% (26 GB liberi). `kosmos/target` 6,2 GB: **3,3 GB sono eseguibili di `examples/`**
(35 binari fino a 199 MB), 14 copie di `libkosmos` e 66 crate in più varianti (feature diverse fra comandi). Inoltre
`hestia/target` 2,9 GB (2,6 GB di musl x86), `keryx` 1,6 GB, `~/.cargo` 6 GB, `~/.rustup` 3,9 GB, sccache 3,9 GB.
`pulisci-target.py` cancella per età e per profilo intero: non vede le copie vecchie dello stesso crate né gli esempi.

## 2. Cosa dice la ricerca (fonti in §7)

**Toolchain: nessuna bacchetta magica in arrivo.** «Relink, don't rebuild» (la cura vera della causa 2) è un
obiettivo 2026 dichiarato «will not complete», 70 k$ non finanziati; MIR-only rlib e cache fra workspace sono
prototipi. Cranelift: +5-12% su Zed, solo nightly, unwind incerto (rompe `should_panic`). Frontend parallelo:
default solo su nightly, poco utile su 4 core. Layout v2 del build-dir e `-Zembed-metadata=no` (fino a -33% di
target): nightly. lld su aarch64 già in uso; mold/wild danno poco se il link non domina (Zed: mold +0,7%).

**Grandi progetti: il guadagno viene da cosa si ricompila ed esegue, non dal compilatore.**
- Materialize: ogni area in `*-types` / `*-client` / implementazione → check 45→23 s, iterazione 2m12→53 s; la
  struttura la tiene un lint in CI (`cargo-deplint`), perché regredisce da sola.
- matklad/rust-analyzer: grafo largo con crate «vocabolario» in basso, niente proc-macro nei crate base, generici
  sottili che delegano a un nucleo non generico, `dyn` ai confini; un binario di test per crate (~3× compilazione,
  ~5× disco).
- ruff/uv/Zed: profilo di iterazione dedicato (`opt-level=1`, `lto=off` esplicito, debug `line-tables-only`),
  `default-features=false` ovunque, `build-override` allineato (Zed: altrimenti ~400 crate compilati due volte).
- nextest in CI su Zed: -35% (esecuzione parallela, processo per test).
- Confronto indipendente (rust-build-bench, 4 vCPU): Bazel su ruff 793→265 s per commit e **1 s contro 239 s a
  modifica nulla**, perché **riusa i risultati dei test già calcolati**; la selezione «solo crate toccate» (moon)
  paga quando il commit tocca pochi crate. Ma migrare 15 workspace a Bazel non conviene (su rust-analyzer: nessun
  guadagno).

**Rattle (Anthropic, 17/12/2026).** Linguaggio Rust-like con tipi dipendenti; ogni funzione ha contratti in AnTT e il
compilatore prova che l'eseguibile x86 li rispetta. **Non adottabile oggi**: solo x86-64 Linux (i nostri host di
build sono aarch64), build con Bazel e bootstrap proprio, nessun uso di crate.io né percorso di adozione
incrementale nei grafi Rust (dichiarato «open question»), «not maintained, not accepting contributions», buchi
noti. **Non accorcia il ciclo**: una build normale riverifica l'intero crate; «10× più veloce di Rust» e «<100 ms»
sono obiettivi dichiarati, non misure. Idee che portiamo: (a) due corsie, `--unproved --incremental` per iterare e
la prova completa per chiudere; (b) contratti come obblighi che l'agente riempie: in Rust oggi con **Kani**
(model checker, nessuna prova da scrivere) sugli algoritmi puri, Verus/Creusot per poche funzioni critiche, fuori
dal ciclo veloce.

**Altri linguaggi.** Nessuno unisce sicurezza di memoria, niente GC e maturità: Zig/Odin non sono memory-safe, Go
ha GC, Roc/Vale/Hylo/Mojo sono giovani. Scripting incorporato (Rhai, Rune, Luau) e componenti Wasm danno cicli di
secondi solo alla logica spostata fuori, al prezzo di un secondo linguaggio o di un confine WIT. Chi ha creato un
linguaggio per questo (Carbon, Jai) dopo anni non ha consegnato.

## 3. Perché non un linguaggio o un compilatore nostro

La causa 2 è dentro rustc (dipendenze per fingerprint dei crate); un compilatore alternativo dovrebbe rifare
frontend, borrow checker, trait solver e standard library — Rattle stesso, con le risorse di Anthropic, non ha
ancora raggiunto i suoi obiettivi di velocità, e il progetto Rust non trova 70 k$ per RDR. Un linguaggio nostro
perderebbe crates.io, rust-analyzer, Kosmos/GPUI e tutto il codice esistente. **Le cause 1 e 3, e metà della 2, sono
fuori dal compilatore**: lì un sistema nostro vince, e subito. La strada «compilatore» resta aperta come contributo a
monte (finanziare o scrivere RDR) se dopo il sistema la cascata resta il collo di bottiglia misurato.

## 4. La soluzione: `tachys`, orchestratore del ciclo Rust della macchina

Un binario Rust (nuovo repo, crate piccoli, l'interfaccia per gli agenti è un solo comando `tachys prova`), che
sostituisce `cargo test` / `verify.sh` nel ciclo degli agenti. Livelli: il **core** gira ovunque, gli altri si
accendono per progetto.

**Core (stable, nessun nightly):**
1. **Selezione esatta per grafo.** `git diff` → crate modificati (`cargo metadata`) → chiusura dei dipendenti →
   solo i loro test. Esatta a livello di crate (nessuna euristica di copertura): un test fuori dalla chiusura non
   può cambiare esito per un cambio di sorgente. File non Rust (fixture, `build.rs`, `Cargo.toml`, `Cargo.lock`) →
   regole dichiarate per crate o ricaduta su tutto.
2. **Esecuzione parallela** con nextest (processo per test, tetto di thread dalla macchina), elimina la causa 1.
3. **Cache dei risultati** (l'idea che fa vincere Bazel): chiave = hash dei byte del binario di test + nome del test
   + input dichiarati (fixture, env). Binario identico e input identici → esito già noto, non si riesegue. Serve fra
   verify ripetuti, fra worktree e fra agenti. Solo per test dichiarati ermetici; la suite intera all'integratore
   resta com'è.
4. **Coda unica della macchina** che sostituisce `gx-cargo`: priorità al ciclo interno (check e test stretti) sulle
   build release/musl/cross, slot calcolati sui core reali (oggi 4), deduplica di richieste identiche.
5. **Uscita per agenti**: poche righe (verdi/rossi, primo errore), dettaglio su file; tempo per fase registrato
   (compila, linka, esegue) per misurare ogni scelta.
6. **Raccoglitore di target**: tiene per ogni crate e profilo solo l'ultimo artefatto, toglie gli eseguibili di
   esempi e test vecchi, tetto per repo; estende `pulisci-target.py`.

**Livelli facoltativi:**
- **L1 forma del grafo**: lint in `verify` (stile `cargo-deplint`): un binario di test per crate, esempi dietro
  `autoexamples = false` o un crate a parte, niente proc-macro nei crate base, `default-features = false`, profilo
  di iterazione unico (`build-override` allineato). Rapporto «crate più costosi per cascata» da `--timings`.
- **L2 build remota su `ohos`**: i test x86 compilati ed eseguiti sul PC quando è acceso e scarico (8 thread
  gratuiti), aarch64 resta la verità finale su `nexus-core`.
- **L3 corsia nightly** solo per `check` e test interni (frontend parallelo, `-Zembed-metadata=no`, Cranelift dove
  la misura supera +20%), stable per verify e CI.
- **L4 corsia di prova** (idea di Rattle): Kani sugli algoritmi puri, fuori dal ciclo veloce.

**Lavoro sui progetti (in parallelo al tool):** dividere i crate «base» più costosi in types / interfaccia /
implementazione, nell'ordine indicato dal rapporto di cascata, misurando prima e dopo.

## Baseline F0 (2026-12-19, nexus-core 4 core, cloni puliti)

Tempi in secondi. «base»: il crate con più dipendenti nel workspace (fra parentesi quanti sono). «esecuzione»: secondo
`test` senza modifiche, con `--no-fail-fast`. Il carico è il loadavg all'inizio e alla fine della fase.

| progetto | crate | binari test | fredda | target GB | base (dip.) | test no-run dopo modifica al base | test run | di cui esecuzione | foglia no-run | carico |
|---|---|---|---|---|---|---|---|---|---|---|
| keryx | — | 49 | 76 | 0,9 | keryx-core | 31 | 76 | ~44 | 1,5 | 5-12 |
| hestia | 21 | ~87 | 2359 | 17-20 | hestia-model (14) | 432 | 411 (fermo al primo rosso) | 118 | 9,9 | 18-30 |
| kleis | 9 | 60 | 1322 | 4,7 | kleis-model (7) | 158 | 1203 | 331 | 9,6 | 11-39 |
| iris | 49 | 117 | 1310 | 9,0 | iris-model (37) | 363 | 2029 | ~1665 (quasi tutto `iris_agent`) | 5,6 | 3-13 |
| kosmos | 1 | 3 | 405 | 4,9 | kosmos (0) | 45 | 59 | 19 | 37,6 | 3-4 |
| Riftgate (`native/riftgate-runtime`) | 1 + core | 2 | 387 | 4,0 | riftgate-core (3) | 42 | 373 | 89 | 19,4 | 3 |

- Hestia, kleis e l'inizio di iris sono misurati a carico 18-39 su 4 core: limite superiore, non tempo tipico.
- Domina la compilazione dopo una modifica al base (hestia, e in parte keryx); domina l'esecuzione in kleis, iris e
  Riftgate. Quindi selezione e cache dei risultati (core 1 e 3 di tachys) servono a tutti; la divisione dei crate
  base (F4) serve prima a hestia e iris (14 e 37 dipendenti).
- Difetti visti e non corretti: `iris_agent` si è appeso oltre 65 min in un secondo run (socket in CLOSE-WAIT, CPU ~4%);
  hestia ha 165 test rossi nel clone (`hestia-auth` `admin_api`, `webhooks_*`; causa non indagata, forse un database
  assente); kosmos ha 1 rosso (`--test guardie`); Riftgate runtime ha 2 binari rossi.
- Riftgate non ha un workspace unico in `native/`: è misurato solo il runtime, i test del core non sono compilati.

## 5. Piano

| Fase | Contenuto | Esecutore | Criterio di fine |
|---|---|---|---|
| F0 | Protocollo di misura unico (§1) su keryx, hestia, kosmos, iris, kleis, Riftgate: foglia, base, esecuzione, disco | sonnet | tabella baseline in questo file |
| F1 | Subito, senza tool: nextest in `verify.sh` dei progetti, `autoexamples=false` dove gli esempi pesano, slot di `gx-cargo` ricalcolati su 4 core con priorità al ciclo interno | sonnet, un commit per progetto | keryx `test --workspace` ≤ 45 s nel caso base (oggi 76); stessi test verdi |
| F2 | `tachys` core 1-2-5 (selezione + nextest + uscita) | progetto: opus; implementazione: sonnet | caso base keryx ≤ 20 s con test equivalenti; nessun test saltato rispetto alla chiusura del grafo (test di proprietà sul selettore) |
| F3 | Core 3-4-6 (cache dei risultati, coda, raccoglitore) | opus + sonnet | verify ripetuto senza modifiche ≤ 3 s; disco target totale -50% |
| F4 | L1 lint e divisioni dei crate base nei progetti, per costo di cascata | sonnet a sciame, un crate per voce | check workspace dopo modifica in un crate base dimezzato |
| F5 | L2-L4, ognuno solo se la misura di F3 lo giustifica | opus decide | — |

## 6. Cosa resta non provato

- La baseline F0 di hestia, kleis e iris è presa a carico alto: va ripetuta a carico basso prima di confrontarla
  con i criteri di F1-F3. Il tempo di un `check` ripetuto non è misurato.
- Il guadagno della cache dei risultati dipende da quanto i test sono ermetici: da misurare per progetto.
- Tornare a 16 OCPU darebbe ~4× la capacità a ~127 €/mese: è una spesa che spetta al proprietario, non fa parte
  del piano.

## 7. Fonti

Rattle: github.com/anthropics/rattle (README, `rattle/docs/GUIDE.md`, `RELATED_WORK.md`). Toolchain:
goals.rust-lang.org/2026/roadmap-fast-builds.html, goals.rust-lang.org/blog-post-2026-09.html,
goals.rust-lang.org/2026/improve-cg_clif-performance.html, goals.rust-lang.org/2026/parallel-front-end.html,
blog.rust-lang.org/inside-rust/2026/08/18/reducing-target-dir-size-on-nightly/,
blog.rust-lang.org/2026/03/13/call-for-testing-build-dir-layout-v2, nexte.st/CHANGELOG. Progetti:
materialize.com/blog/compile-times-and-code-graphs/, matklad.github.io/2021/09/04/fast-rust-builds.html,
matklad.github.io/2021/02/27/delete-cargo-integration-tests.html, Cargo.toml di zed, uv, ruff (main),
depot.dev/blog/guide-to-faster-rust-builds-in-ci, github.com/jesperanzasolo/rust-build-bench,
kobzol.github.io/rust/rustc/2025/05/20/disable-debuginfo-to-improve-rust-compile-times,
www.pingcap.com/blog/reasons-rust-compiles-slowly/. Verifica: Kani, Verus, Creusot (stato da una nota di ricerca
non verificata: ricontrollare prima di adottarli).
