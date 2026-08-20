"""Ponto de entrada do Hardware Monitor Overlay."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from hwoverlay import APP_TITLE
from hwoverlay.app import OverlayApp
from hwoverlay.native import SingleInstance


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setQuitOnLastWindowClosed(False)

    guard = SingleInstance("HardwareOverlay.SingleInstance")
    if guard.already_running:
        print("O Hardware Monitor ja esta em execucao.", file=sys.stderr)
        return 0

    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("Bandeja do sistema indisponivel.", file=sys.stderr)

    controller = OverlayApp(app)          # noqa: F841 - mantem as referencias vivas
    code = app.exec()
    guard.release()
    return code


if __name__ == "__main__":
    sys.exit(main())
