"""Controlador: junta config, sensores, barra, menu e bandeja."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import APP_TITLE
from .config import Config
from .menu import ComponentMenu
from .overlay import OverlayBar
from .sensors import SensorHub
from .startup import is_enabled as startup_enabled
from .startup import set_enabled as set_startup
from .theme import ACCENT_CHOICES, Theme
from .tray import TrayIcon


class OverlayApp:
    def __init__(self, qapp: QApplication) -> None:
        self.qapp = qapp
        self.cfg = Config()
        self.hub = SensorHub(self.cfg["selected"])
        self._menu_hidden_at = 0.0

        self.theme = self._make_theme()
        self.bar = OverlayBar(
            self.hub, self.theme, self.cfg["scale"], self.cfg["meters"],
            self.cfg["selected"], self.cfg["open"],
        )
        self.menu = ComponentMenu(self.hub, self.theme, self.cfg["scale"], self.cfg["selected"])
        self.tray = TrayIcon(self.theme)

        self._wire()
        self.tray.apply_theme(self.theme, self.cfg["click_through"])
        self.tray.show()

        pos = self.cfg["pos"]
        self.bar.set_anchor(QPoint(pos["right"], pos["top"]) if pos else None)
        self.bar.show()
        self.bar.set_click_through(self.cfg["click_through"])

        self.poll_timer = QTimer(self.qapp)
        self.poll_timer.timeout.connect(self._poll)
        self.poll_timer.start(self.cfg["interval_ms"])
        self.top_timer = QTimer(self.qapp)
        self.top_timer.timeout.connect(self.bar.keep_on_top)
        self.top_timer.start(4000)

        self._poll()
        self._sync_tray()

    # ---------------------------------------------------------------- tema
    def _accent_hex(self, dark: bool | None = None) -> str:
        dark = self.cfg.dark if dark is None else dark
        key = self.cfg["accent"] or ""
        if "|" in key:
            light_hex, dark_hex = key.split("|", 1)
            return dark_hex if dark else light_hex
        return ""

    def _make_theme(self) -> Theme:
        return Theme(self.cfg.dark, self._accent_hex(), self.cfg["opacity"],
                     bool(self.cfg["blur"]))

    def _refresh_theme(self) -> None:
        self.theme = self._make_theme()
        self.bar.apply_theme(self.theme, self.cfg["scale"], self.cfg["meters"])
        self.menu.apply_theme(self.theme, self.cfg["scale"])
        self.tray.apply_theme(self.theme, self.cfg["click_through"])
        self._sync_tray()

    # ------------------------------------------------------------ ligacoes
    def _wire(self) -> None:
        self.bar.menu_requested.connect(self._toggle_menu)
        self.bar.moved.connect(self._on_moved)

        self.menu.selection_changed.connect(self._on_selection)
        self.menu.theme_changed.connect(self._on_theme)
        self.menu.closed.connect(self._on_menu_closed)

        tray = self.tray
        tray.click_through_toggled.connect(self._on_click_through)
        tray.visibility_toggled.connect(self._on_visibility)
        tray.expanded_toggled.connect(self._on_expanded)
        tray.metric_toggled.connect(self._on_metric)
        tray.theme_selected.connect(self._on_theme)
        tray.accent_selected.connect(self._on_accent)
        tray.meters_toggled.connect(self._on_meters)
        tray.blur_toggled.connect(self._on_blur)
        tray.scale_selected.connect(self._on_scale)
        tray.opacity_selected.connect(self._on_opacity)
        tray.opacity_previewed.connect(lambda v: self._on_opacity(v, persist=False))
        tray.interval_selected.connect(self._on_interval)
        tray.startup_toggled.connect(self._on_startup)
        tray.reset_position.connect(self._on_reset_position)
        tray.quit_requested.connect(self.quit)

    def _on_menu_closed(self) -> None:
        """Popup fechado (clique fora ou Esc): gira o botao "+" de volta."""
        self._menu_hidden_at = time.monotonic()
        self.bar.btn_menu.set_angle(0)

    # ------------------------------------------------------------- eventos
    def _poll(self) -> None:
        values = self.hub.poll()
        self.bar.refresh(values)
        # a linha de fontes muda quando o HWiNFO/Afterburner entra ou sai do ar
        self.tray.act_sources.setText(self.hub.source_note())
        if self.menu.isVisible():
            self.menu.refresh_availability()

    def _toggle_menu(self) -> None:
        if self.menu.isVisible():
            self.menu.hide()
            return
        if time.monotonic() - self._menu_hidden_at < 0.25:
            return
        rect = self.bar.panel_rect()
        self.menu.set_selected(self.cfg["selected"])
        self.menu.popup_at(rect.right(), rect.bottom())
        self.bar.btn_menu.set_angle(45)

    def _on_moved(self, x: int, y: int) -> None:
        self.cfg["pos"] = {"right": x, "top": y}

    def _on_selection(self, keys: list[str]) -> None:
        self.cfg["selected"] = list(keys)
        self.hub.set_selected(keys)
        self.bar.set_selected(keys)
        if keys and not self.bar.expanded:
            self._on_expanded(True)
        self._sync_tray()

    def _on_metric(self, key: str, checked: bool) -> None:
        selected = set(self.cfg["selected"])
        if checked:
            selected.add(key)
        else:
            selected.discard(key)
        from .sensors import METRICS
        ordered = [spec.key for spec in METRICS if spec.key in selected]
        self.menu.set_selected(ordered)
        self._on_selection(ordered)

    def _on_theme(self, dark: bool) -> None:
        self.cfg["theme"] = "escuro" if dark else "claro"
        self._refresh_theme()

    def _on_accent(self, key: str) -> None:
        self.cfg["accent"] = key
        self._refresh_theme()

    def _on_meters(self, enabled: bool) -> None:
        self.cfg["meters"] = enabled
        self.bar.apply_theme(self.theme, self.cfg["scale"], enabled)
        self._sync_tray()

    def _on_scale(self, value: float) -> None:
        self.cfg["scale"] = value
        self.bar.apply_theme(self.theme, value, self.cfg["meters"])
        self.menu.apply_theme(self.theme, value)
        self._sync_tray()

    def _on_opacity(self, value: float, persist: bool = True) -> None:
        self.cfg.set("opacity", value, save=persist)
        self._refresh_theme()

    def _on_blur(self, enabled: bool) -> None:
        self.cfg["blur"] = enabled
        self._refresh_theme()

    def _on_interval(self, value: int) -> None:
        self.cfg["interval_ms"] = value
        self.poll_timer.setInterval(value)
        self._sync_tray()

    def _on_click_through(self, enabled: bool) -> None:
        self.cfg["click_through"] = enabled
        self.bar.set_click_through(enabled)
        if enabled and self.menu.isVisible():
            self.menu.hide()
        self.tray.apply_theme(self.theme, enabled)
        self._sync_tray()

    def _on_visibility(self, visible: bool) -> None:
        self.bar.setVisible(visible)
        if visible:
            self.bar.set_click_through(self.cfg["click_through"])
            self.bar.keep_on_top()
        elif self.menu.isVisible():
            self.menu.hide()
        self._sync_tray()

    def _on_expanded(self, expanded: bool) -> None:
        self.cfg["open"] = expanded
        self.bar.set_expanded(expanded)
        self._sync_tray()

    def _on_startup(self, enabled: bool) -> None:
        if not set_startup(enabled):
            self.tray.showMessage(
                APP_TITLE, "Nao foi possivel alterar a inicializacao automatica.",
                QSystemTrayIcon.MessageIcon.Warning, 4000)
        self._sync_tray()

    def _on_reset_position(self) -> None:
        self.cfg["pos"] = None
        self.bar.set_anchor(None)

    # --------------------------------------------------------------- tray
    def _sync_tray(self) -> None:
        accent_key = self.cfg["accent"] or ""
        if not accent_key:
            accent_key = f"{ACCENT_CHOICES[0][1]}|{ACCENT_CHOICES[0][2]}"
        self.tray.sync(
            click_through=self.cfg["click_through"],
            visible=self.bar.isVisible(),
            expanded=self.bar.expanded,
            selected=self.cfg["selected"],
            dark=self.cfg.dark,
            accent_key=accent_key,
            meters=self.cfg["meters"],
            blur=bool(self.cfg["blur"]),
            scale=float(self.cfg["scale"]),
            opacity=float(self.cfg["opacity"]),
            interval=int(self.cfg["interval_ms"]),
            startup=startup_enabled(),
            sources=self.hub.source_note(),
        )

    # --------------------------------------------------------------- saida
    def quit(self) -> None:
        self.cfg["open"] = self.bar.expanded
        self.poll_timer.stop()
        self.top_timer.stop()
        self.menu.hide()
        self.bar.hide()
        self.tray.hide()
        self.hub.stop()
        self.qapp.quit()


def warn_no_tray(app: QApplication) -> None:
    QMessageBox.critical(None, APP_TITLE,
                         "A bandeja do sistema nao esta disponivel nesta sessao.")
