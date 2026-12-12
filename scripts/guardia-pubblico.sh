#!/usr/bin/env bash
# Guardia del repo pubblico: nessun dato personale o d'infrastruttura nei file tracciati.
# Da lanciare dalla radice; esce 0 se non trova nulla. I nomi nexus-core e ohos restano come etichette dei runner.
# Esclusi: i file che contengono il modello dei dati da cercare (questo, CLAUDE.md) o un percorso d'esempio voluto.
set -euo pipefail
cd "$(dirname "$0")/.."
if git grep -nE '(^|[^0-9.])(10\.[0-9]+|192\.168|100\.64)\.[0-9]+\.[0-9]+|metisnet|hAP-casa|[A-Za-z0-9._-]+@(gmail|outlook|hotmail|icloud)\.|/home/ubuntu' -- . ':!setup/action.yml' ':!docs/cache-remota.md' ':!CLAUDE.md' ':!scripts/guardia-pubblico.sh'; then
  echo "guardia-pubblico: dati personali nei file tracciati (vedi sopra)" >&2
  exit 1
fi
