# Pubblicare un progetto: repo privato + specchio pubblico

Lo sviluppo sta in un repo privato (`<nome>-private`), il pubblico (`<nome>`) riceve le
modifiche come PR preparate dal privato. Nato su Kagami, che resta il riferimento: il suo
`.github/workflows/CLAUDE.md` descrive lo stesso sistema dal lato del progetto.

```text
repo privato                                              specchio pubblico
  .github/workflows/public-sync.yml   thin wrapper: push su main, a mano (dry_run)
    └─ uses: build-kit/.github/workflows/public-sync.yml@main     runner self-hosted
         └─ uses: build-kit/public-sync@main   sync.py + modelli generici, stessa ref
  .github/public-sync/{exclude,patterns,allow}   del progetto, mai pubblici
        ── PR sync/<sha> di un commit, trailer Private-Sync ──→  main
                                                                  ├─ ci.yml       analisi e test, anche nei fork
                                                                  ├─ build.yml    ogni merge, runner di GitHub
                                                                  └─ release.yml  a mano: GitHub Release
```

## Come funziona il sync

- **Un commit per PR, mai la storia privata.** A ogni push su `main` del privato,
  `sync.py plan` costruisce l'albero di `main` meno i percorsi di `exclude` e ne fa un
  commit il cui unico genitore è `main` del pubblico, sul branch `sync/<sha corto>`. Il
  messaggio elenca i soggetti dei commit privati che toccano file pubblici. Un percorso
  escluso che esiste nel pubblico resta com'è. Albero uguale = niente da fare; una PR di
  sync nuova chiude quella ancora aperta.
- **Il trailer `Private-Sync: <sha>`** (ultima riga del commit e della descrizione della
  PR, che lo squash usa come messaggio) dice qual è l'ultimo commit privato arrivato: il
  sync seguente riparte da lì. Merge, squash o rebase vanno bene. Finché il pubblico non
  ha un trailer vale l'input `baseline`. Se il commit del trailer non è più un antenato
  (storia privata riscritta) il sync si ferma: si decide a mano.
- **Lo scanner blocca le fughe**, su ogni file dell'albero, sul messaggio e sulla
  descrizione. Il rapporto dice file, riga e id del modello, mai il valore. Un soggetto
  di commit che contiene un modello si omette invece di bloccare (resta per sempre nella
  storia privata). Eccezioni in `allow`, una per file e id, ciascuna motivata.
- **Un commit fatto direttamente nel pubblico non si perde.** Se la PR cancellerebbe
  cambiamenti del pubblico che non vengono da un sync, il sync si ferma, carica la patch
  come artefatto `public-sync` (30 giorni) e apre o commenta una issue nel privato. Si
  riporta con `git am`/`git apply`; se il riporto non è identico, il commit nel privato
  porta `Public-Sync-Accept: <sha di main pubblico>`.

## Scelte

- **Reusable più azione composita, non solo l'uno o l'altra.** Lo script deve girare alla
  stessa ref di chi lo chiama, e un reusable non conosce la propria (`github.workflow_ref`
  e `job.workflow_ref` sono del chiamante): un checkout di build-kit dal reusable dovrebbe
  cablare `main`. Un'azione invece ha `github.action_path`, quindi `public-sync/action.yml`
  fa una cosa sola: dà al job la cartella con `sync.py` e i modelli generici, scaricata da
  GitHub insieme all'azione. Tutto il resto sta nel reusable perché lì `failure()`,
  `job.status` e gli output di step valgono per il job intero, come negli altri reusable, e
  il runner (`runs_on`) è un input con default. Come per `notify`, il reusable usa
  `public-sync@main`.
- **Modelli dello scanner su tre livelli**, sommati: `public-sync/patterns` del kit (solo
  ciò che è segreto per chiunque: token, chiavi, keystore, configurazioni Firebase; il kit
  è pubblico e un modello dice già cosa cerca), `patterns` del progetto (ciò che riguarda
  solo lui) e il secret `PUBLIC_SYNC_PATTERNS` (quelli personali del manutentore, uguali in
  tutti i progetti: nomi di macchine, indirizzi, email, org dei servizi). Il secret finisce
  in un file del job con permessi 600, mai negli argomenti né nel log; un modello rotto
  ferma il sync senza stamparne il testo.
