#!/usr/bin/env bash
# Build Rust a mano e degli agenti su una macchina self-hosted (nexus-core): sccache con la cache S3 della CI
# e un limite automatico allo spazio delle target. Idempotente: si rilancia dopo ogni pull di build-kit.
#
#   locale/installa.sh            # installa o aggiorna
#   locale/installa.sh --verifica # stato, senza cambiare nulla
#
# Cosa fa:
#   ~/.local/bin/gx-sccache        → symlink a locale/gx-sccache (rustc-wrapper)
#   ~/.local/bin/gx-cc-lld         → symlink a locale/gx-cc-lld (linker: lld del toolchain, fuori dalla CI)
#   ~/.local/bin/gx-link-slot      → symlink a locale/gx-link-slot (al più GX_LINK_SLOTS link insieme, incluso dai linker)
#   ~/.local/bin/cargo             → symlink a locale/gx-cargo (semaforo di compilazione della macchina: al più
#                                    max(2, core/2) cargo che compilano insieme; attese in ~/.cache/gx-cargo/coda.tsv)
#   ~/.cargo/config.toml           → build.rustc-wrapper, build.incremental = true e linker dell'host (file generato)
#   ~/ci/tools/bin/sccache         → stessa versione e sha256 di setup/action.yml, se manca
#   ~/.gradle/init.d/gx-remote-cache.gradle → copia di setup/gx-remote-cache.gradle: le build Gradle a mano e
#                                    degli agenti usano la build cache del bucket (URL dal file d'ambiente)
#   timer di utente gx-pulisci-target (ogni 5 minuti; sotto IGIENE_L2_GB liberi cancella ciò che si rigenera, sotto
#                                    IGIENE_L4_GB anche i profili) → locale/pulisci-target.py
#   timer di utente gx-sorveglia-sccache (ogni 2 minuti) → locale/sorveglia-sccache.py (riavvia il server
#                                    4227 se bloccato)
set -euo pipefail
kit=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
bin=$HOME/.local/bin
cfg=${CARGO_HOME:-$HOME/.cargo}/config.toml
units=$HOME/.config/systemd/user
mark="# Generato da build-kit/locale/installa.sh"

if [ "${1:-}" = --verifica ]; then
  ls -l "$bin/gx-sccache" "$bin/cargo"; cat "$cfg"
  echo "slot di compilazione: ${TACHYS_SLOT:-${GX_CARGO_SLOTS:-max(2, core fisici / 2)}}; attese registrate: $(wc -l <"$HOME/.cache/gx-cargo/coda.tsv" 2>/dev/null || echo 0)"
  systemctl --user list-timers gx-pulisci-target.timer gx-sorveglia-sccache.timer --no-pager
  "$bin/gx-sccache" --show-stats | grep -E 'Cache location|Compile requests |Cache hits  |Cache misses  '
  df -h /
  exit 0
fi

mkdir -p "$bin" "$units" "$(dirname "$cfg")"
ln -sfn "$kit/gx-sccache" "$bin/gx-sccache"
ln -sfn "$kit/gx-cc-lld" "$bin/gx-cc-lld"
ln -sfn "$kit/gx-cargo" "$bin/cargo"
ln -sfn "$kit/gx-link-slot" "$bin/gx-link-slot"

if [ -e "$cfg" ] && ! grep -qF "$mark" "$cfg"; then
  echo "$cfg esiste e non è generato da qui: aggiungi a mano [build] rustc-wrapper = \"$bin/gx-sccache\" e incremental = true" >&2
  exit 1
fi
cat > "$cfg" <<EOF
$mark: non modificarlo a mano.
# Ogni cargo dell'utente (a mano, agenti, worktree) passa da sccache con la cache S3 della CI; nei job CI
# il RUSTC_WRAPPER di setup prevale e gx-sccache resta inerte. Incrementale acceso: cargo lo usa solo per i crate
# del workspace (le dipendenze restano non incrementali e passano da sccache); rebuild dopo una modifica 5,4 → 1,3 s
# con +185 MB di incremental/ per crate (iris-ssh, 2026-12-17). Il disco lo tiene gx-pulisci-target. La CI esporta
# CARGO_INCREMENTAL=0, che vince sulla config; per spegnerlo in una sessione: CARGO_INCREMENTAL=0.
[build]
rustc-wrapper = "$bin/gx-sccache"
incremental = true

