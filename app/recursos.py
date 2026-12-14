# -*- coding: utf-8 -*-
import sys
from pathlib import Path


def caminho(nome: str) -> Path:
    """Arquivo que acompanha o programa (ícone etc.), tanto rodando por python quanto empacotado."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "app" / nome
