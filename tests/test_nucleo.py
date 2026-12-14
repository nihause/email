# -*- coding: utf-8 -*-
"""Testes offline do núcleo (não conectam no Gmail). Rodar: python -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SISTEMA_EMAIL_DADOS"] = tempfile.mkdtemp()

from app import config, gmail  # noqa: E402


class Utf7(unittest.TestCase):
    def test_ida_e_volta(self):
        for nome in ["INBOX", "[Gmail]/Enviados", "Clientes & Processos", "Ação/Cível", "日本語"]:
            self.assertEqual(gmail.utf7_decodificar(gmail.utf7_codificar(nome)), nome)

    def test_exemplo_conhecido(self):
        self.assertEqual(gmail.utf7_decodificar("Caf&AOk-"), "Café")


class Mensagens(unittest.TestCase):
    def test_montar_e_analisar(self):
        m = gmail.montar_mensagem(("Rodrigo", "r@gmail.com"), [("Ação Ltda", "a@x.com")], [], [("", "o@x.com")],
                                  "Olá, é uma prova", "<p>Texto <b>com</b> acento: ção</p>", "Texto com acento: ção",
                                  [("relatório.pdf", "application/pdf", b"%PDF-1.4 teste")],
                                  in_reply_to="<abc@x>", references="<abc@x>", incluir_cco=True)
        a = gmail.analisar(m.as_bytes(), 7)
        self.assertEqual(a.assunto, "Olá, é uma prova")
        self.assertEqual(a.para, [("Ação Ltda", "a@x.com")])
        self.assertEqual(a.cco, [("", "o@x.com")])
        self.assertIn("ção", a.html)
        self.assertIn("ção", a.texto)
        self.assertEqual(len(a.anexos), 1)
        self.assertEqual(a.anexos[0].nome, "relatório.pdf")
        self.assertEqual(a.anexos[0].dados, b"%PDF-1.4 teste")
        self.assertEqual(a.in_reply_to, "<abc@x>")

    def test_cco_fora_do_cabecalho_no_envio(self):
        m = gmail.montar_mensagem(("", "r@gmail.com"), [("", "a@x.com")], [], [("", "o@x.com")], "x", "", "oi", [])
        self.assertNotIn(b"Bcc", m.as_bytes())

    def test_imagem_embutida_cid(self):
        bruto = (b"From: a@x.com\r\nTo: b@x.com\r\nSubject: =?UTF-8?B?w6l4aWdl?=\r\nMIME-Version: 1.0\r\n"
                 b"Content-Type: multipart/related; boundary=BB\r\n\r\n--BB\r\nContent-Type: text/html; charset=iso-8859-1\r\n"
                 b"Content-Transfer-Encoding: quoted-printable\r\n\r\n<img src=\"cid:logo1\"> a=E7=E3o\r\n--BB\r\n"
                 b"Content-Type: image/png\r\nContent-ID: <logo1>\r\nContent-Transfer-Encoding: base64\r\n"
                 b"Content-Disposition: inline\r\n\r\niVBORw0KGgo=\r\n--BB--\r\n")
        a = gmail.analisar(bruto)
        self.assertEqual(a.assunto, "éxige")
        self.assertIn("ação", a.html)
        self.assertTrue(a.anexos[0].inline)
        self.assertIn("data:image/png;base64,", gmail.html_com_imagens_embutidas(a))

    def test_mensagem_anexada_e_charset_estranho(self):
        bruto = (b"From: a@x.com\r\nSubject: oi\r\nContent-Type: text/plain; charset=charset-inexistente\r\n\r\ncorpo\r\n")
        self.assertIn("corpo", gmail.analisar(bruto).texto)

    def test_enderecos(self):
        self.assertEqual(gmail.lista_enderecos('Fulano <f@x.com>; "Silva, Ana" <a@y.com>, solto@z.com, lixo'),
                         [("Fulano", "f@x.com"), ("Silva, Ana", "a@y.com"), ("", "solto@z.com")])

    def test_endereco_de_campo_ida_e_volta(self):
        campo = ", ".join(gmail.endereco_campo(n, e) for n, e in [("José", "j@x.com"), ("Silva, Ana", "a@y.com")])
        self.assertEqual(campo, 'José <j@x.com>, "Silva, Ana" <a@y.com>')
        self.assertEqual(gmail.lista_enderecos(campo), [("José", "j@x.com"), ("Silva, Ana", "a@y.com")])

    def test_texto_de_html(self):
        self.assertEqual(gmail.texto_de_html("<style>x{}</style><p>Oi&nbsp;você</p><p>Tchau</p>"), "Oi\xa0você\nTchau")


class RespostaFetch(unittest.TestCase):
    def test_resumo(self):
        cab = (b"From: =?UTF-8?Q?Jos=C3=A9?= <jose@x.com>\r\nTo: r@gmail.com\r\nSubject: Ol=?UTF-8?Q?=C3=A1?=\r\n"
               b"Content-Type: multipart/mixed; boundary=x\r\n\r\n")
        meta = rb'1 (UID 42 FLAGS (\Seen \Flagged) INTERNALDATE "14-Dec-2026 10:00:00 -0300" RFC822.SIZE 999 BODY[HEADER.FIELDS (FROM TO)] {10}'
        r = gmail._resumos_da_resposta([(meta, cab), b")"])[42]
        self.assertTrue(r.lida and r.estrela and r.anexo)
        self.assertEqual((r.de_nome, r.de_email), ("José", "jose@x.com"))
        self.assertEqual(r.assunto, "Olá")
        self.assertEqual(r.tamanho, 999)


class Config(unittest.TestCase):
    def test_conta_e_contatos(self):
        c = config.salvar_conta("a@gmail.com", "abcd efgh ijkl mnop", "A", "--\nA")
        self.assertEqual(config.senha_da_conta(c).replace(" ", ""), "abcdefghijklmnop")
        config.salvar_conta("a@gmail.com", "", "Novo nome")  # atualiza sem apagar a senha
        self.assertEqual(len(config.listar_contas()), 1)
        self.assertEqual(config.listar_contas()[0]["nome"], "Novo nome")
        self.assertEqual(config.senha_da_conta(config.listar_contas()[0]), "abcdefghijklmnop")
        config.registrar_contatos([("Zé", "ZE@x.com"), ("", "ze@x.com")])
        self.assertEqual(config.listar_contatos()["ze@x.com"]["n"], 2)
        config.remover_conta(c["id"])
        self.assertEqual(config.listar_contas(), [])


if __name__ == "__main__":
    unittest.main()
