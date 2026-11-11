# CLAUDE.md — build-kit

## Cos'è

I **componenti comuni delle build** di tutti i progetti dell'organizzazione: ciò che
`flutter-ci`, `expo-ci`, `desktop-ci` e `android-ci` facevano ognuno a modo suo (quanti worker, quali
cache, cosa vuol dire «pulire») sta qui una volta sola, come azioni composite, più lo
script che lancia più build insieme. È il posto da cui parte chi scrive o rivede un
workflow di build: la sezione «Come si scrive una build» è il modello da seguire.

Contiene anche il **sistema di pubblicazione** comune: un repo privato di sviluppo che
porta `main` in uno specchio pubblico come PR di un commit solo, con uno scanner anti-fuga,
e i template per build e release dello specchio (sezione «Pubblicare un progetto»).

`README.md` ha l'uso; questo file i vincoli e il perché.

## Stack

Azioni composite di GitHub Actions (bash con `set -euo pipefail`), uno script bash, un
reusable workflow e uno script `python3` di sola libreria standard. Nessuna dipendenza,
niente da compilare.

## Struttura

```text
setup/action.yml     worker (max_workers), cache condivise della macchina, clear_cache di sola esecuzione,
                     cache remota facoltativa (remote_cache); gx-remote-cache.gradle è il suo init script
docs/cache-contract.md  prefissi, metadati e pulizia del bucket della cache remota
nix-env/action.yml   carica nel job il devShell di un flake del progetto (profilo ohos): GITHUB_ENV/GITHUB_PATH, in cache per hash
pick-runner/         sceglie il runner (nexus-core, ohos, Ubicloud): action.yml, pick_runner.py, tests/ con fixture dell'API
x86-64/action.yml    lanciatore per binari x86-64 sul runner ARM64: Box64 (default) o QEMU 10
summary/             riassunto di cache e tempi a fine job (step summary + output `line`): action.yml, summary.sh
notify/              esito su Telegram (action.yml + notify.sh): copia pubblica di ci-bot/notify
bin/ci-batch         lancia le build di più progetti in un colpo (gh workflow run)
locale/              build Rust a mano e degli agenti sulla macchina self-hosted: installa.sh (idempotente) mette
                     gx-sccache come rustc-wrapper in ~/.cargo/config.toml (sccache porta 4227, disco 2G + S3
                     v1/rust/sccache/<arch>/ come la CI, incrementale spento, CARGO_TARGET_DIR tolta dalla chiave),
                     gx-cc-lld come linker dell'host (lld del toolchain, inerte nei job CI);
                     sorveglia-sccache.py nello stesso timer riavvia il server 4227 se si blocca (token del jobserver persi)
                     e il timer di utente gx-pulisci-target (pulisci-target.py: incrementali, test, target ferme,
                     profili sotto 25/10 GB liberi; mai con lock di cargo o di progetto occupati)
public-sync/         specchio pubblico: sync.py (piano, commit, scanner), patterns generici,
                     test_sync.py, action.yml che dà al job la cartella dello script
.github/workflows/public-sync.yml   il reusable del sync: fetch, push, PR, issue, notifica
flake.nix, nix/      toolchain di build comuni (Nix): devShell di progetto da rust-toolchain.toml + moduli gpui/android/go
templates/publish/   da copiare in un progetto: wrapper del sync, exclude/patterns/allow
                     d'esempio, build e release dello specchio per flutter/, desktop/, expo/
```

## Comandi

```bash
python3 -c "import yaml,glob; [yaml.safe_load(open(f)) for f in glob.glob('*/action.yml')]"
python3 -B -m unittest discover -s pick-runner/tests   # pick-runner con risposte finte dell'API
bash -n bin/ci-batch && bin/ci-batch --list
bash -n notify/notify.sh && shellcheck notify/notify.sh
python3 -m py_compile public-sync/sync.py && python3 -B -m unittest public-sync/test_sync.py
actionlint .github/workflows/*.yml   # i template: copiati in un repo finto, placeholder sostituiti
```

