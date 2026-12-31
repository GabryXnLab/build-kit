#!/usr/bin/env python3
"""Ciò che i test di un progetto chiedono alla macchina, dichiarato in `ambiente.toml`. Formato e uso: README.it.md §ambiente.

    ambiente.py verifica                  elenca tutto ciò che manca, con il rimedio; esce 1
    ambiente.py prepara                   installa ciò che manca (apt da root o con sudo; binari e strumenti con sha256 fissato)
    ambiente.py esegui [-- comando]       avvia i servizi, esporta le variabili, esegue, spegne tutto; esce col codice del comando

Un file solo e sola libreria standard: si copia su qualunque macchina Linux con Python 3.11 o successivo.
"""
import hashlib
import json
import os
import platform
import re
import resource
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.request
from pathlib import Path

NON_PRONTO = 90  # `esegui`: la macchina non è pronta, il comando non è partito
ATTESA_S = 60
# (tipo, versione, architettura): indirizzo, sha256 del file scaricato, eseguibile dentro l'archivio
BINARI = {
    ("garage", "2.5.0", "aarch64"): ("https://garagehq.deuxfleurs.fr/_releases/v2.5.0/aarch64-unknown-linux-musl/garage",
                                     "69b6040cef428b993500c17dd0d0c1240acf2f3f667b9b05ceba4b9660db4e8c", None),
    ("garage", "2.5.0", "x86_64"): ("https://garagehq.deuxfleurs.fr/_releases/v2.5.0/x86_64-unknown-linux-musl/garage",
                                    "2ff667286217cd73ebcb1c03af993822365000441dfe31a80cb64c5189a9dea8", None),
    ("openbao", "2.7.2", "aarch64"): ("https://github.com/openbao/openbao/releases/download/v2.7.2/openbao_2.7.2_linux_arm64.tar.gz",
                                      "5b97bf816fa820e5e521abec1db19c6161fcca2f666cf4a84e335089c0e83edd", "bao"),
    ("openbao", "2.7.2", "x86_64"): ("https://github.com/openbao/openbao/releases/download/v2.7.2/openbao_2.7.2_linux_amd64.tar.gz",
                                     "582b1f3c2fdc5afd443b2d57a225ef654de75adea609fdb66731fd582a9cbc96", "bao"),
}
PBS = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-"
# (strumento, versione, architettura): indirizzo, sha256 dell'archivio, cartella degli eseguibili dentro l'archivio
STRUMENTI = {
    ("uv", "0.14.0", a): (f"https://github.com/astral-sh/uv/releases/download/0.14.0/uv-{a}-unknown-linux-gnu.tar.gz",
                          h, f"uv-{a}-unknown-linux-gnu")
    for a, h in (("aarch64", "8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef"),
                 ("x86_64", "5ef099434875a9c9178db4c6d058b829f9b0619aaf9258ee38dec848acc216b9"))
} | {
    ("python", v, a): (f"{PBS}{intera}%2B20261215-{a}-unknown-linux-gnu-install_only_stripped.tar.gz", h, "python/bin")
    for v, intera, a, h in (
        ("3.12", "3.12.16", "aarch64", "377068f63325422b75679c9c1b3f9a73d5630ea545b289cfe4bc6b969dfd1c20"),
        ("3.12", "3.12.16", "x86_64", "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad"),
        ("3.13", "3.13.18", "aarch64", "6ba18019c976442543df14609e3c8d32943a85dff417900cea3fc9290a61748d"),
        ("3.13", "3.13.18", "x86_64", "ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7"))
} | {
    ("node", v, a): (f"https://nodejs.org/dist/v{intera}/node-v{intera}-linux-{suo}.tar.xz", h, f"node-v{intera}-linux-{suo}/bin")
    for v, intera, a, suo, h in (
        ("20", "20.20.2", "aarch64", "arm64", "73093db209e4e9e09dd7d15a47aeaab1b74833830df03efa5f942a1122c5fa71"),
        ("20", "20.20.2", "x86_64", "x64", "df770b2a6f130ed8627c9782c988fda9669fa23898329a61a871e32f965e007d"),
        ("22", "22.24.0", "aarch64", "arm64", "2c80687029b236cb3db838be270e061391b6cee0bf32ac9aa303a3f15c405152"),
        ("22", "22.24.0", "x86_64", "x64", "d97f6cf3dcda8aac8401ffc168b0e6b6debb387a10816752e40e4bc88de33fa2"),
        ("24", "24.24.0", "aarch64", "arm64", "1d72b6c0f94bed300f455af7a57c373b1b899cf6768c51176b336a200db5de31"),
        ("24", "24.24.0", "x86_64", "x64", "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17"))
} | {
    # Flutter non pubblica un SDK Linux per aarch64
    ("flutter", "3.47.4", "x86_64"): ("https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/"
                                      "flutter_linux_3.47.4-stable.tar.xz",
                                      "5b45f0ceda99b9bebdc873e7e69f6450aeb4c30f454b505e2e62fc9255a907d3", "flutter/bin"),
}
# chiavi proprie, versione predefinita e segnaposto di ogni tipo di servizio
TIPI = {
    "postgres": ({"parametri": dict}, "18", ("porta", "password")),
    "garage": ({}, "2.5.0", ("endpoint", "regione", "bucket", "chiave", "segreto")),
    "openbao": ({"chiavi": list}, "2.7.2", ("endpoint", "token")),
}


