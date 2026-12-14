# -*- coding: utf-8 -*-
"""Janela de nova mensagem, resposta, encaminhamento e edição de rascunho."""
from __future__ import annotations

import os

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QKeySequence, QTextCharFormat, QTextCursor, QTextListFormat
from PySide6.QtWidgets import (QApplication, QComboBox, QCompleter, QFileDialog, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QTextEdit,
                               QToolBar, QVBoxLayout, QWidget)

from . import cia, config, gmail
from .trabalho import Trabalho

LIMITE_ANEXOS = 25 * 1024 * 1024  # limite do Gmail


class CompletadorLista(QCompleter):
    """Autocompleta o último endereço de um campo separado por vírgulas."""

    def splitPath(self, caminho: str):
        return [caminho.split(",")[-1].strip()]

    def pathFromIndex(self, indice):
        anteriores = [p.strip() for p in self.widget().text().split(",")[:-1] if p.strip()]
        anteriores.append(indice.data())
        return ", ".join(anteriores) + ", "


class Composicao(QWidget):
    def __init__(self, principal, dados: dict):
        """dados: conta_id, para, cc, cco, assunto, html, in_reply_to, references, anexos[Anexo], rascunho_uid"""
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.principal = principal
        self.trabalho = Trabalho(self._falha)
        self.in_reply_to = dados.get("in_reply_to", "")
        self.references = dados.get("references", "")
        self.rascunho_uid: int | None = dados.get("rascunho_uid")
        self.anexos: list[gmail.Anexo] = list(dados.get("anexos", []))
        self._sujo = False
        self._enviando = False
        self._salvando = False
        self.setWindowTitle(dados.get("assunto") or "Nova mensagem")
        self.resize(820, 640)
        self.setAcceptDrops(True)

        self.de = QComboBox()
        for c in config.listar_contas():
            self.de.addItem(c["email"], c["id"])
        i = self.de.findData(dados.get("conta_id"))
        self.de.setCurrentIndex(max(i, 0))

        self.para, self.cc, self.cco = QLineEdit(), QLineEdit(), QLineEdit()
        self.assunto = QLineEdit()
        for campo in (self.para, self.cc, self.cco):
            comp = CompletadorLista(QStringListModel(self._sugestoes()), self)
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
            campo.setCompleter(comp)
        self.para.setText(dados.get("para", ""))
        self.cc.setText(dados.get("cc", ""))
        self.cco.setText(dados.get("cco", ""))
        self.assunto.setText(dados.get("assunto", ""))

        self.btn_cc = QPushButton("Cc / Cco")
        self.btn_cc.setFlat(True)
        self.btn_cc.clicked.connect(self._mostrar_copias)
        linha_para = QHBoxLayout()
        linha_para.addWidget(self.para, 1)
        linha_para.addWidget(self.btn_cc)

        self.form = QFormLayout()
        self.form.addRow("De", self.de)
        self.form.addRow("Para", linha_para)
        self.form.addRow("Cc", self.cc)
        self.form.addRow("Cco", self.cco)
        self.form.addRow("Assunto", self.assunto)
        if not (dados.get("cc") or dados.get("cco")):
            self._copias(False)

        self.editor = QTextEdit()
        self.editor.setAcceptRichText(True)
        self.editor.setFont(QFont("Arial", 11))
        self.editor.setHtml(dados.get("html", ""))
        self.editor.document().setModified(False)

        barra = QToolBar()
        for texto, atalho, fn in (("N", "Ctrl+B", self._negrito), ("I", "Ctrl+I", self._italico),
                                  ("S", "Ctrl+U", self._sublinhado)):
            a = QAction(texto, self)
            a.setShortcut(QKeySequence(atalho))
            a.triggered.connect(fn)
            barra.addAction(a)
        for texto, fn in (("• Lista", lambda: self._lista(QTextListFormat.ListDisc)),
                          ("1. Lista", lambda: self._lista(QTextListFormat.ListDecimal)),
                          ("Link", self._link)):
            a = QAction(texto, self)
            a.triggered.connect(fn)
            barra.addAction(a)
        a = QAction("Anexar arquivo", self)
        a.triggered.connect(self._escolher_arquivos)
        barra.addAction(a)
        self.acao_cia = QAction("Formalizar com a CIA", self)
        self.acao_cia.setToolTip("Reescreve o texto (ou só o trecho selecionado) em linguagem formal, usando a CIA. "
                                 "Ctrl+Z desfaz.")
        self.acao_cia.triggered.connect(self.formalizar)
        barra.addAction(self.acao_cia)

        self.faixa_anexos = QHBoxLayout()
        self.faixa_anexos.setContentsMargins(0, 0, 0, 0)
        self.area_anexos = QWidget()
        self.area_anexos.setLayout(self.faixa_anexos)

        self.btn_enviar = QPushButton("Enviar")
        self.btn_enviar.setDefault(True)
        self.btn_enviar.setShortcut(QKeySequence("Ctrl+Return"))
        self.btn_enviar.clicked.connect(self.enviar)
        self.btn_rascunho = QPushButton("Salvar rascunho")
        self.btn_rascunho.clicked.connect(lambda: self.salvar_rascunho(False))
        descartar = QPushButton("Descartar")
        descartar.clicked.connect(self.descartar)
        self.status = QLabel("")
        rodape = QHBoxLayout()
        rodape.addWidget(self.btn_enviar)
        rodape.addWidget(self.btn_rascunho)
        rodape.addWidget(descartar)
        rodape.addWidget(self.status, 1)

        raiz = QVBoxLayout(self)
        raiz.addLayout(self.form)
        raiz.addWidget(barra)
        raiz.addWidget(self.editor, 1)
        raiz.addWidget(self.area_anexos)
        raiz.addLayout(rodape)
        self._redesenhar_anexos()

        for campo in (self.para, self.cc, self.cco, self.assunto):
            campo.textEdited.connect(self._marcar_sujo)
        self.editor.textChanged.connect(self._marcar_sujo)
        self._sujo = False
        self.auto = QTimer(self)
        self.auto.timeout.connect(self._autosalvar)
        self.auto.start(60_000)
        (self.para if not dados.get("para") else self.editor).setFocus()

    # -- campos
    def _sugestoes(self) -> list[str]:
        contatos = config.listar_contatos()
        ordem = sorted(contatos.items(), key=lambda kv: -kv[1]["n"])
        return [gmail.endereco_campo(v["nome"], e) for e, v in ordem]

    def _copias(self, mostrar: bool):
        for campo in (self.cc, self.cco):
            self.form.setRowVisible(campo, mostrar)

    def _mostrar_copias(self):
        self._copias(True)
        self.btn_cc.hide()

    def _marcar_sujo(self, *_):
        self._sujo = True

    # -- formatação
    def _negrito(self):
        f = QTextCharFormat()
        f.setFontWeight(QFont.Normal if self.editor.fontWeight() > 50 else QFont.Bold)
        self.editor.mergeCurrentCharFormat(f)

    def _italico(self):
        f = QTextCharFormat()
        f.setFontItalic(not self.editor.fontItalic())
        self.editor.mergeCurrentCharFormat(f)

    def _sublinhado(self):
        f = QTextCharFormat()
        f.setFontUnderline(not self.editor.fontUnderline())
        self.editor.mergeCurrentCharFormat(f)

    def _lista(self, estilo):
        self.editor.textCursor().createList(estilo)

    def _link(self):
        url, ok = QInputDialog.getText(self, "Inserir link", "Endereço (https://...)")
        if not ok or not url.strip():
            return
        url = url.strip()
        c = self.editor.textCursor()
        texto = c.selectedText() or url
        c.insertHtml(f'<a href="{url}">{texto}</a>&nbsp;')

    # -- anexos
    # -- CIA
    def formalizar(self):
        cursor = self.editor.textCursor()
        so_selecao = cursor.hasSelection()
        texto = (cursor.selection().toPlainText() if so_selecao else self.editor.toPlainText()).replace("\u2029", "\n").strip()
        if not texto:
            QMessageBox.information(self, "Formalizar com a CIA", "Escreva o texto da mensagem primeiro.")
            return
        k = cia.chave()
        if not k:
            k, ok = QInputDialog.getText(self, "Chave da CIA", "Cole a chave da API da CIA (fica guardada neste computador):",
                                         QLineEdit.Password)
            if not ok or not k.strip():
                return
            cia.salvar_chave(k)
        self.acao_cia.setEnabled(False)
        self.status.setText("A CIA está formalizando o texto, aguarde…")
        if so_selecao:
            inicio, fim = cursor.selectionStart(), cursor.selectionEnd()
        else:
            inicio, fim = 0, self.editor.document().characterCount() - 1
        self.trabalho.rodar(lambda: cia.formalizar(texto, k),
                            lambda novo: self._formalizado(novo, inicio, fim, texto),
                            self._falha_cia)

    def _formalizado(self, novo: str, inicio: int, fim: int, original: str):
        self.acao_cia.setEnabled(True)
        self.status.setText("")
        atual = self.editor.textCursor()
        atual.setPosition(inicio)
        atual.setPosition(min(fim, self.editor.document().characterCount() - 1), QTextCursor.KeepAnchor)
        if atual.selection().toPlainText().replace("\u2029", "\n").strip() != original:
            QMessageBox.information(self, "Formalizar com a CIA",
                                    "O texto mudou enquanto a CIA trabalhava, então não troquei nada.\n\n" + novo)

            return
        atual.beginEditBlock()
        atual.insertText(novo)
        atual.endEditBlock()
        self.status.setText("Texto formalizado pela CIA. Confira antes de enviar (Ctrl+Z desfaz).")

    def _falha_cia(self, e):
        self.acao_cia.setEnabled(True)
        self.status.setText("")
        if isinstance(e, cia.CiaErro) and "chave" in str(e).lower() and "recusou" in str(e).lower():
            cia.salvar_chave("")  # chave errada: pede de novo no próximo clique
        QMessageBox.warning(self, "Formalizar com a CIA", str(e))

    def _escolher_arquivos(self):
        caminhos, _ = QFileDialog.getOpenFileNames(self, "Anexar arquivos")
        self._adicionar_arquivos(caminhos)

    def _adicionar_arquivos(self, caminhos: list[str]):
        for cam in caminhos:
            try:
                with open(cam, "rb") as f:
                    dados = f.read()
            except OSError as e:
                QMessageBox.warning(self, "Anexo", f"Não consegui ler {cam}: {e}")
                continue
            nome = os.path.basename(cam)
            if sum(a.tamanho for a in self.anexos) + len(dados) > LIMITE_ANEXOS:
                QMessageBox.warning(self, "Anexo", "O Gmail aceita no máximo 25 MB por mensagem. "
                                    f"Não anexei {nome}.")
                continue
            self.anexos.append(gmail.Anexo(len(self.anexos), nome, gmail.tipo_do_arquivo(nome), len(dados), dados=dados))
            self._sujo = True
        self._redesenhar_anexos()

    def _redesenhar_anexos(self):
        while self.faixa_anexos.count():
            w = self.faixa_anexos.takeAt(0).widget()
            if w:
                w.deleteLater()
        for a in self.anexos:
            b = QPushButton(f"{a.nome} ({_tamanho(a.tamanho)})  ✕")
            b.setToolTip("Clique para remover este anexo")
            b.clicked.connect(lambda _=False, alvo=a: self._remover_anexo(alvo))
            self.faixa_anexos.addWidget(b)
        self.faixa_anexos.addStretch(1)
        self.area_anexos.setVisible(bool(self.anexos))

    def _remover_anexo(self, a):
        self.anexos.remove(a)
        self._sujo = True
        self._redesenhar_anexos()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self._adicionar_arquivos([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # -- montar
    def _montar(self, incluir_cco: bool):
        conta_id = self.de.currentData()
        conta = next(c for c in config.listar_contas() if c["id"] == conta_id)
        para, cc, cco = (gmail.lista_enderecos(c.text()) for c in (self.para, self.cc, self.cco))
        html = html_limpo(self.editor.document())
        texto = self.editor.toPlainText()
        msg = gmail.montar_mensagem(
            (conta.get("nome", ""), conta["email"]), para, cc, cco, self.assunto.text().strip(), html, texto,
            [(a.nome, a.tipo, a.dados) for a in self.anexos], self.in_reply_to, self.references, incluir_cco)
        return conta_id, msg, para + cc + cco

    # -- ações
    def enviar(self):
        if self._enviando:
            return
        for campo, nome in ((self.para, "Para"), (self.cc, "Cc"), (self.cco, "Cco")):
            bruto = campo.text().replace(";", ",")
            partes = [p for p in bruto.split(",") if p.strip()]
            if len(gmail.lista_enderecos(campo.text())) < len(partes):
                QMessageBox.warning(self, "Endereço inválido", f"Confira os endereços do campo {nome}.")
                return
        conta_id, msg, todos = self._montar(False)
        if not todos:
            QMessageBox.warning(self, "Enviar", "Informe pelo menos um destinatário.")
            return
        if not self.assunto.text().strip():
            r = QMessageBox.question(self, "Sem assunto", "Enviar mesmo sem assunto?")
            if r != QMessageBox.Yes:
                return
        cliente = self.principal.cliente(conta_id)
        enderecos = [e for _, e in todos]
        self._enviando = True
        self.btn_enviar.setEnabled(False)
        self.status.setText("Enviando...")
        rasc = self.rascunho_uid

        def tarefa():
            cliente.enviar(msg, enderecos)
            if rasc:
                try:
                    cliente.apagar_definitivo(cliente.pasta_do_tipo("drafts").id, [rasc])
                except gmail.ErroEmail:
                    pass
            return True
        self.trabalho.rodar(tarefa, ok=lambda _: self._enviou(todos))

    def _enviou(self, todos):
        config.registrar_contatos(todos)
        self._sujo = False
        self.principal.avisar("Mensagem enviada para " + ", ".join(e for _, e in todos) + ".")
        self.principal.depois_de_enviar()
        self.close()

    def salvar_rascunho(self, silencioso: bool):
        if self._salvando or self._enviando:
            return
        try:
            conta_id, msg, _ = self._montar(True)
        except StopIteration:
            return
        cliente = self.principal.cliente(conta_id)
        antigo = self.rascunho_uid
        self._salvando = True
        if not silencioso:
            self.status.setText("Salvando rascunho...")

        def tarefa():
            return cliente.salvar_rascunho(msg, antigo)
        self.trabalho.rodar(tarefa, ok=self._rascunho_salvo, erro=self._falha_rascunho)

    def _rascunho_salvo(self, uid):
        self._salvando = False
        self.rascunho_uid = uid
        self._sujo = False
        self.status.setText("Rascunho salvo.")
        self.principal.depois_de_rascunho()

    def _falha_rascunho(self, e):
        self._salvando = False
        self.status.setText(f"Rascunho não salvo: {e}")

    def _autosalvar(self):
        if self._sujo and not self._enviando:
            self.salvar_rascunho(True)

    def descartar(self):
        if self._sujo or self.anexos or self.rascunho_uid:
            r = QMessageBox.question(self, "Descartar", "Descartar esta mensagem?" + (
                "\nO rascunho salvo também será apagado." if self.rascunho_uid else ""))
            if r != QMessageBox.Yes:
                return
        if self.rascunho_uid:
            cliente = self.principal.cliente(self.de.currentData())
            uid = self.rascunho_uid
            self.trabalho.rodar(lambda: cliente.apagar_definitivo(cliente.pasta_do_tipo("drafts").id, [uid]),
                                ok=lambda _: self.principal.depois_de_rascunho())
        self._sujo = False
        self.rascunho_uid = None
        self.close()

    def closeEvent(self, e):
        if self._sujo and not self._enviando:
            caixa = QMessageBox(QMessageBox.Question, "Mensagem não enviada",
                                "Salvar como rascunho antes de fechar?", parent=self)
            salvar = caixa.addButton("Salvar rascunho", QMessageBox.AcceptRole)
            caixa.addButton("Descartar", QMessageBox.DestructiveRole)
            cancelar = caixa.addButton("Continuar editando", QMessageBox.RejectRole)
            caixa.exec()
            if caixa.clickedButton() is cancelar:
                e.ignore()
                return
            if caixa.clickedButton() is salvar:
                self.salvar_rascunho(True)
        self.principal.composicao_fechada(self)
        super().closeEvent(e)

    def _falha(self, e):
        self._enviando = False
        self.btn_enviar.setEnabled(True)
        self.status.setText("")
        QMessageBox.warning(self, "Erro", str(e))


def html_limpo(doc) -> str:
    """HTML simples e enxuto do texto digitado. O toHtml() do Qt traz DOCTYPE antigo, meta qrichtext e estilos
    em pt em cada parágrafo, coisas que filtros de spam estranham e que fazem a mensagem parecer gerada por máquina."""
    import html as _h
    saida: list[str] = []
    lista_aberta = ""
    bloco = doc.begin()
    while bloco.isValid():
        partes: list[str] = []
        it = bloco.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.isValid():
                texto = _h.escape(frag.text().replace("\u2028", "\n")).replace("\n", "<br>")
                f = frag.charFormat()
                if texto.strip() or texto:
                    if f.fontWeight() >= 700:
                        texto = f"<b>{texto}</b>"
                    if f.fontItalic():
                        texto = f"<i>{texto}</i>"
                    if f.fontUnderline() and not f.isAnchor():
                        texto = f"<u>{texto}</u>"
                    if f.isAnchor() and f.anchorHref():
                        texto = f'<a href="{_h.escape(f.anchorHref(), quote=True)}">{texto}</a>'
                partes.append(texto)
            it += 1
        conteudo = "".join(partes) or "<br>"
        lista = bloco.textList()
        if lista is not None:
            marca = "ol" if lista.format().style() in (-4, -5, -6, -7, -8, -9, -10, -11, -12) else "ul"
            if lista_aberta != marca:
                if lista_aberta:
                    saida.append(f"</{lista_aberta}>")
                saida.append(f"<{marca}>")
                lista_aberta = marca
            saida.append(f"<li>{conteudo}</li>")
        else:
            if lista_aberta:
                saida.append(f"</{lista_aberta}>")
                lista_aberta = ""
            saida.append(f"<div>{conteudo}</div>")
        bloco = bloco.next()
    if lista_aberta:
        saida.append(f"</{lista_aberta}>")
    corpo = "".join(saida)
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
            f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:11pt">{corpo}</div></body></html>')


def _tamanho(n: int) -> str:
    for un in ("B", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{n:.0f} {un}" if un == "B" else f"{n:.1f} {un}"
        n /= 1024
    return ""
