# -*- coding: utf-8 -*-
"""Cliente da CIA, a IA local do escritório (POST /api/v1/chat.php, cabeçalho X-API-Key).

A chave fica no chaveiro do sistema (pacote keyring) ou, na falta dele, em preferencias.json.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import config

URL_PADRAO = "https://rodrigonchagas.adv.br/cia"
_SERVICO = "SistemaEmail-CIA"
LIMITE = 16000  # a API recusa mensagem acima disso

PROMPT_FORMALIZAR = (
    "Você revisa e-mails de um escritório de advocacia brasileiro. Reescreva o texto do usuário em português "
    "formal e cordial, claro e objetivo, adequado à comunicação profissional. Regras: mantenha todos os fatos, "
    "nomes, números, datas e valores exatamente como estão; não invente nada; não acrescente assunto, saudação ou "
    "assinatura que não estejam no texto; preserve saudação e despedida se existirem; não use travessão nem hífen "
    "como pontuação, use vírgula; mantenha parágrafos curtos. Responda somente com o texto reescrito, sem "
    "explicações, sem aspas e sem comentários."
)


class CiaErro(Exception):
    pass


def url_base() -> str:
    return str(config.preferencia("cia_url", URL_PADRAO) or URL_PADRAO).rstrip("/")


def chave() -> str:
    try:
        import keyring  # type: ignore
        k = keyring.get_password(_SERVICO, "api")
        if k:
            return k
    except Exception:  # noqa: BLE001
        pass
    return str(config.preferencia("cia_chave", "") or "")


def salvar_chave(valor: str) -> None:
    valor = valor.strip()
    try:
        import keyring  # type: ignore
        keyring.set_password(_SERVICO, "api", valor)
        config.definir_preferencia("cia_chave", "")
        return
    except Exception:  # noqa: BLE001
        pass
    config.definir_preferencia("cia_chave", valor)


def formalizar(texto: str, chave_api: str | None = None, base: str | None = None, tempo: int = 260) -> str:
    texto = texto.strip()
    if not texto:
        raise CiaErro("Não há texto para formalizar.")
    if len(texto) > LIMITE - len(PROMPT_FORMALIZAR) - 200:
        raise CiaErro("O texto é grande demais para a CIA. Selecione um trecho menor e tente de novo.")
    k = (chave_api if chave_api is not None else chave()).strip()
    if not k:
        raise CiaErro("Falta a chave da API da CIA.")
    corpo = json.dumps({"messages": [{"role": "system", "content": PROMPT_FORMALIZAR},
                                     {"role": "user", "content": texto}], "stream": False},
                       ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request((base or url_base()) + "/api/v1/chat.php", data=corpo, method="POST",
                                 headers={"Content-Type": "application/json", "X-API-Key": k,
                                          "User-Agent": "Email-RODSOFT"})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            dados = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error") or ""
        except Exception:  # noqa: BLE001
            msg = ""
        if e.code == 401:
            raise CiaErro("A CIA recusou a chave da API. Confira a chave.") from e
        if e.code == 429:
            raise CiaErro("A CIA recebeu pedidos demais. Espere um minuto.") from e
        raise CiaErro(msg or f"A CIA respondeu com erro {e.code}.") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CiaErro("Não consegui falar com a CIA. Confira a internet e se o servidor está ligado.") from e
    resposta = str((dados.get("message") or {}).get("content") or "").strip()
    if not resposta:
        raise CiaErro("A CIA não devolveu texto.")
    return resposta