class Errore(Exception):
    pass


# --- prove che chiedono ciò che una macchina in affitto può non avere

def _cgroup_proprio() -> bool:
    try:
        return any(r.startswith("0::") and r != "0::/" for r in Path("/proc/self/cgroup").read_text().splitlines())
    except OSError:
        return False


CAPACITA = {
    "cgroup": ("un cgroup v2 proprio", _cgroup_proprio),
    "render": ("un nodo di render", lambda: any(os.access(n, os.R_OK | os.W_OK) for n in Path("/dev/dri").glob("renderD*"))),
}


def non_qui(conf: dict) -> tuple[str, list[str]]:
    """Filtro di nextest che toglie le sole prove impossibili su questa macchina, e una riga per capacità mancante."""
    tolte, righe = [], []
    for k, prove in conf.get("chiedono", {}).items():
        nome, presente = CAPACITA[k]
        if not presente():
            tolte += prove
            righe.append(f"{len(prove)} non eseguiti qui, manca {nome}: {', '.join(prove)}")
    filtro = " | ".join("(binary_id({}) & test(={}))".format(*p.split()) for p in tolte)
    return f"not ({filtro})" if filtro else "all()", righe


# --- dichiarazione

def _chiavi(tabella: dict, ammesse: dict, dove: str) -> None:
    for k, v in tabella.items():
        if k not in ammesse:
            raise Errore(f"{dove}: chiave ignota «{k}» (ammesse: {', '.join(ammesse)})")
        if not isinstance(v, ammesse[k]) or isinstance(v, bool):
            raise Errore(f"{dove}: «{k}» deve essere {ammesse[k].__name__}")


def _testi(tabella: dict, dove: str) -> None:
    for k, v in tabella.items():
        if not isinstance(v, str) or not v:
            raise Errore(f"{dove}: «{k}» deve essere un testo")


def _modelli(servizio: dict) -> dict:
    """{variabile: righe} di `esporta` e `file`."""
    return {**{k: [v] for k, v in servizio.get("esporta", {}).items()}, **servizio.get("file", {})}


