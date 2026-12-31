"""Contratto di `ambiente.toml` e comportamento di `esegui`, senza rete né servizi veri (quelli: servizi.sh)."""
import hashlib
import os
import platform
import resource
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

KIT = Path(__file__).resolve().parent.parent / "ambiente.py"
sys.path.insert(0, str(KIT.parent))
import ambiente  # noqa: E402

PG = '[servizi.pg]\ntipo = "postgres"\nesporta = { PROVA_PG = "postgres://postgres:{password}@127.0.0.1:{porta}/postgres" }\n'


class Dichiarazione(unittest.TestCase):
    def test_accetta_il_contratto_intero(self):
        conf = ambiente.leggi('comando = "true"\nminuti = 20\nmacchina = "arm"\nkernel = "5.3"\n[programmi]\nzip = "zip"\n'
                              '[fratelli]\nVETTORI = "altro/vettori"\n' + PG +
                              '[servizi.s3]\ntipo = "garage"\nfile = { PROVA_S3 = ["URL={endpoint}", "B={bucket}"] }\n'
                              '[servizi.v]\ntipo = "openbao"\nchiavi = ["prova"]\nesporta = { T = "{token}" }\n')
        self.assertEqual(("18", "2.5.0"), (conf["servizi"]["pg"]["versione"], conf["servizi"]["s3"]["versione"]))

    def test_rifiuta_gli_errori_di_scrittura(self):
        for testo, atteso in {
            'comandi = "x"': "chiave ignota", 'minuti = "20"': "int", 'kernel = "nuovo"': "kernel", 'memlock = 0': "MiB",
            '[programmi]\nzip = 1': "testo", '[fratelli]\nX = "../fuori"': "fratelli",
            '[servizi.a]\ntipo = "mysql"': "tipo", '[servizi.a]\ntipo = "garage"': "nessuno saprebbe",
            '[servizi.a]\ntipo = "garage"\nversione = "9"\nesporta = { X = "{endpoint}" }': "non prevista",
            '[servizi.a]\ntipo = "garage"\nchiavi = ["x"]\nesporta = { X = "{endpoint}" }': "chiave ignota",
            PG.replace("{porta}", "{port}"): "segnaposto", '[fratelli]\nPROVA_PG = "a/b"\n' + PG: "due volte",
        }.items():
            with self.subTest(testo), self.assertRaisesRegex(ambiente.Errore, atteso):
                ambiente.leggi(testo)

    def test_ogni_versione_ha_le_due_architetture(self):
        for tipo, versione, _ in ambiente.BINARI:
            for arch in ("aarch64", "x86_64"):
                self.assertRegex(ambiente.BINARI[tipo, versione, arch][1], "^[0-9a-f]{64}$")

    def test_variabile_presente_vince(self):
        conf = ambiente.leggi(PG + '[fratelli]\nVETTORI = "manca/davvero"\n')
        with mock.patch.dict(os.environ, {"PROVA_PG": "postgres://mio", "VETTORI": "/miei"}):
            self.assertEqual(({}, ([], [])), (ambiente._servizi(conf), ambiente.mancanze(conf)))

    def test_variabili_impostate_a_metà(self):
        conf = ambiente.leggi('[servizi.s]\ntipo = "garage"\nesporta = { AA = "{endpoint}", BB = "{chiave}" }')
        with mock.patch.dict(os.environ, {"AA": "x"}), self.assertRaisesRegex(ambiente.Errore, "BB manca"):
            ambiente._servizi(conf)


