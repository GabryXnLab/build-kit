#!/usr/bin/env bash
# shellcheck disable=SC2015  # «A && B || die»: die esce sempre
# Mette un repo privato sotto specchio pubblico in un colpo solo, poi non serve più nessuno:
# il wrapper installato qui fa il sync ogni giorno e unisce da solo la PR (docs/pubblicare.md).
#
#   bootstrap.sh app-page <org> <file.html>        pagina che crea la GitHub App del sync (una volta sola, un clic)
#   bootstrap.sh app-key <codice>                  dal codice nell'URL dopo la creazione: client-id e key.pem in PUBLIC_SYNC_APP_DIR
#   bootstrap.sh init <cartella del privato> <owner>/<pubblico> [--app-name N] [--description D] [--baseline SHA]
#   bootstrap.sh secrets <owner>/<privato>...      rimette i secret del sync (dopo un cambio dei modelli o della chiave)
#   bootstrap.sh secrets --all <owner>             in tutti i privati di <owner> che hanno il wrapper
#
# Fuori da ogni repo, nell'ambiente di chi lo lancia:
#   PUBLIC_SYNC_PATTERNS_FILE  i modelli personali dello scanner (diventano il secret PUBLIC_SYNC_PATTERNS)
#   PUBLIC_SYNC_APP_DIR        cartella con `client-id` e `key.pem` della GitHub App del sync
# `gh` autenticato con diritto di creare repo nell'owner e di scrivere i secret del privato.
set -euo pipefail

KIT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(dirname "$KIT")
WRAPPER=.github/workflows/public-sync.yml

die() { echo "bootstrap: $*" >&2; exit 1; }
step() { echo "▶ $*"; }

need_env() {
  [ -n "${PUBLIC_SYNC_PATTERNS_FILE:-}" ] && [ -s "$PUBLIC_SYNC_PATTERNS_FILE" ] ||
    die "PUBLIC_SYNC_PATTERNS_FILE non indica un file di modelli non vuoto"
  [ -n "${PUBLIC_SYNC_APP_DIR:-}" ] && [ -s "$PUBLIC_SYNC_APP_DIR/client-id" ] && [ -s "$PUBLIC_SYNC_APP_DIR/key.pem" ] ||
    die "PUBLIC_SYNC_APP_DIR deve contenere client-id e key.pem della GitHub App del sync"
}

set_secrets() {  # $1 = owner/privato
  gh secret set PUBLIC_SYNC_PATTERNS -R "$1" < "$PUBLIC_SYNC_PATTERNS_FILE"
  gh secret set PUBLIC_SYNC_APP_CLIENT_ID -R "$1" < "$PUBLIC_SYNC_APP_DIR/client-id"
  gh secret set PUBLIC_SYNC_APP_KEY -R "$1" < "$PUBLIC_SYNC_APP_DIR/key.pem"
  local have
  have=$(gh secret list -R "$1" --json name -q '.[].name')
  grep -qx TELEGRAM_BOT_TOKEN <<< "$have" && grep -qx TELEGRAM_CHAT_ID <<< "$have" ||
    echo "  attenzione: $1 non ha TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID, un sync fallito non avviserà" >&2
}