def leggi(testo: str) -> dict:
    try:
        conf = tomllib.loads(testo)
    except tomllib.TOMLDecodeError as e:
        raise Errore(f"ambiente.toml: {e}") from None
    _chiavi(conf, {"comando": str, "minuti": int, "macchina": str, "kernel": str, "memlock": int, "programmi": dict, "librerie": dict,
                   "strumenti": dict, "fratelli": dict,
                   "servizi": dict, "chiedono": dict}, "ambiente.toml")
    _chiavi(conf.get("chiedono", {}), {k: list for k in CAPACITA}, "[chiedono]")
    for k, prove in conf.get("chiedono", {}).items():
        if not prove or not all(isinstance(v, str) and re.fullmatch(r"[\w-]+(::[\w-]+)? [\w:]+", v) for v in prove):
            raise Errore(f"[chiedono]: «{k}» vuole nomi interi come li scrive nextest, \"crate::binario modulo::prova\"")
    if not re.fullmatch(r"\d+(\.\d+)*", conf.get("kernel", "0")):
        raise Errore("ambiente.toml: «kernel» deve essere come \"5.3\"")
    if conf.get("memlock", 1) < 1:
        raise Errore("ambiente.toml: «memlock» è in MiB, almeno 1")
    _testi(conf.get("programmi", {}), "[programmi]")
    _testi(conf.get("librerie", {}), "[librerie]")
    _testi(conf.get("fratelli", {}), "[fratelli]")
    _testi(conf.get("strumenti", {}), "[strumenti]")
    for nome, versione in conf.get("strumenti", {}).items():
        if note := sorted({v for n, v, _ in STRUMENTI if n == nome}):
            if versione not in note:
                raise Errore(f"[strumenti]: {nome} {versione} non previsto (noti: {', '.join(note)})")
        else:
            raise Errore(f"[strumenti]: «{nome}» ignoto (noti: {', '.join(sorted({n for n, _, _ in STRUMENTI}))})")
    for k, v in conf.get("fratelli", {}).items():
        if v.startswith("/") or ".." in v.split("/"):
            raise Errore(f"[fratelli]: «{k}» deve essere \"<repo>/<percorso>\"")
    viste = list(conf.get("fratelli", {}))
    for nome, s in conf.get("servizi", {}).items():
        dove = f"[servizi.{nome}]"
        if not isinstance(s, dict) or s.get("tipo") not in TIPI:
            raise Errore(f"{dove}: «tipo» deve essere uno fra {', '.join(TIPI)}")
        proprie, versione, segnaposto = TIPI[s["tipo"]]
        _chiavi(s, {"tipo": str, "versione": str, "esporta": dict, "file": dict, **proprie}, dove)
        s.setdefault("versione", versione)
        note = {v for t, v, _ in BINARI if t == s["tipo"]}
        if note and s["versione"] not in note or not re.fullmatch(r"[\d.]+", s["versione"]):
            raise Errore(f"{dove}: versione {s['versione']} non prevista (note: {', '.join(note) or 'solo il numero, es. 18'})")
        _testi(s.get("esporta", {}), dove)
        if not all(re.fullmatch(r"[\w-]+", str(c)) for c in s.get("chiavi", [])):
            raise Errore(f"{dove}: «chiavi» sono nomi di lettere, cifre e trattini")
        for variabile, righe in _modelli(s).items():
            if not isinstance(righe, list):
                raise Errore(f"{dove}: «{variabile}» deve essere un elenco di righe")
            for riga in righe:
                try:
                    str(riga).format(**dict.fromkeys(segnaposto, ""))
                except (KeyError, IndexError, ValueError):
                    raise Errore(f"{dove}: segnaposto sbagliato in «{riga}» (ammessi: {{{'}, {'.join(segnaposto)}}})") from None
        if not _modelli(s):
            raise Errore(f"{dove}: senza «esporta» né «file» nessuno saprebbe dov'è")
        viste += _modelli(s)
    if doppie := {v for v in viste if viste.count(v) > 1}:
        raise Errore(f"ambiente.toml: variabile dichiarata due volte: {', '.join(doppie)}")
    return conf


def _servizi(conf: dict) -> dict:
    """Quelli da avviare: se le sue variabili sono già nell'ambiente, il servizio c'è già."""
    scelti = {}
    for nome, s in conf.get("servizi", {}).items():
        presenti = {v: bool(os.environ.get(v)) for v in _modelli(s)}
        if any(presenti.values()) and not all(presenti.values()):
            raise Errore(f"[servizi.{nome}]: impostate solo in parte: {', '.join(v for v, c in presenti.items() if not c)} manca")
        if not any(presenti.values()):
            scelti[nome] = s
    return scelti


# --- ciò che c'è e ciò che manca

