"""Widgets desenhados a mao, seguindo o layout do Claude Design."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation,
                            QRectF, QSize, Qt, Signal)
from PySide6.QtGui import (QColor, QFontMetricsF, QPainter, QPainterPath, QPen)
from PySide6.QtWidgets import QWidget

from . import native
from .sensors import MetricSpec
from .theme import Theme

RADIUS = 14.0


def paint_panel(painter: QPainter, rect: QRectF, theme: Theme, radius: float,
                border: Optional[QColor] = None, border_width: float = 1.0) -> None:
    """Fundo "vidro" arredondado + borda + brilho superior interno."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.glass)
    painter.drawRoundedRect(rect, radius, radius)

    inner = rect.adjusted(border_width / 2, border_width / 2, -border_width / 2, -border_width / 2)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(border or theme.stroke, border_width))
    painter.drawRoundedRect(inner, radius, radius)

    highlight = QPainterPath()
    highlight.addRoundedRect(rect.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
    painter.setClipPath(highlight)
    painter.setPen(QPen(theme.highlight, 1))
    painter.drawLine(QPointF(rect.left() + radius, rect.top() + 1.0),
                     QPointF(rect.right() - radius, rect.top() + 1.0))
    painter.setClipping(False)


class MetricColumn(QWidget):
    """Uma coluna: rotulo, valor + unidade e a barrinha de progresso."""

    BASE_W = 76.0

    def __init__(self, spec: MetricSpec, theme: Theme, scale: float, meters: bool,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.theme = theme
        self.scale = scale
        self.meters = meters
        self._text = "--"
        self._fill = 0.0
        self._target = 0.0
        self._color = theme.accent
        self.parts: list[tuple[str, float]] = []   # (letra, uso) por disco
        self._anim = QPropertyAnimation(self, b"fill", self)
        self._anim.setDuration(650)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._sync_fonts()

    # ------------------------------------------------------------ layout
    def _sync_fonts(self) -> None:
        s = self.scale
        self.f_label = self.theme.mono(9.5 * s, 500, 1.5 * s)
        self.f_value = self.theme.mono(18 * s, 600)
        self.f_unit = self.theme.mono(10 * s, 400)
        self.f_part = self.theme.mono(8.5 * s, 500)
        self.updateGeometry()
        self.update()

    def _meters_height(self) -> float:
        """Altura do bloco de medidores: 1 barra, ou 1 por disco."""
        s = self.scale
        if len(self.parts) > 1:
            return len(self.parts) * 10 * s + (len(self.parts) - 1) * 2 * s
        return 3 * s

    def sizeHint(self) -> QSize:
        s = self.scale
        fm_l = QFontMetricsF(self.f_label)
        fm_v = QFontMetricsF(self.f_value)
        height = fm_l.height() + 6 * s + fm_v.height()
        if self.meters:
            height += 6 * s + self._meters_height()
        return QSize(round(self.BASE_W * s), round(height))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def apply_theme(self, theme: Theme, scale: float, meters: bool) -> None:
        self.theme, self.scale, self.meters = theme, scale, meters
        self._sync_fonts()

    # ------------------------------------------------------------- dados
    def set_reading(self, value: Optional[float], ratio: float,
                    parts: list[tuple[str, float]] | None = None) -> bool:
        """Devolve True quando o numero de barras mudou (a altura mudou junto)."""
        parts = parts or []
        resized = len(parts) != len(self.parts)
        self.parts = parts
        if resized:
            self.updateGeometry()
        if value is None:
            self._text = "--"
            self._target = 0.0
        else:
            self._text = f"{value:.{self.spec.dec}f}"
            self._target = max(0.0, min(1.0, ratio))
        self._color = self.theme.meter_color(self._target)
        self._anim.stop()
        self._anim.setStartValue(self._fill)
        self._anim.setEndValue(self._target)
        self._anim.start()
        self.update()
        return resized

    def _get_fill(self) -> float:
        return self._fill

    def _set_fill(self, value: float) -> None:
        self._fill = value
        self.update()

    fill = Property(float, _get_fill, _set_fill)

    # ------------------------------------------------------------ pintura
    def paintEvent(self, event) -> None:  # noqa: N802
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        fm_l = QFontMetricsF(self.f_label)
        fm_v = QFontMetricsF(self.f_value)
        fm_u = QFontMetricsF(self.f_unit)

        p.setFont(self.f_label)
        p.setPen(self.theme.dim)
        p.drawText(QPointF(0, fm_l.ascent()), self.spec.label.upper())

        baseline = fm_l.height() + 6 * s + fm_v.ascent()
        p.setFont(self.f_value)
        p.setPen(self.theme.fg)
        p.drawText(QPointF(0, baseline), self._text)

        if self.spec.unit:
            p.setFont(self.f_unit)
            p.setPen(self.theme.dim)
            p.drawText(QPointF(fm_v.horizontalAdvance(self._text) + 2 * s, baseline),
                       self.spec.unit)

        if self.meters:
            h = 3 * s
            p.setPen(Qt.PenStyle.NoPen)
            if len(self.parts) > 1:
                # uma barra por disco, com a letra da unidade a esquerda; a
                # letra sai de dentro da largura da barra, nao alem dela
                fm_p = QFontMetricsF(self.f_part)
                letter_w = max(fm_p.horizontalAdvance(letter) for letter, _ in self.parts)
                bar_x = letter_w + 4 * s
                row_h, gap = 10 * s, 2 * s
                top = self.height() - self._meters_height()
                for index, (letter, ratio) in enumerate(self.parts):
                    y = top + index * (row_h + gap)
                    p.setFont(self.f_part)
                    p.setPen(self.theme.dim)
                    p.drawText(QPointF(0, y + fm_p.ascent()), letter)
                    p.setPen(Qt.PenStyle.NoPen)
                    bar_y = y + (row_h - h) / 2
                    bar_w = self.width() - bar_x
                    p.setBrush(self.theme.track)
                    p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, h), h / 2, h / 2)
                    p.setBrush(self.theme.meter_color(ratio))
                    p.drawRoundedRect(QRectF(bar_x, bar_y, max(h, bar_w * min(1.0, ratio)), h),
                                      h / 2, h / 2)
            else:
                top = self.height() - h
                p.setBrush(self.theme.track)
                p.drawRoundedRect(QRectF(0, top, self.width(), h), h / 2, h / 2)
                p.setBrush(self._color)
                p.drawRoundedRect(QRectF(0, top, max(h, self.width() * self._fill), h),
                                  h / 2, h / 2)
        _ = fm_u


