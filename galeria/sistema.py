"""Coisas do Windows que o motor consulta. Fora do Windows, respostas neutras."""

from __future__ import annotations

import sys


def janela_em_tela_cheia() -> bool:
    """True se a janela da frente ocupa o monitor inteiro (jogo, vídeo em tela cheia).

    Usado para o app não pesar o PC enquanto você joga: miniaturas e
    conversão de vídeo esperam a tela cheia acabar.
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        hwnd = user32.GetForegroundWindow()
        if not hwnd or hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
            return False
        classe = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, classe, 256)
        if classe.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        janela = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(janela)):
            return False
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        m = info.rcMonitor
        return (janela.left <= m.left and janela.top <= m.top
                and janela.right >= m.right and janela.bottom >= m.bottom)
    except Exception:  # noqa: BLE001
        return False


def nucleos() -> int:
    import os

    return os.cpu_count() or 2


def mandar_para_lixeira(caminho: str) -> None:
    """Manda um arquivo para a Lixeira do Windows (dá para recuperar por lá).
    Só é usado em "Excluir para sempre", depois de você confirmar."""
    from send2trash import send2trash

    if caminho.startswith("\\\\?\\"):
        caminho = caminho[4:]
    send2trash(caminho)