def _radice_fratelli() -> Path:
    """La cartella che contiene i nostri repo: quella del repo principale, anche da un worktree."""
    if data := os.environ.get("AMBIENTE_FRATELLI"):
        return Path(data)
    r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True)
    return Path(r.stdout.strip()).parent.parent if r.returncode == 0 else Path.cwd().parent


def _fratelli(conf: dict) -> dict[str, Path]:
    return {k: _radice_fratelli() / v for k, v in conf.get("fratelli", {}).items() if not os.environ.get(k)}


def _cartelle_binari() -> list[Path]:
    utente = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ambiente"
    return [Path("/usr/local/lib/ambiente"), *([utente] if os.geteuid() else [])]


def _binario(s: dict) -> Path | None:
    nome = f"{s['tipo']}-{s['versione']}"
    return next((c / nome for c in _cartelle_binari() if (c / nome).exists()), None)


def _strumento(nome: str, versione: str) -> tuple[str, str, Path | None]:
    """(indirizzo, sha256, cartella degli eseguibili se già installato)."""
    if not (voce := STRUMENTI.get((nome, versione, platform.machine()))):
        raise Errore(f"{nome} {versione}: nessun archivio per {platform.machine()}; usa un'altra macchina")
    url, atteso, interna = voce
    # l'impronta nel nome: se il kit cambia archivio, quello vecchio non vale più
    casa = f"{nome}-{versione}-{atteso[:8]}"
    return url, atteso, next((c / casa / interna for c in _cartelle_binari() if (c / casa).exists()), None)


def _postgres(versione: str) -> Path | None:
    """La cartella dei binari di quella versione maggiore: quella di Debian, o quella del PATH."""
    if (debian := Path(f"/usr/lib/postgresql/{versione}/bin")).joinpath("initdb").exists():
        return debian
    if trovato := shutil.which("postgres"):
        r = subprocess.run([trovato, "--version"], capture_output=True, text=True)
        if re.search(rf"\) {re.escape(versione)}\b", r.stdout):
            return Path(trovato).resolve().parent
    return None


def _librerie(conf: dict) -> dict[str, str]:
    """{modulo pkg-config: pacchetti} di quelle assenti; senza pkg-config mancano tutte."""
    pc = shutil.which("pkg-config")
    return {m: p for m, p in conf.get("librerie", {}).items()
            if not pc or subprocess.run([pc, "--exists", m], capture_output=True).returncode}


def _memlock(conf: dict, limite: int) -> bool:
    """Se `limite` (RLIMIT_MEMLOCK in byte) copre quello dichiarato."""
    return limite == resource.RLIM_INFINITY or limite >= conf.get("memlock", 0) * 2**20


def mancanze(conf: dict) -> tuple[list[str], list[str]]:
    """Ciò che `prepara` sa installare e ciò che no."""
    installabili, altre = [], []
    for comando, pacchetto in conf.get("programmi", {}).items():
        if not shutil.which(comando):
            installabili.append(f"{comando}: non è nel PATH; apt install {pacchetto}")
    for modulo, pacchetti in _librerie(conf).items():
        installabili.append(f"{modulo}: pkg-config non la trova; apt install {pacchetti}")
    for nome, s in _servizi(conf).items():
        if not (_postgres(s["versione"]) if s["tipo"] == "postgres" else _binario(s)):
            installabili.append(f"{s['tipo']} {s['versione']}: serve a [servizi.{nome}]; ambiente.py prepara")
    for nome, versione in conf.get("strumenti", {}).items():
        try:
            if not _strumento(nome, versione)[2]:
                installabili.append(f"{nome} {versione}: serve a [strumenti]; ambiente.py prepara")
        except Errore as e:
            altre.append(str(e))
    for variabile, percorso in _fratelli(conf).items():
        if not percorso.exists():
            altre.append(f"{variabile}: manca {percorso}; clona il repo lì accanto o imposta la variabile")
    numeri = lambda v: [int(n) for n in re.findall(r"\d+", v)[:3]]  # noqa: E731
    if numeri(platform.release()) < numeri(conf.get("kernel", "0")):
        altre.append(f"kernel {platform.release()}: serve almeno {conf['kernel']}; usa un'altra macchina")
    if not _memlock(conf, massimo := resource.getrlimit(resource.RLIMIT_MEMLOCK)[1]):
        altre.append(f"memoria bloccabile: RLIMIT_MEMLOCK arriva a {massimo // 1024} KiB, servono {conf['memlock']} MiB; "
                     "alza il limite o usa un'altra macchina")
    return installabili, altre