class IconButton(QWidget):
    """Botao 30x30 com fundo suave no hover e icone rotacionavel."""

    clicked = Signal()

    def __init__(self, kind: str, theme: Theme, scale: float, tooltip: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind                 # "plus" | "chevron"
        self.theme = theme
        self.scale = scale
        self._hover = False
        self._angle = 0.0
        self._anim = QPropertyAnimation(self, b"angle", self)
        self._anim.setDuration(300)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._sync_size()

    def _sync_size(self) -> None:
        # quadrado de verdade: sem tamanho fixo o layout estica o botao ate a
        # altura da barra e ele vira um retangulo vertical
        side = round(30 * self.scale)
        self.setFixedSize(side, side)

    def sizeHint(self) -> QSize:
        side = round(30 * self.scale)
        return QSize(side, side)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def apply_theme(self, theme: Theme, scale: float) -> None:
        self.theme, self.scale = theme, scale
        self._sync_size()
        self.updateGeometry()
        self.update()

    def set_angle(self, degrees: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._angle)
        self._anim.setEndValue(degrees)
        self._anim.start()

    def _get_angle(self) -> float:
        return self._angle

    def _set_angle(self, value: float) -> None:
        self._angle = value
        self.update()

    angle = Property(float, _get_angle, _set_angle)

    # ------------------------------------------------------------ eventos
    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
        else:
            event.ignore()

    # ------------------------------------------------------------ pintura
    def paintEvent(self, event) -> None:  # noqa: N802
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.btn_hover if self._hover else self.theme.btn)
        p.drawRoundedRect(QRectF(self.rect()), 9 * s, 9 * s)

        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self._angle)
        pen = QPen(self.theme.fg, 1.6 * s)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        if self.kind == "plus":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.theme.fg)
            arm, thick = 13 * s, 1.6 * s
            p.drawRoundedRect(QRectF(-arm / 2, -thick / 2, arm, thick), thick / 2, thick / 2)
            p.drawRoundedRect(QRectF(-thick / 2, -arm / 2, thick, arm), thick / 2, thick / 2)
        else:
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(1.5 * s, -4 * s)
            path.lineTo(-2.5 * s, 0)
            path.lineTo(1.5 * s, 4 * s)
            p.drawPath(path)


