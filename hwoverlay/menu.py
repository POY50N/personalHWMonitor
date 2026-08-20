"""Popup de selecao dos componentes monitorados."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import native
from .sensors import METRICS, SensorHub
from .theme import Theme
from .widgets import CheckRow, GlassWindow, PillToggle


class MonoLabel(QLabel):
    def __init__(self, text: str, theme: Theme, scale: float, parent: QWidget | None = None) -> None:
        super().__init__(text.upper(), parent)
        self.apply_theme(theme, scale)

    def apply_theme(self, theme: Theme, scale: float) -> None:
        self.setFont(theme.mono(9.5 * scale, 400, 1.5 * scale))
        self.setStyleSheet(f"color: rgba({theme.dim.red()},{theme.dim.green()},"
                           f"{theme.dim.blue()},{theme.dim.alphaF():.3f}); "
                           f"background: transparent;")


class ComponentMenu(GlassWindow):
    """Lista de componentes com caixas de selecao e alternador de tema."""

    selection_changed = Signal(list)
    theme_changed = Signal(bool)
    closed = Signal()

    def __init__(self, hub: SensorHub, theme: Theme, scale: float,
                 selected: list[str]) -> None:
        super().__init__(None)
        self.hub = hub
        self.theme = theme
        self.scale = scale
        self.selected = list(selected)
        self._rows: dict[str, CheckRow] = {}

        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._build()

    # ------------------------------------------------------------ montagem
    def _build(self) -> None:
        s = self.scale
        box = QVBoxLayout(self)
        box.setContentsMargins(round(12 * s), round(12 * s), round(12 * s), round(12 * s))
        box.setSpacing(round(1 * s))

        header = QHBoxLayout()
        header.setContentsMargins(round(4 * s), 0, 0, round(10 * s))
        self.header_label = MonoLabel("Monitorar", self.theme, s, self)
        header.addWidget(self.header_label)
        header.addStretch(1)
        self.pill = PillToggle(self.theme, s, self.theme.dark, self)
        self.pill.changed.connect(self._on_theme)
        header.addWidget(self.pill)
        box.addLayout(header)

        for spec in METRICS:
            row = CheckRow(spec, self.theme, s, spec.key in self.selected, self)
            row.toggled.connect(self._on_toggle)
            box.addWidget(row)
            self._rows[spec.key] = row

        footer = QHBoxLayout()
        footer.setContentsMargins(round(8 * s), round(9 * s), round(8 * s), 0)
        self.count_label = MonoLabel("", self.theme, s, self)
        self.hint_label = MonoLabel("expande a esquerda", self.theme, s, self)
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        footer.addWidget(self.hint_label)
        box.addSpacing(round(8 * s))
        box.addLayout(footer)

        self.setFixedWidth(round(268 * s))
        self._update_footer()

    # -------------------------------------------------------------- estado
    def apply_theme(self, theme: Theme, scale: float) -> None:
        self.theme, self.scale = theme, scale
        for label in (self.header_label, self.count_label, self.hint_label):
            label.apply_theme(theme, scale)
        self.pill.theme, self.pill.scale, self.pill.dark = theme, scale, theme.dark
        self.pill.updateGeometry()
        for row in self._rows.values():
            row.theme, row.scale = theme, scale
            row.updateGeometry()
        self.setFixedWidth(round(268 * scale))
        self.refresh_glass()
        self.repaint_tree()

    def set_selected(self, keys: list[str]) -> None:
        self.selected = list(keys)
        for key, row in self._rows.items():
            row.set_checked(key in self.selected)
        self._update_footer()

    def refresh_availability(self) -> None:
        for key, row in self._rows.items():
            row.set_detail("" if self.hub.available(key) else f"{row.spec.label} n/d")

    def _on_toggle(self, key: str) -> None:
        selected = set(self.selected)
        if key in selected:
            selected.discard(key)
        else:
            selected.add(key)
        ordered = [spec.key for spec in METRICS if spec.key in selected]
        self.set_selected(ordered)
        self.selection_changed.emit(ordered)

    def _on_theme(self, dark: bool) -> None:
        if dark != self.theme.dark:
            self.theme_changed.emit(dark)

    def _update_footer(self) -> None:
        self.count_label.setText(f"{len(self.selected)} ATIVOS")

    # ---------------------------------------------------------- exibicao
    def popup_at(self, panel_right: int, panel_bottom: int) -> None:
        self.refresh_availability()
        self.layout().activate()
        size = self.sizeHint()
        self.move(QPoint(panel_right - size.width(), panel_bottom + 10))
        self.show()
        self.raise_()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        native.apply_overlay_styles(self.winId())
        self.refresh_glass()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.closed.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        self.paint_glass(QPainter(self))
