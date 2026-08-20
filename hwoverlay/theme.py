"""Tokens visuais extraidos do layout "Hardware Overlay" (Claude Design)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont

OPACITY_MIN = 0.20
OPACITY_MAX = 0.80

MONO_FAMILIES = ["IBM Plex Mono", "Cascadia Mono", "Consolas", "Courier New", "monospace"]
SANS_FAMILIES = ["IBM Plex Sans", "Segoe UI Variable Text", "Segoe UI", "sans-serif"]

ACCENT_CHOICES = [
    ("Azul", "#3d6fd6", "#7fb2ff"),
    ("Verde", "#4fa48c", "#63c7ab"),
    ("Ambar", "#c0703c", "#e0995f"),
    ("Violeta", "#8b6fd6", "#a78bfa"),
]


def _c(r: int, g: int, b: int, a: float = 1.0) -> QColor:
    return QColor(r, g, b, max(0, min(255, round(a * 255))))


class Theme:
    """Paleta resolvida para um estado (tema/acento/opacidade)."""

    def __init__(self, dark: bool, accent: str = "", opacity: float = 1.0,
                 blur: bool = True) -> None:
        self.dark = dark
        self.opacity = max(OPACITY_MIN, min(OPACITY_MAX, opacity))
        self.blur = blur

        # Com desfoque quem tinge o painel e o acrilico do Windows; o widget
        # pinta so um veu por cima. Sem desfoque o veu precisa segurar sozinho
        # (por isso o piso: 20% de tinta sem desfoque seria ilegivel).
        veil = 0.10 if blur else 0.55 + 0.45 * self.opacity

        if dark:
            self.glass = _c(44, 48, 56, veil)
            self.stroke = _c(255, 255, 255, 0.12)
            self.fg = _c(238, 241, 246)
            self.dim = _c(228, 234, 244, 0.46)
            self.track = _c(255, 255, 255, 0.11)
            self.btn = _c(255, 255, 255, 0.06)
            self.btn_hover = _c(255, 255, 255, 0.13)
            self.warn = QColor("#e8a04a")
            self.crit = QColor("#e2705f")
            self.on_fg = QColor("#15181e")
            self.shadow = _c(0, 0, 0, 0.45)
            self.highlight = _c(255, 255, 255, 0.07)
            self.acrylic_rgb = (20, 23, 29)
            default_accent = "#7fb2ff"
        else:
            self.glass = _c(226, 232, 242, veil)
            self.stroke = _c(255, 255, 255, 0.65)
            self.fg = QColor("#1c2431")
            self.dim = _c(38, 52, 74, 0.52)
            self.track = _c(38, 52, 74, 0.13)
            self.btn = _c(255, 255, 255, 0.42)
            self.btn_hover = _c(255, 255, 255, 0.78)
            self.warn = QColor("#c07a1e")
            self.crit = QColor("#c0503c")
            self.on_fg = QColor("#ffffff")
            self.shadow = _c(38, 52, 74, 0.22)
            self.highlight = _c(255, 255, 255, 0.55)
            self.acrylic_rgb = (233, 238, 246)
            default_accent = "#3d6fd6"

        chosen = QColor(accent) if accent else QColor()
        self.accent = chosen if chosen.isValid() else QColor(default_accent)

    # ------------------------------------------------------------- fonts
    def mono(self, px: float, weight: int = 400, spacing: float = 0.0) -> QFont:
        return self._font(MONO_FAMILIES, px, weight, spacing)

    def sans(self, px: float, weight: int = 400, spacing: float = 0.0) -> QFont:
        return self._font(SANS_FAMILIES, px, weight, spacing)

    @staticmethod
    def _font(families: list[str], px: float, weight: int, spacing: float) -> QFont:
        font = QFont()
        font.setFamilies(families)
        font.setPixelSize(max(6, round(px)))
        font.setWeight(QFont.Weight(weight))
        if spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        return font

    # ------------------------------------------------------------ helper
    @property
    def acrylic_alpha(self) -> int:
        """Quanto o acrilico tinge o desfoque (0 = so o borrado, 255 = solido).

        A escala 20-80% da barra de opacidade vira 40-160 de tinta: mesmo no
        maximo sobra desfoque aparecendo, que e a ideia de vidro.
        """
        return round(200 * self.opacity)

    def meter_color(self, ratio: float) -> QColor:
        if ratio > 0.90:
            return self.crit
        if ratio > 0.75:
            return self.warn
        return self.accent