cmd_secrets() {
  need_env
  local repos=()
  if [ "${1:-}" = --all ]; then
    [ -n "${2:-}" ] || die "secrets --all <owner>"
    while read -r r; do
      gh api "repos/$r/contents/$WRAPPER" --silent 2>/dev/null && repos+=("$r")
    done < <(gh repo list "$2" --visibility private --limit 500 --json nameWithOwner -q '.[].nameWithOwner')
  else
    repos=("$@")
  fi
  [ ${#repos[@]} -gt 0 ] || die "nessun repo"
  for r in "${repos[@]}"; do step "secret in $r"; set_secrets "$r"; done
}

cmd_init() {
  local dir=${1:-} public=${2:-}
  [ -n "$dir" ] && [ -n "$public" ] && [[ $public == */* ]] || die "init <cartella del privato> <owner>/<pubblico>"
  shift 2
  local app_name=${public#*/} description="" baseline=""
  while [ $# -gt 0 ]; do
    case $1 in
      --app-name) app_name=$2; shift 2 ;;
      --description) description=$2; shift 2 ;;
      --baseline) baseline=$2; shift 2 ;;
      *) die "opzione sconosciuta: $1" ;;
    esac
  done
  need_env
  cd "$dir"
  local private
  private=$(gh repo view --json nameWithOwner,visibility -q 'select(.visibility == "PRIVATE") | .nameWithOwner')
  [ -n "$private" ] || die "$dir non è un clone di un repo privato su GitHub"
  [ "$(git branch --show-current)" = main ] || die "il privato deve essere su main"
  git diff --quiet HEAD -- || die "il privato ha file tracciati modificati: committali o mettili da parte"
  git fetch -q origin main
  [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || die "main locale diverso da origin/main: prima push o pull"
  if [ ! -f .github/public-sync/exclude ]; then
    mkdir -p .github/public-sync
    cp "$ROOT"/templates/publish/public-sync/{exclude,patterns,allow} .github/public-sync/
    die "copiati in .github/public-sync/ exclude, patterns e allow del kit: riempili, committali e rilancia"
  fi
  grep -qxF "$WRAPPER" .github/public-sync/exclude || die ".github/public-sync/exclude deve contenere $WRAPPER"

  local head first
  head=$(git rev-parse HEAD)
  if gh repo view "$public" --json name >/dev/null 2>&1 &&
     [ -n "$(gh api "repos/$public/commits?per_page=1" -q '.[0].sha' 2>/dev/null)" ]; then
    [ -n "$baseline" ] || die "$public ha già dei commit: serve --baseline <commit privato del suo albero>"
    step "$public esiste già: parto dalla baseline $baseline"
  else
    step "scanner e commit iniziale (albero filtrato di $head, senza storia)"
    first=$(python3 -B "$KIT/sync.py" first --message "$app_name" --extra-patterns "$PUBLIC_SYNC_PATTERNS_FILE") ||
      die "lo scanner ha trovato delle fughe (tabella sopra): toglile, escludile o motivale in allow"
    if ! gh repo view "$public" --json name >/dev/null 2>&1; then
      step "creo $public (pubblico)"
      gh repo create "$public" --public ${description:+--description "$description"} >/dev/null
    fi
    git push -q "https://github.com/$public.git" "$first:refs/heads/main"
    baseline=$head
  fi

  step "secret scanning e push protection su $public"
  gh api -X PATCH "repos/$public" --silent \
    -f 'security_and_analysis[secret_scanning][status]=enabled' \
    -f 'security_and_analysis[secret_scanning_push_protection][status]=enabled' ||
    echo "  attenzione: impostali a mano (Settings → Code security)" >&2

  step "secret del sync in $private"
  set_secrets "$private"

  step "wrapper $WRAPPER (baseline $baseline)"
  local minute
  minute=$(( $(cksum <<< "$public" | cut -d' ' -f1) % 60 ))
  mkdir -p .github/workflows
  sed -e "s|<APP_NAME>|$app_name|; s|<OWNER>/<PUBLIC_REPO>|$public|; s|<SHA_BASELINE>|$baseline|; s|<MINUTO>|$minute|" \
    "$ROOT/templates/publish/public-sync.yml" > "$WRAPPER"
  git add "$WRAPPER"
  git commit -q -m "public-sync: specchio $public, ogni giorno con merge automatico" -- "$WRAPPER"
  git push -q origin main

  step "primo sync (deve uscire noop: il pubblico ha già l'albero della baseline)"
  sleep 5
  gh workflow run public-sync.yml -R "$private"
  local run=""
  for _ in $(seq 1 12); do
    sleep 5
    run=$(gh run list -R "$private" --workflow public-sync.yml --event workflow_dispatch --limit 1 --json databaseId -q '.[0].databaseId')
    [ -n "$run" ] && break
  done
  [ -n "$run" ] || die "il run del sync non è partito: guarda le Actions di $private"
  gh run watch -R "$private" "$run" --exit-status >/dev/null || die "il primo sync è fallito: gh run view -R $private $run --log-failed"
  echo "✓ $public è uno specchio di $private: sync ogni giorno alle 04:$(printf %02d "$minute") UTC, PR unite da sole"
}

# La App si crea dal manifesto: un modulo che GitHub accetta solo in POST dal browser di chi
# amministra l'org. Dopo «Create» GitHub rimanda a redirect_url con ?code=…, che vale un'ora
# e si scambia (senza altre credenziali) con id, client_id e chiave privata: la chiave arriva
# qui via API, senza scaricarla e copiarla a mano.
cmd_app_page() {
  local org=${1:-} out=${2:-}
  [ -n "$org" ] && [ -n "$out" ] || die "app-page <org> <file.html>"
  local manifest
  manifest=$(python3 -c '
import json, sys
org = sys.argv[1]
print(json.dumps({
    "name": f"{org}-public-sync".lower(),
    "url": f"https://github.com/{org}",
    "hook_attributes": {"url": "https://example.invalid/", "active": False},
    "redirect_url": f"https://github.com/{org}",
    "public": False,
    "default_permissions": {"contents": "write", "pull_requests": "write", "workflows": "write", "metadata": "read"},
}))' "$org")
  python3 - "$org" "$manifest" "$out" <<'PY'
import html, sys
org, manifest, out = sys.argv[1:]
open(out, "w").write(f"""<!DOCTYPE html><meta charset="utf-8"><title>GitHub App del sync</title>
<p>Crea la GitHub App del sync pubblico nell'organizzazione {html.escape(org)}.
Dopo «Create GitHub App» GitHub torna alla pagina dell'org con <code>?code=…</code> nell'indirizzo:
quel codice va dato a <code>bootstrap.sh app-key</code> entro un'ora.</p>
<form method="post" action="https://github.com/organizations/{html.escape(org)}/settings/apps/new">
<input type="hidden" name="manifest" value="{html.escape(manifest)}">
<button type="submit">Crea la App su GitHub</button></form>
""")
PY
  echo "pagina scritta in $out: aprila nel browser dove sei collegato a GitHub come amministratore di $org"
}

cmd_app_key() {
  local code=${1:-}
  [ -n "$code" ] || die "app-key <codice>"
  [ -n "${PUBLIC_SYNC_APP_DIR:-}" ] || die "PUBLIC_SYNC_APP_DIR non impostata"
  mkdir -p "$PUBLIC_SYNC_APP_DIR" && chmod 700 "$PUBLIC_SYNC_APP_DIR"
  local json
  json=$(gh api -X POST "app-manifests/$code/conversions")
  (umask 077
   jq -r .pem <<< "$json" > "$PUBLIC_SYNC_APP_DIR/key.pem"
   jq -r .client_id <<< "$json" > "$PUBLIC_SYNC_APP_DIR/client-id"
   jq -r .slug <<< "$json" > "$PUBLIC_SYNC_APP_DIR/slug")
  echo "App $(cat "$PUBLIC_SYNC_APP_DIR/slug") salvata in $PUBLIC_SYNC_APP_DIR."
  echo "Ora installala su tutti i repo dell'org (così copre anche gli specchi futuri):"
  echo "  https://github.com/apps/$(cat "$PUBLIC_SYNC_APP_DIR/slug")/installations/new"
}

case ${1:-} in
  app-page) shift; cmd_app_page "$@" ;;
  app-key) shift; cmd_app_key "$@" ;;
  init) shift; cmd_init "$@" ;;
  secrets) shift; cmd_secrets "$@" ;;
  *) sed -n '2,14p' "$0"; exit 2 ;;
esac