## Runner, cache remota, toolchain Nix

- Scelta del runner (`pick-runner`, allowlist Ubicloud, sentinella di ohos): [`docs/pick-runner.md`](docs/pick-runner.md).
- Cache remota di `setup`, archivi `s3-cache`, chiavi di sccache fra runner: [`docs/cache-remota.md`](docs/cache-remota.md);
  contratto del bucket: [`docs/cache-contract.md`](docs/cache-contract.md).
- Flake `lib.mkDevShell`, moduli `nix/`, azione `nix-env`, adozione in un progetto: [`docs/nix.md`](docs/nix.md).

## Architettura delle build

```text
progetto (thin wrapper: solo scelte)          es. kagami/.github/workflows/build-android.yml
  └─ uses: GabryXnLab/<stack>-ci/…@main        logica dello stack: flutter-ci | expo-ci | desktop-ci | android-ci
       ├─ uses: GabryXnLab/build-kit/setup@main   worker, cache condivise, clear_cache
       ├─ uses: GabryXnLab/build-kit/x86-64@main  solo se serve un binario x86-64
       └─ uses: GabryXnLab/build-kit/notify@main  inizio ed esito su Telegram (tutti e quattro)
```

Runner: `[self-hosted, nexus-core]` — **due istanze** sulla stessa macchina
(`~/ci/actions-runner` e `~/ci/actions-runner-2`, stesso utente), quindi due build in
parallelo e cache della macchina in comune. `runner: github` resta l'eccezione.

## Note architetturali importanti

- **`@main` è live per tutti**: i quattro reusable usano `build-kit/…@main`. Input nuovi con
  default, mai rinominati né tolti senza aggiornare i chiamanti.
- **Il repo è pubblico, e deve restarlo.** `flutter-ci` è chiamato anche da repo
  pubblici, e un repo pubblico non può usare azioni di repo privati: GitHub le risolve
  tutte all'avvio del job, anche quelle di uno step con un `if` falso. Per questo
  `notify` è una copia di `ci-bot/notify` (che resta privato insieme al bot) e nessuna
  azione contiene token, chat o chiavi: arrivano dal chiamante, e senza la notifica si
  salta in silenzio. I quattro reusable usano tutti `build-kit/notify`; `ci-bot/notify` resta
  per i workflow privati che lo chiamano direttamente, e una modifica funzionale di qui si
  porta là (differenze volute: testi, commenti e l'URL con il token passato a curl da
  stdin, perché negli argomenti si legge con `ps`). Lo stesso vale per ogni `uses:` dei
  reusable: solo azioni pubbliche, di qui o di terzi.
  Le azioni devono funzionare anche sui runner di GitHub (Linux e macOS): lì `setup`
  scrive solo variabili d'ambiente, `x86-64` non serve (host x86-64).
- **Su `runner: github` la cache è quella di GitHub, nel reusable.** Un runner GitHub è
  nuovo a ogni job e le cartelle della macchina non ci sono: ciò che sul self-hosted sta in
  `~/.gradle`, pub-cache, store di pnpm, sccache lo riprende la cache di GitHub, che è per
  repo (vale fra i run dello stesso progetto, non fra progetti). Sta nel reusable e non in
  `setup` perché percorsi e chiavi sono dello stack: flutter-ci `flutter-action` con
  `cache: true` (SDK e pub cache) e `gradle/actions/setup-gradle`; expo-ci lo store di pnpm
  nei job EAS; desktop-ci `Swatinem/rust-cache` e lo store di pnpm o la cache di npm; android-ci
  `gradle/actions/setup-gradle`, `Swatinem/rust-cache` e `actions/cache` per cargo-ndk. Gli
  step hanno `if` sul runner GitHub: sul self-hosted non girano, perché caricherebbero
  gigabyte della macchina nella cache di GitHub. Con `clear_cache` la cache dei risultati
  (cargo) non si riprende; le dipendenze scaricate sì, come sul self-hosted.