# --- preparazione

def _da_root(*comando: str, dati: str | None = None) -> None:
    if os.geteuid():
        comando = ("sudo", "-n", *comando)
    try:
        r = subprocess.run(comando, input=dati, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise Errore(f"{e.filename} non c'è: serve Debian o Ubuntu, da root o con sudo") from None
    if r.returncode:
        raise Errore(f"{shlex.join(comando)}\n{(r.stdout + r.stderr).strip()[-1500:]}")


def _apt(*pacchetti: str) -> None:
    _da_root("env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-qq", "-y", "--no-install-recommends", *pacchetti)


def _scarica(url: str, dest: Path) -> None:
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
    except OSError as e:
        raise Errore(f"{url}: {e}") from None


def _installa_postgres(versioni: set[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="ambiente-") as t:
        _scarica("https://www.postgresql.org/media/keys/ACCC4CF8.asc", Path(t) / "chiave")
        chiave = (Path(t) / "chiave").read_text()
    codice = platform.freedesktop_os_release()["VERSION_CODENAME"]
    _da_root("tee", "/usr/share/keyrings/ambiente-pgdg.asc", dati=chiave)
    _da_root("tee", "/etc/apt/sources.list.d/ambiente-pgdg.list", dati="deb [signed-by=/usr/share/keyrings/ambiente-pgdg.asc] "
             f"https://apt.postgresql.org/pub/repos/apt {codice}-pgdg main\n")
    _da_root("apt-get", "update", "-qq")
    _apt("postgresql-common")
    # niente cluster di sistema: si usano solo i binari
    _da_root("sed", "-ri", r"s/^#?\s*create_main_cluster\b.*/create_main_cluster = false/", "/etc/postgresql-common/createcluster.conf")
    _apt(*(f"postgresql-{v}" for v in versioni))


def _scarica_fissato(url: str, atteso: str, dest: Path) -> None:
    """Scarica e confronta l'impronta: prima di quella il file non si apre."""
    _scarica(url, dest)
    with open(dest, "rb") as f:
        trovato = hashlib.file_digest(f, "sha256").hexdigest()
    if trovato != atteso:
        raise Errore(f"{url}: sha256 {trovato}, atteso {atteso}")


def _installa_strumento(nome: str, versione: str) -> None:
    url, atteso, presente = _strumento(nome, versione)
    if presente:
        return
    cartella = _cartelle_binari()[-1]
    cartella.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".scarico-", dir=cartella) as t:
        scaricato, albero = Path(t) / "scaricato", Path(t) / "albero"
        _scarica_fissato(url, atteso, scaricato)
        albero.mkdir()
        # `tar` di sistema: conserva i collegamenti ed è molto più svelto di tarfile sull'SDK di Flutter
        r = subprocess.run(["tar", "-xf", scaricato, "-C", albero, "--no-same-owner"], capture_output=True, text=True)
        if r.returncode:
            raise Errore(f"{url}: non si estrae: {r.stderr.strip()[-500:]}")
        scaricato.unlink()
        if nome == "node":  # pnpm e yarn, alla versione che il progetto fissa in `packageManager`
            bin = albero / STRUMENTI[nome, versione, platform.machine()][2]
            r = subprocess.run([bin / "corepack", "enable", "--install-directory", bin], capture_output=True, text=True,
                               env={**os.environ, "PATH": f"{bin}{os.pathsep}{os.environ['PATH']}"})
            if r.returncode:
                raise Errore(f"corepack enable: {(r.stdout + r.stderr).strip()[-500:]}")
        if nome == "flutter" and not os.geteuid():
            # scrive dentro il proprio SDK: installato da root, lo userà un altro utente
            subprocess.run(["chmod", "-R", "a+rwX", albero], check=True)
        albero.chmod(0o755)
        albero.rename(cartella / f"{nome}-{versione}-{atteso[:8]}")


def _installa_binario(tipo: str, versione: str) -> None:
    voce = BINARI.get((tipo, versione, platform.machine()))
    if not voce:
        raise Errore(f"{tipo} {versione}: nessun binario per {platform.machine()}")
    url, atteso, interno = voce
    cartella = _cartelle_binari()[-1]
    cartella.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".scarico-", dir=cartella) as t:
        scaricato = Path(t) / "scaricato"
        _scarica_fissato(url, atteso, scaricato)
        if interno:
            with tarfile.open(scaricato) as tar, open(Path(t) / interno, "wb") as f:
                shutil.copyfileobj(tar.extractfile(interno), f)
            scaricato = Path(t) / interno
        scaricato.chmod(0o755)
        scaricato.replace(cartella / f"{tipo}-{versione}")


