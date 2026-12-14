# -*- coding: utf-8 -*-
"""Atualização do programa pelas versões publicadas no GitHub (releases).

Fluxo: buscar() -> baixar() (confere o SHA-256) -> aplicar() -> o programa reinicia.
  - Windows (programa empacotado): o pacote é uma pasta zipada; um script copia por cima da pasta
    instalada depois que o programa fecha e abre de novo.
  - Linux (e quem roda pelo código-fonte): o pacote é um tar.gz com o código; os arquivos são copiados
    por cima e as dependências são conferidas com pip.
Os dados do usuário (contas, contatos) ficam fora da pasta do programa e nunca são tocados.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .versao import REPOSITORIO, VERSAO

URL_ULTIMA = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
ARQUIVOS_DO_PROGRAMA = ("app", "main.py", "requirements.txt", "README.md", "instalar.sh", "iniciar.sh", "iniciar.bat")


class ErroAtualizacao(Exception):
    """Mensagem já em português, para mostrar ao usuário."""


@dataclass
class Atualizacao:
    versao: str
    notas: str
    nome_arquivo: str
    url: str
    sha256: str
    tamanho: int


def tupla(v: str) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", v.split("-")[0])]
    return tuple(nums + [0] * (3 - len(nums)))


def congelado() -> bool:
    return bool(getattr(sys, "frozen", False))


def pasta_instalacao() -> Path:
    return Path(sys.executable).resolve().parent if congelado() else Path(__file__).resolve().parent.parent


def instalado_por_instalador() -> bool:
    """O Inno Setup deixa o unins000.exe ao lado do programa; a versão portátil (zip) não tem."""
    return congelado() and sys.platform.startswith("win") and (pasta_instalacao() / "unins000.exe").exists()


def _sufixo_do_pacote() -> str:
    # Windows instalado = Setup.exe; Windows portátil (zip) = zip; o resto roda pelo código-fonte = tar.gz
    if congelado() and sys.platform.startswith("win"):
        return "-Setup.exe" if instalado_por_instalador() else "-Windows.zip"
    return "-Linux.tar.gz"


def _get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Email-Atualizador", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ErroAtualizacao("Ainda não há versão publicada para atualizar.") from e
        raise ErroAtualizacao(f"O servidor de atualizações respondeu {e.code}.") from e
    except (urllib.error.URLError, OSError) as e:
        raise ErroAtualizacao("Não consegui falar com o servidor de atualizações. Verifique a internet.") from e


def escolher(release: dict, versao_atual: str = VERSAO, sufixo: str | None = None) -> Atualizacao | None:
    """Recebe o JSON da release e devolve a atualização, ou None se já está na última."""
    nova = str(release.get("tag_name", "")).lstrip("vV")
    if not nova or tupla(nova) <= tupla(versao_atual):
        return None
    sufixo = sufixo or _sufixo_do_pacote()
    ativos = release.get("assets", [])
    pacote = next((a for a in ativos if str(a.get("name", "")).endswith(sufixo)), None)
    if not pacote:
        raise ErroAtualizacao(f"A versão {nova} existe, mas ainda não tem pacote para este sistema.")
    sha = ""
    somas = next((a for a in ativos if a.get("name") == "SHA256SUMS.txt"), None)
    if somas:
        for linha in _get(somas["browser_download_url"]).decode("utf-8", "replace").splitlines():
            m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", linha.strip())
            if m and m.group(2).strip() == pacote["name"]:
                sha = m.group(1).lower()
    if not sha and str(pacote.get("digest", "")).startswith("sha256:"):
        sha = pacote["digest"][7:].lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ErroAtualizacao("A versão nova não traz a soma de verificação (SHA-256). Por segurança, não atualizo.")
    return Atualizacao(nova, str(release.get("body") or "").strip(), pacote["name"],
                       pacote["browser_download_url"], sha, int(pacote.get("size") or 0))


def buscar(timeout: int = 20) -> Atualizacao | None:
    try:
        release = json.loads(_get(URL_ULTIMA, timeout))
    except ValueError as e:
        raise ErroAtualizacao("Resposta inválida do servidor de atualizações.") from e
    return escolher(release)


def baixar(atu: Atualizacao, progresso: dict | None = None) -> Path:
    """Baixa para uma pasta temporária e confere o SHA-256. `progresso` recebe {'feito': bytes, 'total': bytes}."""
    pasta = Path(tempfile.mkdtemp(prefix="email-atualizacao-"))
    destino = pasta / atu.nome_arquivo
    h = hashlib.sha256()
    req = urllib.request.Request(atu.url, headers={"User-Agent": "Email-Atualizador"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, destino.open("wb") as f:
            total = int(r.headers.get("Content-Length") or atu.tamanho or 0)
            feito = 0
            while True:
                bloco = r.read(1 << 20)
                if not bloco:
                    break
                f.write(bloco)
                h.update(bloco)
                feito += len(bloco)
                if progresso is not None:
                    progresso.update(feito=feito, total=total)
    except (urllib.error.URLError, OSError) as e:
        shutil.rmtree(pasta, ignore_errors=True)
        raise ErroAtualizacao("O download foi interrompido. Tente de novo.") from e
    if h.hexdigest() != atu.sha256:
        shutil.rmtree(pasta, ignore_errors=True)
        raise ErroAtualizacao("O arquivo baixado não confere com a soma de verificação. Nada foi instalado.")
    return destino


def _extrair(pacote: Path, destino: Path) -> Path:
    """Extrai com proteção contra caminhos fora da pasta; devolve a pasta raiz do programa dentro do pacote."""
    destino.mkdir(parents=True, exist_ok=True)
    base = destino.resolve()
    if pacote.name.endswith(".zip"):
        with zipfile.ZipFile(pacote) as z:
            for n in z.namelist():
                if not (base / n).resolve().is_relative_to(base):
                    raise ErroAtualizacao("Pacote inválido.")
            z.extractall(destino)
    else:
        with tarfile.open(pacote) as t:
            for m in t.getmembers():
                if not (base / m.name).resolve().is_relative_to(base) or m.issym() or m.islnk():
                    raise ErroAtualizacao("Pacote inválido.")
            t.extractall(destino, filter="data")
    pastas = [p for p in destino.iterdir() if p.is_dir()]
    return pastas[0] if len(pastas) == 1 and not (destino / "main.py").exists() else destino


def aplicar(pacote: Path, instalacao: Path | None = None, *, rodar_pip: bool = True) -> list[str] | None:
    """Instala o pacote baixado. Devolve o comando para reabrir o programa (ou None se já está tratado).

    No Windows empacotado o script copia depois que o programa fecha, então quem chama deve sair logo em seguida.
    """
    instalacao = (instalacao or pasta_instalacao()).resolve()
    temp = pacote.parent
    if pacote.name.lower().endswith("-setup.exe"):
        # O instalador espera este programa fechar (EMAILWAITPID), atualiza por cima e reabre o Email.
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen([str(pacote), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                          f"/EMAILWAITPID={os.getpid()}"], creationflags=flags, close_fds=True)
        return None
    raiz = _extrair(pacote, temp / "novo")
    if not os.access(instalacao, os.W_OK):
        raise ErroAtualizacao(f"Sem permissão para gravar em {instalacao}. Instale o programa numa pasta sua "
                              "(por exemplo na pasta do usuário) e tente de novo.")
    if congelado() and sys.platform.startswith("win"):
        exe = Path(sys.executable).name
        bat = temp / "atualizar.bat"
        # newline="": sem isso o Windows troca \r\n por \r\r\n e o cmd se perde
        with bat.open("w", encoding="utf-8", newline="") as f_bat:
            f_bat.write(
            "@echo off\r\nchcp 65001 >NUL\r\n"
            f":espera\r\ntasklist /FI \"PID eq {os.getpid()}\" /FO CSV /NH 2>NUL | find \"\"\"{os.getpid()}\"\"\" >NUL\r\n"
            "if not errorlevel 1 (ping -n 2 127.0.0.1 >NUL & goto espera)\r\n"
            f"robocopy \"{raiz}\" \"{instalacao}\" /E /NFL /NDL /NJH /NJS /NP /R:5 /W:2 >NUL\r\n"
            "if errorlevel 8 (echo Falha ao copiar os arquivos. > \"%TEMP%\\email-atualizacao-erro.txt\" & exit /b 1)\r\n"
            f"start \"\" \"{instalacao / exe}\"\r\n"
            f"(goto) 2>NUL & rmdir /S /Q \"{temp}\" >NUL 2>&1\r\n")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True)
        return None
    # código-fonte (Linux, ou Windows rodando por python): copia por cima
    for nome in ARQUIVOS_DO_PROGRAMA:
        origem = raiz / nome
        if not origem.exists():
            continue
        destino = instalacao / nome
        if origem.is_dir():
            shutil.copytree(origem, destino, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(origem, destino)
    if rodar_pip and (instalacao / "requirements.txt").exists():
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-r", str(instalacao / "requirements.txt")],
                       check=False, timeout=900)
    shutil.rmtree(temp, ignore_errors=True)
    return [sys.executable, str(instalacao / "main.py")]