- **`PUBLIC_SYNC_PATTERNS` è un secret di repo, non d'organizzazione.** Sul piano Free i
  secret d'org non arrivano ai repo privati, cioè proprio a chi fa il sync. La fonte è un
  file solo, fuori da ogni repo, fra i segreti del manutentore; si copia in ogni privato
  con `gh secret set PUBLIC_SYNC_PATTERNS -R <owner>/<privato> < <file>`, e quando cambia
  si ripete per tutti. Con un piano a pagamento diventa un secret d'org visibile ai soli
  repo privati, con lo stesso nome, e wrapper e reusable restano uguali. Il wrapper passa
  `require_extra_patterns: true`: senza il secret il sync fallisce invece di pubblicare
  senza quei controlli.
- **Il sync gira solo nei repo privati** (`if: github.event.repository.private`), sul
  self-hosted: un minuto di git e python che non consuma minuti privati. `ubuntu-latest`
  lo manderebbe su GitHub (minuti privati); dal 2026-10-21 nessun self-hosted ne ha l'etichetta. Il job
  non installa niente e gira con `GIT_CONFIG_GLOBAL=/dev/null` e `GH_CONFIG_DIR` nel temp:
  la config globale della macchina passerebbe a git le credenziali di `gh`, che non devono
  entrare nel push. Il pubblico si tocca solo col token della App (o `PUBLIC_SYNC_TOKEN`), mai col
  `GITHUB_TOKEN`, che serve solo per la issue nel privato.
- **Nel pubblico build e release girano sui runner di GitHub.** Il runner group «Default»
  dell'org non serve i repo pubblici, quindi il self-hosted lì non c'è (un wrapper
  self-hosted portato dal sync resta in coda se lanciato), e un repo pubblico ha minuti
  gratis, macOS compreso. Per lo stesso motivo lì si usano solo azioni e reusable
  pubblici: `flutter-ci`, `desktop-ci`, `expo-ci`, `android-ci` e questo repo. Nel privato gli stessi
  workflow partono solo a mano (un minuto macOS del piano ne vale dieci).
- **I template stanno qui e non nei `<stack>-ci`**: la pubblicazione attraversa gli stack
  (il sync è uguale per tutti) e la checklist è una sola. Si copiano, non si referenziano:
  un template cambiato non tocca i progetti che l'hanno già copiato, e la parità si porta
  a mano come per i wrapper.

## Secret

| Secret | Dove | Cosa |
| :--- | :--- | :--- |
| `PUBLIC_SYNC_APP_CLIENT_ID`, `PUBLIC_SYNC_APP_KEY` | privato | la GitHub App del sync (sotto, Checklist): non scadono; li mette `bootstrap.sh`. |
| `PUBLIC_SYNC_TOKEN` | privato | ripiego se la App manca: PAT fine-grained, owner l'org, «Only select repositories» = il solo pubblico; Contents, Pull requests e Workflows in lettura e scrittura (senza Workflows GitHub rifiuta ogni sync che tocca `.github/workflows/`). Scade: il sync fallito arriva su Telegram, si rigenera e si rimette con `gh secret set PUBLIC_SYNC_TOKEN -R <owner>/<privato>`. |
| `PUBLIC_SYNC_PATTERNS` | privato | i modelli personali, vedi sopra. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | privato e, se si vogliono gli esiti, pubblico | senza, la notifica non parte e il run non avvisa (è il caso di ogni fork). |
| secret di build (`ANDROID_KEYSTORE*`, `GOOGLE_SERVICES_JSON`, `SENTRY_DSN`, `TAURI_SIGNING_*`, `EXPO_TOKEN`) | pubblico | quelli dei template dello stack; la chiave di release è sempre la stessa, o chi ha l'app non la aggiorna più. |

## Checklist per un progetto nuovo

