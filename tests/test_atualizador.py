# -*- coding: utf-8 -*-
"""Atualizador: comparação de versões, escolha do pacote, SHA-256 e instalação por cima (sem rede)."""
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SISTEMA_EMAIL_DADOS"] = tempfile.mkdtemp()

from app import atualizador  # noqa: E402


def _pacote_tar(pasta: Path, versao: str, extra: dict | None = None) -> Path:
    arq = pasta / f"Email-{versao}-Linux.tar.gz"
    arquivos = {"email-%s/main.py" % versao: f"VERSAO='{versao}'\n", "email-%s/app/modulo.py" % versao: f"X='{versao}'\n"}
    arquivos.update(extra or {})
    with tarfile.open(arq, "w:gz") as t:
        for nome, txt in arquivos.items():
            dados = txt.encode()
            info = tarfile.TarInfo(nome)
            info.size = len(dados)
            t.addfile(info, io.BytesIO(dados))
    return arq


class Versoes(unittest.TestCase):
    def test_comparacao(self):
        self.assertGreater(atualizador.tupla("v1.10.0"), atualizador.tupla("1.9.9"))
        self.assertEqual(atualizador.tupla("1.0"), atualizador.tupla("1.0.0"))
        self.assertGreater(atualizador.tupla("2"), atualizador.tupla("1.9.9"))

    def test_escolher(self):
        rel = {"tag_name": "v1.1.0", "body": "novidades", "assets": [
            {"name": "Email-1.1.0-Windows.zip", "browser_download_url": "x", "size": 5, "digest": "sha256:" + "a" * 64},
            {"name": "Email-1.1.0-Linux.tar.gz", "browser_download_url": "y", "size": 7, "digest": "sha256:" + "b" * 64}]}
        a = atualizador.escolher(rel, "1.0.0", "-Linux.tar.gz")
        self.assertEqual((a.versao, a.url, a.sha256), ("1.1.0", "y", "b" * 64))
        self.assertIsNone(atualizador.escolher(rel, "1.1.0", "-Linux.tar.gz"))
        self.assertIsNone(atualizador.escolher(rel, "1.2.0", "-Linux.tar.gz"))

    def test_escolhe_o_instalador_no_windows_instalado(self):
        rel = {"tag_name": "v1.1.0", "assets": [
            {"name": "Email-1.1.0-Setup.exe", "browser_download_url": "s", "size": 5, "digest": "sha256:" + "c" * 64},
            {"name": "Email-1.1.0-Windows.zip", "browser_download_url": "z", "size": 5, "digest": "sha256:" + "d" * 64}]}
        self.assertEqual(atualizador.escolher(rel, "1.0.0", "-Setup.exe").url, "s")
        self.assertEqual(atualizador.escolher(rel, "1.0.0", "-Windows.zip").url, "z")

    def test_sem_pacote_ou_sem_soma(self):
        with self.assertRaises(atualizador.ErroAtualizacao):
            atualizador.escolher({"tag_name": "v2", "assets": []}, "1.0.0", "-Linux.tar.gz")
        with self.assertRaises(atualizador.ErroAtualizacao):
            atualizador.escolher({"tag_name": "v2", "assets": [{"name": "Email-2-Linux.tar.gz", "browser_download_url": "y"}]},
                                 "1.0.0", "-Linux.tar.gz")

    def test_soma_do_arquivo_sums(self):
        pasta = Path(tempfile.mkdtemp())
        pac = _pacote_tar(pasta, "1.1.0")
        soma = hashlib.sha256(pac.read_bytes()).hexdigest()
        sums = pasta / "SHA256SUMS.txt"
        sums.write_text(f"{soma}  {pac.name}\n{'0' * 64}  outro.zip\n")
        rel = {"tag_name": "1.1.0", "assets": [
            {"name": pac.name, "browser_download_url": pac.as_uri(), "size": pac.stat().st_size},
            {"name": "SHA256SUMS.txt", "browser_download_url": sums.as_uri()}]}
        a = atualizador.escolher(rel, "1.0.0", "-Linux.tar.gz")
        self.assertEqual(a.sha256, soma)


class Instalacao(unittest.TestCase):
    def test_baixar_confere_sha(self):
        pasta = Path(tempfile.mkdtemp())
        pac = _pacote_tar(pasta, "1.1.0")
        ok = atualizador.Atualizacao("1.1.0", "", pac.name, pac.as_uri(), hashlib.sha256(pac.read_bytes()).hexdigest(), 0)
        baixado = atualizador.baixar(ok)
        self.assertTrue(baixado.exists())
        ruim = atualizador.Atualizacao("1.1.0", "", pac.name, pac.as_uri(), "0" * 64, 0)
        with self.assertRaises(atualizador.ErroAtualizacao):
            atualizador.baixar(ruim)

    def test_aplicar_por_cima_sem_mexer_no_resto(self):
        inst = Path(tempfile.mkdtemp())
        (inst / "app").mkdir()
        (inst / "main.py").write_text("VERSAO='1.0.0'\n")
        (inst / "app" / "modulo.py").write_text("X='1.0.0'\n")
        (inst / "app" / "dados_do_usuario.txt").write_text("não pode sumir")
        pac = _pacote_tar(Path(tempfile.mkdtemp()), "1.1.0", {"email-1.1.0/app/novo.py": "N=1\n"})
        cmd = atualizador.aplicar(pac, inst, rodar_pip=False)
        self.assertEqual((inst / "main.py").read_text(), "VERSAO='1.1.0'\n")
        self.assertEqual((inst / "app" / "modulo.py").read_text(), "X='1.1.0'\n")
        self.assertTrue((inst / "app" / "novo.py").exists())
        self.assertEqual((inst / "app" / "dados_do_usuario.txt").read_text(), "não pode sumir")
        self.assertEqual(cmd[-1], str(inst.resolve() / "main.py"))

    def test_aplicar_instalador_roda_silencioso_e_passa_o_pid(self):
        pasta = Path(tempfile.mkdtemp())
        setup = pasta / "Email-1.0.1-Setup.exe"
        setup.write_bytes(b"MZ")
        chamadas = []
        original = atualizador.subprocess.Popen
        atualizador.subprocess.Popen = lambda cmd, **kw: chamadas.append(cmd)
        try:
            self.assertIsNone(atualizador.aplicar(setup, Path(tempfile.mkdtemp())))
        finally:
            atualizador.subprocess.Popen = original
        self.assertEqual(chamadas[0][0], str(setup))
        self.assertIn("/SILENT", chamadas[0])
        self.assertIn(f"/EMAILWAITPID={os.getpid()}", chamadas[0])

    def test_pacote_com_caminho_fora_e_recusado(self):
        pasta = Path(tempfile.mkdtemp())
        arq = pasta / "Email-9-Linux.tar.gz"
        with tarfile.open(arq, "w:gz") as t:
            info = tarfile.TarInfo("../fora.txt")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
        with self.assertRaises(atualizador.ErroAtualizacao):
            atualizador.aplicar(arq, Path(tempfile.mkdtemp()), rodar_pip=False)


if __name__ == "__main__":
    unittest.main()
