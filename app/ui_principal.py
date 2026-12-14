# -*- coding: utf-8 -*-
"""Janela principal: pastas, lista de mensagens e painel de leitura."""
from __future__ import annotations

import html as _html
import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRect, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QKeySequence, QPainter
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QAbstractItemView, QStyle, QStyledItemDelegate, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QToolBar, QVBoxLayout,
                               QWidget)

from . import config, gmail
from .gmail import ClienteGmail, ErroEmail, Mensagem, Pasta, Resumo
from .trabalho import Trabalho
from .ui_composicao import Composicao
from .ui_atualizacao import Atualizacao
from .ui_contas import DialogoContas
from .versao import NOME, VERSAO

POR_PAGINA = 50
FILTROS = [("Todas", "todas"), ("Não lidas", "nao_lidas"), ("Com estrela", "estrela"), ("Com anexo", "anexo")]


ICONES = {"inbox": "📥", "starred": "⭐", "sent": "📤", "drafts": "📝", "important": "❗",
          "all": "🗂", "spam": "🚫", "trash": "🗑", "marcador": "🏷"}


class DelegadoPasta(QStyledItemDelegate):
    """Desenha cada pasta com ícone, nome e contador alinhado à direita."""

    def sizeHint(self, opt, idx):
        return QSize(opt.rect.width(), 26 if idx.data(Qt.UserRole + 1) else 36)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect
        if idx.data(Qt.UserRole + 1):
            f = QFont(opt.font)
            f.setPointSizeF(max(7.5, f.pointSizeF() - 1.5))
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#7a8794"))
            p.drawText(r.adjusted(14, 8, -8, 0), Qt.AlignLeft | Qt.AlignVCenter, idx.data(Qt.DisplayRole))
            p.restore()
            return
        pasta: Pasta = idx.data(Qt.UserRole)
        marcada = bool(opt.state & QStyle.State_Selected)
        if marcada:
            p.setBrush(QColor("#dbe8f7"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r.adjusted(6, 2, -6, -2), 6, 6)
            p.setBrush(QColor("#0f6cbd"))
            p.drawRoundedRect(QRect(r.left() + 6, r.top() + 8, 3, r.height() - 16), 1.5, 1.5)
        elif opt.state & QStyle.State_MouseOver:
            p.setBrush(QColor("#e7edf5"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r.adjusted(6, 2, -6, -2), 6, 6)
        nivel = pasta.nome.count("/") if pasta.tipo == "marcador" else 0
        nome = pasta.nome.rsplit("/", 1)[-1]
        recuo = 16 + nivel * 14
        p.setPen(QColor("#1f2d3d"))
        fi = QFont(opt.font)
        fi.setPointSizeF(fi.pointSizeF() + 1)
        p.setFont(fi)
        p.drawText(QRect(r.left() + recuo, r.top(), 26, r.height()), Qt.AlignCenter, ICONES.get(pasta.tipo, "🏷"))
        negrito = pasta.nao_lidas > 0 and pasta.tipo != "drafts"
        f = QFont(opt.font)
        f.setBold(negrito or marcada)
        p.setFont(f)
        p.setPen(QColor("#0b3a66") if marcada else QColor("#1f2d3d"))
        direita = 52
        p.drawText(r.adjusted(recuo + 34, 0, -direita, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(nome, Qt.ElideRight, r.width() - recuo - 34 - direita))
        numero = pasta.nao_lidas if pasta.tipo != "drafts" else pasta.total
        if numero:
            fb = QFont(opt.font)
            fb.setBold(pasta.tipo != "drafts")
            p.setFont(fb)
            p.setPen(QColor("#0f6cbd") if pasta.tipo != "drafts" else QColor("#7a8794"))
            p.drawText(r.adjusted(0, 0, -16, 0), Qt.AlignRight | Qt.AlignVCenter, str(numero))
        p.restore()


class PaginaSegura(QWebEnginePage):
    """Mostra o e-mail sem scripts; clique em link abre no navegador do sistema."""

    def __init__(self, ao_mailto, pai=None):
        super().__init__(pai)
        self.ao_mailto = ao_mailto
        s = self.settings()
        s.setAttribute(QWebEngineSettings.JavascriptEnabled, False)
        s.setAttribute(QWebEngineSettings.PluginsEnabled, False)
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)

    def acceptNavigationRequest(self, url, tipo, principal):
        if tipo == QWebEnginePage.NavigationTypeLinkClicked:
            if url.scheme() == "mailto":
                self.ao_mailto(url)
            elif url.scheme() in ("http", "https"):
                QDesktopServices.openUrl(url)
            return False
        return True


def _formatar_data(d: datetime | None, longo: bool = False) -> str:
    if d is None:
        return ""
    if longo:
        return d.strftime("%d/%m/%Y %H:%M")
    hoje = datetime.now()
    if d.date() == hoje.date():
        return d.strftime("%H:%M")
    if d.year == hoje.year:
        return d.strftime("%d/%m")
    return d.strftime("%d/%m/%y")


def _pessoas(pares) -> str:
    return ", ".join(f"{n} <{e}>" if n else e for n, e in pares)


def _pagina_email(m: Mensagem) -> str:
    csp = "default-src 'none'; style-src 'unsafe-inline'; font-src data: https:; img-src data: https: http:"
    if m.html:
        corpo = gmail.html_com_imagens_embutidas(m)
    else:
        txt = _html.escape(m.texto or "")
        txt = re.sub(r"(https?://[^\s<>\"]+)", r'<a href="\1">\1</a>', txt)
        corpo = f'<pre style="white-space:pre-wrap;font:14px Segoe UI,Arial,sans-serif;margin:0">{txt}</pre>'
    return (f'<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{csp}">'
            '<base target="_blank"><style>body{background:#fff;color:#000;margin:14px;word-wrap:break-word}'
            f'</style>{corpo}')


class Principal(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(NOME)
        self.resize(1320, 800)
        self.trabalho = Trabalho(self._falha)
        self._clientes: dict[str, ClienteGmail] = {}
        self._composicoes: list[Composicao] = []
        self.conta: dict | None = None
        self.pastas: list[Pasta] = []
        self.pasta: Pasta | None = None
        self.itens: list[Resumo] = []
        self.total = 0
        self.msg: Mensagem | None = None
        self._pedido = 0          # evita resposta velha sobrescrever a tela
        self._leitura = 0
        self._maior_uid_visto = 0
        self._arquivo_leitura = config.pasta_dados() / "leitura.html"

        self.atualizacao = Atualizacao(self)
        self._montar_interface()
        self._montar_barra()
        self._montar_menu()
        self.auto = QTimer(self)
        self.auto.timeout.connect(lambda: self.atualizar(silencioso=True))
        self.auto.start(60_000)
        cfg = QSettings("RodrigoChagas", "SistemaEmail")
        if cfg.contains("geometria"):
            self.restoreGeometry(cfg.value("geometria"))
        if cfg.contains("divisor"):
            self.divisor.restoreState(cfg.value("divisor"))
        QTimer.singleShot(0, self._iniciar)
        QTimer.singleShot(4000, self.atualizacao.verificar_se_for_hora)

    # ------------------------------------------------------------ interface
    def _montar_interface(self):
        self.combo_conta = QComboBox()
        self.combo_conta.currentIndexChanged.connect(self._trocar_conta)
        self.lista_pastas = QListWidget()
        self.lista_pastas.setItemDelegate(DelegadoPasta(self.lista_pastas))
        self.lista_pastas.setMouseTracking(True)
        self.lista_pastas.setFrameShape(QFrame.NoFrame)
        self.lista_pastas.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.lista_pastas.setStyleSheet("QListWidget{background:#f3f6fa;outline:0}")
        self.lista_pastas.currentItemChanged.connect(self._trocar_pasta)
        esq = QWidget()
        esq.setStyleSheet("QWidget#lateral{background:#f3f6fa}")
        esq.setObjectName("lateral")
        esq.setMinimumWidth(210)
        le = QVBoxLayout(esq)
        le.setContentsMargins(6, 6, 6, 6)
        botao_novo = QPushButton("Nova mensagem")
        botao_novo.setStyleSheet("padding:8px;font-weight:bold;background:#0f6cbd;color:white;border-radius:4px")
        botao_novo.clicked.connect(lambda: self.nova())
        le.addWidget(botao_novo)
        le.addWidget(self.combo_conta)
        le.addWidget(self.lista_pastas, 1)

        self.busca = QLineEdit()
        self.busca.setPlaceholderText("Pesquisar (aceita from:, to:, has:attachment, after:2026/1/1 ...)")
        self.busca.setClearButtonEnabled(True)
        self.busca.returnPressed.connect(lambda: self.carregar(zerar=True))
        self.filtro = QComboBox()
        for rotulo, valor in FILTROS:
            self.filtro.addItem(rotulo, valor)
        self.filtro.currentIndexChanged.connect(lambda: self.carregar(zerar=True))
        topo = QHBoxLayout()
        topo.addWidget(self.busca, 1)
        topo.addWidget(self.filtro)

        self.tabela = QTableWidget(0, 5)
        self.tabela.setHorizontalHeaderLabels(["", "De", "Assunto", "Data", ""])
        self.tabela.verticalHeader().hide()
        self.tabela.setShowGrid(False)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tabela.setEditTriggers(QAbstractItemView.NoEditTriggers)
        cab = self.tabela.horizontalHeader()
        cab.setSectionResizeMode(0, QHeaderView.Fixed)
        cab.setSectionResizeMode(4, QHeaderView.Fixed)
        cab.setSectionResizeMode(1, QHeaderView.Interactive)
        cab.setSectionResizeMode(2, QHeaderView.Stretch)
        cab.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tabela.setColumnWidth(0, 28)
        self.tabela.setColumnWidth(1, 190)
        self.tabela.setColumnWidth(3, 70)
        self.tabela.setColumnWidth(4, 26)
        self.tabela.itemSelectionChanged.connect(self._selecao_mudou)
        self.tabela.cellClicked.connect(self._clique_celula)
        self.tabela.cellDoubleClicked.connect(lambda *_: self._abrir_rascunho_se_for())
        self.rodape_lista = QLabel("")
        self.mais = QPushButton("Carregar mais")
        self.mais.clicked.connect(lambda: self.carregar(zerar=False))
        self.mais.hide()
        base = QHBoxLayout()
        base.addWidget(self.rodape_lista, 1)
        base.addWidget(self.mais)
        meio = QWidget()
        lm = QVBoxLayout(meio)
        lm.setContentsMargins(6, 6, 6, 6)
        lm.addLayout(topo)
        lm.addWidget(self.tabela, 1)
        lm.addLayout(base)

        self.l_assunto = QLabel("")
        f = QFont()
        f.setPointSize(14)
        f.setBold(True)
        self.l_assunto.setFont(f)
        self.l_assunto.setWordWrap(True)
        self.l_assunto.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.l_cabecalho = QLabel("")
        self.l_cabecalho.setWordWrap(True)
        self.l_cabecalho.setTextFormat(Qt.RichText)
        self.l_cabecalho.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.faixa_anexos = QHBoxLayout()
        self.area_anexos = QWidget()
        self.area_anexos.setLayout(self.faixa_anexos)
        self.faixa_anexos.setContentsMargins(0, 0, 0, 0)
        self.web = QWebEngineView()
        self.web.setPage(PaginaSegura(self._mailto, self.web))
        self.web.setHtml("")
        dir_ = QWidget()
        ld = QVBoxLayout(dir_)
        ld.setContentsMargins(10, 8, 10, 8)
        ld.addWidget(self.l_assunto)
        ld.addWidget(self.l_cabecalho)
        ld.addWidget(self.area_anexos)
        ld.addWidget(self.web, 1)
        self.area_anexos.hide()

        self.divisor = QSplitter()
        self.divisor.addWidget(esq)
        self.divisor.addWidget(meio)
        self.divisor.addWidget(dir_)
        self.divisor.setSizes([230, 480, 610])
        self.divisor.setStretchFactor(2, 1)
        self.setCentralWidget(self.divisor)
        self.statusBar().showMessage("Pronto")

    def _montar_barra(self):
        barra = QToolBar("Ações")
        barra.setMovable(False)
        self.addToolBar(barra)

        def acao(texto, atalho, fn):
            a = QAction(texto, self)
            if atalho:
                a.setShortcut(QKeySequence(atalho))
            a.triggered.connect(fn)
            barra.addAction(a)
            self.addAction(a)
            return a
        acao("Nova", "Ctrl+N", lambda: self.nova())
        barra.addSeparator()
        acao("Responder", "Ctrl+R", lambda: self.responder(False))
        acao("Responder a todos", "Ctrl+Shift+R", lambda: self.responder(True))
        acao("Encaminhar", "Ctrl+Shift+F", self.encaminhar)
        barra.addSeparator()
        acao("Arquivar", "E", self.arquivar)
        acao("Excluir", "Delete", self.excluir)
        acao("Spam", "Ctrl+J", self.spam)
        mover = QPushButton("Mover para ▾")
        mover.setFlat(True)
        self.menu_mover = QMenu(self)
        mover.setMenu(self.menu_mover)
        barra.addWidget(mover)
        barra.addSeparator()
        self.a_lida = acao("Marcar como não lida", "Ctrl+U", self.alternar_lida)
        self.a_estrela = acao("Estrela", "Ctrl+Shift+S", self.alternar_estrela)
        barra.addSeparator()
        acao("Atualizar", "F5", lambda: self.atualizar())
        acao("Contas", "", self.abrir_contas)
        acao("Pesquisar", "Ctrl+F", lambda: self.busca.setFocus())

    def _montar_menu(self):
        ajuda = self.menuBar().addMenu("Ajuda")
        ajuda.addAction("Verificar atualizações...", lambda: self.atualizacao.verificar(silencioso=False))
        auto = QAction("Verificar atualizações ao abrir", self, checkable=True)
        auto.setChecked(bool(config.preferencia("verificar_ao_abrir", True)))
        auto.toggled.connect(lambda v: config.definir_preferencia("verificar_ao_abrir", bool(v)))
        ajuda.addAction(auto)
        ajuda.addSeparator()
        ajuda.addAction("Sobre o " + NOME, self._sobre)

    def _sobre(self):
        QMessageBox.about(self, "Sobre o " + NOME,
                          f"<b>{NOME} {VERSAO}</b><br>Cliente de e-mail simples para contas Gmail.<br><br>"
                          f"Dados em: {config.pasta_dados()}<br>RODSOFT, https://rodsoft.com.br")

    # --------------------------------------------------------------- contas
    def cliente(self, conta_id: str) -> ClienteGmail:
        if conta_id not in self._clientes:
            c = next(c for c in config.listar_contas() if c["id"] == conta_id)
            self._clientes[conta_id] = ClienteGmail(c["email"], config.senha_da_conta(c), c.get("nome", ""))
        return self._clientes[conta_id]

    def _iniciar(self):
        if not config.listar_contas():
            self.abrir_contas()
        self._preencher_contas()

    def abrir_contas(self):
        DialogoContas(self).exec()
        for c in self._clientes.values():
            c.fechar()
        self._clientes.clear()
        self._preencher_contas()

    def _preencher_contas(self):
        atual = self.conta["id"] if self.conta else None
        self.combo_conta.blockSignals(True)
        self.combo_conta.clear()
        for c in config.listar_contas():
            self.combo_conta.addItem(c["email"], c)
        self.combo_conta.blockSignals(False)
        i = max(0, self.combo_conta.findText(next((c["email"] for c in config.listar_contas() if c["id"] == atual), "")))
        self.combo_conta.setCurrentIndex(i if self.combo_conta.count() else -1)
        if self.combo_conta.count():
            self._trocar_conta()
        else:
            self.conta = None
            self.lista_pastas.clear()
            self.tabela.setRowCount(0)

    def _trocar_conta(self, *_):
        self.conta = self.combo_conta.currentData()
        self.pasta = None
        self.pastas = []
        self.lista_pastas.clear()
        self.limpar_leitura()
        self.tabela.setRowCount(0)
        if self.conta:
            self.carregar_pastas(abrir_caixa=True)

    # --------------------------------------------------------------- pastas
    def carregar_pastas(self, abrir_caixa: bool = False):
        if not self.conta:
            return
        conta_id = self.conta["id"]
        cl = self.cliente(conta_id)
        self.statusBar().showMessage("Conectando ao Gmail...")

        def ok(pastas):
            if not self.conta or self.conta["id"] != conta_id:
                return
            self.pastas = pastas
            self._desenhar_pastas(abrir_caixa)
            self.statusBar().showMessage("Pronto", 3000)
        self.trabalho.rodar(cl.pastas, ok=ok)

    def _desenhar_pastas(self, abrir_caixa: bool = False):
        self.lista_pastas.blockSignals(True)
        self.lista_pastas.clear()
        escolhida = None
        marcadores_ok = False
        for p in self.pastas:
            if p.tipo == "marcador" and not marcadores_ok:
                marcadores_ok = True
                cab = QListWidgetItem("MARCADORES")
                cab.setFlags(Qt.NoItemFlags)
                cab.setData(Qt.UserRole + 1, True)
                self.lista_pastas.addItem(cab)
            it = QListWidgetItem(p.nome)
            it.setData(Qt.UserRole, p)
            self.lista_pastas.addItem(it)
            if (self.pasta and p.id == self.pasta.id) or (abrir_caixa and p.tipo == "inbox"):
                escolhida = it
        if escolhida:
            self.lista_pastas.setCurrentItem(escolhida)
            self.pasta = escolhida.data(Qt.UserRole)
        self.lista_pastas.blockSignals(False)
        self._mover_menu()
        if abrir_caixa and escolhida:
            self.carregar(zerar=True)
        self._titulo()

    def _mover_menu(self):
        self.menu_mover.clear()
        for p in self.pastas:
            if p.tipo in ("starred", "important", "drafts") or (self.pasta and p.id == self.pasta.id):
                continue
            self.menu_mover.addAction(p.nome, lambda p=p: self.mover_para(p))

    def _trocar_pasta(self, atual, _antigo):
        if atual is None or atual.data(Qt.UserRole) is None:
            return
        self.pasta = atual.data(Qt.UserRole)
        self.busca.clear()
        self._mover_menu()
        self.limpar_leitura()
        self.carregar(zerar=True)

    def _titulo(self):
        n = next((p.nao_lidas for p in self.pastas if p.tipo == "inbox"), 0)
        self.setWindowTitle(f"({n}) {NOME}" if n else NOME)

    # ---------------------------------------------------------------- lista
    def carregar(self, zerar: bool = True, silencioso: bool = False):
        if not (self.conta and self.pasta):
            return
        self._pedido += 1
        pedido = self._pedido
        conta_id, pasta = self.conta["id"], self.pasta
        deslocamento = 0 if zerar else len(self.itens)
        q, filtro = self.busca.text(), self.filtro.currentData()
        cl = self.cliente(conta_id)
        if not silencioso:
            self.statusBar().showMessage("Carregando mensagens...")

        def tarefa():
            return cl.listar(pasta.id, q, filtro, POR_PAGINA, deslocamento)

        def ok(r):
            if pedido != self._pedido:
                return
            total, itens = r
            self.total = total
            if zerar:
                if silencioso:
                    self._avisar_novas(itens)
                self.itens = itens
            else:
                self.itens += itens
            self._desenhar_lista(manter=silencioso)
            self.statusBar().showMessage("Pronto", 3000)
        self.trabalho.rodar(tarefa, ok=ok)

    def _avisar_novas(self, itens: list[Resumo]):
        if self.pasta and self.pasta.tipo == "inbox" and itens and not self.busca.text():
            maior = max(i.uid for i in itens)
            if self._maior_uid_visto and maior > self._maior_uid_visto:
                novas = [i for i in itens if i.uid > self._maior_uid_visto and not i.lida]
                if novas:
                    self.statusBar().showMessage(f"{len(novas)} nova(s): {novas[0].de_nome} — {novas[0].assunto}", 15000)
                    from PySide6.QtWidgets import QApplication
                    QApplication.alert(self)

    def _desenhar_lista(self, manter: bool = False):
        selecionados = set(self._uids_selecionados()) if manter else set()
        self.tabela.blockSignals(True)
        self.tabela.setRowCount(len(self.itens))
        saida = self.pasta and self.pasta.tipo in ("sent", "drafts")
        for r, it in enumerate(self.itens):
            quem = (("Para: " + it.para) if it.para else "(sem destinatário)") if saida else it.de_nome
            if it.rascunho and not saida:
                quem = "[Rascunho] " + quem
            celulas = ["★" if it.estrela else "☆", quem, it.assunto, _formatar_data(it.data), "📎" if it.anexo else ""]
            for c, txt in enumerate(celulas):
                cel = QTableWidgetItem(txt)
                cel.setData(Qt.UserRole, it.uid)
                if c == 0 and it.estrela:
                    cel.setForeground(Qt.darkYellow)
                self._estilo_linha(cel, it.lida)
                self.tabela.setItem(r, c, cel)
            if it.uid in selecionados:
                self.tabela.selectRow(r) if len(selecionados) == 1 else None
        self.tabela.blockSignals(False)
        if selecionados and len(selecionados) == 1:
            self._reselecionar(next(iter(selecionados)))
        if self.itens:
            self._maior_uid_visto = max(self._maior_uid_visto, max(i.uid for i in self.itens)) \
                if self.pasta and self.pasta.tipo == "inbox" else self._maior_uid_visto
        self.rodape_lista.setText(f"{len(self.itens)} de {self.total} mensagens" if self.total else "Nenhuma mensagem")
        self.mais.setVisible(len(self.itens) < self.total)

    def _reselecionar(self, uid: int):
        for r, it in enumerate(self.itens):
            if it.uid == uid:
                self.tabela.blockSignals(True)
                self.tabela.selectRow(r)
                self.tabela.blockSignals(False)
                return

    @staticmethod
    def _estilo_linha(cel: QTableWidgetItem, lida: bool):
        f = cel.font()
        f.setBold(not lida)
        cel.setFont(f)

    def _linha_de(self, uid: int) -> int:
        return next((r for r, i in enumerate(self.itens) if i.uid == uid), -1)

    def _uids_selecionados(self) -> list[int]:
        linhas = sorted({i.row() for i in self.tabela.selectedIndexes()})
        return [self.itens[r].uid for r in linhas if r < len(self.itens)]

    def _resumos_selecionados(self) -> list[Resumo]:
        linhas = sorted({i.row() for i in self.tabela.selectedIndexes()})
        return [self.itens[r] for r in linhas if r < len(self.itens)]

    def _clique_celula(self, linha: int, coluna: int):
        if coluna == 0 and linha < len(self.itens):
            it = self.itens[linha]
            self._definir_estrela([it], not it.estrela)

    # -------------------------------------------------------------- leitura
    def _selecao_mudou(self):
        sel = self._resumos_selecionados()
        self._atualizar_rotulos(sel)
        if len(sel) == 1:
            self.abrir_mensagem(sel[0])
        elif len(sel) > 1:
            self.limpar_leitura(f"{len(sel)} mensagens selecionadas")

    def _atualizar_rotulos(self, sel: list[Resumo]):
        todas_lidas = bool(sel) and all(s.lida for s in sel)
        self.a_lida.setText("Marcar como não lida" if todas_lidas or not sel else "Marcar como lida")
        todas_estrela = bool(sel) and all(s.estrela for s in sel)
        self.a_estrela.setText("Tirar estrela" if todas_estrela else "Estrela")

    def limpar_leitura(self, texto: str = ""):
        self._leitura += 1
        self.msg = None
        self.l_assunto.setText(texto)
        self.l_cabecalho.setText("")
        self.area_anexos.hide()
        self.web.setHtml("")

    def abrir_mensagem(self, it: Resumo):
        if not (self.conta and self.pasta):
            return
        self._leitura += 1
        marca = self._leitura
        cl, pasta = self.cliente(self.conta["id"]), self.pasta
        self.l_assunto.setText(it.assunto)
        self.l_cabecalho.setText("Carregando...")
        marcar = not it.lida

        def ok(m: Mensagem):
            if marca != self._leitura:
                return
            self.msg = m
            self._mostrar(m)
            if marcar:
                it.lida = True
                self._pintar(it)
                self._ajustar_contagem(pasta, -1)
            self._atualizar_rotulos(self._resumos_selecionados())
            pares = [m.de] + m.para + m.cc
            config.registrar_contatos([(n, e) for n, e in pares if e and e.lower() != self.conta["email"].lower()])
        self.trabalho.rodar(lambda: cl.abrir(pasta.id, it.uid, marcar), ok=ok)

    def _mostrar(self, m: Mensagem):
        self.l_assunto.setText(m.assunto or "(sem assunto)")
        linhas = [f"<b>De:</b> {_html.escape(_pessoas([m.de]))}",
                  f"<b>Para:</b> {_html.escape(_pessoas(m.para))}"]
        if m.cc:
            linhas.append(f"<b>Cc:</b> {_html.escape(_pessoas(m.cc))}")
        if m.cco:
            linhas.append(f"<b>Cco:</b> {_html.escape(_pessoas(m.cco))}")
        linhas.append(f"<b>Data:</b> {_formatar_data(m.data, True)}")
        self.l_cabecalho.setText("<br>".join(linhas))
        while self.faixa_anexos.count():
            w = self.faixa_anexos.takeAt(0).widget()
            if w:
                w.deleteLater()
        visiveis = [a for a in m.anexos if not a.inline or not m.html]
        for a in visiveis:
            b = QPushButton(f"📎 {a.nome} ({_tam(a.tamanho)})")
            b.clicked.connect(lambda _=False, a=a: self.salvar_anexo(a))
            self.faixa_anexos.addWidget(b)
        self.faixa_anexos.addStretch(1)
        self.area_anexos.setVisible(bool(visiveis))
        self._renderizar(m)

    def _renderizar(self, m: Mensagem):
        self._arquivo_leitura.write_text(_pagina_email(m), encoding="utf-8")
        self.web.load(QUrl.fromLocalFile(str(self._arquivo_leitura)))

    def salvar_anexo(self, a: gmail.Anexo):
        destino, _ = QFileDialog.getSaveFileName(self, "Salvar anexo", str(Path.home() / "Downloads" / a.nome))
        if destino:
            Path(destino).write_bytes(a.dados)
            self.statusBar().showMessage(f"Anexo salvo em {destino}", 8000)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(destino).parent)))

    # ------------------------------------------------------------- escrever
    def _assinatura_html(self) -> str:
        sig = (self.conta or {}).get("assinatura", "")
        return "<br><br>-- <br>" + _html.escape(sig).replace("\n", "<br>") if sig else ""

    def nova(self, para: str = ""):
        if not self.conta:
            self.abrir_contas()
            return
        self._abrir_composicao({"conta_id": self.conta["id"], "para": para,
                                "html": "<p></p>" + self._assinatura_html()})

    def _mailto(self, url: QUrl):
        self.nova(url.path())

    def _citacao(self, m: Mensagem, cabecalho: str) -> str:
        texto = m.texto or gmail.texto_de_html(m.html)
        corpo = _html.escape(texto).replace("\n", "<br>")
        return (f'<br><br>{_html.escape(cabecalho)}<br>'
                f'<blockquote style="margin-left:0;padding-left:10px;border-left:3px solid #aaa;color:#444">{corpo}</blockquote>')

    def responder(self, todos: bool):
        m = self.msg
        if not (m and self.conta):
            self.statusBar().showMessage("Abra uma mensagem para responder.", 4000)
            return
        meu = self.conta["email"].lower()
        destino = m.responder_para or [m.de]
        cc: list[tuple[str, str]] = []
        if todos:
            vistos = {e.lower() for _, e in destino} | {meu}
            for n, e in m.para + m.cc:
                if e.lower() not in vistos:
                    vistos.add(e.lower())
                    cc.append((n, e))
        assunto = m.assunto if re.match(r"(?i)^(re|res)\s*:", m.assunto) else "Re: " + m.assunto
        quem = _pessoas([m.de])
        self._abrir_composicao({
            "conta_id": self.conta["id"], "para": ", ".join(gmail.endereco_campo(n, e) for n, e in destino),
            "cc": ", ".join(gmail.endereco_campo(n, e) for n, e in cc), "assunto": assunto,
            "html": "<p></p>" + self._assinatura_html() + self._citacao(m, f"Em {_formatar_data(m.data, True)}, {quem} escreveu:"),
            "in_reply_to": m.message_id, "references": (m.references + " " + m.message_id).strip()})

    def encaminhar(self):
        m = self.msg
        if not (m and self.conta):
            self.statusBar().showMessage("Abra uma mensagem para encaminhar.", 4000)
            return
        assunto = m.assunto if re.match(r"(?i)^(enc|fwd?)\s*:", m.assunto) else "Enc: " + m.assunto
        cab = (f"---------- Mensagem encaminhada ----------\nDe: {_pessoas([m.de])}\nData: {_formatar_data(m.data, True)}\n"
               f"Assunto: {m.assunto}\nPara: {_pessoas(m.para)}")
        self._abrir_composicao({
            "conta_id": self.conta["id"], "assunto": assunto, "anexos": list(m.anexos),
            "html": "<p></p>" + self._assinatura_html() + self._citacao(m, cab)})

    def _abrir_rascunho_se_for(self):
        if not (self.pasta and self.pasta.tipo == "drafts"):
            return
        m = self.msg
        sel = self._resumos_selecionados()
        if not (m and len(sel) == 1 and m.uid == sel[0].uid):
            return
        self._abrir_composicao({
            "conta_id": self.conta["id"], "rascunho_uid": m.uid, "assunto": m.assunto,
            "para": ", ".join(gmail.endereco_campo(n, e) for n, e in m.para),
            "cc": ", ".join(gmail.endereco_campo(n, e) for n, e in m.cc),
            "cco": ", ".join(gmail.endereco_campo(n, e) for n, e in m.cco),
            "html": m.html or _html.escape(m.texto).replace("\n", "<br>"),
            "in_reply_to": m.in_reply_to, "references": m.references, "anexos": list(m.anexos)})

    def _abrir_composicao(self, dados: dict):
        w = Composicao(self, dados)
        self._composicoes.append(w)
        w.show()

    def composicao_fechada(self, w):
        if w in self._composicoes:
            self._composicoes.remove(w)

    def avisar(self, texto: str):
        self.statusBar().showMessage(texto, 8000)

    def depois_de_enviar(self):
        QTimer.singleShot(2500, lambda: self._recarregar_se("sent", "drafts"))

    def depois_de_rascunho(self):
        QTimer.singleShot(500, lambda: self._recarregar_se("drafts"))

    def _recarregar_se(self, *tipos: str):
        if self.pasta and self.pasta.tipo in tipos:
            self.carregar(zerar=True, silencioso=True)
        self.carregar_pastas()

    # --------------------------------------------------------------- ações
    def _alvos(self) -> list[Resumo]:
        return self._resumos_selecionados()

    def _tirar_da_lista(self, alvos: list[Resumo]):
        if not alvos:
            return
        uids = {a.uid for a in alvos}
        primeira = min(self._linha_de(u) for u in uids)
        nao_lidas = sum(1 for a in alvos if not a.lida)
        self.tabela.blockSignals(True)
        self.itens = [i for i in self.itens if i.uid not in uids]
        self.total = max(0, self.total - len(uids))
        self._desenhar_lista()
        self.tabela.clearSelection()
        self.tabela.blockSignals(False)
        self.limpar_leitura()
        if self.pasta and nao_lidas:
            self._ajustar_contagem(self.pasta, -nao_lidas)
        if self.itens:
            self.tabela.selectRow(min(primeira, len(self.itens) - 1))

    def _acao(self, rotulo: str, fn, alvos: list[Resumo], remove: bool = True):
        if not (alvos and self.conta and self.pasta):
            self.statusBar().showMessage("Selecione uma mensagem.", 3000)
            return
        cl, pasta = self.cliente(self.conta["id"]), self.pasta
        uids = [a.uid for a in alvos]
        if remove:
            self._tirar_da_lista(alvos)
        self.statusBar().showMessage(rotulo + "...")

        def ok(_):
            self.statusBar().showMessage(rotulo + ": feito.", 4000)
            QTimer.singleShot(1500, self.carregar_pastas)

        def erro(e):
            self._falha(e)
            self.carregar(zerar=True, silencioso=True)
        self.trabalho.rodar(lambda: fn(cl, pasta, uids), ok=ok, erro=erro)

    def arquivar(self):
        if self.pasta and self.pasta.tipo in ("all",):
            self.statusBar().showMessage("Esta mensagem já está em Todos os e-mails.", 4000)
            return
        self._acao("Arquivando", lambda cl, p, u: cl.arquivar(p.id, u), self._alvos())

    def excluir(self):
        alvos = self._alvos()
        if self.pasta and self.pasta.tipo in ("trash", "spam") and alvos:
            r = QMessageBox.question(self, "Excluir definitivamente",
                                     f"Apagar {len(alvos)} mensagem(ns) para sempre? Isso não pode ser desfeito.")
            if r != QMessageBox.Yes:
                return
        self._acao("Excluindo", lambda cl, p, u: cl.excluir(p.id, u, p.tipo), alvos)

    def spam(self):
        self._acao("Enviando para o spam", lambda cl, p, u: cl.mover(p.id, u, cl.pasta_do_tipo("spam").id), self._alvos())

    def mover_para(self, destino: Pasta):
        self._acao(f"Movendo para {destino.nome}", lambda cl, p, u: cl.mover(p.id, u, destino.id), self._alvos())

    def alternar_lida(self):
        alvos = self._alvos()
        if not alvos:
            return
        ligar = not all(a.lida for a in alvos)
        mudam = [a for a in alvos if a.lida != ligar]
        for a in mudam:
            a.lida = ligar
            self._pintar(a)
        if self.pasta:
            self._ajustar_contagem(self.pasta, -len(mudam) if ligar else len(mudam))
        self._atualizar_rotulos(alvos)
        self._acao("Atualizando", lambda cl, p, u: cl.marcar(p.id, u, "\\Seen", ligar), alvos, remove=False)

    def alternar_estrela(self):
        alvos = self._alvos()
        if alvos:
            self._definir_estrela(alvos, not all(a.estrela for a in alvos))

    def _definir_estrela(self, alvos: list[Resumo], ligar: bool):
        if not (self.conta and self.pasta):
            return
        for a in alvos:
            a.estrela = ligar
            self._pintar(a)
        if self.pasta.tipo == "starred" and not ligar:
            self._acao("Atualizando", lambda cl, p, u: cl.marcar(p.id, u, "\\Flagged", ligar), alvos, remove=True)
            return
        self._atualizar_rotulos(self._resumos_selecionados())
        self._acao("Atualizando", lambda cl, p, u: cl.marcar(p.id, u, "\\Flagged", ligar), alvos, remove=False)

    def _pintar(self, it: Resumo):
        r = self._linha_de(it.uid)
        if r < 0:
            return
        for c in range(5):
            cel = self.tabela.item(r, c)
            if cel:
                self._estilo_linha(cel, it.lida)
        self.tabela.item(r, 0).setText("★" if it.estrela else "☆")

    def _ajustar_contagem(self, pasta: Pasta, delta: int):
        pasta.nao_lidas = max(0, pasta.nao_lidas + delta)
        for i in range(self.lista_pastas.count()):
            it = self.lista_pastas.item(i)
            if it.data(Qt.UserRole) is not None and it.data(Qt.UserRole).id == pasta.id:
                it.setData(Qt.UserRole, pasta)
        self.lista_pastas.viewport().update()
        self._titulo()

    def atualizar(self, silencioso: bool = False):
        if not self.conta:
            return
        if not silencioso:
            self.statusBar().showMessage("Atualizando...")
        self.carregar(zerar=True, silencioso=silencioso)
        self.carregar_pastas()

    # ---------------------------------------------------------------- misc
    def _falha(self, e: Exception):
        self.statusBar().showMessage("")
        if isinstance(e, ErroEmail):
            self.statusBar().showMessage(str(e), 15000)
            if "recusou o login" in str(e):
                QMessageBox.warning(self, "Login recusado", str(e))
        else:
            QMessageBox.critical(self, "Erro inesperado", f"{type(e).__name__}: {e}")

    def closeEvent(self, e):
        for w in list(self._composicoes):
            if not w.close():
                e.ignore()
                return
        cfg = QSettings("RodrigoChagas", "SistemaEmail")
        cfg.setValue("geometria", self.saveGeometry())
        cfg.setValue("divisor", self.divisor.saveState())
        for c in self._clientes.values():
            c.fechar()
        super().closeEvent(e)


def _tam(n: int) -> str:
    for un in ("B", "KB", "MB", "GB"):
        if n < 1024 or un == "GB":
            return f"{n:.0f} {un}" if un == "B" else f"{n:.1f} {un}"
        n /= 1024
    return ""
