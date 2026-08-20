"""Persistencia das preferencias em %APPDATA%/HardwareOverlay/config.json."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import APP_NAME
from .theme import OPACITY_MAX, OPACITY_MIN

CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULTS = {
    "theme": "escuro",              # "claro" | "escuro"
    "accent": "",                   # "" = automatico conforme o tema
    "meters": True,                 # mostra as barrinhas de progresso
    "selected": ["cpu", "gpu", "ram", "fps"],
    "open": True,                   # expandido / recolhido
    "click_through": False,         # True = mouse ignora a barra
    "opacity": 0.45,                # 0.20 .. 0.80 (tinta sobre o desfoque)
    "blur": True,                   # vidro com desfoque do fundo (acrilico)
    "scale": 1.0,                   # 0.8 .. 1.6
    "interval_ms": 1000,
    "pos": None,                    # {"right": int, "top": int}
}


class Config:
    def __init__(self) -> None:
        self._data = dict(DEFAULTS)
        self.load()

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for key, value in raw.items():
            if key in DEFAULTS:
                self._data[key] = value
        # sanidade
        if not isinstance(self._data.get("selected"), list) or not self._data["selected"]:
            self._data["selected"] = list(DEFAULTS["selected"])
        self._data["opacity"] = min(OPACITY_MAX, max(OPACITY_MIN,
                                                    float(self._data.get("opacity", 0.45))))
        self._data["scale"] = min(1.6, max(0.8, float(self._data.get("scale", 1.0))))
        self._data["interval_ms"] = min(5000, max(250, int(self._data.get("interval_ms", 1000))))

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(CONFIG_PATH)
        except OSError:
            pass

    # ------------------------------------------------------------ acesso
    def __getitem__(self, key: str):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key: str, value) -> None:
        if self._data.get(key) != value:
            self._data[key] = value
            self.save()

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value, save: bool = True) -> None:
        """save=False para previews continuos (arrastar a barra de opacidade)."""
        self._data[key] = value
        if save:
            self.save()

    @property
    def dark(self) -> bool:
        return str(self._data.get("theme", "escuro")).lower() != "claro"
