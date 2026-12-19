# Reusable per backend Rust / immagini container e runner GitHub-hosted per repo pubblici

- **Data:** 2026-12-19
- **Origine:** preparazione alla pubblicazione di `mppt-cancello` (backend Rust `mpptd` + `Containerfile` multi-arch `aarch64`/`x86_64`)

## Cosa manca

1. **Nessun workflow riusabile per backend Rust e immagini container** (equivalente di `flutter-ci`, `expo-ci`, `desktop-ci`, `android-ci`): oggi `mppt-cancello/.github/workflows/build.yml` duplica la logica (verifica Rust, build Docker multi-arch, smoke check, push su GHCR, manifest multi-arch, notifica).
2. **`pick-runner` non gestisce un livello `github` (runner gratuiti GitHub-hosted per repo pubblici)** né una guardia che eviti `self-hosted` sui repo pubblici:
   - Per un repo pubblico, i runner GitHub-hosted (`ubuntu-latest` per `x86_64` e `ubuntu-24.04-arm` per `aarch64`) sono gratuiti e non espongono i runner self-hosted a PR esterne o fork.
   - `pick-runner` oggi sceglie fra `nexus-core`, `ohos` e `ubicloud` (solo allowlist).

## Proposta

- Valutare un reusable dedicato (es. `container-ci` o workflow in `build-kit`) con:
  - input standard (`runner`, `max_workers`, `clear_cache`);
  - supporto a `runner: github` nativo multi-arch (`ubuntu-latest` + `ubuntu-24.04-arm`, `Swatinem/rust-cache` per la verifica Rust) senza QEMU;
  - push su GHCR e creazione del manifest multi-arch;
  - notifica tramite `build-kit/notify`.
- Estendere `pick-runner` (o la documentazione di `build-kit`) per instradare di default i repo pubblici sui runner GitHub-hosted quando non è richiesto un accesso esclusivo alla macchina locale.

## Note

Nel frattempo `mppt-cancello` aggiorna il proprio `.github/workflows/build.yml` per usare direttamente runner GitHub-hosted (`ubuntu-latest` e `ubuntu-24.04-arm`) con `build-kit/setup` e `build-kit/notify`.
