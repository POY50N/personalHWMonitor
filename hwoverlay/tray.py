"""Icone na bandeja: bloqueio do mouse + todas as opcoes do overlay."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QSlider, QSystemTrayIcon,
                               QWidget, QWidgetAction)

from . import APP_TITLE, VERSION
from .sensors import METRICS
from .theme import ACCENT_CHOICES, OPACITY_MAX, OPACITY_MIN, Theme


def make_icon(theme: Theme, interactive: bool) -> QIcon:
    """Quadrado "hm" no estilo do layout.

    interactive=True  -> quadrado preenchido com o acento (mouse interage)
    interactive=False -> quadrado vazado (mouse atravessa a barra)
    """
    icon = QIcon()
    for side in (16, 24, 32, 48, 64):
        pixmap = QPixmap(side, side)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        unit = side / 64.0
        inset = 3 * unit
        rect = QRectF(inset, inset, side - 2 * inset, side - 2 * inset)
        radius = 14 * unit
        border = max(1.5, 4 * unit)

        base = QColor("#20242c") if theme.dark else QColor("#e6ebf3")
        if interactive:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.accent)
            painter.drawRoundedRect(rect, radius, radius)
            text_color = theme.on_fg
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(base)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.accent, border))
            painter.drawRoundedRect(rect.adjusted(border / 2, border / 2, -border / 2, -border / 2),
                                    radius, radius)
            text_color = theme.accent

        font = theme.mono(side * 0.44, 600, -side * 0.01)
        painter.setFont(font)
        painter.setPen(text_color)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "hm")
        painter.end()
        icon.addPixmap(pixmap)
    return icon


MENU_QSS = """
QMenu {{
    background-color: {bg};
    color: {fg};
    border: 1px solid {stroke};
    border-radius: 10px;
    padding: 6px;
    font-family: 'Segoe UI';
    font-size: 12px;
}}
QMenu::item {{ padding: 6px 26px 6px 24px; border-radius: 6px; }}
QMenu::item:selected {{ background-color: {hover}; }}
QMenu::item:disabled {{ color: {dim}; }}
QMenu::separator {{ height: 1px; background: {stroke}; margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 7px; }}
QMenu::indicator:checked {{
    background-color: {accent}; border-radius: 4px; border: 1px solid {accent};
}}
QMenu::indicator:unchecked {{
    background-color: transparent; border-radius: 4px; border: 1px solid {dim};
}}
QLabel {{ color: {fg}; font-family: 'Segoe UI'; font-size: 11px; }}
QSlider::groove:horizontal {{
    height: 4px; border-radius: 2px; background: {hover};
}}
QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {accent}; }}
QSlider::handle:horizontal {{
    width: 12px; height: 12px; margin: -5px 0; border-radius: 6px; background: {accent};
}}
"""


class TrayIcon(QSystemTrayIcon):
    """Toda a interacao fora da barra acontece aqui."""

    click_through_toggled = Signal(bool)     # True = mouse ignora a barra
    opacity_previewed = Signal(float)        # arrastando: aplica sem gravar
    visibility_toggled = Signal(bool)
    expanded_toggled = Signal(bool)
    metric_toggled = Signal(str, bool)
    theme_selected = Signal(bool)
    accent_selected = Signal(str)
    meters_toggled = Signal(bool)
    blur_toggled = Signal(bool)
    scale_selected = Signal(float)
    opacity_selected = Signal(float)
    interval_selected = Signal(int)
    startup_toggled = Signal(bool)
    reset_position = Signal()
    quit_requested = Signal()

    def __init__(self, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self._menu = QMenu()
        self._build_menu()
        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

    # ------------------------------------------------------------ montagem
    def _build_menu(self) -> None:
        menu = self._menu

        self.act_title = menu.addAction(f"{APP_TITLE} {VERSION}")
        self.act_title.setEnabled(False)
        self.act_sources = menu.addAction("")
        self.act_sources.setEnabled(False)
        menu.addSeparator()

        self.act_mouse = menu.addAction("Mouse interage com a barra")
        self.act_mouse.setCheckable(True)
        self.act_mouse.setChecked(True)
        self.act_mouse.toggled.connect(lambda on: self.click_through_toggled.emit(not on))

        self.act_visible = menu.addAction("Mostrar a barra")
        self.act_visible.setCheckable(True)
        self.act_visible.setChecked(True)
        self.act_visible.toggled.connect(self.visibility_toggled.emit)

        self.act_expanded = menu.addAction("Expandida")
        self.act_expanded.setCheckable(True)
        self.act_expanded.setChecked(True)
        self.act_expanded.toggled.connect(self.expanded_toggled.emit)
        menu.addSeparator()

        components = menu.addMenu("Componentes")
        self.metric_actions: dict[str, QAction] = {}
        for spec in METRICS:
            action = components.addAction(f"{spec.name}  ({spec.label})")
            action.setCheckable(True)
            action.toggled.connect(
                lambda checked, key=spec.key: self.metric_toggled.emit(key, checked))
            self.metric_actions[spec.key] = action

        appearance = menu.addMenu("Aparencia")
        theme_menu = appearance.addMenu("Tema")
        self.theme_group = QActionGroup(self)
        for label, dark in (("Claro", False), ("Escuro", True)):
            action = theme_menu.addAction(label)
            action.setCheckable(True)
            action.setActionGroup(self.theme_group)
            action.triggered.connect(lambda _=False, d=dark: self.theme_selected.emit(d))
            setattr(self, f"act_theme_{'dark' if dark else 'light'}", action)

        accent_menu = appearance.addMenu("Cor de destaque")
        self.accent_group = QActionGroup(self)
        self.accent_actions: dict[str, QAction] = {}
        for name, light_hex, dark_hex in ACCENT_CHOICES:
            action = accent_menu.addAction(name)
            action.setCheckable(True)
            action.setActionGroup(self.accent_group)
            key = f"{light_hex}|{dark_hex}"
            action.triggered.connect(lambda _=False, k=key: self.accent_selected.emit(k))
            self.accent_actions[key] = action

        self.act_meters = appearance.addAction("Mostrar medidores")
        self.act_meters.setCheckable(True)
        self.act_meters.toggled.connect(self.meters_toggled.emit)

        self.act_blur = appearance.addAction("Vidro com desfoque")
        self.act_blur.setCheckable(True)
        self.act_blur.toggled.connect(self.blur_toggled.emit)

        scale_menu = appearance.addMenu("Tamanho")
        self.scale_group = QActionGroup(self)
        self.scale_actions: dict[float, QAction] = {}
        for value in (0.9, 1.0, 1.15, 1.3, 1.5):
            action = scale_menu.addAction(f"{round(value * 100)}%")
            action.setCheckable(True)
            action.setActionGroup(self.scale_group)
            action.triggered.connect(lambda _=False, v=value: self.scale_selected.emit(v))
            self.scale_actions[value] = action

        opacity_menu = appearance.addMenu("Opacidade do vidro")
        holder = QWidget()
        hbox = QHBoxLayout(holder)
        hbox.setContentsMargins(12, 6, 12, 6)
        hbox.setSpacing(10)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal, holder)
        self.opacity_slider.setRange(round(OPACITY_MIN * 100), round(OPACITY_MAX * 100))
        self.opacity_slider.setSingleStep(1)
        self.opacity_slider.setPageStep(5)
        self.opacity_slider.setFixedWidth(170)
        self.opacity_value = QLabel("45%", holder)
        self.opacity_value.setFixedWidth(38)
        hbox.addWidget(self.opacity_slider)
        hbox.addWidget(self.opacity_value)
        # enquanto arrasta so atualiza a tela; grava no disco ao soltar
        self.opacity_slider.valueChanged.connect(self._on_slider_moved)
        self.opacity_slider.sliderReleased.connect(
            lambda: self.opacity_selected.emit(self.opacity_slider.value() / 100))
        holder_action = QWidgetAction(self)
        holder_action.setDefaultWidget(holder)
        opacity_menu.addAction(holder_action)

        interval_menu = menu.addMenu("Atualizacao")
        self.interval_group = QActionGroup(self)
        self.interval_actions: dict[int, QAction] = {}
        for value in (500, 1000, 2000, 3000):
            action = interval_menu.addAction(
                f"{value} ms" if value < 1000 else f"{value // 1000} s")
            action.setCheckable(True)
            action.setActionGroup(self.interval_group)
            action.triggered.connect(lambda _=False, v=value: self.interval_selected.emit(v))
            self.interval_actions[value] = action

        menu.addSeparator()
        self.act_startup = menu.addAction("Iniciar com o Windows")
        self.act_startup.setCheckable(True)
        self.act_startup.toggled.connect(self.startup_toggled.emit)

        menu.addAction("Reposicionar no topo").triggered.connect(self.reset_position.emit)
        menu.addSeparator()
        menu.addAction("Sair").triggered.connect(self.quit_requested.emit)

    # -------------------------------------------------------------- estado
    def apply_theme(self, theme: Theme, click_through: bool) -> None:
        self.theme = theme
        self.setIcon(make_icon(theme, not click_through))
        stroke = theme.stroke
        self._menu.setStyleSheet(MENU_QSS.format(
            bg="#22262e" if theme.dark else "#f2f5fa",
            fg="#eef1f6" if theme.dark else "#1c2431",
            dim="rgba(150,160,175,255)",
            stroke=f"rgba({stroke.red()},{stroke.green()},{stroke.blue()},60)",
            hover="rgba(255,255,255,20)" if theme.dark else "rgba(38,52,74,22)",
            accent=theme.accent.name(),
        ))

    def sync(self, *, click_through: bool, visible: bool, expanded: bool,
             selected: list[str], dark: bool, accent_key: str, meters: bool,
             blur: bool, scale: float, opacity: float, interval: int,
             startup: bool, sources: str) -> None:
        blockers = [self.act_mouse, self.act_visible, self.act_expanded,
                    self.act_meters, self.act_blur, self.act_startup,
                    *self.metric_actions.values()]
        for action in blockers:
            action.blockSignals(True)

        self.act_mouse.setChecked(not click_through)
        self.act_visible.setChecked(visible)
        self.act_expanded.setChecked(expanded)
        self.act_meters.setChecked(meters)
        self.act_blur.setChecked(blur)
        self.act_startup.setChecked(startup)
        for key, action in self.metric_actions.items():
            action.setChecked(key in selected)

        for action in blockers:
            action.blockSignals(False)

        (self.act_theme_dark if dark else self.act_theme_light).setChecked(True)
        if accent_key in self.accent_actions:
            self.accent_actions[accent_key].setChecked(True)
        for value, action in self.scale_actions.items():
            action.setChecked(abs(value - scale) < 1e-6)
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(round(opacity * 100))
        self.opacity_slider.blockSignals(False)
        self.opacity_value.setText(f"{round(opacity * 100)}%")
        for value, action in self.interval_actions.items():
            action.setChecked(value == interval)

        self.act_sources.setText(sources)
        state = "mouse ignora a barra" if click_through else "mouse interage com a barra"
        self.setToolTip(f"{APP_TITLE} - {state}")
        self.setIcon(make_icon(self.theme, not click_through))

    def _on_slider_moved(self, value: int) -> None:
        self.opacity_value.setText(f"{value}%")
        self.opacity_previewed.emit(value / 100)

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.act_mouse.toggle()          # clique simples = bloqueio do mouse
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.act_visible.toggle()
