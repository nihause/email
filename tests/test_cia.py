# -*- coding: utf-8 -*-
"""Cliente da CIA contra um servidor falso que imita o /api/v1/chat.php."""
import http.server
import json
import threading
import unittest

from app import cia

CHAVE = "chave-de-teste"


class Falso(http.server.BaseHTTPRequestHandler):
    visto = {}

    def log_message(self, *a):
        pass

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        Falso.visto = {"caminho": self.path, "chave": self.headers.get("X-API-Key"), "corpo": corpo}
        if self.headers.get("X-API-Key") != CHAVE:
            return self._json(401, {"error": "Não autorizado. (#32031)"})
        if "limite" in corpo["messages"][-1]["content"]:
            return self._json(429, {"error": "Limite de requisições excedido. (#32034)"})
        if "vazio" in corpo["messages"][-1]["content"]:
            return self._json(200, {"message": {"role": "assistant", "content": ""}})
        self._json(200, {"model": "qwen3:14b", "message": {"role": "assistant", "content": "Prezado, ação concluída."}})

    def _json(self, codigo, obj):
        dados = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)


class TesteCia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Falso)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}/cia"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_formaliza_e_envia_do_jeito_que_a_api_pede(self):
        r = cia.formalizar("oi dr, tem novidade? preciso até sexta", CHAVE, self.base)
        self.assertEqual(r, "Prezado, ação concluída.")
        self.assertEqual(Falso.visto["caminho"], "/cia/api/v1/chat.php")
        self.assertEqual(Falso.visto["chave"], CHAVE)
        self.assertIs(Falso.visto["corpo"]["stream"], False)
        self.assertEqual([m["role"] for m in Falso.visto["corpo"]["messages"]], ["system", "user"])
        self.assertIn("preciso até sexta", Falso.visto["corpo"]["messages"][1]["content"])

    def test_chave_errada(self):
        with self.assertRaisesRegex(cia.CiaErro, "recusou a chave"):
            cia.formalizar("oi", "errada", self.base)

    def test_limite_e_resposta_vazia(self):
        with self.assertRaisesRegex(cia.CiaErro, "pedidos demais"):
            cia.formalizar("limite", CHAVE, self.base)
        with self.assertRaisesRegex(cia.CiaErro, "não devolveu"):
            cia.formalizar("vazio", CHAVE, self.base)

    def test_texto_vazio_grande_e_sem_servidor(self):
        with self.assertRaises(cia.CiaErro):
            cia.formalizar("   ", CHAVE, self.base)
        with self.assertRaisesRegex(cia.CiaErro, "grande demais"):
            cia.formalizar("a" * 20000, CHAVE, self.base)
        with self.assertRaisesRegex(cia.CiaErro, "Não consegui falar"):
            cia.formalizar("oi", CHAVE, "http://127.0.0.1:9/cia", tempo=3)
        with self.assertRaisesRegex(cia.CiaErro, "Falta a chave"):
            cia.formalizar("oi", "", self.base)


if __name__ == "__main__":
    unittest.main()