Una volta per l'organizzazione: la **GitHub App del sync**, al posto dei PAT che scadono
(un PAT fine-grained dura al più un anno, e va ritoccato a ogni specchio nuovo).
`public-sync/bootstrap.sh app-page <org> pagina.html` scrive la pagina col manifesto
(Contents, Pull requests, Workflows in scrittura, nessun webhook); chi amministra l'org la
apre e preme «Create»; il `?code=…` dell'indirizzo d'arrivo, entro un'ora, va a
`bootstrap.sh app-key <codice>`, che scarica via API client ID e chiave in
`$PUBLIC_SYNC_APP_DIR`. Poi si installa la App su **tutti i repo** dell'org: copre anche gli
specchi futuri, e ogni run chiede un token ristretto al solo specchio.

Per ogni progetto, dopo aver riempito `.github/public-sync/{exclude,patterns,allow}` (il
primo lancio li copia dai template se mancano) e committato:

```bash
PUBLIC_SYNC_PATTERNS_FILE=<modelli personali> PUBLIC_SYNC_APP_DIR=<cartella della App> \
  public-sync/bootstrap.sh init <clone del privato> <owner>/<pubblico> --description "<…>"
```

Fa, nell'ordine, ciò che prima erano otto passi a mano: scanner sull'albero filtrato
(`sync.py first`: commit senza genitori, autore il bot), creazione del pubblico e push di
quel commit come `main`, secret scanning e push protection, i tre secret del sync nel
privato (avvisa se mancano quelli di Telegram), il wrapper con baseline = `HEAD` e orario
derivato dal nome, commit e push del wrapper, un primo run che deve uscire `noop` (prova
anche il token della App). Da lì il sync gira **ogni giorno alle 04:xx UTC** e unisce da
solo la PR (`auto_merge: true`): nessun agente e nessuna approvazione. Un fallimento
(fuga trovata, contributo del pubblico da riportare, App non installata) arriva su
Telegram, e il pubblico resta com'era.

Quando cambiano i modelli personali o la chiave della App:
`bootstrap.sh secrets --all <owner>` li rimette in tutti i privati che hanno il wrapper.

Restano a mano: build e release dello specchio (template dello stack in
`.github/workflows/` del privato, arrivano col sync) e la release (versione alzata nel
privato, `release.yml` lanciato dal pubblico).

Da ricordare: i commit fatti col `GITHUB_TOKEN` (per esempio un aggiornamento delle
dipendenze che committa da solo) non fanno partire workflow, quindi nemmeno il sync: va
lanciato a mano o aspetta il push seguente.

## Cosa c'è per ogni stack

- **Flutter** (`templates/publish/flutter/`): completo. `ci.yml` autonomo (analisi,
  test, APK a mano; niente reusable, così funziona in ogni fork), `build.yml` su
  `flutter-ci` con `runner: github` (APK per architettura, universale, IPA non firmato),
  `release.yml` (versione da `pubspec.yaml`, controlli di `ci.yml`, build di `build.yml`,
  rifiuto di un APK firmato con una chiave di debug, SHA-256 di tutti i file).
- **Tauri desktop** (`templates/publish/desktop/`): `build.yml` e `release.yml` su
  `desktop-ci` con `runner_type: github`; la release va nel pubblico stesso con il token del
  run (`RELEASES_TOKEN: ${{ github.token }}` e `contents: write`). Manca, in `desktop-ci`:
  il titolo e le note della release sono ancora cablati su WarpMobile, nella release
  vanno solo i file con una firma dell'updater (niente `.deb`, `.rpm`, `.dmg`), niente
  SHA-256, e un `ci.yml` di analisi e test non c'è (è del progetto).
- **Expo** (`templates/publish/expo/`): solo `build.yml` su EAS, a mano. Nel pubblico
  `expo-ci` ha solo EAS: la build locale è cablata sul self-hosted, e con EAS l'APK
  resta sui server di Expo (nel run e su Telegram arriva l'esito, non il file). Per una
  release come quella di Flutter mancano, in `expo-ci`: una build locale su
  `ubuntu-latest` (con la firma dai secret `ANDROID_KEYSTORE_*`), oppure lo scaricamento
  dell'artefatto EAS (`eas build --json` dà l'URL) come artefatto del run; poi un
  `release.yml` che lo pubblichi.
