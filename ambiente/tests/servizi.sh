#!/usr/bin/env bash
# Prova coi servizi veri in un contenitore usa e getta: `prepara` da root, `esegui` da utente, scritture e letture su ogni
# servizio, spegnimento a fine comando e su SIGTERM. Scarica ~300 MB: si lancia a mano, serve podman.
set -euo pipefail
kit=$(cd "$(dirname "$0")/.." && pwd)
podman run --rm -i -v "$kit:/kit:ro" "${IMMAGINE:-docker.io/library/rust:1-bookworm}" bash -s <<'DENTRO'
set -euo pipefail
mkdir /p && cd /p && useradd -m prova
cat >ambiente.toml <<'T'
[programmi]
zip = "zip"
[servizi.pg]
tipo = "postgres"
parametri = { wal_level = "logical" }
esporta = { P_PG = "postgres://postgres:{password}@127.0.0.1:{porta}/postgres" }
[servizi.s3]
tipo = "garage"
file = { P_S3 = ["URL={endpoint}/{bucket}", "REGIONE={regione}", "UTENTE={chiave}:{segreto}"] }
[servizi.vault]
tipo = "openbao"
chiavi = ["prova"]
file = { P_VAULT = ["INDIRIZZO={endpoint}/v1", "TOKEN={token}"] }
T
cat >prova.sh <<'T'
set -euo pipefail
[ "$(psql "$P_PG" -Atc "select current_setting('wal_level'), 6*7")" = "logical|42" ]
. "$P_S3"; s3() { curl -sf --aws-sigv4 "aws:amz:$REGIONE:s3" --user "$UTENTE" -H 'x-amz-content-sha256: UNSIGNED-PAYLOAD' "$@"; }
echo ciao >c; s3 -T c "$URL/c"; [ "$(s3 "$URL/c")" = ciao ]
. "$P_VAULT"; cifra() { curl -s -o /tmp/r -w '%{http_code}' -H "X-Vault-Token: $TOKEN" -d '{"plaintext":"Y2lhbw=="}' "$INDIRIZZO/transit/encrypt/$1"; }
[ "$(cifra prova)" = 200 ] && grep -q vault:v1: /tmp/r
[ "$(cifra altra)" = 403 ]
echo "servizi: postgres, garage e openbao rispondono"
T
chown -R prova /p
come() { setpriv --reuid=prova --regid=prova --init-groups env HOME=/home/prova "$@"; }
spenti() { ! grep -sqE "^(postgres|garage|openbao)" /proc/[0-9]*/comm && ! compgen -G "/tmp/ambiente-*" >/dev/null; }
come python3 -B /kit/ambiente.py verifica && exit 1
python3 -B /kit/ambiente.py prepara
come python3 -B /kit/ambiente.py esegui -- bash prova.sh
spenti && echo "spenti a fine comando"
python3 -B /kit/ambiente.py esegui -- true && exit 1 || echo "da root: codice $?"
come python3 -B /kit/ambiente.py esegui -- 'touch pronto; sleep 300' & p=$!
until [ -e pronto ]; do sleep 0.2; done
pkill -TERM -f 'ambiente.py esegui' || kill -TERM $p
wait $p || echo "SIGTERM: codice $?"
spenti && echo "spenti su SIGTERM"
DENTRO
