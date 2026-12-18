---
progetto: keryx (notifiche Telegram della macchina dei runner; repo privato)
urgenza: quando-possibile
stato: aperta
---
# `notify.sh`: l'esito dei job passa dalla coda locale `keryx send` dove c'è, con il ripiego al `curl` di oggi

Il progetto che chiede è privato: questo file non ne riporta il contenuto, solo la CLI che `notify.sh` deve chiamare.
Prima richiesta di migrazione di un mittente (decisione KX17 del progetto; voce `t4-01`). Il resto del programma
(ci-bot, Ergon, Pronoia, Argos, autopilota) segue con richieste sue.

## Cosa c'è oggi (letto il 2026-12-18)

`notify/notify.sh` parla con la Bot API col suo `curl` (`curl_url`, `:53-56`; `call`, `:67-78`):
`sendMessage` (`:101,106,172`), `editMessageText` (`:97,156`), `sendDocument` (`:169`). Il token passa da stdin
(`-K -`), quindi non è in `ps` (il difetto «token in argv» sta solo nella copia di ci-bot, che si allinea con la sua
richiesta). Difetti rimasti:

- il testo totale non è limitato: solo `details` è tagliato a 2500 (`:45`), titolo, meta e `inputs` no; un messaggio
  oltre 4096 dà HTTP 400 e `call` lo scrive nel log del job, ma nessuno lo vede (`:74-77`);
- l'esito è `job.status` passato dal chiamante (`success`/`failure`/`cancelled`, `:26-31`): l'icona ✅ dipende da un
  valore che nessuno prova, e niente lo tiene in una coda: un 429 o una rete caduta perdono la notifica;
- nessuna deduplica: un rilancio manda un messaggio nuovo (salvo `message_id` dello step `started`).

## Cosa si chiede

1. **Interruttore.** Nuovo input facoltativo `keryx` (`auto` | `off`, default **`off`**) in `notify/action.yml`,
   passato a `notify.sh` come `KERYX`. Con `off` il comportamento è identico a oggi. Con `auto` si usa `keryx send`
   **solo se** `command -v keryx` riesce (cioè sui job dei runner self-hosted dove gira il demone); su runner ospitati,
   fork e repo senza `keryx` non cambia niente. Il default passa ad `auto` solo quando il proprietario lo decide, dopo
   la prova dal vivo.
