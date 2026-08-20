"""Gera assets/hm.png e assets/hm.ico a partir do icone desenhado no codigo."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QGuiApplication  # noqa: E402
from hwoverlay.theme import Theme          # noqa: E402
from hwoverlay.tray import make_icon       # noqa: E402

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
SIZES = (16, 24, 32, 48, 64, 128, 256)


def main() -> int:
    os.makedirs(ASSETS, exist_ok=True)
    app = QGuiApplication(sys.argv)          # noqa: F841 - necessario para pintar
    icon = make_icon(Theme(True, "", 1.0), interactive=True)

    png = os.path.join(ASSETS, "hm.png")
    icon.pixmap(256, 256).save(png, "PNG")

    ico = os.path.join(ASSETS, "hm.ico")
    try:
        from PIL import Image
        base = Image.open(png)
        base.save(ico, sizes=[(s, s) for s in SIZES])
    except ImportError:
        icon.pixmap(64, 64).save(ico, "ICO")
    print("gerado:", png, "e", ico)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
