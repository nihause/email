# -*- coding: utf-8 -*-
"""Gera app/icone.png e app/icone.ico. Rodar: python tools/gerar_icone.py"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPolygonF

app = QGuiApplication(sys.argv)


def desenhar(tam: int) -> QImage:
    img = QImage(tam, tam, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, tam, tam)
    g.setColorAt(0, QColor("#2b8ae6"))
    g.setColorAt(1, QColor("#0a4f8f"))
    p.setBrush(QBrush(g))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, tam, tam), tam * 0.22, tam * 0.22)
    m = tam * 0.2
    env = QRectF(m, tam * 0.29, tam - 2 * m, tam * 0.42)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(env, tam * 0.05, tam * 0.05)
    pen = QPen(QColor("#0a4f8f"), max(2.0, tam * 0.035), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(env.left() + tam * 0.03, env.top() + tam * 0.04),
                              QPointF(tam / 2, env.top() + env.height() * 0.58),
                              QPointF(env.right() - tam * 0.03, env.top() + tam * 0.04)]))
    p.end()
    return img


saida = Path(__file__).resolve().parent.parent / "app"
desenhar(256).save(str(saida / "icone.png"))
desenhar(256).save(str(saida / "icone.ico"), "ICO")
print("ícones gerados em", saida)