# Link con l'lld del toolchain (gx-cc-lld); un progetto può sovrascriverlo nel suo .cargo/config.toml.
[target.$(uname -m)-unknown-linux-gnu]
linker = "$bin/gx-cc-lld"
EOF

sc=$HOME/ci/tools/bin/sccache
if [ ! -x "$sc" ]; then
  act=$kit/../setup/action.yml
  ver=$(sed -n "s/^ *SCCACHE_VERSION: '\(.*\)'/\1/p" "$act")
  case "$(uname -m)" in
    aarch64|arm64) arch=aarch64; sha=$(sed -n "s/^ *SCCACHE_SHA256_AARCH64: '\(.*\)'/\1/p" "$act") ;;
    *) arch=x86_64; sha=$(sed -n "s/^ *SCCACHE_SHA256_X86_64: '\(.*\)'/\1/p" "$act") ;;
  esac
  name=sccache-v$ver-$arch-unknown-linux-musl
  tmp=$(mktemp -d)
  curl -fsSL -o "$tmp/s.tgz" "https://github.com/mozilla/sccache/releases/download/v$ver/$name.tar.gz"
  echo "$sha  $tmp/s.tgz" | sha256sum -c -
  tar -xzf "$tmp/s.tgz" -C "$tmp"
  mkdir -p "$(dirname "$sc")"
  install -m 755 "$tmp/$name/sccache" "$sc"
  rm -rf "$tmp"
fi

# Soglie di disco: le stesse di ogni timer della macchina (igiene/soglie.env di agent-skills), lette e mai scritte qui,
# perché due soglie diverse sullo stesso disco fanno lavorare un timer contro l'altro.
soglie=${IGIENE_SOGLIE:-$HOME/repos/agent-skills/igiene/soglie.env}
if [ -r "$soglie" ]; then . "$soglie"; else echo "avviso: $soglie assente, soglie di default (15 e 12 GB)" >&2; fi
soglia_gb=${IGIENE_L2_GB:-15} critica_gb=${IGIENE_L4_GB:-12}

cat > "$units/gx-pulisci-target.service" <<EOF
$mark
[Unit]
Description=Pulizia delle target cargo di build a mano e agenti (build-kit/locale)

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 $kit/pulisci-target.py --soglia-gb $soglia_gb --critica-gb $critica_gb --attesa 240 --forza --radice $HOME/repos --radice /tmp --radice $HOME/.cache --radice $HOME/ci/cache/cargo-target
Nice=19
IOSchedulingClass=idle
EOF
cat > "$units/gx-pulisci-target.timer" <<EOF
$mark
[Unit]
Description=Pulizia delle target cargo ogni 5 minuti

[Timer]
OnBootSec=5min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF
# Timer proprio e non dentro gx-pulisci-target: a 10 minuti un cargo bloccato restava fermo 10-20 minuti
# (journal del 2026-11-04 e 05). Bloccato = stesso PID e CPU ferma fra due passaggi, quindi 2-4 minuti.
cat > "$units/gx-sorveglia-sccache.service" <<EOF
$mark
[Unit]
Description=Riavvio del server sccache degli agenti se bloccato (build-kit/locale)

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 $kit/sorveglia-sccache.py
EOF
cat > "$units/gx-sorveglia-sccache.timer" <<EOF
$mark
[Unit]
Description=Controllo del server sccache degli agenti ogni 2 minuti

[Timer]
OnBootSec=2min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
EOF
# Copia, non symlink: setup la sovrascrive con `cp` nei job CI, e attraverso un link cambierebbe il file del repo.
gradle_init=${GRADLE_USER_HOME:-$HOME/.gradle}/init.d
mkdir -p "$gradle_init"
cmp -s "$kit/../setup/gx-remote-cache.gradle" "$gradle_init/gx-remote-cache.gradle" || cp "$kit/../setup/gx-remote-cache.gradle" "$gradle_init/gx-remote-cache.gradle"
systemctl --user daemon-reload
systemctl --user enable --now gx-pulisci-target.timer gx-sorveglia-sccache.timer >/dev/null
echo "installato: $bin/gx-sccache, $bin/cargo (semaforo), $cfg, $gradle_init/gx-remote-cache.gradle, timer gx-pulisci-target e gx-sorveglia-sccache"
