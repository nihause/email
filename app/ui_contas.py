# -*- coding: utf-8 -*-
"""Janela para cadastrar as contas Gmail."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from . import config
from .gmail import ClienteGmail
from .trabalho import Trabalho


class DialogoContas(QDialog):
    def __init__(self, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Contas de e-mail")
        self.resize(720, 420)
        self.trabalho = Trabalho(self._falha)
        self._editando: str | None = None

        self.lista = QListWidget()
        self.lista.setMaximumWidth(220)
        self.lista.currentRowChanged.connect(self._escolheu)
        self.btn_nova = QPushButton("Nova conta")
        self.btn_nova.clicked.connect(self._nova)
        self.btn_remover = QPushButton("Remover")
        self.btn_remover.clicked.connect(self._remover)

        esq = QVBoxLayout()
        esq.addWidget(self.lista)
        esq.addWidget(self.btn_nova)
        esq.addWidget(self.btn_remover)

        self.f_email, self.f_senha, self.f_nome = QLineEdit(), QLineEdit(), QLineEdit()
        self.f_senha.setEchoMode(QLineEdit.Password)
        self.f_email.setPlaceholderText("seunome@gmail.com")
        self.f_senha.setPlaceholderText("16 letras da senha de app (deixe vazio para manter)")
        self.f_assinatura = QPlainTextEdit()
        self.f_assinatura.setPlaceholderText("Assinatura que entra no fim das mensagens novas")
        form = QFormLayout()
        form.addRow("E-mail", self.f_email)
        form.addRow("Senha de app", self.f_senha)
        form.addRow("Nome de envio", self.f_nome)
        form.addRow("Assinatura", self.f_assinatura)

        ajuda = QLabel(
            "O Gmail não aceita a senha normal em programas. Crie uma <b>senha de app</b>: "
            "ative a verificação em duas etapas na conta Google e gere a senha em "
            '<a href="https://myaccount.google.com/apppasswords">myaccount.google.com/apppasswords</a>. '
            "Ela aparece em 4 blocos de 4 letras; pode colar com os espaços.")
        ajuda.setWordWrap(True)
        ajuda.setOpenExternalLinks(True)
        ajuda.setTextFormat(Qt.RichText)

        self.status = QLabel("")
        self.btn_salvar = QPushButton("Testar e salvar")
        self.btn_salvar.setDefault(True)
        self.btn_salvar.clicked.connect(self._salvar)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.accept)
        base = QHBoxLayout()
        base.addWidget(self.status, 1)
        base.addWidget(self.btn_salvar)
        base.addWidget(fechar)

        dir_ = QVBoxLayout()
        dir_.addWidget(ajuda)
        dir_.addLayout(form)
        dir_.addLayout(base)
        raiz = QHBoxLayout(self)
        raiz.addLayout(esq)
        raiz.addLayout(dir_, 1)
        self._recarregar()
        if self.lista.count() == 0:
            self._nova()

    def _recarregar(self, selecionar: str | None = None):
        self.lista.blockSignals(True)
        self.lista.clear()
        for c in config.listar_contas():
            self.lista.addItem(c["email"])
        self.lista.blockSignals(False)
        contas = config.listar_contas()
        if selecionar:
            for i, c in enumerate(contas):
                if c["id"] == selecionar:
                    self.lista.setCurrentRow(i)
                    return
        elif contas:
            self.lista.setCurrentRow(0)

    def _escolheu(self, linha: int):
        contas = config.listar_contas()
        if not 0 <= linha < len(contas):
            return
        c = contas[linha]
        self._editando = c["id"]
        self.f_email.setText(c["email"])
        self.f_email.setReadOnly(True)
        self.f_senha.clear()
        self.f_nome.setText(c.get("nome", ""))
        self.f_assinatura.setPlainText(c.get("assinatura", ""))
        self.status.setText("")

    def _nova(self):
        self.lista.blockSignals(True)
        self.lista.clearSelection()
        self.lista.setCurrentRow(-1)
        self.lista.blockSignals(False)
        self._editando = None
        self.f_email.setReadOnly(False)
        for f in (self.f_email, self.f_senha, self.f_nome):
            f.clear()
        self.f_assinatura.clear()
        self.f_email.setFocus()

    def _remover(self):
        if not self._editando:
            return
        if QMessageBox.question(self, "Remover conta",
                                "Remover esta conta do programa? Os e-mails continuam no Gmail.") != QMessageBox.Yes:
            return
        config.remover_conta(self._editando)
        self._editando = None
        self._recarregar()
        if self.lista.count() == 0:
            self._nova()

    def _salvar(self):
        email = self.f_email.text().strip()
        senha = "".join(self.f_senha.text().split())
        if "@" not in email:
            self.status.setText("Informe o e-mail.")
            return
        antigo = next((c for c in config.listar_contas() if c["id"] == self._editando), None)
        if not senha and antigo:
            senha = config.senha_da_conta(antigo)
        if not senha:
            self.status.setText("Informe a senha de app.")
            return
        self.btn_salvar.setEnabled(False)
        self.status.setText("Testando login no Gmail...")
        nome = self.f_nome.text()

        def testar():
            ClienteGmail(email, senha, nome).testar()
            return True
        self.trabalho.rodar(testar, ok=lambda _: self._gravar(email, senha), erro=self._falha)

    def _gravar(self, email: str, senha: str):
        c = config.salvar_conta(email, senha, self.f_nome.text(), self.f_assinatura.toPlainText(), self._editando)
        self.btn_salvar.setEnabled(True)
        self.status.setText("Conta salva.")
        self._recarregar(c["id"])

    def _falha(self, e: Exception):
        self.btn_salvar.setEnabled(True)
        self.status.setText("")
        QMessageBox.warning(self, "Não foi possível entrar", str(e))