2. **Cosa passa a `keryx send`: l'esito che non ha pulsanti di ci-bot.** Con `KERYX=auto`, `STATUS=success`, **senza
   `FILES` e senza `MESSAGE_ID`** (cioè il caso `send_text "$TEXT" ""` di `:150-153`: workflow che non ha mandato
   `started`) e `STATUS=failure` in un workflow **senza ci-bot** (`INBOX` assente, `:127`): il modello **`build`** del
   catalogo (guida `docs/INTEGRARE.md` di Keryx, §Il catalogo; modulo shell = `keryx send` con gli argomenti dei
   vettori `vectors/v2/models.json`):
   ```bash
   printf '%s\n' "$DETAILS" | keryx send --key "build:${GITHUB_REPOSITORY//\//.}:${GITHUB_JOB}" \
     --source build-kit --severity critical --class build --topic Build --subject "$GITHUB_JOB" \
     --status "$KX_STATUS" --evidence "$KX_EVIDENCE" --link "$RUN_URL" Run --detail-file - -- "$TITLE"
   rc=$?
   ```
   `KX_STATUS` = `succeeded` per `success` (chiude prima l'avviso aperto con `keryx resolve --key … --source build-kit`),
   `failed` per `failure`; `KX_EVIDENCE` = «job.status=success, run $GITHUB_RUN_ID» (dice dove l'esito è stato letto;
   `succeeded` senza prova la CLI lo declassa a «non verificato», K-86). `--severity info --notice` per `success`. Un
   valore fuori forma (identificatori `a-z 0-9 . _ -`: `tr 'A-Z/' 'a-z.'` sul repo) è uscita 65 e quindi ripiego.
   Il log di `DETAILS`/`DETAILS_FILE` va **su stdin** (`--detail-file -`), mai negli argomenti; Keryx lo taglia
   (sommario 1024 byte, dettaglio 3000, K-11): **chiude E11** per questi messaggi senza altro codice.
3. **Ripiego (K-45), alla lettera.** Se `keryx` manca o `rc` è diverso da 0 e da 3 (anche 64, 65, 69, 101, morte per
   segnale), `notify.sh` esegue il suo `send_text` di oggi, invariato. Con `rc=3` (tetto di sorgente: Keryx ha già fermato
   un'inondazione e ha avvisato) il ripiego **non** parte. Uscita 0 = accettato dopo il COMMIT nella coda: il messaggio
   non si perde anche se il demone è fermo (parte al riavvio).
4. **Cosa NON passa, dichiarato.** Restano al `curl` di `notify.sh`, finché Keryx non offre la modifica di messaggi con
   tastiere di altri prefissi:
   - `started` («In corso…» con **⏹ Annulla**, prefisso `cx`) e la **riscrittura** di quel messaggio a fine job
     (`editMessageText`, `:97,156`): Keryx non modifica messaggi altrui (regola 3 di ci-bot, «non toccare i messaggi di
     Keryx» e viceversa); se un job ha `MESSAGE_ID`, tutto il suo esito resta a `curl`;
   - l'esito `failure`/`cancelled` **con ci-bot** (pulsanti `rr rf lg ai cc`, la cartella `INBOX` e la riga `ci-bot-msg:`
     che ci-bot rilegge): il messaggio e i suoi prefissi sono di ci-bot (stesso bot unico da config, KX25);
   - `sendDocument` degli artefatti e i loro pulsanti `ra` (Keryx non allega file).
   Quindi la migrazione di `notify.sh` è **parziale per costruzione**: copre i job brevi o senza ci-bot e il percorso di
   rete caduta. Se si vuole che anche l'esito con pulsanti passi da Keryx serve una richiesta *a Keryx* (modifica di
   messaggi e tastiere con prefissi registrati da un handler, K-100/K-101): la scrive il proprietario del progetto Keryx
   quando ci-bot è passato a handler (voce `t3-06`).
5. **Chiude E9 (copia di ci-bot) ed E11.** `notify/` qui è la fonte pubblica; la copia di ci-bot ha ancora il token
   negli argomenti di `curl` (`ci-bot/notify/notify.sh:48,59`). La riallinea la richiesta di ci-bot (punto 5);
   qui basta non divergere: ogni modifica a questo file va portata là, o la copia si toglie e ci-bot usa
   `GabryXnLab/build-kit/notify@main`.
6. **Topic.** `--topic Build` (nome, mai id numerico, K-88). Il file dei topic lo genera Iris (voce `t2-03`, in attesa):
   finché `keryx topics` non elenca `Build`, decide la rotta di `keryx.toml` (oggi un solo canale di prova) e il
   messaggio non va nel topic definitivo; `notify.sh` non deve conoscere né token, né chat, né id di topic per questa
   via (il repo è pubblico). Quando `keryx topics` elenca `Build`, nessun cambio qui.

## Criterio di fatto

- `KERYX=off` o `keryx` assente: byte per byte lo stesso comportamento (test con `PATH` senza `keryx`).
- Con un `keryx` finto che esce 0, 3, 64, 65 e 101: 0 e 3 non chiamano `curl`; 64, 65 e 101 chiamano `send_text` come oggi.
- Nessun token, chat o topic nei log del job né negli argomenti di `keryx`; il log lungo arriva su stdin.
- Prova dal vivo (`proprietario`): un job di prova su nexus-core con `keryx: auto` e `success` senza file accoda
  un esito `build` verificabile con `keryx status`; `failure` con ci-bot resta come oggi.
- `scripts/guardia-pubblico.sh` pulito.

## Ripiego

Rimettere `keryx: off` (o togliere l'input): il percorso `curl` non è mai stato tolto.

## Esito

(da scrivere da build-kit)
