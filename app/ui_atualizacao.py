# -*- coding: utf-8 -*-
"""Telas da atualização: verificar, mostrar novidades, baixar e reiniciar."""
from __future__ import annotations

import subprocess
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

from . import atualizador, config
from .versao import NOME, VERSAO
from .trabalho import Trabalho

INTERVALO_AUTOMATICO = 12 * 3600


class Atualizacao:
    def __init__(self, janela):
        self.janela = janela
        self.trabalho = Trabalho(self._erro)
        self.silencioso = False
        self._ocupado = False

    def verificar_se_for_hora(self):
        if not config.preferencia("verificar_ao_abrir", True):
            return
        if time.time() - float(config.preferencia("ultima_verificacao", 0)) < INTERVALO_AUTOMATICO:
            return
        self.verificar(silencioso=True)

    def verificar(self, silencioso: bool = False):
        if self._ocupado:
            return
        self._ocupado = True
        self.silencioso = silencioso
        if not silencioso:
            self.janela.statusBar().showMessage("Procurando atualizações...")
        self.trabalho.rodar(atualizador.buscar, ok=self._achou, erro=self._erro)

    def _erro(self, e: Exception):
        self._ocupado = False
        if self.silencioso:
            config.registrar_log(f"atualização: {e}")
            return
        self.janela.statusBar().clearMessage()
        QMessageBox.warning(self.janela, "Atualização", str(e))

    def _achou(self, atu):
        self._ocupado = False
        config.definir_preferencia("ultima_verificacao", time.time())
        self.janela.statusBar().clearMessage()
        if atu is None:
            if not self.silencioso:
                QMessageBox.information(self.janela, "Atualização", f"Você já está na versão mais nova ({VERSAO}).")
            return
        caixa = QMessageBox(QMessageBox.Question, "Atualização disponível",
                            f"O {NOME} {atu.versao} está disponível. Você usa a {VERSAO}.", parent=self.janela)
        if atu.notas:
            caixa.setInformativeText("Novidades:\n" + atu.notas[:1500])
        sim = caixa.addButton("Atualizar agora", QMessageBox.AcceptRole)
        caixa.addButton("Depois", QMessageBox.RejectRole)
        caixa.exec()
        if caixa.clickedButton() is sim:
            self._baixar(atu)

    def _baixar(self, atu):
        pendentes = [w for w in self.janela._composicoes if getattr(w, "_sujo", False)]
        if pendentes:
            QMessageBox.information(self.janela, "Atualização",
                                    "Há mensagens abertas sem salvar. Envie ou salve como rascunho e tente de novo.")
            return
        prog: dict = {"feito": 0, "total": atu.tamanho}
        dlg = QProgressDialog(f"Baixando o {NOME} {atu.versao}...", None, 0, 100, self.janela)
        dlg.setWindowTitle("Atualizando")
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.show()
        timer = QTimer(dlg)

        def tique():
            if prog["total"]:
                dlg.setValue(int(prog["feito"] * 100 / prog["total"]))
        timer.timeout.connect(tique)
        timer.start(200)

        def pronto(pacote):
            timer.stop()
            dlg.setLabelText("Instalando...")
            dlg.setValue(100)
            QApplication.processEvents()
            try:
                cmd = atualizador.aplicar(pacote)
            except atualizador.ErroAtualizacao as e:
                dlg.close()
                QMessageBox.warning(self.janela, "Atualização", str(e))
                return
            except Exception as e:  # noqa: BLE001
                dlg.close()
                config.registrar_log(f"atualização: falha ao aplicar ({type(e).__name__}: {e})")
                QMessageBox.warning(self.janela, "Atualização", f"Não consegui instalar: {e}")
                return
            dlg.close()
            QMessageBox.information(self.janela, "Atualização", "Atualização instalada. O programa vai reabrir.")
            if cmd:
                subprocess.Popen(cmd, close_fds=True, start_new_session=not sys.platform.startswith("win"))
            QApplication.quit()

        def falhou(e):
            timer.stop()
            dlg.close()
            QMessageBox.warning(self.janela, "Atualização", str(e))
        self.trabalho.rodar(lambda: atualizador.baixar(atu, prog), ok=pronto, erro=falhou)
