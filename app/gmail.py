# -*- coding: utf-8 -*-
"""Núcleo de e-mail: IMAP e SMTP do Gmail usando só a biblioteca padrão.

Login por senha de app (conta Google com verificação em duas etapas).
Nada aqui depende de interface gráfica.
"""
from __future__ import annotations

import base64
import binascii
import email
import email.policy
import email.utils
import html as _html
import imaplib
import mimetypes
import re
import smtplib
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage

IMAP_HOST, IMAP_PORTA = "imap.gmail.com", 993
SMTP_HOST, SMTP_PORTA = "smtp.gmail.com", 465

NOMES_ESPECIAIS = {
    "inbox": "Caixa de entrada",
    "starred": "Com estrela",
    "sent": "Enviados",
    "drafts": "Rascunhos",
    "all": "Todos os e-mails",
    "spam": "Spam",
    "trash": "Lixeira",
    "important": "Importantes",
}
ORDEM = ["inbox", "starred", "sent", "drafts", "important", "all", "spam", "trash"]
ATRIBUTO_TIPO = {
    "\\sent": "sent", "\\drafts": "drafts", "\\trash": "trash", "\\junk": "spam",
    "\\all": "all", "\\flagged": "starred", "\\important": "important",
}


class ErroEmail(Exception):
    """Erro já em português, pronto para mostrar ao usuário."""


# ---------------------------------------------------------------- UTF-7 IMAP

def utf7_decodificar(s: str) -> str:
    def troca(m: re.Match) -> str:
        if m.group(1) == "":
            return "&"
        b64 = m.group(1).replace(",", "/")
        b64 += "=" * (-len(b64) % 4)
        return base64.b64decode(b64).decode("utf-16-be", errors="replace")
    return re.sub(r"&([^-]*)-", troca, s)


def utf7_codificar(s: str) -> str:
    saida, buf = [], ""

    def descarrega():
        nonlocal buf
        if buf:
            b = base64.b64encode(buf.encode("utf-16-be")).decode().rstrip("=")
            saida.append("&" + b.replace("/", ",") + "-")
            buf = ""
    for ch in s:
        if 0x20 <= ord(ch) <= 0x7E:
            descarrega()
            saida.append("&-" if ch == "&" else ch)
        else:
            buf += ch
    descarrega()
    return "".join(saida)


def _aspas(s: str) -> str:
    s = s.replace("\r", "").replace("\n", "")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ------------------------------------------------------------------- modelos

@dataclass
class Pasta:
    id: str            # nome IMAP (UTF-7), usado nos comandos
    nome: str          # nome para exibir
    tipo: str          # inbox, sent, drafts, trash, spam, all, starred, important, marcador
    nao_lidas: int = 0
    total: int = 0


@dataclass
class Resumo:
    uid: int
    lida: bool
    estrela: bool
    rascunho: bool
    de_nome: str
    de_email: str
    para: str
    assunto: str
    data: datetime
    tamanho: int
    anexo: bool


@dataclass
class Anexo:
    idx: int
    nome: str
    tipo: str
    tamanho: int
    cid: str = ""
    inline: bool = False
    dados: bytes = field(default=b"", repr=False)


@dataclass
class Mensagem:
    uid: int
    assunto: str = ""
    de: tuple[str, str] = ("", "")
    para: list[tuple[str, str]] = field(default_factory=list)
    cc: list[tuple[str, str]] = field(default_factory=list)
    cco: list[tuple[str, str]] = field(default_factory=list)
    responder_para: list[tuple[str, str]] = field(default_factory=list)
    data: datetime | None = None
    message_id: str = ""
    references: str = ""
    in_reply_to: str = ""
    html: str = ""
    texto: str = ""
    anexos: list[Anexo] = field(default_factory=list)
    lida: bool = True
    estrela: bool = False
    rascunho: bool = False


# --------------------------------------------------------------- cabeçalhos

