# build-kit: `gen_snapshot` 46 s against 316 s under QEMU on the same ARM64 runner (6.9x), identical output

*Italiano: [README.it.md](README.it.md)*

Shared GitHub Actions building blocks for CI builds. The piece worth reading first is
[`x86-64`](x86-64/action.yml): a composite action that runs x86-64 tools (Flutter's `gen_snapshot`,
React Native's `hermesc`) on an ARM64 runner through [Box64](https://github.com/ptitSeb/box64), with QEMU 10 as a fallback.

It exists because Flutter and React Native ship some build tools as x86-64 only, and the runner
we had free was ARM64. Under QEMU those tools were the slowest step of the build.

The number: Flutter `gen_snapshot` (AOT, Android release), Box64 v0.4.4 against QEMU 10 user-mode, same 4-CPU ARM64
runner, two `app.dill` outputs compared with `cmp`. It is **declared in [`docs/x86-64.md`](docs/x86-64.md) (CI runs, not
re-verified; the inputs are private)**. The command that reproduces the comparison on your own tool is under
"Reproduce it on your own tool" below: `time "$emu" ./tool ...` against `time "$qemu" ./tool ...`, then `cmp`.

Method note: built by directing AI coding agents; every claim below is backed by a test or a
measurement in this repo, or is marked as not re-verified. The method and its tools: [turncost](https://github.com/GabryXnLab/turncost).

## Measured result

Same inputs, same ARM64 host (4 CPU), Box64 v0.4.4 against QEMU 10 user-mode:

| Tool | QEMU 10 | Box64 | Output |
| :--- | ---: | ---: | :--- |
| Flutter `gen_snapshot` (AOT, Android release) | 316 s | **46 s** | identical byte for byte (two `app.dill` files) |
| React Native `hermesc` | 95 s | **43 s** | identical byte for byte (a 9 MB JS bundle) |

These figures come from the CI runs of one Flutter app and one React Native app, recorded in
[`docs/x86-64.md`](docs/x86-64.md). They are **declared there and were not re-run for this README**:
the inputs are private. A small re-run is below.

### Reproduce it on your own tool

On an ARM64 Linux host, with `emu` being the launcher the action prints (`~/ci/tools/bin/x86-64-box64`)
and `qemu` the QEMU it installs (`~/qemu-x86_64-10/bin/qemu-x86_64`):

```bash
time "$emu"  ./hermesc -O -emit-binary -out box.hbc bundle.js
time "$qemu" ./hermesc -O -emit-binary -out qemu.hbc bundle.js
cmp box.hbc qemu.hbc && echo identical
```

One run of this on a 300 KB JS file (`react-dom.development.js` repeated 17 times, `hermesc` 0.14.1):
Box64 2.2 s, QEMU 4.0 s, identical output. Small inputs hide most of the gap, which grows with the work
done after start-up; use your real bundle. Note that `hermesc` embeds the source path, so compare outputs
only when the path is the same.

## What did not work

- **Box64 `master` crashed.** The master of 2026-09-26 died with "double free or corruption" inside
  `gen_snapshot` on a real `app.dill`, even on an idle machine. The action pins release v0.4.4.
- **QEMU 8.2 (Ubuntu 24.04) crashed.** It fails with "QEMU internal SIGSEGV" inside `gen_snapshot`;
  the action extracts QEMU 10 from a Debian trixie package instead (SHA-256 verified, no system install).
- **Thread races under load.** Box64 v0.4.4 still showed races visible only with a contended CPU:
  `gen_snapshot` with the Dart VM's parallel GC crashed in CI (where Gradle compiles at the same time) and
  never on an idle machine. Reproduced with four busy-loop processes: 4 crashes out of 4, also with
  `BOX64_DYNAREC_STRONGMEM`; 0 out of 3 with a single-threaded GC. Hence the rules in
  [`docs/x86-64.md`](docs/x86-64.md): pinned release, fewest threads possible, test emulators under load,
  and for `gen_snapshot` (whose output ends up on a phone) two parallel runs accepted only if both succeed
  and match. That last check lives in [`flutter-ci`](https://github.com/GabryXnLab/flutter-ci), not in this action.
- The launcher re-runs the same command under QEMU if Box64 exits with an error: the build gets slower,
  it does not fail.

## Use it outside this org

The repo is public; anyone can call its actions. What works for you:

| Component | On a GitHub-hosted runner | On your own runner |
| :--- | :--- | :--- |
| `x86-64` | no-op on x86-64 hosts (`launcher` is empty, the command runs natively) | ARM64 Linux: works, see below |
| `setup` | yes with `runner: github` (only writes environment variables) | the `self-hosted` branch assumes the cache folders of the org's machine |
| `notify` | yes, with your own Telegram bot and supergroup | inline buttons stay mute: their callbacks belong to the org's bot |
| `public-sync` | yes, pass `runs_on: '["ubuntu-latest"]'` (the default targets the org's runner) | |
| `bin/ci-batch` | no: its `TARGETS` table lists the org's projects | |

### `x86-64` on your ARM64 runner

```yaml
jobs:
  build:
    runs-on: [self-hosted, linux, ARM64]     # your own labels
    steps:
      - id: x86
        uses: GabryXnLab/build-kit/x86-64@<commit sha>
        with:
          emulator: box64                    # box64 | qemu
      - run: ${{ steps.x86.outputs.launcher }} ./some-x86-64-tool --args
```

- Needs on the runner: `bash`, `curl`, `dpkg-deb`, `flock`, `sha256sum`, and for the one-time Box64
  build `git`, `cmake`, `make` and a C compiler (about 6 minutes on 4 CPU). No `sudo`.
- Installs only under `$HOME` (`~/ci/tools`, `~/qemu-x86_64-10`), so it is cached across jobs on the same runner.
- Outputs: `launcher`, `emulator` (`box64` | `qemu` | `native`), `box64`, `qemu`.
- Not suitable as is for ephemeral runners without a persistent `$HOME`: it would rebuild Box64 every job.
- Pin a commit SHA, not `@main`: `@main` changes for every caller on each push.

Check performed for this README: see "Verification" below.

## The rest of the kit

| Component | What it does |
| :--- | :--- |
| [`setup`](setup/action.yml) | worker count from free CPUs, shared caches, a `clear_cache` that never deletes shared caches |
| [`notify`](notify/action.yml) | start and result of a job on Telegram, artifacts attached; never fails the job |
| [`pick-runner`](pick-runner/action.yml) | chooses the runner by free capacity |
| [`public-sync`](public-sync/action.yml) | publishes a private repo to a public mirror as one-commit PRs, behind a leak scanner |
| [`s3-cache`](s3-cache/action.yml) | dependency archives on S3 (currently switched off) |
| [`ambiente`](ambiente/ambiente.py) | runs a project's tests on any Linux machine: requirements declared in `ambiente.toml`, pinned uv, Python, Node and Flutter, disposable Postgres, Garage and OpenBao ([format, in Italian](README.it.md#ambiente-i-test-su-qualunque-macchina)) |
| [`bin/ci-batch`](bin/ci-batch) | launches several builds of the org at once |

Sibling repositories that use this kit as reusable workflows, one per stack:
[flutter-ci](https://github.com/GabryXnLab/flutter-ci),
[expo-ci](https://github.com/GabryXnLab/expo-ci),
[desktop-ci](https://github.com/GabryXnLab/desktop-ci),
[android-ci](https://github.com/GabryXnLab/android-ci).

Full reference (inputs, outputs, shared-cache rules) is in the Italian [README.it.md](README.it.md).
Agent-facing documentation is in Italian too: [`CLAUDE.md`](CLAUDE.md) and [`docs/`](docs/).

## Checks

```bash
python3 -c "import yaml,glob; [yaml.safe_load(open(f)) for f in glob.glob('*/action.yml')]"
python3 -B -m unittest discover -s pick-runner/tests
python3 -B -m unittest public-sync/test_sync.py
bash s3-cache/tests/test.sh
bash -n bin/ci-batch && bash -n notify/notify.sh && shellcheck notify/notify.sh
```

## Verification

Run on the owner's ARM64 host (aarch64, 4 CPU), 2026-12-12:

- Clone of the repo into a temporary folder, then the checks in "Checks" above: YAML of all actions parses,
  `pick-runner` 38 tests OK, `public-sync` 10 tests OK, `s3-cache` tests OK, `bash -n` and `shellcheck` clean.
- The Box64 launcher produced by `x86-64` ran `hermesc` and gave output identical to QEMU 10 (see "Reproduce it").
- Bootstrap from an empty `$HOME` (the step of `x86-64/action.yml` run as a plain script, with the action's
  default inputs): succeeded: Box64 v0.4.4 compiled and QEMU 10 downloaded and SHA-256 checked, both under that empty home,
  the launcher ran `hermesc` with output identical to QEMU. It took 39 minutes here only because the host was at
  load ~20 on 4 CPU; the action's own estimate for an idle machine is about 6 minutes.
- **Not verified:** a GitHub Actions run on a third-party runner (it needs a runner outside the org), and the
  headline 316 s / 46 s figures (private inputs).

## Status and limits

- In daily use by the owner's projects on one 4-CPU ARM64 machine; `@main` is live for all callers.
- Box64 behaviour was measured on that host only. Other CPUs, other Box64 builds and other x86-64 tools
  are not covered; test them under load before trusting them.
- Some actions assume the owner's runner layout (cache folders, runner labels); those are marked above.
- The remote build cache (`s3-cache`, `setup` `remote_cache`) is switched off: the bucket was removed to save cost.

## License

[Apache 2.0](LICENSE).