class Comandi(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name) / "progetto"
        self.dir.mkdir()

    def lancia(self, *argomenti, toml=None, **ambiente_extra):
        if toml is not None:
            (self.dir / "ambiente.toml").write_text(toml)
        return subprocess.run([sys.executable, "-B", KIT, *argomenti], cwd=self.dir, capture_output=True, text=True,
                              env={**os.environ, **ambiente_extra})

    def test_libreria_assente_si_dichiara(self):
        r = self.lancia("verifica", toml='[librerie]\nnon-esiste-mai = "pacco-dev"\n')
        self.assertEqual(1, r.returncode, r.stdout + r.stderr)
        self.assertIn("apt install pacco-dev", r.stdout)

    def test_programma_fuori_dal_path_col_percorso_intero(self):
        server = self.dir / "sftp-server"
        toml = f'[programmi]\n"{server}" = "openssh-sftp-server"\n'
        self.assertIn("apt install openssh-sftp-server", self.lancia("verifica", toml=toml).stdout)
        server.touch(0o755)
        self.assertEqual(0, self.lancia("verifica", toml=toml).returncode)

    def test_memlock_alza_il_morbido_e_rifiuta_oltre_il_duro(self):
        def limita(morbido, duro):
            return lambda: resource.setrlimit(resource.RLIMIT_MEMLOCK, (morbido, duro))
        (self.dir / "ambiente.toml").write_text('comando = "ulimit -Sl"\nmemlock = 2\n')
        for morbido, duro, atteso in ((2**16, 2**21, (0, "2048")), (2**21, 2**21, (0, "2048")),
                                      (2**16, 2**20, (ambiente.NON_PRONTO, ""))):
            with self.subTest(morbido=morbido, duro=duro):
                r = subprocess.run([sys.executable, "-B", KIT, "esegui"], cwd=self.dir, capture_output=True, text=True,
                                   preexec_fn=limita(morbido, duro))
                self.assertEqual(atteso, (r.returncode, r.stdout.strip()), r.stderr)
        self.assertIn("1024 KiB, servono 2 MiB", r.stderr)

    def test_verifica_elenca_tutto(self):
        r = self.lancia("verifica", toml='kernel = "99.1"\n[programmi]\nnon-esiste-mai = "pacco"\n[fratelli]\nVETTORI = "altro/v"\n')
        self.assertEqual((1, 3), (r.returncode, len(r.stdout.splitlines())), r.stdout + r.stderr)
        self.assertIn("apt install pacco", r.stdout)
        self.assertIn(f"{self.dir.parent}/altro/v", r.stdout)

    def test_esegui_non_parte_se_manca_qualcosa(self):
        r = self.lancia("esegui", "--", "touch partito", toml='[programmi]\nnon-esiste-mai = "pacco"')
        self.assertEqual((ambiente.NON_PRONTO, False), (r.returncode, (self.dir / "partito").exists()))

    def test_esegui_esporta_i_fratelli_e_riporta_il_codice(self):
        (self.dir.parent / "altro").mkdir()
        r = self.lancia("esegui", toml='comando = "echo $V; exit 7"\n[fratelli]\nV = "altro"\n')
        self.assertEqual((7, f"{self.dir.parent}/altro"), (r.returncode, r.stdout.strip()))

    def test_fratelli_accanto_al_repo_principale_anche_da_un_worktree(self):
        g = ["git", "-C", str(self.dir), "-c", "user.name=x", "-c", "user.email=x@x"]
        for c in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "c"], ["worktree", "add", "-q", "sotto/wt"]):
            subprocess.run([*g, *c], check=True)
        (self.dir.parent / "altro").mkdir()
        self.dir /= "sotto/wt"
        self.assertEqual(0, self.lancia("verifica", toml='[fratelli]\nV = "altro"\n').returncode)

    def test_senza_file_esegue_e_basta(self):
        self.assertEqual("ab c", self.lancia("esegui", "--", "printf", "%s", "ab c").stdout)
        self.assertEqual(ambiente.NON_PRONTO, self.lancia("esegui").returncode)

    def test_un_segnale_ferma_anche_i_nipoti(self):
        p = subprocess.Popen([sys.executable, "-B", KIT, "esegui", "--", "sleep 300 & echo $! >nipote; wait"], cwd=self.dir)
        for _ in range(100):
            if (f := self.dir / "nipote").exists() and f.read_text().strip():
                break
            time.sleep(0.05)
        p.send_signal(signal.SIGTERM)
        self.assertEqual(128 + signal.SIGTERM, p.wait(15))
        stato = Path(f"/proc/{f.read_text().strip()}/stat")
        self.assertTrue(not stato.exists() or ") Z " in stato.read_text())

    def test_prove_impossibili_qui(self):
        testo = '[chiedono]\nrender = ["a::esterni m::uno", "a::esterni m::due"]\ncgroup = ["b tre"]\n'
        conf = ambiente.leggi(testo)
        with mock.patch.dict(ambiente.CAPACITA, render=("un nodo di render", lambda: False), cgroup=("un cgroup", lambda: True)):
            filtro, righe = ambiente.non_qui(conf)
        self.assertEqual("not ((binary_id(a::esterni) & test(=m::uno)) | (binary_id(a::esterni) & test(=m::due)))", filtro)
        self.assertEqual(["2 non eseguiti qui, manca un nodo di render: a::esterni m::uno, a::esterni m::due"], righe)
        with mock.patch.dict(ambiente.CAPACITA, render=("", lambda: True), cgroup=("", lambda: True)):
            self.assertEqual(("all()", []), ambiente.non_qui(conf))
        for largo in ('render = ["dmabuf"]', 'render = ["a::esterni m::*"]', 'render = []', 'gpu = ["a b"]'):
            with self.subTest(largo), self.assertRaises(ambiente.Errore):
                ambiente.leggi("[chiedono]\n" + largo)


