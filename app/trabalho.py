# -*- coding: utf-8 -*-
"""Roda funções demoradas (rede) fora da thread da interface e devolve o resultado nela."""
import threading

from PySide6.QtCore import QObject, Signal


class Trabalho(QObject):
    _volta = Signal(object, object)

    def __init__(self, erro_padrao=None):
        super().__init__()
        self.erro_padrao = erro_padrao
        self._volta.connect(lambda cb, arg: cb(arg) if cb else None)

    def rodar(self, fn, ok=None, erro=None):
        def alvo():
            try:
                r = fn()
            except Exception as e:  # noqa: BLE001  qualquer falha vira mensagem na tela
                self._volta.emit(erro or self.erro_padrao, e)
            else:
                self._volta.emit(ok, r)
        threading.Thread(target=alvo, daemon=True).start()