- **Sul self-hosted si va veloci facendo meno lavoro.** Misure su Kagami (APK release,
  26/09): 545 s, di cui 321 di `gen_snapshot` sotto QEMU, 51 di compilazione Dart, il resto
  Gradle quasi tutto dalla build cache. Da qui le regole sotto, in ordine di peso.
- **Un binario x86-64 si esegue con Box64 (release fissata v0.4.4), QEMU 10 di riserva.** Box64 è 7 volte più
  veloce e dà output identico, ma ha corse fra thread visibili solo con la CPU contesa: misure e regole
  (thread ridotti, prove sotto carico, doppia esecuzione di `gen_snapshot`) in [`docs/x86-64.md`](docs/x86-64.md).
- **Le cache condivise non si cancellano da una build.** `~/.gradle` (dipendenze,
  trasformazioni e build cache di tutti i progetti Gradle), `~/.pub-cache`, lo store di
  pnpm, `~/.cache/ccache` e `~/.cache/sccache` servono a tutti: `clear_cache` le rende
  **non fidate per quel run** (build cache di Gradle spenta, ccache/sccache in
  `RECACHE`: ricompilano e riscrivono) e cancella solo le cartelle del progetto. Un tempo
  expo-ci cancellava `~/.gradle/caches` e ccache: una build «pulita» di un progetto
  costava la build successiva a tutti gli altri.
- **Progetti simili condividono la cache perché usano le stesse versioni.** La build
  cache di Gradle e `modules-2` si riusano fra progetti diversi solo a parità di Gradle,
  AGP e Kotlin (oggi Kagami e Riftgate: Gradle 9.3.1). ccache usa `CCACHE_BASEDIR=$HOME`,
  quindi un oggetto compilato nel checkout di un runner vale per l'altro runner e per un
  altro progetto con la stessa dipendenza. sccache fa lo stesso per le dipendenze Rust
  (tutte da `~/.cargo/registry`). Allineare le versioni fra progetti è quindi anche una
  scelta di velocità.
- **Gli intermedi del progetto restano fra i run.** Checkout con `clean: false` sul
  self-hosted (un runner GitHub è nuovo a ogni job); ciò che la pulizia di un altro
  workflow potrebbe togliere va fuori dal checkout: la cartella target di cargo sta in
  `~/ci/cache/cargo-target/<repo>`, perché mobile e desktop dello stesso repo condividono
  la cartella di lavoro e il checkout dell'uno cancellava gli intermedi dell'altro.
- **I worker li decide `max_workers`, per run.** `auto` prende le CPU libere al momento
  (4 meno il carico, mai sotto 2): da sola una build usa tutta la macchina, con un'altra
  build o un agente al lavoro si stringe. Passa per `GRADLE_OPTS` con `-D`, che prevale su
  `~/.gradle/gradle.properties` della macchina (lì restano 2 worker e 4 GB di heap per
  chi lancia Gradle a mano), e per `CARGO_BUILD_JOBS` e `CMAKE_BUILD_PARALLEL_LEVEL`.
- **Il daemon di Gradle resta spento.** Il runner uccide i processi rimasti a fine job,
  e un daemon vivo occuperebbe gigabyte a riposo su una macchina condivisa; l'avvio della
  JVM costa pochi secondi contro minuti di AOT.
- **Due runner, non di più.** 4 CPU e 23 GB: due build Gradle insieme stanno in memoria
  (4 GB di heap ciascuna più Kotlin), tre no. Nessuno dei due ha le etichette
  `ubuntu-latest`/`ubuntu-24.04` (tolte il 2026-10-21 dal primo, che prendeva anche job
  destinati a GitHub): quei job consumano minuti GitHub.

## Riassunto di cache (`summary`)

