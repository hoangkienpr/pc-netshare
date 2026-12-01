import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .theme import DARK_QSS
from .ui.main_window import MainWindow


def _app_icon():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in [
        os.path.join(here, "assets", "app.ico"),
        os.path.join(here, "assets", "app.png"),
    ]:
        if os.path.exists(p):
            return QIcon(p)
    return QIcon()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_QSS)
    icon = _app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    window = MainWindow()
    if not icon.isNull():
        window.setWindowIcon(icon)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
