"""A barra de sobreposicao propriamente dita."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QRect,
                            Qt, QTimer, Signal)
from PySide6.QtGui import QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from . import native
from .sensors import METRIC_BY_KEY, MetricSpec, SensorHub
from .theme import Theme
from .widgets import GlassWindow, IconButton, MetricColumn

HOLD_MS = 2000          # tempo de pressao para liberar o arrasto
EDGE_MARGIN = 18        # distancia padrao das bordas da tela


class Divider(QWidget):
    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setFixedWidth(1)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.theme.stroke)


class OverlayBar(GlassWindow):
    """Janela sem moldura, sempre no topo, ancorada pela borda direita."""

    menu_requested = Signal()
    moved = Signal(int, int)

    def __init__(self, hub: SensorHub, theme: Theme, scale: float, meters: bool,
                 selected: list[str], expanded: bool) -> None:
        super().__init__(None)
        self.hub = hub
        self.theme = theme
        self.scale = scale
        self.meters = meters
        self.selected = list(selected)
        self.expanded = expanded

        self.drag_unlocked = False
        self.hold_progress = 0.0
        self._press_pos: Optional[QPoint] = None
        self._anchor = QPoint(0, 0)
        self._pending_animate: bool | None = None
        self._columns: dict[str, MetricColumn] = {}
        self._geom_anim = QPropertyAnimation(self, b"geometry", self)
        self._geom_anim.setDuration(240)
        self._geom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Hardware Monitor")

        self._build()

        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._unlock_drag)
        self._hold_anim = QTimer(self)
        self._hold_anim.setInterval(30)
        self._hold_anim.timeout.connect(self._tick_hold)
        self._hold_elapsed = 0

    # ------------------------------------------------------------ montagem
    def _build(self) -> None:
        s = self.scale
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(round(16 * s), round(9 * s), round(9 * s), round(9 * s))
        self.row.setSpacing(round(16 * s))

        self.metrics_host = QWidget(self)
        self.metrics_host.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.metrics_row = QHBoxLayout(self.metrics_host)
        self.metrics_row.setContentsMargins(0, 0, 0, 0)
        self.metrics_row.setSpacing(round(18 * s))
        self.row.addWidget(self.metrics_host)

        self.divider = Divider(self.theme, self)
        self.row.addWidget(self.divider)

        # os dois botoes vivem num container proprio: assim o par inteiro fica
        # centralizado na vertical e o espaco entre eles nao herda o espacamento
        # de 16 px da linha de fora
        self.buttons = QWidget(self)
        brow = QHBoxLayout(self.buttons)
        brow.setContentsMargins(0, 0, 0, 0)
        brow.setSpacing(round(4 * s))
        self.btn_menu = IconButton("plus", self.theme, s, "Selecionar componentes", self.buttons)
        self.btn_menu.clicked.connect(self.menu_requested.emit)
        self.btn_toggle = IconButton("chevron", self.theme, s, "Recolher / expandir", self.buttons)
        self.btn_toggle.clicked.connect(self.toggle_expanded)
        brow.addWidget(self.btn_menu)
        brow.addWidget(self.btn_toggle)
        self.buttons_row = brow
        self.row.addWidget(self.buttons, 0, Qt.AlignmentFlag.AlignVCenter)

        self.rebuild_columns()
        self.btn_toggle.set_angle(180 if self.expanded else 0)

    def rebuild_columns(self) -> None:
        for column in self._columns.values():
            self.metrics_row.removeWidget(column)
            column.deleteLater()
        self._columns.clear()
        for key in self.selected:
            spec: MetricSpec | None = METRIC_BY_KEY.get(key)
            if spec is None:
                continue
            column = MetricColumn(spec, self.theme, self.scale, self.meters, self.metrics_host)
            self.metrics_row.addWidget(column)
            self._columns[key] = column
        self._sync_expanded()
        self.refresh(self.hub.values)
        self.apply_geometry()

    # -------------------------------------------------------------- estado
    def apply_theme(self, theme: Theme, scale: float, meters: bool) -> None:
        self.theme, self.scale, self.meters = theme, scale, meters
        s = scale
        self.row.setContentsMargins(round(16 * s), round(9 * s), round(9 * s), round(9 * s))
        self.row.setSpacing(round(16 * s))
        self.metrics_row.setSpacing(round(18 * s))
        self.buttons_row.setSpacing(round(4 * s))
        self.divider.theme = theme
        for button in (self.btn_menu, self.btn_toggle):
            button.apply_theme(theme, scale)
        for column in self._columns.values():
            column.apply_theme(theme, scale, meters)
        self.refresh_glass()
        self.repaint_tree()
        self.apply_geometry(animate=False)

    def set_selected(self, keys: list[str]) -> None:
        self.selected = list(keys)
        self.rebuild_columns()

    def toggle_expanded(self) -> None:
        self.set_expanded(not self.expanded)

    def set_expanded(self, expanded: bool) -> None:
        self.expanded = expanded
        self._sync_expanded()
        self.btn_toggle.set_angle(180 if expanded else 0)
        self.apply_geometry()

    def _sync_expanded(self) -> None:
        visible = self.expanded and bool(self._columns)
        self.metrics_host.setVisible(visible)
        self.divider.setVisible(visible)

    def refresh(self, values: dict[str, Optional[float]]) -> None:
        for key, column in self._columns.items():
            value = values.get(key)
            scale = self.hub.scale_for(column.spec)
            ratio = 0.0 if value is None or scale <= 0 else value / scale
            parts = self.hub.disk_parts if key == "disk" else None
            if column.set_reading(value, ratio, parts):
                self.apply_geometry()   # mudou o numero de barras de disco

    # ----------------------------------------------------------- geometria
    def default_anchor(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        return QPoint(area.right() + 1 - EDGE_MARGIN, area.top() + EDGE_MARGIN)

    def set_anchor(self, point: QPoint | None) -> None:
        self._anchor = point or self.default_anchor()
        self.apply_geometry(animate=False)

    @property
    def anchor(self) -> QPoint:
        return QPoint(self._anchor)

    def apply_geometry(self, animate: bool = True) -> None:
        """Reposiciona/redimensiona mantendo a borda direita fixa.

        O calculo e adiado um ciclo do event loop: o Qt so recalcula o
        sizeHint depois de processar o LayoutRequest disparado ao esconder,
        criar ou remover as colunas.
        """
        self._pending_animate = animate and self._pending_animate is not False
        QTimer.singleShot(0, self._apply_geometry_now)

    def _apply_geometry_now(self, animate: bool | None = None) -> None:
        if animate is None:
            animate = bool(self._pending_animate)
        self._pending_animate = None

        for layout in (self.metrics_row, self.buttons_row, self.row):
            layout.invalidate()
        self.row.activate()
        size = self.sizeHint()
        target = QRect(self._anchor.x() - size.width(), self._anchor.y(),
                       size.width(), size.height())
        if target == self.geometry():
            return
        if animate and self.isVisible():
            self._geom_anim.stop()
            self._geom_anim.setStartValue(self.geometry())
            self._geom_anim.setEndValue(target)
            self._geom_anim.start()
        else:
            self._geom_anim.stop()
            self.setGeometry(target)

    def _move_to_anchor(self) -> None:
        """Apenas move (usado no arrasto, sem recalcular o layout)."""
        self.move(self._anchor.x() - self.width(), self._anchor.y())

    def panel_rect(self) -> QRect:
        return self.geometry()

    # -------------------------------------------------- pressionar e mover
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.begin_hold(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.drag_to(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.end_hold()

    def begin_hold(self, global_pos: QPoint) -> None:
        self._press_pos = global_pos
        self._hold_elapsed = 0
        self.hold_progress = 0.0
        self._hold_timer.start(HOLD_MS)
        self._hold_anim.start()
        self.update()

    def _tick_hold(self) -> None:
        self._hold_elapsed += self._hold_anim.interval()
        self.hold_progress = min(1.0, self._hold_elapsed / HOLD_MS)
        self.update()

    def _unlock_drag(self) -> None:
        self._hold_anim.stop()
        self.drag_unlocked = True
        self.hold_progress = 0.0
        self._press_pos = QCursor.pos()
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        # o acrilico engasga ao arrastar; o blur simples acompanha o mouse
        self.refresh_glass(cheap=True)
        self.update()

    def drag_to(self, global_pos: QPoint) -> None:
        if not self.drag_unlocked or self._press_pos is None:
            if self._press_pos is not None and (global_pos - self._press_pos).manhattanLength() > 12:
                self._cancel_hold()
            return
        delta = global_pos - self._press_pos
        self._press_pos = global_pos
        self._anchor += delta
        self._clamp_anchor()
        self._move_to_anchor()

    def end_hold(self) -> None:
        moved = self.drag_unlocked
        self._cancel_hold()
        if moved:
            self.moved.emit(self._anchor.x(), self._anchor.y())

    def _cancel_hold(self) -> None:
        was_unlocked = self.drag_unlocked
        self._hold_timer.stop()
        self._hold_anim.stop()
        self.drag_unlocked = False
        self.hold_progress = 0.0
        self._press_pos = None
        self.unsetCursor()
        if was_unlocked:
            self.refresh_glass()
        self.update()

    def _clamp_anchor(self) -> None:
        screen = QGuiApplication.screenAt(self._anchor) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = min(max(self._anchor.x(), area.left() + self.width()), area.right() + 1)
        y = min(max(self._anchor.y(), area.top()), area.bottom() - self.height())
        self._anchor = QPoint(x, y)

    # ------------------------------------------------------------ pintura
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        border = self.theme.accent if self.drag_unlocked else None
        self.paint_glass(painter, border, 1.6 if self.drag_unlocked else 1.0)

        if self.hold_progress > 0 and not self.drag_unlocked:
            radius = self.radius()
            pen = QPen(self.theme.accent, 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            y = self.height() - 2.5
            span = (self.width() - 2 * radius) * self.hold_progress
            painter.drawLine(int(radius), int(y), int(radius + span), int(y))

    # -------------------------------------------------------------- win32
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_geometry_now(animate=False)
        native.apply_overlay_styles(self.winId())
        native.raise_topmost(self.winId())
        self.refresh_glass()

    def set_click_through(self, enabled: bool) -> None:
        native.set_click_through(self.winId(), enabled)
        if enabled:
            self._cancel_hold()

    def keep_on_top(self) -> None:
        if self.isVisible():
            native.raise_topmost(self.winId())
