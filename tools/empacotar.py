# -*- coding: utf-8 -*-
"""Gera os pacotes da versão atual em pacotes/<versão>/: Windows (zip) e Linux (tar.gz) + SHA256SUMS.txt.

Rodar no Windows: python tools/empacotar.py   (precisa de pyinstaller: pip install pyinstaller)
"""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from app.versao import VERSAO  # noqa: E402

SAIDA = RAIZ / "pacotes" / VERSAO
FONTES = ["main.py", "requirements.txt", "README.md", "instalar.sh", "iniciar.sh", "iniciar.bat"]


def linux():
    destino = SAIDA / f"Email-{VERSAO}-Linux.tar.gz"
    raiz = f"email-{VERSAO}"
    with tarfile.open(destino, "w:gz") as t:
        def add(caminho: Path, nome: str):
            dados = caminho.read_bytes()
            if caminho.suffix in (".sh", ".py", ".md", ".txt", ".bat"):
                dados = dados.replace(b"\r\n", b"\n") if caminho.suffix != ".bat" else dados
            info = tarfile.TarInfo(f"{raiz}/{nome}")
            info.size = len(dados)
            info.mode = 0o755 if caminho.suffix == ".sh" else 0o644
            t.addfile(info, io.BytesIO(dados))
        for f in FONTES:
            add(RAIZ / f, f)
        for f in sorted((RAIZ / "app").rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".ico":
                add(f, f.relative_to(RAIZ).as_posix())
    return destino


def windows():
    trabalho = Path(tempfile.mkdtemp(prefix="email-build-"))
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "Email",
                    "--icon", str(RAIZ / "app" / "icone.ico"),
                    "--add-data", f"{RAIZ / 'app' / 'icone.png'};app", "--add-data", f"{RAIZ / 'app' / 'icone.ico'};app",
                    "--exclude-module", "tkinter", "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtQuick",
                    "--distpath", str(trabalho / "dist"), "--workpath", str(trabalho / "build"), "--specpath", str(trabalho),
                    str(RAIZ / "main.py")], check=True, cwd=RAIZ)
    pasta = trabalho / "dist" / "Email"
    destino = SAIDA / f"Email-{VERSAO}-Windows.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(pasta.rglob("*")):
            if f.is_file():
                z.write(f, "Email/" + f.relative_to(pasta).as_posix())
    shutil.rmtree(trabalho, ignore_errors=True)
    return destino


def somas(arquivos):
    linhas = []
    for a in arquivos:
        h = hashlib.sha256(a.read_bytes()).hexdigest()
        linhas.append(f"{h}  {a.name}")
        # formato que a página de downloads da RODSOFT lê
        a.with_name(a.name + ".info.json").write_text(
            json.dumps({"sha256": h, "data": date.today().isoformat(), "tamanho": a.stat().st_size}), encoding="utf-8")
    (SAIDA / "SHA256SUMS.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    SAIDA.mkdir(parents=True, exist_ok=True)
    pacotes = [linux()]
    if "--sem-windows" not in sys.argv:
        pacotes.append(windows())
    somas(pacotes)
    for p in pacotes:
        print(p, f"{p.stat().st_size / 1048576:.1f} MB")