class Strumenti(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        sorgente = self.dir / "sorgente" / "tutto" / "bin"
        sorgente.mkdir(parents=True)
        (sorgente / "finto").write_text("#!/bin/sh\necho sono-il-finto\n")
        (sorgente / "finto").chmod(0o755)
        archivio = self.dir / "a.tar.gz"
        subprocess.run(["tar", "-czf", archivio, "-C", self.dir / "sorgente", "tutto"], check=True)
        self.sha = hashlib.sha256(archivio.read_bytes()).hexdigest()
        self.url = archivio.as_uri()
        self.casa = self.dir / "casa"
        p = mock.patch.object(ambiente, "_cartelle_binari", lambda: [self.casa])
        p.start()
        self.addCleanup(p.stop)

    def voce(self, sha, arch=None):
        return mock.patch.dict(ambiente.STRUMENTI, {("finto", "1", arch or platform.machine()): (self.url, sha, "tutto/bin")})

    def test_si_installa_e_va_davanti_al_path(self):
        with self.voce(self.sha):
            conf = ambiente.leggi('[strumenti]\nfinto = "1"\n')
            self.assertIn("finto 1", ambiente.mancanze(conf)[0][0])
            self.assertEqual([], ambiente.prepara(conf))
            uscita = self.dir / "uscita"
            self.assertEqual(0, ambiente.esegui(conf, ["bash", "-c", f"finto > {uscita}"]))
            self.assertEqual("sono-il-finto\n", uscita.read_text())

    def test_sha_sbagliato_non_si_estrae(self):
        with self.voce("0" * 64), mock.patch.object(ambiente.subprocess, "run") as estrai:
            with self.assertRaisesRegex(ambiente.Errore, "sha256"):
                ambiente._installa_strumento("finto", "1")
            estrai.assert_not_called()
        self.assertEqual([], list(self.casa.iterdir()))

    def test_versione_nome_o_architettura_ignoti(self):
        with self.assertRaisesRegex(ambiente.Errore, "non previsto"):
            ambiente.leggi('[strumenti]\nnode = "19"')
        with self.assertRaisesRegex(ambiente.Errore, "ignoto"):
            ambiente.leggi('[strumenti]\nruby = "3"')
        with self.voce(self.sha, "vax"):
            conf = ambiente.leggi('[strumenti]\nfinto = "1"')
            self.assertIn("nessun archivio", ambiente.mancanze(conf)[1][0])
            self.assertEqual(ambiente.NON_PRONTO, ambiente.esegui(conf, ["false"]))

    def test_impronte_ben_formate(self):
        for url, sha, _ in ambiente.STRUMENTI.values():
            self.assertRegex(sha, "^[0-9a-f]{64}$", url)


class Binari(unittest.TestCase):
    def test_sha_sbagliato_non_si_installa(self):
        with tempfile.TemporaryDirectory() as t:
            finto = lambda url, dest: dest.write_bytes(b"manomesso")  # noqa: E731
            with mock.patch.object(ambiente, "_scarica", finto), mock.patch.object(ambiente, "_cartelle_binari", lambda: [Path(t)]), \
                 mock.patch("platform.machine", return_value="x86_64"), self.assertRaisesRegex(ambiente.Errore, "sha256"):
                ambiente._installa_binario("garage", "2.5.0")
            self.assertEqual([], os.listdir(t))


if __name__ == "__main__":
    unittest.main()
