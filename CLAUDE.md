# CLAUDE.md — build-kit

## Cos'è

I **componenti comuni delle build** di tutti i progetti dell'organizzazione: ciò che
`flutter-ci`, `expo-ci`, `desktop-ci` e `android-ci` facevano ognuno a modo suo (quanti worker, quali
cache, cosa vuol dire «pulire») sta qui una volta sola, come azioni composite, più lo
script che lancia più build insieme. È il posto da cui parte chi scrive o rivede un
workflow di build: la sezione «Come si scrive una build» è il modello da seguire.
Contiene anche il **sistema di pubblicazione** comune (repo privato → specchio pubblico, sezione
«Pubblicare un progetto») e il kit delle build Rust a mano e degli agenti sulla macchina (`locale/`).

`README.md` (inglese, per chi arriva da fuori) e `README.it.md` (italiano, riferimento completo: input e output delle azioni) hanno l'uso; questo file i vincoli e il perché, i documenti
in `docs/` il dettaglio di ogni area. Il repo è **pubblico**: ciò che si scrive qui lo legge chiunque, quindi niente IP, domini, email, percorsi della home né nomi di persona (controllo nei Comandi; i nomi `nexus-core` e `ohos` restano solo come etichette dei runner, che le azioni devono conoscere).

## Stack

Azioni composite di GitHub Actions (bash con `set -euo pipefail`), script bash, reusable workflow,
script `python3` di sola libreria standard, un flake Nix. Nessuna dipendenza, niente da compilare.

## Comandi

```bash
python3 -c "import yaml,glob; [yaml.safe_load(open(f)) for f in glob.glob('*/action.yml')]"
python3 -B -m unittest discover -s pick-runner/tests   # pick-runner con risposte finte dell'API
bash s3-cache/tests/test.sh                            # s3-cache offline, con un s5cmd finto
bash -n bin/ci-batch && bin/ci-batch --list
bash -n notify/notify.sh && shellcheck notify/notify.sh
python3 -m py_compile public-sync/sync.py && python3 -B -m unittest public-sync/test_sync.py
actionlint .github/workflows/*.yml   # i template: copiati in un repo finto, placeholder sostituiti
scripts/guardia-pubblico.sh       # dati personali nei file tracciati: nessun risultato, esce 0 (repo pubblico)
locale/installa.sh --verifica        # stato di sccache, timer e disco delle build a mano, senza cambiare nulla
bash locale/tests/test-coda.sh       # semaforo di gx-cargo con un cargo finto: cartella unica, slot, transizione
bash locale/tests/test-soglie.sh     # installa.sh legge le soglie di disco da igiene/soglie.env, non le scrive
python3 -B -m unittest discover -s ambiente/tests         # contratto di ambiente.toml, esegui, segnali
ambiente/tests/servizi.sh            # Postgres, Garage e OpenBao veri in un contenitore podman (~25 s, scarica ~300 MB)
bash locale/tests/test-pulisci-target.sh  # pulizia delle target: disposizione di cargo fino a 1.99 e da 1.100
```

## Dove sta cosa