class CheckRow(QWidget):
    """Linha do menu: caixa de selecao + nome + sigla."""

    toggled = Signal(str)

    def __init__(self, spec: MetricSpec, theme: Theme, scale: float, checked: bool,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.theme = theme
        self.scale = scale
        self.checked = checked
        self.detail = ""
        self._hover = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(round(244 * self.scale), round(31 * self.scale))

    def set_checked(self, checked: bool) -> None:
        self.checked = checked
        self.update()

    def set_detail(self, text: str) -> None:
        if text != self.detail:
            self.detail = text
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit(self.spec.key)

    def paintEvent(self, event) -> None:  # noqa: N802
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect())

        if self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.theme.btn_hover)
            p.drawRoundedRect(rect, 8 * s, 8 * s)

        box = QRectF(8 * s, (rect.height() - 15 * s) / 2, 15 * s, 15 * s)
        p.setPen(QPen(self.theme.accent if self.checked else self.theme.dim, 1.4 * s))
        p.setBrush(self.theme.accent if self.checked else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, 5 * s, 5 * s)
        if self.checked:
            pen = QPen(self.theme.on_fg, 1.8 * s)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            path.moveTo(box.left() + 3.4 * s, box.top() + 7.6 * s)
            path.lineTo(box.left() + 6.2 * s, box.top() + 10.4 * s)
            path.lineTo(box.left() + 11.4 * s, box.top() + 4.6 * s)
            p.drawPath(path)

        f_name = self.theme.sans(12.5 * s, 500)
        f_tag = self.theme.mono(9.5 * s, 400, 1.0 * s)
        fm_name = QFontMetricsF(f_name)
        baseline = (rect.height() + fm_name.ascent() - fm_name.descent()) / 2

        tag = self.detail or self.spec.label.upper()
        p.setFont(f_tag)
        fm_tag = QFontMetricsF(f_tag)
        tag_w = fm_tag.horizontalAdvance(tag)
        p.setPen(self.theme.dim)
        p.drawText(QPointF(rect.width() - 8 * s - tag_w, baseline), tag)

        p.setFont(f_name)
        p.setPen(self.theme.fg)
        name = fm_name.elidedText(self.spec.name, Qt.TextElideMode.ElideRight,
                                  rect.width() - 34 * s - tag_w - 10 * s)
        p.drawText(QPointF(33 * s, baseline), name)


class PillToggle(QWidget):
    """Alternador Claro / Escuro do cabecalho do menu."""

    changed = Signal(bool)   # True = escuro

    def __init__(self, theme: Theme, scale: float, dark: bool,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.scale = scale
        self.dark = dark
        self.labels = ("Claro", "Escuro")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        s = self.scale
        f = self.theme.mono(9.5 * s, 400, 0.8 * s)
        fm = QFontMetricsF(f)
        width = sum(fm.horizontalAdvance(t) + 18 * s for t in self.labels) + 4 * s
        return QSize(round(width), round(21 * s))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.changed.emit(event.position().x() > self.width() / 2)

    def paintEvent(self, event) -> None:  # noqa: N802
        s = self.scale
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.track)
        p.drawRoundedRect(rect, 7 * s, 7 * s)

        half = rect.width() / 2
        active = QRectF(rect.left() + 2 * s + (half - 2 * s if self.dark else 0),
                        rect.top() + 2 * s, half - 2 * s, rect.height() - 4 * s)
        p.setBrush(self.theme.accent)
        p.drawRoundedRect(active, 5 * s, 5 * s)

        font = self.theme.mono(9.5 * s, 400, 0.8 * s)
        p.setFont(font)
        for index, text in enumerate(self.labels):
            cell = QRectF(rect.left() + index * half, rect.top(), half, rect.height())
            on = (index == 1) == self.dark
            p.setPen(self.theme.on_fg if on else self.theme.dim)
            p.drawText(cell, int(Qt.AlignmentFlag.AlignCenter), text.upper())


class GlassWindow(QWidget):
    """Janela sem moldura com vidro de verdade.

    O acrilico do Windows desfoca o retangulo inteiro da janela, entao a
    janela tem exatamente o tamanho do painel (sem margem para sombra) e um
    recorte arredondado da o formato. De quebra, o mouse so e capturado em
    cima da barra - nao ha moldura invisivel roubando cliques.
    """

    theme: Theme
    scale: float
    _dwm_rounded = False

    def radius(self) -> float:
        # com acrilico quem recorta e o DWM, entao o desenho precisa usar
        # exatamente o raio dele; senao a borda pintada nao bate com o vidro
        if self.theme.blur and self._dwm_rounded:
            return float(native.DWM_CORNER_RADIUS)
        return RADIUS * self.scale

    def refresh_glass(self, cheap: bool = False) -> None:
        if not self.isVisible():
            return
        win_id = self.winId()
        native.set_acrylic(win_id, self.theme.blur, self.theme.acrylic_rgb,
                           self.theme.acrylic_alpha, cheap)
        self._dwm_rounded = native.set_round_corners(win_id, self.theme.blur)

    def repaint_tree(self) -> None:
        """Repinta a janela inteira.

        Sem isso, trocar o tema so redesenha os widgets que ja tinham
        atualizacao pendente (as colunas que estao recebendo leitura nova).
        """
        for child in self.findChildren(QWidget):
            child.update()
        self.update()
        if self.isVisible():
            self.repaint()      # sincrono: o tema troca na hora, nao no proximo ciclo

    def paint_glass(self, painter: QPainter, border: QColor | None = None,
                    border_width: float = 1.0) -> None:
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_panel(painter, rect, self.theme, self.radius(), border, border_width)
