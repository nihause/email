# -*- coding: utf-8 -*-
"""Roda o ClienteGmail contra o servidor falso (sem rede externa)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["SISTEMA_EMAIL_DADOS"] = tempfile.mkdtemp()

import servidor_falso  # noqa: E402
from app import gmail  # noqa: E402


class Integracao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = servidor_falso.iniciar()
        cls.porta = cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def cliente(self, senha="boa"):
        return gmail.ClienteGmail("eu@gmail.com", senha, "Eu", imap_host="127.0.0.1", imap_porta=self.porta, imap_ssl=False)

    def test_login_errado(self):
        with self.assertRaises(gmail.ErroEmail) as c:
            self.cliente("errada").testar()
        self.assertIn("senha de app", str(c.exception))

    def test_fluxo_completo(self):
        cl = self.cliente()
        pastas = cl.pastas()
        tipos = [p.tipo for p in pastas]
        self.assertEqual(tipos[:6], ["inbox", "sent", "drafts", "all", "spam", "trash"])
        self.assertNotIn("[Gmail]", [p.id for p in pastas])
        self.assertEqual(next(p for p in pastas if p.tipo == "inbox").nao_lidas, 1)
        self.assertIn("Aç", [p.nome for p in pastas if p.tipo == "marcador"][0][:2] + "")  # "A&AOc-&AOM-o" = "Aç ã o"

        total, itens = cl.listar("INBOX")
        self.assertEqual(total, 3)
        self.assertEqual([i.assunto for i in itens], ["Oferta çãõ", "Com anexo", "Primeira"])
        self.assertTrue(itens[1].anexo and itens[0].estrela and not itens[2].lida)
        self.assertEqual(itens[2].de_nome, "José")

        self.assertEqual(cl.listar("INBOX", filtro="nao_lidas")[0], 1)
        self.assertEqual(cl.listar("INBOX", filtro="estrela")[0], 1)
        self.assertEqual(cl.listar("INBOX", consulta="contrato")[0], 1)
        self.assertEqual(cl.listar("INBOX", consulta="ação")[0], 1)  # busca com acento (literal)
        self.assertEqual(cl.listar("INBOX", limite=2, deslocamento=2)[1][0].assunto, "Primeira")

        anexo = next(i for i in itens if i.anexo)
        m = cl.abrir("INBOX", anexo.uid)
        self.assertEqual(m.anexos[0].nome, "contrato.pdf")
        self.assertEqual(cl.baixar_anexo("INBOX", anexo.uid, 0).dados, b"%PDF-1")
        html = cl.abrir("INBOX", itens[0].uid)
        self.assertIn("ação", html.html)

        nova = next(i for i in cl.listar("INBOX")[1] if i.assunto == "Primeira")
        self.assertFalse(nova.lida)
        cl.abrir("INBOX", nova.uid, marcar_lida=True)
        self.assertTrue(next(i for i in cl.listar("INBOX")[1] if i.uid == nova.uid).lida)
        cl.marcar("INBOX", [nova.uid], "\\Flagged", True)
        self.assertEqual(cl.listar("INBOX", filtro="estrela")[0], 2)

        cl.arquivar("INBOX", [nova.uid])
        self.assertEqual(cl.listar("INBOX")[0], 2)
        self.assertEqual(cl.listar("[Gmail]/All Mail")[0], 1)

        alvo = itens[1].uid
        self.assertFalse(cl.excluir("INBOX", [alvo], "inbox"))
        self.assertEqual(cl.listar("INBOX")[0], 1)
        self.assertEqual(cl.listar("[Gmail]/Trash")[0], 1)
        self.assertTrue(cl.excluir("[Gmail]/Trash", [alvo], "trash"))
        self.assertEqual(cl.listar("[Gmail]/Trash")[0], 0)

    def test_rascunho(self):
        cl = self.cliente()
        cl.pastas(contar=False)
        msg = gmail.montar_mensagem(("Eu", "eu@gmail.com"), [("", "a@x.com")], [], [("", "o@x.com")], "Meu rascunho", "<p>oi</p>", "oi", [], incluir_cco=True)
        uid1 = cl.salvar_rascunho(msg)
        self.assertTrue(uid1)
        uid2 = cl.salvar_rascunho(msg, apagar_uid=uid1)
        total, itens = cl.listar("[Gmail]/Drafts")
        self.assertEqual([i.uid for i in itens], [uid2])
        self.assertTrue(itens[0].rascunho)
        self.assertEqual(cl.abrir("[Gmail]/Drafts", uid2).cco, [("", "o@x.com")])
        cl.esvaziar("[Gmail]/Drafts")
        self.assertEqual(cl.listar("[Gmail]/Drafts")[0], 0)


if __name__ == "__main__":
    unittest.main()
