# Scelta del runner (`pick-runner`)

Vincoli e perché dell'azione `pick-runner/` (test: `python3 -B -m unittest discover -s pick-runner/tests`); lo stato
dei runner e del PAT sta nella wiki `infra-wiki`, `GitHub/BUILD.md`.

Ordine nexus-core, ohos, `ubicloud-standard-<N>`; per i repo in allowlist nexus-core, `ubicloud-standard-<N>`, ohos (Ubicloud
sempre pronto, ohos può essere spento): il primo livello con capacità libera, cioè runner
`online` e non `busy` con la sua etichetta meno i job `queued` che la chiedono nei `repos` dati. Per i repo in allowlist nexus
è contato per **macchina** (le due istanze sono le stesse 4 CPU): libero solo se nessuna istanza è `busy` e nessun job è in
coda con la sua etichetta, quindi la seconda build lanciata insieme va su Ubicloud; fuori allowlist si conta per istanza e la
seconda build si affianca (meglio che la coda). nexus è
ARM64 e ohos X64: per le build che producono un binario dell'host (desktop) `target_arch` esclude il
livello di architettura sbagliata; per Android/EAS resta `any`. `allow=nexus` serve alle firme che esistono
solo su nexus-core. Senza token o con l'API in errore: avviso e nexus (o Ubicloud se nexus è escluso
dall'architettura). **Allowlist Ubicloud**: `pick-runner/ubicloud-repos.txt` (un repo per riga, `#` commenti) elenca i repo
che possono usare Ubicloud; per gli altri (`github.repository`, o input `repo`) il livello è escluso: solo nexus e ohos e,
se pieni, coda su nexus. Un repo nuovo si aggiunge a quel file. `setup` accetta già `runner: ohos` (ramo self-hosted) e `ubicloud` (come github).
**Sentinella**: ohos può essere spento ma ancora `online` per GitHub. `ci-bot` annulla il run con un job in coda su `ohos`
da più di 10 minuti e lo rilancia per intero (`rerun`, nuovo tentativo, stessi input); `pick-runner` dal tentativo 2 guarda i
job del tentativo precedente e, se uno con etichetta `ohos` è stato annullato senza runner, toglie `ohos` da `allow`. Nessun
input da ricostruire: serve il rilancio completo (non `rerun-failed-jobs`), altrimenti `pick` non rigira.