def _str_cab(msg, nome: str) -> str:
    try:
        v = msg[nome]
        return str(v) if v is not None else ""
    except Exception:  # noqa: BLE001  cabeçalho malformado
        raw = msg.get(nome) if hasattr(msg, "get") else ""
        return str(raw or "")


def _enderecos(msg, nome: str) -> list[tuple[str, str]]:
    try:
        v = msg[nome]
        if v is None:
            return []
        if hasattr(v, "addresses"):
            return [(a.display_name, a.addr_spec) for a in v.addresses if a.addr_spec]
        return [(n, e) for n, e in email.utils.getaddresses([str(v)]) if e]
    except Exception:  # noqa: BLE001
        return [(n, e) for n, e in email.utils.getaddresses([str(msg.get(nome) or "")]) if e]


def lista_enderecos(texto: str) -> list[tuple[str, str]]:
    """Converte 'Fulano <a@b.com>; c@d.com' em pares (nome, email)."""
    pares = email.utils.getaddresses([texto.replace(";", ",")])
    return [(n, e.strip()) for n, e in pares if e and "@" in e]


def endereco_campo(nome: str, endereco: str) -> str:
    """Forma legível para os campos Para/Cc da tela (sem codificação de cabeçalho)."""
    if not nome:
        return endereco
    if any(ch in nome for ch in ',;<>"@()[]:\\'):
        nome = '"' + nome.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{nome} <{endereco}>"


def formatar_endereco(nome: str, endereco: str) -> str:
    return email.utils.formataddr((nome, endereco)) if nome else endereco


def _data(msg) -> datetime | None:
    try:
        d = email.utils.parsedate_to_datetime(_str_cab(msg, "date"))
        return d.astimezone().replace(tzinfo=None) if d.tzinfo else d
    except Exception:  # noqa: BLE001
        return None