| Area | File | Vincoli e perché |
| :--- | :--- | :--- |
| Worker, cache condivise, `clear_cache` di sola esecuzione, cache remota facoltativa (`remote_cache`) | `setup/` (`gx-remote-cache.gradle` è l'init script della cache remota, `gx-task-stats.gradle` dei conteggi Gradle) | sotto, §Note architetturali |
| Cache remota di `setup`, archivi di dipendenze (`s3-cache/`), chiavi di sccache fra runner. **Spenta dal 2026-12-02: il bucket OCI `build-cache` e le sue credenziali sono rimossi per i costi**; senza credenziali il codice la salta. Non ricrearla né proporre un bucket a pagamento (infra-wiki `Oracle Cloud/COSTI.md`) | `setup/`, `s3-cache/` | [`docs/cache-remota.md`](docs/cache-remota.md); contratto storico: [`docs/cache-contract.md`](docs/cache-contract.md) |
| Riassunto di cache (`summary`): formato stabile della riga `cache_summary` | `summary/` | [`docs/cache-remota.md`](docs/cache-remota.md#riassunto-di-cache-summary) |
| Scelta del runner (nexus-core, ohos, Ubicloud), allowlist Ubicloud, sentinella di ohos | `pick-runner/` (`ubicloud-repos.txt`, `tests/` con fixture dell'API) | [`docs/pick-runner.md`](docs/pick-runner.md) |
| Binari x86-64 sul runner ARM64: Box64, QEMU 10 di riserva | `x86-64/` | [`docs/x86-64.md`](docs/x86-64.md) |
| Toolchain Nix comuni: `lib.mkDevShell`, moduli gpui/android/go, azione `nix-env` | `flake.nix`, `nix/`, `nix-env/` | [`docs/nix.md`](docs/nix.md) |
| Esito su Telegram | `notify/` (copia pubblica di `ci-bot/notify`) | sotto, «Il repo è pubblico» |
| Più build in un colpo (`gh workflow run`) | `bin/ci-batch` (tabella `TARGETS`) | `README.it.md` §Per chi lo mantiene |
| Build Rust e Gradle a mano e degli agenti sulla macchina: sccache su disco (lo strato S3 è spento: bucket rimosso), linker lld, semaforo di compilazione (`cargo` → `gx-cargo`, al più max(2, core/2) cargo che compilano insieme; cartella dei lock e numero di slot hanno la stessa regola di `tachys`, si cambiano insieme), pulizia delle target, sorveglianza di sccache | `locale/` | intestazioni di `installa.sh`, `gx-cargo`, `gx-sccache`, `pulisci-target.py`, `sorveglia-sccache.py` |
| Prove su qualunque macchina: `ambiente.toml` (programmi, repo fratelli, Postgres/Garage/OpenBao usa e getta, strumenti uv/Python/Node/Flutter) e il suo kit | `ambiente/ambiente.py` | sotto, §Prove su qualunque macchina; formato in `README.it.md` §ambiente |
| Pubblicare un progetto: repo privato + specchio pubblico (sync, scanner, secret, checklist) | `public-sync/`, `.github/workflows/public-sync.yml`, `templates/publish/` | [`docs/pubblicare.md`](docs/pubblicare.md) |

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

## Come si scrive una build (modello per progetti nuovi)

1. **Il progetto ha un thin wrapper** in `.github/workflows/`: solo `workflow_dispatch`,
   input `choice`/`boolean`, `run-name` con le scelte, `uses: GabryXnLab/<stack>-ci/…@main`,
   secret passati per nome (non `secrets: inherit`: fra owner diversi arrivano vuoti, senza errore). Se lo stack non ha un reusable, si
   crea `<stack>-ci` con lo stesso schema, non si mette la logica nel progetto.
2. **Input comuni, uguali ovunque** (nome, valori, significato):
   - `runner`: `self-hosted` (default) | `github`; i reusable accettano anche `auto` (job `pick`,
     [`docs/pick-runner.md`](docs/pick-runner.md)) e `setup` i profili `ohos` e `ubicloud`;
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
   della CI stanno in `~/ci/tools` e l'azione che li usa sa installarli da sola. Gli SDK sono
   condivisi con altri servizi della macchina: una modifica da una build li cambia per tutti.
5. **Parità fra progetti dello stesso stack** (oggi: Ascend e Riftgate su `expo-ci`,
   Kagami su `flutter-ci`, Riftgate desktop su `desktop-ci`, Riftgate Android nativo su
   `android-ci`): stessi input, stesse
   descrizioni, `run-name` con le scelte, esito nel topic Build (`telegram_topic_id: '6'`)
   per build **e** update, secret per nome. Una miglioria nasce nel reusable o qui, non in
   un wrapper; se tocca un wrapper, si porta negli altri nello stesso giro o si scrive
   perché no. Il controllo rapido è `ci-batch --list` più un `diff` fra i wrapper.
6. **Si misura prima e dopo**: tempi per step (`gh run view <id> --json jobs`) e, dentro
   la build, il log verboso con i tempi (per Flutter `-v`, per Gradle `--profile`).

## Prove su qualunque macchina (`ambiente/`)

I test di un progetto devono girare su una VM, un job di Cloud Run o un contenitore appena creato, non solo dove è nato:

- Ogni progetto dichiara in `ambiente.toml` ciò che i test chiedono alla macchina; ciò che manca è un errore prima della build,
  mai un test saltato in silenzio.
- I test sono ermetici: niente `~/.config`, niente servizi della macchina, niente porte fisse.
- Un percorso non parte mai da `$HOME/repos`: un file di un altro repo si dichiara in `[fratelli]` e si legge dalla variabile.
- Un servizio si raggiunge solo dalle variabili dichiarate; se sono già impostate il kit usa quel servizio e non ne avvia un altro.
- Una syscall recente ha un ripiego (AWS CodeBuild ha il kernel 4.14); `kernel = "…"` solo se il ripiego è impossibile.
- `ambiente.py` resta un file solo, di sola libreria standard e valido per Python 3.11: chi lancia su macchine esterne lo copia da `origin/main`.
- Una versione nuova di Garage o OpenBao è una voce di `BINARI` con lo sha256 delle due architetture (Garage non pubblica
  checksum: si confronta con il binario dell'immagine ufficiale), poi `servizi.sh`.
- Una versione nuova di uno strumento è una voce di `STRUMENTI` con lo sha256 preso dalla fonte di chi lo pubblica
  (`SHASUMS256.txt` di Node, `SHA256SUMS` di python-build-standalone, `.sha256` di uv, `releases_linux.json` di Flutter).

## Convenzioni

Nomi di input in inglese, descrizioni e commenti in italiano. Un cambio a un vincolo qui si porta
nei `CLAUDE.md` dei `<stack>-ci` che lo ripetono e, se cambia lo stato dei runner, nella wiki
`infra-wiki` (`GitHub/BUILD.md`).