def prepara(conf: dict) -> list[str]:
    """Installa e restituisce ciò che manca ancora."""
    pacchetti = [p for c, ps in conf.get("programmi", {}).items() if not shutil.which(c) for p in ps.split()]
    pacchetti += [p for ps in _librerie(conf).values() for p in ps.split()]
    if pacchetti:
        _da_root("apt-get", "update", "-qq")
        _apt(*pacchetti)
    for nome, versione in conf.get("strumenti", {}).items():
        _installa_strumento(nome, versione)
    servizi = _servizi(conf).values()
    if postgres := {s["versione"] for s in servizi if s["tipo"] == "postgres" and not _postgres(s["versione"])}:
        _installa_postgres(postgres)
    for tipo, versione in {(s["tipo"], s["versione"]) for s in servizi if s["tipo"] != "postgres" and not _binario(s)}:
        _installa_binario(tipo, versione)
    return sum(mancanze(conf), [])


# --- servizi usa e getta: ognuno restituisce il processo e i valori dei segnaposto

def _porte(n: int) -> list[int]:
    prese = [socket.create_server(("127.0.0.1", 0)) for _ in range(n)]
    porte = [p.getsockname()[1] for p in prese]
    for p in prese:
        p.close()
    return porte


def _avvia(comando: list, registro: Path, accesi: list, spegni=signal.SIGTERM, **ambiente) -> None:
    with open(registro, "wb") as f:
        # sessione propria: il Ctrl-C del terminale deve fermare prima i test, poi i servizi
        p = subprocess.Popen(comando, stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True, cwd=registro.parent,
                             env={**os.environ, **ambiente})
    accesi.append((p, spegni))


def _attendi(pronto, registro: Path, accesi: list) -> None:
    fine = time.monotonic() + ATTESA_S
    while not pronto():
        if accesi[-1][0].poll() is not None or time.monotonic() > fine:
            coda = "\n".join(registro.read_text(errors="replace").splitlines()[-15:])
            raise Errore(f"{registro.stem} non è partito:\n{coda}")
        time.sleep(0.1)


def _http(url: str, corpo: dict | None = None, **intestazioni) -> dict:
    richiesta = urllib.request.Request(url, None if corpo is None else json.dumps(corpo).encode(), intestazioni)
    # senza proxy: è la macchina stessa
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(richiesta, timeout=10) as r:
        testo = r.read()
    return json.loads(testo) if testo.startswith(b"{") else {}


def _risponde(url: str) -> bool:
    try:
        _http(url)
        return True
    except OSError:
        return False


