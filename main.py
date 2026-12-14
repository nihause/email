# -*- coding: utf-8 -*-
"""Email (Gmail). Rodar: python main.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import config  # noqa: E402
from app.ui_principal import Principal  # noqa: E402


def _erro_nao_tratado(tipo, valor, tb):
    """Sem isto, erro dentro de um clique some em silêncio quando roda sem console."""
    import traceback
    texto = "".join(traceback.format_exception(tipo, valor, tb))
    config.registrar_log("ERRO NÃO TRATADO\n" + texto)
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.critical(None, "Erro inesperado",
                         f"{tipo.__name__}: {valor}\n\nDetalhes gravados em:\n{config.pasta_dados() / 'registro.log'}")


def main() -> int:
    app = QApplication(sys.argv)
    sys.excepthook = _erro_nao_tratado
    app.setApplicationName("Email")
    from PySide6.QtGui import QIcon
    from app import recursos
    app.setWindowIcon(QIcon(str(recursos.caminho("icone.png"))))
    app.setStyle("Fusion")
    janela = Principal()
    janela.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
