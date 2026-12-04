"""Restore a Qt window hidden by the Windows shell on another virtual desktop."""
import ctypes
from ctypes import wintypes

from PySide6.QtWidgets import QApplication


def bring_to_current_desktop(widget):
    if QApplication.platformName() != "windows":
        return
    try:
        get_attribute = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
        get_attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        get_attribute.restype = ctypes.c_long
        cloaked = wintypes.DWORD()
        dwmwa_cloaked = 14
        dwm_cloaked_shell = 2
        result = get_attribute(int(widget.winId()), dwmwa_cloaked, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    except (AttributeError, OSError):
        return
    if result == 0 and cloaked.value & dwm_cloaked_shell:
        # Explorer places a newly shown native window on the active desktop.
        # Keep the QWidget, its signals, and the companion session alive.
        widget.hide()
        widget.destroy()
        widget.show()