def _avvia_postgres(s: dict, t: Path, accesi: list) -> dict:
    binari, (porta,), password = _postgres(s["versione"]), _porte(1), secrets.token_hex(16)
    (t / "password").write_text(password)
    r = subprocess.run([binari / "initdb", "-D", t / "dati", "-U", "postgres", "--auth=scram-sha-256", f"--pwfile={t / 'password'}",
                        "-E", "UTF8", "--locale=C.UTF-8", "--no-sync"], capture_output=True, text=True)
    if r.returncode:
        raise Errore(f"initdb: {r.stderr.strip()[-1500:]}")
    # i dati si buttano: senza fsync i test vanno più veloci
    parametri = {"max_connections": 300, "fsync": "off", "full_page_writes": "off", **s.get("parametri", {}),
                 "listen_addresses": "127.0.0.1", "port": porta, "unix_socket_directories": ""}
    opzioni = [x for k, v in parametri.items() for x in ("-c", f"{k}={str(v).lower() if isinstance(v, bool) else v}")]
    _avvia([binari / "postgres", "-D", t / "dati", *opzioni], t / "postgres.log", accesi, spegni=signal.SIGINT)
    _attendi(lambda: subprocess.run([binari / "pg_isready", "-q", "-h", "127.0.0.1", "-p", str(porta)]).returncode == 0,
             t / "postgres.log", accesi)
    return {"porta": porta, "password": password}


def _avvia_garage(s: dict, t: Path, accesi: list) -> dict:
    s3, rpc, admin = _porte(3)
    chiave, segreto = "GK" + secrets.token_hex(12), secrets.token_hex(32)
    (t / "garage.toml").write_text(f'''metadata_dir = "{t}/meta"
data_dir = "{t}/dati"
db_engine = "sqlite"
replication_factor = 1
rpc_bind_addr = "127.0.0.1:{rpc}"
rpc_public_addr = "127.0.0.1:{rpc}"
rpc_secret = "{secrets.token_hex(32)}"
[s3_api]
s3_region = "garage"
api_bind_addr = "127.0.0.1:{s3}"
root_domain = ".s3.garage.localhost"
[admin]
api_bind_addr = "127.0.0.1:{admin}"
''')
    _avvia([_binario(s), "-c", t / "garage.toml", "server", "--single-node", "--default-bucket"], t / "garage.log", accesi,
           GARAGE_DEFAULT_ACCESS_KEY=chiave, GARAGE_DEFAULT_SECRET_KEY=segreto, GARAGE_DEFAULT_BUCKET="prova")
    _attendi(lambda: _risponde(f"http://127.0.0.1:{admin}/health"), t / "garage.log", accesi)
    return {"endpoint": f"http://127.0.0.1:{s3}", "regione": "garage", "bucket": "prova", "chiave": chiave, "segreto": segreto}


def _avvia_openbao(s: dict, t: Path, accesi: list) -> dict:
    (porta,), radice = _porte(1), secrets.token_hex(16)
    endpoint = f"http://127.0.0.1:{porta}"
    _avvia([_binario(s), "server", "-dev", "-dev-no-store-token", f"-dev-listen-address=127.0.0.1:{porta}"], t / "openbao.log",
           accesi, BAO_DEV_ROOT_TOKEN_ID=radice, HOME=str(t))
    _attendi(lambda: _risponde(f"{endpoint}/v1/sys/health"), t / "openbao.log", accesi)
    chiedi = lambda percorso, corpo: _http(f"{endpoint}/v1/{percorso}", corpo, **{"X-Vault-Token": radice})  # noqa: E731
    chiedi("sys/mounts/transit", {"type": "transit"})
    regole = ['path "auth/token/lookup-self" { capabilities = ["read"] }', 'path "auth/token/renew-self" { capabilities = ["update"] }']
    for c in s.get("chiavi", []):
        chiedi(f"transit/keys/{c}", {"type": "aes256-gcm96"})
        regole += [f'path "transit/{verbo}/{c}" {{ capabilities = ["update"] }}' for verbo in ("encrypt", "decrypt")]
    chiedi("sys/policies/acl/ambiente", {"policy": "\n".join(regole)})
    # il token vede solo quelle chiavi: i test possono provare anche il rifiuto sulle altre
    token = chiedi("auth/token/create-orphan", {"policies": ["ambiente"], "period": "24h", "no_default_policy": True})
    return {"endpoint": endpoint, "token": token["auth"]["client_token"]}


