"""Chamadas Win32 usadas pela sobreposicao (click-through, topmost, mutex)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.restype = wintypes.LONG
user32.SetWindowPos.restype = wintypes.BOOL


def _hwnd(win_id) -> int:
    return int(win_id)


def apply_overlay_styles(win_id) -> None:
    """Marca a janela como toolwindow que nunca recebe foco."""
    hwnd = _hwnd(win_id)
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def set_click_through(win_id, enabled: bool) -> None:
    """True = o mouse atravessa a barra e interage com o que estiver atras."""
    hwnd = _hwnd(win_id)
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = (style | WS_EX_TRANSPARENT) if enabled else (style & ~WS_EX_TRANSPARENT)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def raise_topmost(win_id) -> None:
    user32.SetWindowPos(_hwnd(win_id), HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


# --------------------------------------------------------------- vidro real
class _AccentPolicy(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class _CompositionAttribData(ctypes.Structure):
    _fields_ = [("Attrib", ctypes.c_int), ("pvData", ctypes.c_void_p),
                ("cbData", ctypes.c_size_t)]


WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_BLURBEHIND = 3          # desfoque simples, barato ao arrastar
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4   # acrilico do Fluent, mais bonito

_set_composition = getattr(user32, "SetWindowCompositionAttribute", None)


def acrylic_supported() -> bool:
    return _set_composition is not None


def set_acrylic(win_id, enabled: bool, rgb: tuple[int, int, int] = (20, 23, 29),
                alpha: int = 120, cheap: bool = False) -> bool:
    """Aplica o desfoque do sistema atras da janela.

    `cheap=True` troca o acrilico pelo blur simples: o acrilico engasga
    enquanto a janela e arrastada, o blur normal nao.
    """
    if _set_composition is None:
        return False
    if enabled:
        state = ACCENT_ENABLE_BLURBEHIND if cheap else ACCENT_ENABLE_ACRYLICBLURBEHIND
    else:
        state = ACCENT_DISABLED
    red, green, blue = rgb
    gradient = (max(0, min(255, alpha)) << 24) | (blue << 16) | (green << 8) | red
    policy = _AccentPolicy(state, 0, gradient, 0)
    data = _CompositionAttribData(WCA_ACCENT_POLICY,
                                  ctypes.cast(ctypes.byref(policy), ctypes.c_void_p),
                                  ctypes.sizeof(policy))
    return bool(_set_composition(_hwnd(win_id), ctypes.byref(data)))


DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWM_CORNER_RADIUS = 8      # raio que o Windows 11 aplica em DWMWCP_ROUND


def set_round_corners(win_id, enabled: bool) -> bool:
    """Arredonda os cantos pelo proprio DWM.

    Nao da para usar SetWindowRgn aqui: a regiao recorta o que a janela
    desenha, mas o acrilico e composto pelo DWM no retangulo inteiro e
    ignora a regiao - o vidro vazava para fora da borda arredondada. O
    arredondamento do DWM recorta as duas coisas.
    """
    value = ctypes.c_int(DWMWCP_ROUND if enabled else DWMWCP_DONOTROUND)
    ok = dwmapi.DwmSetWindowAttribute(_hwnd(win_id), DWMWA_WINDOW_CORNER_PREFERENCE,
                                      ctypes.byref(value), ctypes.sizeof(value)) == 0
    if ok:
        user32.SetWindowRgn(_hwnd(win_id), None, True)   # limpa regiao antiga
    return ok


class SingleInstance:
    """Mutex nomeado: impede duas copias do overlay ao mesmo tempo."""

    ERROR_ALREADY_EXISTS = 183

    def __init__(self, name: str) -> None:
        self._handle = kernel32.CreateMutexW(None, False, f"Global\\{name}")
        self.already_running = ctypes.get_last_error() == self.ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle:
            kernel32.CloseHandle(self._handle)
            self._handle = None
