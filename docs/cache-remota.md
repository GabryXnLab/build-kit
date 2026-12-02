# Cache remota, archivi di dipendenze e riassunto di cache

> **Spenta dal 2026-12-02.** Il bucket OCI `build-cache`, l'utente IAM, la PAR Gradle, `~/secrets/oci-build-cache.env`
> e i secret `BUILD_CACHE_S3` sono rimossi: il bucket era a ~200 GB oltre l'Always Free (infra-wiki
> `Oracle Cloud/COSTI.md`). Senza credenziali `setup`, `s3-cache` e `gx-sccache` saltano lo strato remoto da soli.
> Il resto della pagina descrive il meccanismo, che resta nel codice.

Come `setup`, `s3-cache` e `summary` usano il bucket; prefissi, metadati e pulizia del bucket sono in
[`cache-contract.md`](cache-contract.md).

## Cache remota (`setup` con `remote_cache`)

`setup` con `remote_cache: true` usa un bucket S3 (contratto in `docs/cache-contract.md`). Credenziali: input
`cache_env` (testo del `.env`, da un secret per nome) o il file della macchina; si leggono solo le chiavi note,
si mascherano, e senza si salta. Gradle: `HttpBuildCache` verso un URL pre-autenticato (PAR OCI di tipo prefisso,
lettura e scrittura su `v1/gradle/build-cache/`, una chiave mancante dà 404 = miss), attivo su ogni profilo e
in push anche da nexus, che scalda gli altri; l'init script è inerte senza `GX_REMOTE_CACHE`, quindi le build
a mano non cambiano, e `clear_cache` lo spegne. sccache su S3 con un prefisso per architettura
(`v1/rust/sccache/<arch>/`): sul self-hosted (nexus-core, ohos) `SCCACHE_MULTILEVEL_CHAIN=disk,s3`, disco davanti e S3
dietro; sugli effimeri solo S3. La chiave di sccache per Rust contiene cwd, argomenti e variabili `CARGO_*` con i
percorsi assoluti (sorgenti in `CARGO_HOME`, `OUT_DIR` nella target) e il digest delle librerie del rustc;
`SCCACHE_BASEDIRS` di 0.18 vale solo per C/C++. Per questo un effimero Linux monta la sua home anche in `/home/ubuntu`
(bind mount: `getcwd` risolve i symlink) e usa `CARGO_HOME` e target come nexus-core: i crate delle dipendenze danno
hit fra nexus-core e Ubicloud arm64; quelli del workspace no (stanno nel checkout, percorso diverso per runner). ohos
non fa hit con gli altri: il rustc di Nix (rust-overlay) è ripatchato da `autoPatchelfHook`, quindi il digest delle
librerie differisce da quello di rustup.

## Archivi di dipendenze (`s3-cache`)

`s3-cache` ripristina e salva su `v1/deps/` (contratto in `docs/cache-contract.md`) gli archivi `.tar.zst` di pnpm-store,
pub-cache, gradle-modules/wrapper e cargo-registry, con `s5cmd` fissato per sha256 e chiave = hash dei lockfile più
versione dello strumento (ripiego su un prefisso più largo). Lo usano i reusable solo con `runner=auto` e profilo diverso
da nexus (nexus ha il disco caldo); senza credenziali salta. Test offline: `bash s3-cache/tests/test.sh`.

## Riassunto di cache (`summary`)

A fine job (`if: always()`, prima della notifica) i reusable chiamano `build-kit/summary`: scrive una tabella nel
`GITHUB_STEP_SUMMARY` e l'output `line`, che il job espone come output `cache_summary` (e il reusable come
output di `workflow_call`). Serve a ci-bot (storico dei run) e a chi misura senza grep dei log. Formato stabile:
token `chiave=valore` separati da uno spazio, nessuno spazio dentro un valore, `n/d` se il dato manca.

```text
runner=<nome> profile=<nexus|ohos|ephemeral> arch=<x64|arm64> stack=<flutter|android|expo|desktop> totale=<N>s
fasi=<passo>:<N>s,... sccache=hit:<n>,miss:<n>,req:<n>,backend:<s3|local|...>
gradle=cache:<n>,uptodate:<n>,eseguiti:<n>,altri:<n>,totale:<n> s3=<tipo>:<esito>:<MB>MB:<s>s,...
```

- `fasi`: i passi del job con durata >= 5 s (slug del nome, `Set up job`/`Post`/`Complete job` esclusi), letti
  dall'API dei job del run. Il token del run non ha `actions:read`: l'azione usa `RUNNER_PICK_TOKEN` (stesso
  secret di pick-runner) e senza token o senza `jq` le fasi sono `n/d`.
- `sccache`: `--show-stats` del server del job (stesse variabili d'ambiente di cargo), con il backend che dichiara.
  Il log mostra anche `SCCACHE_*` (senza chiavi) e i server vivi: serve a capire quando i conti non tornano.
- `gradle`: lo scrive l'init script `setup/gx-task-stats.gradle` (installato da `setup`, inerte senza
  `GX_TASK_STATS`) con una riga per task; funziona anche quando Gradle lo lancia `flutter build` e ne
  nasconde l'output. `eseguiti` = task realmente eseguiti, `altri` = NO-SOURCE/SKIPPED.
- `s3`: un elemento per archivio di `s3-cache` (`exact|fallback|miss` al restore, `save-<tipo>:salvato` al
  salvataggio; MB e secondi); lo scrive `s3cache.sh` in `$RUNNER_TEMP/gx-s3-cache/events.tsv`.