def esegui(conf: dict, comando: list[str]) -> int:
    servizi = _servizi(conf)
    voci = sum(mancanze(conf), [])
    if not os.geteuid() and any(s["tipo"] == "postgres" for s in servizi.values()):
        voci.append("postgres: non parte da root; lancia `esegui` come utente normale")
    if voci:
        print("\n".join(f"ambiente: manca {v}" for v in voci), file=sys.stderr)
        return NON_PRONTO

    def ferma(segnale, _):
        raise SystemExit(128 + segnale)
    segnali = [s for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP) if signal.getsignal(s) != signal.SIG_IGN]
    for s in segnali:
        signal.signal(s, ferma)
    morbido, duro = resource.getrlimit(resource.RLIMIT_MEMLOCK)
    if not _memlock(conf, morbido):
        resource.setrlimit(resource.RLIMIT_MEMLOCK, (conf["memlock"] * 2**20, duro))
    accesi, figlio = [], None
    with tempfile.TemporaryDirectory(prefix="ambiente-", ignore_cleanup_errors=True) as t:
        try:
            ambiente = {k: str(v) for k, v in _fratelli(conf).items()}
            ambiente["AMBIENTE_QUI"], assenti = non_qui(conf)
            if strumenti := [str(_strumento(*s)[2]) for s in conf.get("strumenti", {}).items()]:
                ambiente["PATH"] = os.pathsep.join([*strumenti, os.environ.get("PATH", os.defpath)])
            for nome, s in servizi.items():
                cartella = Path(t) / nome
                cartella.mkdir(mode=0o700)
                valori = {"postgres": _avvia_postgres, "garage": _avvia_garage, "openbao": _avvia_openbao}[s["tipo"]](s, cartella, accesi)
                ambiente |= {k: v.format(**valori) for k, v in s.get("esporta", {}).items()}
                for k, righe in s.get("file", {}).items():
                    (cartella / f"{k}.env").write_text("".join(str(r).format(**valori) + "\n" for r in righe))
                    ambiente[k] = str(cartella / f"{k}.env")
            figlio = subprocess.Popen(comando, env={**os.environ, **ambiente}, process_group=0)
            codice = figlio.wait()
            for riga in assenti:  # in fondo, dove si legge: un verde parziale non deve passare per intero
                print(f"ambiente: {riga}", flush=True)
            return codice if codice >= 0 else 128 - codice
        finally:
            for s in segnali:
                signal.signal(s, signal.SIG_IGN)
            if figlio and figlio.returncode is None:
                _spegni(figlio, signal.SIGTERM, gruppo=True)
            for p, segnale in reversed(accesi):
                _spegni(p, segnale)


def _spegni(p: subprocess.Popen, segnale: int, gruppo: bool = False) -> None:
    try:
        os.killpg(p.pid, segnale) if gruppo else p.send_signal(segnale)
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass
    except ProcessLookupError:
        return
    try:
        os.killpg(p.pid, signal.SIGKILL)  # chi è rimasto del suo gruppo
    except ProcessLookupError:
        pass
    p.wait()


def principale(argv: list[str]) -> int:
    if not argv or argv[0] not in ("verifica", "prepara", "esegui") or (len(argv) > 1 and (argv[0] != "esegui" or argv[1] != "--")):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        file = Path("ambiente.toml")
        conf = leggi(file.read_text(encoding="utf-8")) if file.exists() else {}
        if argv[0] == "esegui":
            comando = argv[2:] or ([conf["comando"]] if "comando" in conf else [])
            if not comando:
                raise Errore("nessun comando: né dopo `--` né in ambiente.toml")
            return esegui(conf, ["bash", "-eo", "pipefail", "-c", comando[0]] if len(comando) == 1 else comando)
        voci = prepara(conf) if argv[0] == "prepara" else sum(mancanze(conf), [])
        print("\n".join(f"ambiente: manca {v}" for v in voci) or "ambiente: pronto")
        return 1 if voci else 0
    except (Errore, OSError) as e:
        print(f"ambiente: {e}", file=sys.stderr)
        return NON_PRONTO if argv[0] == "esegui" else 1


if __name__ == "__main__":
    sys.exit(principale(sys.argv[1:]))