def texto_de_html(h: str) -> str:
    h = re.sub(r"(?is)<(script|style|head).*?</\1>", "", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", h)
    h = re.sub(r"(?s)<[^>]+>", "", h)
    h = _html.unescape(h)
    return re.sub(r"\n{3,}", "\n\n", h).strip()


# --------------------------------------------------------- análise de e-mail

def _conteudo_texto(parte) -> str:
    try:
        return parte.get_content()
    except Exception:  # noqa: BLE001  charset desconhecido etc.
        dados = parte.get_payload(decode=True) or b""
        for cs in (parte.get_content_charset() or "utf-8", "utf-8", "latin-1"):
            try:
                return dados.decode(cs, errors="replace")
            except LookupError:
                continue
        return ""


def _percorrer(parte, m: Mensagem) -> None:
    tipo = parte.get_content_type()
    if tipo == "message/rfc822":
        internos = parte.get_payload()
        dados = internos[0].as_bytes() if internos else b""
        sub = _str_cab(internos[0], "subject") if internos else ""
        m.anexos.append(Anexo(len(m.anexos), (sub or "mensagem") + ".eml", tipo, len(dados), dados=dados))
        return
    if parte.is_multipart():
        for filho in parte.iter_parts():
            _percorrer(filho, m)
        return
    disp = parte.get_content_disposition()
    nome = parte.get_filename() or ""
    if tipo in ("text/plain", "text/html") and disp != "attachment" and not nome:
        conteudo = _conteudo_texto(parte)
        if tipo == "text/html":
            m.html += conteudo
        else:
            m.texto += conteudo
        return
    dados = parte.get_payload(decode=True) or b""
    cid = (parte.get("content-id") or "").strip().strip("<>")
    if not nome:
        ext = mimetypes.guess_extension(tipo) or ".bin"
        nome = ("convite" if tipo == "text/calendar" else "anexo") + ext
    m.anexos.append(Anexo(len(m.anexos), nome, tipo, len(dados), cid=cid,
                          inline=bool(cid) and disp != "attachment", dados=dados))


def analisar(bruto: bytes, uid: int = 0) -> Mensagem:
    msg = email.message_from_bytes(bruto, policy=email.policy.default)
    m = Mensagem(uid=uid)
    m.assunto = _str_cab(msg, "subject")
    de = _enderecos(msg, "from")
    m.de = de[0] if de else ("", "")
    m.para, m.cc, m.cco = _enderecos(msg, "to"), _enderecos(msg, "cc"), _enderecos(msg, "bcc")
    m.responder_para = _enderecos(msg, "reply-to")
    m.data = _data(msg)
    m.message_id = _str_cab(msg, "message-id").strip()
    m.references = " ".join(_str_cab(msg, "references").split())
    m.in_reply_to = _str_cab(msg, "in-reply-to").strip()
    _percorrer(msg, m)
    return m


def html_com_imagens_embutidas(m: Mensagem) -> str:
    """Troca src="cid:..." pelos dados da própria mensagem (imagens embutidas)."""
    por_cid = {a.cid: a for a in m.anexos if a.cid}

    def troca(mt: re.Match) -> str:
        a = por_cid.get(mt.group(2))
        if not a:
            return mt.group(0)
        b64 = base64.b64encode(a.dados).decode()
        return f"{mt.group(1)}data:{a.tipo};base64,{b64}"
    return re.sub(r"""(?i)(["'(])cid:([^"')\s>]+)""", troca, m.html)


# ------------------------------------------------------------ montar mensagem

def montar_mensagem(de: tuple[str, str], para, cc, cco, assunto: str, html: str, texto: str,
                    anexos: list[tuple[str, str, bytes]], in_reply_to: str = "", references: str = "",
                    incluir_cco: bool = False) -> EmailMessage:
    m = EmailMessage()
    m["From"] = formatar_endereco(*de)
    if para:
        m["To"] = ", ".join(formatar_endereco(n, e) for n, e in para)
    if cc:
        m["Cc"] = ", ".join(formatar_endereco(n, e) for n, e in cc)
    if cco and incluir_cco:
        m["Bcc"] = ", ".join(formatar_endereco(n, e) for n, e in cco)
    m["Subject"] = assunto.replace("\r", " ").replace("\n", " ")
    m["Date"] = email.utils.formatdate(localtime=True)
    m["Message-ID"] = email.utils.make_msgid(domain=de[1].split("@")[-1] or "localhost")
    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
    if references:
        m["References"] = references
    m.set_content(texto or "")
    if html:
        m.add_alternative(html, subtype="html")
    for nome, tipo, dados in anexos:
        principal, _, sub = (tipo or "application/octet-stream").partition("/")
        m.add_attachment(dados, maintype=principal, subtype=sub or "octet-stream", filename=nome)
    return m


def tipo_do_arquivo(nome: str) -> str:
    return mimetypes.guess_type(nome)[0] or "application/octet-stream"


# ------------------------------------------------------------------- cliente

class ClienteGmail:
    """Uma conta. Seguro para uso por várias threads (serializa com trava)."""

    def __init__(self, endereco: str, senha: str, nome: str = "", *,
                 imap_host: str = IMAP_HOST, imap_porta: int = IMAP_PORTA, imap_ssl: bool = True,
                 smtp_host: str = SMTP_HOST, smtp_porta: int = SMTP_PORTA, smtp_ssl: bool = True):
        self.endereco, self.nome = endereco, nome
        self._senha = senha
        self._cfg = (imap_host, imap_porta, imap_ssl)
        self._smtp = (smtp_host, smtp_porta, smtp_ssl)
        self._m: imaplib.IMAP4 | None = None
        self._trava = threading.RLock()
        self._pastas_cache: list[Pasta] = []

    # -- conexão
    def _conectar(self) -> imaplib.IMAP4:
        host, porta, usa_ssl = self._cfg
        try:
            m = (imaplib.IMAP4_SSL(host, porta, timeout=30) if usa_ssl
                 else imaplib.IMAP4(host, porta, timeout=30))
            m.login(self.endereco, self._senha)
            try:
                m.capability()
            except imaplib.IMAP4.error:
                pass
        except imaplib.IMAP4.error as e:
            txt = str(e)
            if "AUTHENTICATIONFAILED" in txt.upper() or "credentials" in txt.lower():
                raise ErroEmail("O Gmail recusou o login. Confira o e-mail e a senha de app "
                                "(não é a senha normal da conta).") from e
            if "web login" in txt.lower() or "ALERT" in txt.upper():
                raise ErroEmail("O Gmail pediu login pelo navegador. Entre na conta no navegador "
                                "e tente de novo, ou gere uma nova senha de app.") from e
            raise ErroEmail(f"Erro do servidor: {txt}") from e
        except OSError as e:
            raise ErroEmail(f"Sem conexão com o Gmail ({e}).") from e
        self._m = m
        return m

    def testar(self) -> None:
        with self._trava:
            self._fechar()
            self._conectar()

    def _fechar(self) -> None:
        if self._m is not None:
            try:
                self._m.logout()
            except Exception:  # noqa: BLE001
                pass
            self._m = None

    def fechar(self) -> None:
        with self._trava:
            self._fechar()

    def _executar(self, fn):
        """Roda fn(imap) reconectando uma vez se a conexão caiu."""
        with self._trava:
            for tentativa in (1, 2):
                try:
                    m = self._m or self._conectar()
                    return fn(m)
                except (imaplib.IMAP4.abort, OSError, EOFError):
                    self._fechar()
                    if tentativa == 2:
                        raise ErroEmail("A conexão com o Gmail caiu. Tente novamente.") from None
                except imaplib.IMAP4.error as e:
                    raise ErroEmail(f"Erro do servidor: {e}") from e

    @staticmethod
    def _ok(resp, o_que: str):
        typ, dados = resp
        if typ != "OK":
            raise ErroEmail(f"O servidor recusou: {o_que} ({dados[0].decode(errors='replace') if dados and dados[0] else typ})")
        return dados

    def _selecionar(self, m, pasta_id: str, somente_leitura: bool = False) -> int:
        dados = self._ok(m.select(_aspas(pasta_id), readonly=somente_leitura), f"abrir {pasta_id}")
        return int(dados[0]) if dados and dados[0] else 0

    # -- pastas
    def pastas(self, contar: bool = True) -> list[Pasta]:
        def f(m):
            dados = self._ok(m.list(), "listar pastas")
            out: list[Pasta] = []
            for item in dados:
                if item is None:
                    continue
                if isinstance(item, tuple):
                    linha, nome_lit = item[0], item[1].decode("utf-8", "replace")
                    atributos = re.search(rb"\(([^)]*)\)", linha)
                    nome = nome_lit
                else:
                    mt = re.match(rb'\((?P<a>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+(?P<n>.*)$', item)
                    if not mt:
                        continue
                    atributos, nome = mt, mt.group("n").decode("utf-8", "replace").strip()
                    if nome.startswith('"') and nome.endswith('"'):
                        nome = nome[1:-1].replace('\\"', '"').replace("\\\\", "\\")
                attrs = [a.lower() for a in (atributos.group(1) if isinstance(item, tuple) and atributos
                                              else atributos.group("a") if atributos else b"").decode().split()]
                if "\\noselect" in attrs or "\\nonexistent" in attrs:
                    continue
                if nome.upper() == "INBOX":
                    tipo = "inbox"
                else:
                    tipo = next((ATRIBUTO_TIPO[a] for a in attrs if a in ATRIBUTO_TIPO), "marcador")
                exibir = NOMES_ESPECIAIS.get(tipo) or utf7_decodificar(nome)
                out.append(Pasta(nome, exibir, tipo))
            if contar:
                for p in out:
                    if p.tipo in ("all", "sent", "trash", "starred", "important"):
                        continue
                    try:
                        r = self._ok(m.status(_aspas(p.id), "(MESSAGES UNSEEN)"), "contar")
                        txt = r[0].decode() if isinstance(r[0], bytes) else str(r[0])
                        mu = re.search(r"UNSEEN (\d+)", txt)
                        mt = re.search(r"MESSAGES (\d+)", txt)
                        p.nao_lidas = int(mu.group(1)) if mu else 0
                        p.total = int(mt.group(1)) if mt else 0
                    except ErroEmail:
                        pass
            out.sort(key=lambda p: (ORDEM.index(p.tipo) if p.tipo in ORDEM else 99, p.nome.lower()))
            return out
        r = self._executar(f)
        self._pastas_cache = r
        return r

    def pasta_do_tipo(self, tipo: str) -> Pasta:
        if not self._pastas_cache:
            self.pastas(contar=False)
        p = next((p for p in self._pastas_cache if p.tipo == tipo), None)
        if p is None:
            raise ErroEmail(f"Pasta '{NOMES_ESPECIAIS.get(tipo, tipo)}' não encontrada nesta conta.")
        return p

    # -- listagem
    def listar(self, pasta_id: str, consulta: str = "", filtro: str = "todas",
               limite: int = 50, deslocamento: int = 0) -> tuple[int, list[Resumo]]:
        def f(m):
            self._selecionar(m, pasta_id)
            criterios: list[str] = []
            consulta_final = consulta.strip()
            if filtro == "nao_lidas":
                criterios.append("UNSEEN")
            elif filtro == "estrela":
                criterios.append("FLAGGED")
            elif filtro == "anexo":
                consulta_final = (consulta_final + " has:attachment").strip()
            if consulta_final:
                self._buscar_gmail(m, criterios, consulta_final)
                uids = self._ultima_busca
            else:
                typ, d = m.uid("SEARCH", *(criterios or ["ALL"]))
                self._ok((typ, d), "buscar")
                uids = [int(x) for x in (d[0] or b"").split()]
            uids.sort(reverse=True)
            total = len(uids)
            fatia = uids[deslocamento:deslocamento + limite]
            return total, self._cabecalhos(m, fatia)
        return self._executar(f)

    def _buscar_gmail(self, m, criterios: list[str], consulta: str) -> None:
        simples = consulta.isascii() and '"' not in consulta and "\\" not in consulta and "\n" not in consulta
        if simples:
            typ, d = m.uid("SEARCH", *(criterios or []), "X-GM-RAW", '"' + consulta + '"')
        else:
            m.literal = consulta.encode("utf-8")
            typ, d = m.uid("SEARCH", *(criterios or []), "X-GM-RAW")
        self._ok((typ, d), "buscar")
        self._ultima_busca = [int(x) for x in (d[0] or b"").split()]

    def _cabecalhos(self, m, uids: list[int]) -> list[Resumo]:
        if not uids:
            return []
        campos = "(FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE CONTENT-TYPE)])"
        achados: dict[int, Resumo] = {}
        for i in range(0, len(uids), 100):
            lote = uids[i:i + 100]
            dados = self._ok(m.uid("FETCH", ",".join(map(str, lote)), campos), "ler cabeçalhos")
            achados.update(_resumos_da_resposta(dados))
        return [achados[u] for u in uids if u in achados]

    # -- leitura
    def _baixar(self, m, pasta_id: str, uid: int, marcar_lida: bool = False) -> tuple[bytes, list[str]]:
        self._selecionar(m, pasta_id)
        comando = "(FLAGS BODY[])" if marcar_lida else "(FLAGS BODY.PEEK[])"
        dados = self._ok(m.uid("FETCH", str(uid), comando), "baixar mensagem")
        bruto, flags = b"", []
        for item in dados:
            if isinstance(item, tuple):
                bruto = item[1]
                fm = re.search(rb"FLAGS \(([^)]*)\)", item[0])
                if fm:
                    flags = fm.group(1).decode().split()
        if not bruto:
            raise ErroEmail("Mensagem não encontrada (talvez já tenha sido movida).")
        return bruto, flags

    def abrir(self, pasta_id: str, uid: int, marcar_lida: bool = True) -> Mensagem:
        def f(m):
            bruto, flags = self._baixar(m, pasta_id, uid, marcar_lida)
            msg = analisar(bruto, uid)
            baixas = [x.lower() for x in flags]
            msg.lida = "\\seen" in baixas or marcar_lida
            msg.estrela = "\\flagged" in baixas
            msg.rascunho = "\\draft" in baixas
            return msg
        return self._executar(f)

    def baixar_anexo(self, pasta_id: str, uid: int, idx: int) -> Anexo:
        def f(m):
            bruto, _ = self._baixar(m, pasta_id, uid)
            msg = analisar(bruto, uid)
            if not 0 <= idx < len(msg.anexos):
                raise ErroEmail("Anexo não encontrado.")
            return msg.anexos[idx]
        return self._executar(f)

    # -- alterações
    def marcar(self, pasta_id: str, uids: list[int], sinalizador: str, ligar: bool) -> None:
        if not uids:
            return

        def f(m):
            self._selecionar(m, pasta_id)
            sinal = "+FLAGS.SILENT" if ligar else "-FLAGS.SILENT"
            self._ok(m.uid("STORE", ",".join(map(str, uids)), sinal, f"({sinalizador})"), "marcar")
        self._executar(f)

    def mover(self, pasta_id: str, uids: list[int], destino_id: str) -> None:
        if not uids or pasta_id == destino_id:
            return
        conj = ",".join(map(str, uids))

        def f(m):
            self._selecionar(m, pasta_id)
            caps = getattr(m, "capabilities", ())
            if "MOVE" in caps:
                self._ok(m.uid("MOVE", conj, _aspas(destino_id)), "mover")
                return
            self._ok(m.uid("COPY", conj, _aspas(destino_id)), "copiar para o destino")
            self._ok(m.uid("STORE", conj, "+FLAGS.SILENT", "(\\Deleted)"), "marcar para remover")
            if "UIDPLUS" in caps:
                self._ok(m.uid("EXPUNGE", conj), "remover da pasta de origem")
            else:
                self._ok(m.expunge(), "remover da pasta de origem")
        self._executar(f)

    def arquivar(self, pasta_id: str, uids: list[int]) -> None:
        """No Gmail, arquivar é tirar o marcador Caixa de entrada; a mensagem fica em Todos os e-mails."""
        if not uids:
            return
        if pasta_id.upper() == "INBOX":
            def f(m):
                self._selecionar(m, pasta_id)
                self._ok(m.uid("STORE", ",".join(map(str, uids)), "-X-GM-LABELS", "(\\Inbox)"), "arquivar")
            self._executar(f)
        else:
            self.mover(pasta_id, uids, self.pasta_do_tipo("all").id)

    def excluir(self, pasta_id: str, uids: list[int], pasta_tipo: str) -> bool:
        """Manda para a lixeira; se já estiver na lixeira ou no spam, apaga de vez. Devolve True se foi definitivo."""
        if pasta_tipo in ("trash", "spam"):
            self.apagar_definitivo(pasta_id, uids)
            return True
        self.mover(pasta_id, uids, self.pasta_do_tipo("trash").id)
        return False

    def apagar_definitivo(self, pasta_id: str, uids: list[int]) -> None:
        if not uids:
            return
        conj = ",".join(map(str, uids))

        def f(m):
            self._selecionar(m, pasta_id)
            self._ok(m.uid("STORE", conj, "+FLAGS.SILENT", "(\\Deleted)"), "apagar")
            if "UIDPLUS" in getattr(m, "capabilities", ()):
                self._ok(m.uid("EXPUNGE", conj), "apagar")
            else:
                self._ok(m.expunge(), "apagar")
        self._executar(f)

    def esvaziar(self, pasta_id: str) -> None:
        def f(m):
            if self._selecionar(m, pasta_id) == 0:
                return
            typ, d = m.uid("SEARCH", "ALL")
            self._ok((typ, d), "esvaziar")
            conj = ",".join((d[0] or b"").decode().split())
            if conj:
                self._ok(m.uid("STORE", conj, "+FLAGS.SILENT", "(\\Deleted)"), "esvaziar")
                self._ok(m.expunge(), "esvaziar")
        self._executar(f)

    # -- envio e rascunho
    def enviar(self, msg: EmailMessage, destinatarios: list[str]) -> None:
        from . import config
        host, porta, usa_ssl = self._smtp
        config.registrar_log(f"envio: {self.endereco} -> {len(destinatarios)} destinatário(s), {len(msg.as_bytes())} bytes")
        try:
            s = smtplib.SMTP_SSL(host, porta, timeout=60) if usa_ssl else smtplib.SMTP(host, porta, timeout=60)
            with s:
                s.login(self.endereco, self._senha)
                recusados = s.send_message(msg, to_addrs=destinatarios)
            if recusados:
                raise ErroEmail("Alguns destinatários foram recusados: " + ", ".join(recusados))
            config.registrar_log("envio: aceito pelo servidor")
        except smtplib.SMTPAuthenticationError as e:
            config.registrar_log(f"envio: login recusado ({e.smtp_code})")
            raise ErroEmail("O Gmail recusou o login de envio. Confira a senha de app.") from e
        except smtplib.SMTPRecipientsRefused as e:
            config.registrar_log("envio: destinatário recusado")
            raise ErroEmail("Destinatário recusado: " + ", ".join(e.recipients)) from e
        except (smtplib.SMTPException, OSError) as e:
            config.registrar_log(f"envio: falhou ({type(e).__name__}: {e})")
            raise ErroEmail(f"Não foi possível enviar: {e}") from e

    def salvar_rascunho(self, msg: EmailMessage, apagar_uid: int | None = None) -> int | None:
        rasc = self.pasta_do_tipo("drafts").id
        bruto = msg.as_bytes()

        def f(m):
            typ, d = m.append(_aspas(rasc), "(\\Draft)", imaplib.Time2Internaldate(time.time()), bruto)
            self._ok((typ, d), "salvar rascunho")
            novo = None
            mt = re.search(rb"APPENDUID \d+ (\d+)", d[0] or b"")
            if mt:
                novo = int(mt.group(1))
            else:
                self._selecionar(m, rasc)
                mid = str(msg["Message-ID"]).strip("<>")
                typ2, d2 = m.uid("SEARCH", "HEADER", "Message-ID", _aspas(mid))
                achados = (d2[0] or b"").split() if typ2 == "OK" else []
                novo = int(achados[-1]) if achados else None
            return novo
        novo = self._executar(f)
        if apagar_uid:
            try:
                self.apagar_definitivo(rasc, [apagar_uid])
            except ErroEmail:
                pass
        return novo


def _resumos_da_resposta(dados) -> dict[int, Resumo]:
    out: dict[int, Resumo] = {}
    for item in dados:
        if not isinstance(item, tuple):
            continue
        meta, cab = item[0], item[1]
        mu = re.search(rb"UID (\d+)", meta)
        if not mu:
            continue
        uid = int(mu.group(1))
        fm = re.search(rb"FLAGS \(([^)]*)\)", meta)
        flags = [x.lower() for x in (fm.group(1).decode().split() if fm else [])]
        ms = re.search(rb"RFC822\.SIZE (\d+)", meta)
        try:
            t = imaplib.Internaldate2tuple(meta)
            data = datetime.fromtimestamp(time.mktime(t)) if t else datetime.now()
        except Exception:  # noqa: BLE001
            data = datetime.now()
        h = email.message_from_bytes(cab, policy=email.policy.default)
        de = _enderecos(h, "from")
        para = _enderecos(h, "to")
        ctype = _str_cab(h, "content-type").lower()
        out[uid] = Resumo(
            uid=uid, lida="\\seen" in flags, estrela="\\flagged" in flags, rascunho="\\draft" in flags,
            de_nome=(de[0][0] if de else "") or (de[0][1] if de else ""),
            de_email=de[0][1] if de else "",
            para=", ".join((n or e) for n, e in para),
            assunto=_str_cab(h, "subject") or "(sem assunto)",
            data=data,  # data de chegada no servidor, mais confiável para ordenar
            tamanho=int(ms.group(1)) if ms else 0,
            anexo=ctype.startswith("multipart/mixed") or ctype.startswith("multipart/report"),
        )
    return out
