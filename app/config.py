# -*- coding: utf-8 -*-
"""Configuração local: contas, contatos e preferências.

Fica na pasta de configuração do usuário (APPDATA no Windows, ~/.config no Linux).
A senha de app do Gmail vai para o chaveiro do sistema quando o pacote `keyring`
estiver instalado; sem ele, vai no arquivo de contas com permissão restrita ao usuário.
"""
import json
import os
import sys
import uuid
from pathlib import Path


def pasta_dados() -> Path:
    base = os.environ.get("SISTEMA_EMAIL_DADOS")
    if base:
        p = Path(base)
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", Path.home())) / "SistemaEmail"
    else:
        p = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "sistema-email"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ler(nome: str, padrao):
    arq = pasta_dados() / nome
    if not arq.exists():
        return padrao
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar(nome: str, dados) -> None:
    arq = pasta_dados() / nome
    tmp = arq.with_suffix(arq.suffix + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, arq)


try:  # chaveiro é opcional
    import keyring  # type: ignore
except Exception:  # noqa: BLE001
    keyring = None

_SERVICO = "sistema-email-gmail"


def listar_contas() -> list[dict]:
    """Contas sem a senha. Use senha_da_conta() para obtê-la."""
    return _ler("contas.json", [])


def senha_da_conta(conta: dict) -> str:
    if keyring is not None:
        try:
            s = keyring.get_password(_SERVICO, conta["email"])
            if s:
                return s
        except Exception:  # noqa: BLE001
            pass
    return conta.get("senha", "")


def salvar_conta(email: str, senha: str, nome: str = "", assinatura: str = "", id_: str | None = None) -> dict:
    senha = "".join(senha.split())  # a senha de app aparece com espaços no Google
    contas = listar_contas()
    existente = next((c for c in contas if c["id"] == id_ or c["email"].lower() == email.lower()), None)
    conta = existente or {"id": uuid.uuid4().hex[:8]}
    conta.update({"email": email.strip(), "nome": nome.strip(), "assinatura": assinatura})
    guardada = False
    if senha and keyring is not None:
        try:
            keyring.set_password(_SERVICO, conta["email"], senha)
            conta.pop("senha", None)
            guardada = True
        except Exception:  # noqa: BLE001
            guardada = False
    if senha and not guardada:
        conta["senha"] = senha
    if existente is None:
        contas.append(conta)
    _gravar("contas.json", contas)
    return conta


def remover_conta(id_: str) -> None:
    contas = listar_contas()
    alvo = next((c for c in contas if c["id"] == id_), None)
    if alvo and keyring is not None:
        try:
            keyring.delete_password(_SERVICO, alvo["email"])
        except Exception:  # noqa: BLE001
            pass
    _gravar("contas.json", [c for c in contas if c["id"] != id_])


# ---- contatos para autocompletar ---------------------------------------

def listar_contatos() -> dict[str, dict]:
    return _ler("contatos.json", {})


def registrar_contatos(pares: list[tuple[str, str]]) -> None:
    """pares = [(nome, email)]"""
    contatos = listar_contatos()
    mudou = False
    for nome, email in pares:
        email = (email or "").strip().lower()
        if not email or "@" not in email:
            continue
        c = contatos.setdefault(email, {"nome": "", "n": 0})
        if nome and not c["nome"]:
            c["nome"] = nome
        c["n"] += 1
        mudou = True
    if mudou:
        _gravar("contatos.json", contatos)


# ---- registro de eventos e erros (sem conteúdo de mensagem) ----------------

def registrar_log(texto: str) -> None:
    from datetime import datetime
    try:
        arq = pasta_dados() / "registro.log"
        if arq.exists() and arq.stat().st_size > 500_000:
            arq.replace(arq.with_suffix(".log.antigo"))
        with arq.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {texto}\n")
    except OSError:
        pass


# ---- preferências simples -------------------------------------------------

def preferencia(nome: str, padrao=None):
    return _ler("preferencias.json", {}).get(nome, padrao)


def definir_preferencia(nome: str, valor) -> None:
    d = _ler("preferencias.json", {})
    d[nome] = valor
    _gravar("preferencias.json", d)