Formato stabile della riga `cache_summary` e significato dei token: [`docs/cache-remota.md`](docs/cache-remota.md#riassunto-di-cache-summary).

## Come si scrive una build (modello per progetti nuovi)

1. **Il progetto ha un thin wrapper** in `.github/workflows/`: solo `workflow_dispatch`,
   input `choice`/`boolean`, `run-name` con le scelte, `uses: GabryXnLab/<stack>-ci/…@main`,
   secret passati per nome (mai `secrets: inherit`). Se lo stack non ha un reusable, si
   crea `<stack>-ci` con lo stesso schema, non si mette la logica nel progetto.
2. **Input comuni, uguali ovunque** (nome, valori, significato):
   - `runner`: `self-hosted` (default) | `github`;
   - `max_workers`: `auto` (default) | `2` | `4`;
   - `clear_cache`: boolean, semantica di `setup` (cartelle del progetto sì, cache
     condivise mai).
   Nel wrapper la descrizione di `max_workers` è sempre: «⚙️ Worker di Gradle/cargo.
   auto = le CPU libere di nexus-core in quel momento (mai sotto 2), su GitHub tutte.
   4 = tutta la macchina, 2 = lascia spazio a un'altra build.»
   Unica eccezione voluta: lo stack Expo (`expo-ci`) non ha `runner` ma `build_target`
   (`local` = self-hosted | `eas` = cloud di Expo), perché l'alternativa a nexus-core lì è
   EAS e non un runner GitHub. Per questo `ci-batch -f runner=…` non vale per `ascend`.
3. **Nel reusable**, in quest'ordine: notifica di inizio (`build-kit/notify`), checkout con
   `clean: ${{ inputs.runner == 'github' }}` (o solo con `clear_cache`),
   `build-kit/setup`, eventuale `build-kit/x86-64`, pulizia delle sole cartelle del
   progetto se `clear_cache`, build, artefatto, notifica d'esito con `if: always()`.
   L'upload dell'artefatto ha `continue-on-error`: la quota di storage è dell'org (piano
   free, ricalcolata ogni 6-12 h) e piena non deve far fallire una build riuscita, che
   arriva comunque su Telegram. Resta bloccante solo dove un job successivo lo scarica
   (release di `desktop-ci`). Con `runner: github`, la cache di GitHub per ciò che sul
   self-hosted è cache della macchina (vedi sopra). Anche update e verifiche hanno
   notifica di inizio ed esito, e sul self-hosted non puliscono il checkout (la cartella di
   lavoro è quella delle build del repo) salvo `clear_cache` o un motivo scritto:
   `flutter-update` pulisce perché committa con `git add -A`.
4. **Niente installazioni di sistema dal workflow** su nexus-core: SDK condivisi
   (`/opt/android-sdk`, `~/sdk/flutter`) si usano, non si modificano; gli strumenti propri
   della CI stanno in `~/ci/tools` e l'azione che li usa sa installarli da sola.
5. **Parità fra progetti dello stesso stack** (oggi: Ascend e Riftgate su `expo-ci`,
   Kagami su `flutter-ci`, Riftgate desktop su `desktop-ci`, Riftgate Android nativo su
   `android-ci`): stessi input, stesse
   descrizioni, `run-name` con le scelte, esito nel topic Build (`telegram_topic_id: '6'`)
   per build **e** update, secret per nome. Una miglioria nasce nel reusable o qui, non in
   un wrapper; se tocca un wrapper, si porta negli altri nello stesso giro o si scrive
   perché no. Il controllo rapido è `ci-batch --list` più un `diff` fra i wrapper.
6. **Si misura prima e dopo**: tempi per step (`gh run view <id> --json jobs`) e, dentro
   la build, il log verboso con i tempi (per Flutter `-v`, per Gradle `--profile`).

## Pubblicare un progetto: repo privato + specchio pubblico

Sync, scanner, scelte, secret, checklist per un progetto nuovo e stato per stack: [`docs/pubblicare.md`](docs/pubblicare.md).

## Convenzioni

Nomi di input in inglese, descrizioni e commenti in italiano; i commenti spiegano il
perché. Commit atomici, messaggi in italiano.
