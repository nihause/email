# -*- coding: utf-8 -*-
"""Servidor IMAP de mentira (texto puro, só para teste) que imita o formato de resposta do Gmail."""
import re
import socketserver
import threading

from email.message import EmailMessage

PASTAS = [
    (r"\HasNoChildren", "INBOX"), (r"\HasNoChildren \Sent", "[Gmail]/Sent Mail"),
    (r"\HasNoChildren \Drafts", "[Gmail]/Drafts"), (r"\HasNoChildren \Trash", "[Gmail]/Trash"),
    (r"\HasNoChildren \Junk", "[Gmail]/Spam"), (r"\HasNoChildren \All", "[Gmail]/All Mail"),
    (r"\Noselect \HasChildren", "[Gmail]"), (r"\HasNoChildren", "Clientes"), (r"\HasNoChildren", "A&AOc-&AOM-o"),
]


def _msg(de, para, assunto, corpo, anexo=None, html=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = de, para, assunto, "Mon, 14 Dec 2026 10:00:00 -0300"
    m["Message-ID"] = f"<{abs(hash(assunto))}@teste>"
    m.set_content(corpo)
    if html:
        m.add_alternative(html, subtype="html")
    if anexo:
        m.add_attachment(anexo, maintype="application", subtype="pdf", filename="contrato.pdf")
    return m.as_bytes()


class Estado:
    def __init__(self):
        self.trava = threading.RLock()
        self.pastas = {p[1]: {} for p in PASTAS if "Noselect" not in p[0]}
        self.flags = {p: {} for p in self.pastas}
        self.proximo = 100
        self.comandos: list[str] = []
        self.add("INBOX", _msg("José <jose@x.com>", "eu@gmail.com", "Primeira", "Olá, tudo bem?"), [])
        self.add("INBOX", _msg("Ana <ana@y.com>", "eu@gmail.com", "Com anexo", "Segue contrato", anexo=b"%PDF-1"), [r"\Seen"])
        self.add("INBOX", _msg("Loja <loja@z.com>", "eu@gmail.com", "Oferta çãõ", "texto", html="<p>Oi <b>ação</b></p>"), [r"\Seen", r"\Flagged"])

    def add(self, pasta, bruto, flags):
        with self.trava:
            self.proximo += 1
            self.pastas[pasta][self.proximo] = bruto
            self.flags[pasta][self.proximo] = set(flags)
            return self.proximo


class Manipulador(socketserver.StreamRequestHandler):
    def escrever(self, s):
        self.wfile.write(s if isinstance(s, bytes) else s.encode("utf-8"))

    def handle(self):
        st: Estado = self.server.estado
        self.sel = None
        self.escrever("* OK fake ready\r\n")
        while True:
            linha = self.rfile.readline()
            if not linha:
                return
            linha = linha.decode("utf-8", "replace").rstrip("\r\n")
            m = re.match(r"(\S+) (\S+)(?: (.*))?$", linha)
            if not m:
                continue
            tag, cmd, resto = m.group(1), m.group(2).upper(), m.group(3) or ""
            literal = None
            lm = re.search(r"\{(\d+)\}$", resto)
            if lm:
                self.escrever("+ pronto\r\n")
                literal = self.rfile.read(int(lm.group(1)))
                resto = resto[:lm.start()].rstrip()
                resto += " " + self.rfile.readline().decode().strip() if False else ""
                self.rfile.readline()  # fim da linha do comando
            st.comandos.append(f"{cmd} {resto}".strip())
            with st.trava:
                if self.executar(st, tag, cmd, resto, literal):
                    return

    def pasta(self, resto):
        m = re.search(r'"((?:[^"\\]|\\.)*)"', resto)
        return m.group(1).replace('\\"', '"') if m else None

    def executar(self, st, tag, cmd, resto, literal) -> bool:
        ok = lambda txt="done": self.escrever(f"{tag} OK {txt}\r\n")  # noqa: E731
        if cmd == "LOGIN":
            if "errada" in resto:
                self.escrever(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials (Failure)\r\n")
            else:
                ok()
        elif cmd == "CAPABILITY":
            self.escrever("* CAPABILITY IMAP4rev1 UIDPLUS X-GM-EXT-1\r\n")
            ok()
        elif cmd == "LIST":
            for attrs, nome in PASTAS:
                self.escrever(f'* LIST ({attrs}) "/" "{nome}"\r\n')
            ok()
        elif cmd == "STATUS":
            p = self.pasta(resto)
            n = len(st.pastas[p])
            u = sum(1 for f in st.flags[p].values() if r"\Seen" not in f)
            self.escrever(f'* STATUS "{p}" (MESSAGES {n} UNSEEN {u})\r\n')
            ok()
        elif cmd == "SELECT":
            p = self.pasta(resto)
            if p not in st.pastas:
                self.escrever(f"{tag} NO [NONEXISTENT] Unknown Mailbox\r\n")
            else:
                self.sel = p
                self.escrever(f"* {len(st.pastas[p])} EXISTS\r\n")
                ok("[READ-WRITE] SELECT completed")
        elif cmd == "UID":
            sub, _, args = resto.partition(" ")
            self.uid(st, tag, sub.upper(), args, literal)
        elif cmd == "EXPUNGE":
            self.expurgar(st, None)
            ok()
        elif cmd == "APPEND":
            p = self.pasta(resto)
            fl = re.search(r"\(([^)]*)\)", resto)
            novo = st.add(p, literal, (fl.group(1).split() if fl else []))
            ok(f"[APPENDUID 1 {novo}] (Success)")
        elif cmd == "LOGOUT":
            self.escrever("* BYE\r\n")
            ok()
            return True
        else:
            self.escrever(f"{tag} BAD comando desconhecido\r\n")
        return False

    def conj(self, txt, st):
        uids = []
        for parte in txt.split(","):
            if ":" in parte:
                a, b = parte.split(":")
                uids += [u for u in st.pastas[self.sel] if int(a) <= u <= (int(b) if b != "*" else 10**9)]
            elif parte.strip().isdigit():
                uids.append(int(parte))
        return [u for u in uids if u in st.pastas[self.sel]]

    def expurgar(self, st, so):
        for u in [u for u, f in st.flags[self.sel].items() if r"\Deleted" in f and (so is None or u in so)]:
            del st.pastas[self.sel][u], st.flags[self.sel][u]

    def uid(self, st, tag, sub, args, literal):
        ok = lambda txt="done": self.escrever(f"{tag} OK {txt}\r\n")  # noqa: E731
        msgs, fl = st.pastas[self.sel], st.flags[self.sel]
        if sub == "SEARCH":
            achados = sorted(msgs)
            if "UNSEEN" in args:
                achados = [u for u in achados if r"\Seen" not in fl[u]]
            if "FLAGGED" in args:
                achados = [u for u in achados if r"\Flagged" in fl[u]]
            if "X-GM-RAW" in args:
                q = literal.decode() if literal else re.search(r'X-GM-RAW "(.*)"', args).group(1)
                achados = [u for u in achados if q.lower() in msgs[u].decode("utf-8", "replace").lower()]
            if "HEADER" in args:
                mid = re.search(r'Message-ID "(.*)"', args).group(1)
                achados = [u for u in achados if mid.encode() in msgs[u]]
            self.escrever("* SEARCH " + " ".join(map(str, achados)) + "\r\n")
            ok()
        elif sub == "FETCH":
            cj, _, campos = args.partition(" ")
            for seq, u in enumerate(self.conj(cj, st), 1):
                bruto = msgs[u]
                f = " ".join(sorted(fl[u]))
                if "HEADER.FIELDS" in campos:
                    cab = bruto.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                    self.escrever(f'* {seq} FETCH (UID {u} FLAGS ({f}) INTERNALDATE "14-Dec-2026 10:00:00 -0300" '
                                  f'RFC822.SIZE {len(bruto)} BODY[HEADER.FIELDS (FROM TO SUBJECT DATE CONTENT-TYPE)] {{{len(cab)}}}\r\n')
                    self.escrever(cab)
                    self.escrever(")\r\n")
                else:
                    if ".PEEK" not in campos:
                        fl[u].add(r"\Seen")
                        f = " ".join(sorted(fl[u]))
                    self.escrever(f"* {seq} FETCH (UID {u} FLAGS ({f}) BODY[] {{{len(bruto)}}}\r\n")
                    self.escrever(bruto)
                    self.escrever(")\r\n")
            ok()
        elif sub == "STORE":
            cj, op, val = args.split(" ", 2)
            marcas = set(re.findall(r"\\\w+", val))
            for u in self.conj(cj, st):
                if op.startswith("+FLAGS"):
                    fl[u] |= marcas
                elif op.startswith("-FLAGS"):
                    fl[u] -= marcas
                elif op.startswith("-X-GM-LABELS") and self.sel == "INBOX" and r"\Inbox" in marcas:
                    st.pastas["[Gmail]/All Mail"][u] = msgs.pop(u)
                    st.flags["[Gmail]/All Mail"][u] = fl.pop(u)
            ok()
        elif sub == "COPY":
            cj, _, dest = args.partition(" ")
            d = dest.strip('"')
            for u in self.conj(cj, st):
                st.pastas[d][u] = msgs[u]
                st.flags[d][u] = set(fl[u])
            ok()
        elif sub == "EXPUNGE":
            self.expurgar(st, set(self.conj(args, st)))
            ok()
        else:
            self.escrever(f"{tag} BAD uid {sub}\r\n")


class Servidor(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def iniciar():
    s = Servidor(("127.0.0.1", 0), Manipulador)
    s.estado = Estado()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
