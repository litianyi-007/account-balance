"""System-tray icon via Shell_NotifyIcon. No third-party packages."""

from __future__ import annotations

import ctypes
import time

from TokenTray.iconart import render_rgba, rgba_to_premultiplied_bgra
from TokenTray.logutil import debug_log, log_exception
from TokenTray.winutil import (
    ERROR_CLASS_ALREADY_EXISTS,
    ICONINFO,
    BITMAPINFO,
    MSG,
    SM_CXICON,
    WNDCLASSW,
    WNDPROC,
    WM_CONTEXTMENU,
    WM_DESTROY,
    WM_LBUTTONDBLCLK,
    WM_LBUTTONUP,
    WM_RBUTTONUP,
    WM_SHOW_PANEL,
    WM_TRAY,
    gdi32,
    kernel32,
    shell32,
    user32,
)

NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_SHOWTIP = 0x00000080
PM_REMOVE = 0x0001

WM_NULL = 0x0000


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hWnd", ctypes.c_void_p),
        ("uID", ctypes.c_uint32),
        ("uFlags", ctypes.c_uint32),
        ("uCallbackMessage", ctypes.c_uint32),
        ("hIcon", ctypes.c_void_p),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", ctypes.c_uint32),
        ("dwStateMask", ctypes.c_uint32),
        ("szInfo", ctypes.c_wchar * 256),
        ("uTimeoutOrVersion", ctypes.c_uint32),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", ctypes.c_uint32),
        ("guidItem", GUID),
        ("hBalloonIcon", ctypes.c_void_p),
    ]


shell32.Shell_NotifyIconW.argtypes = [ctypes.c_uint32, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = ctypes.c_bool


def _hicon_from_rgba(size: int) -> int:
    pixels = rgba_to_premultiplied_bgra(render_rgba(size))
    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(info.bmiHeader)
    info.bmiHeader.biWidth = size
    info.bmiHeader.biHeight = -size
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    info.bmiHeader.biSizeImage = size * size * 4
    hdc = user32.GetDC(None)
    bits = ctypes.c_void_p()
    color = gdi32.CreateDIBSection(hdc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    if not color or not bits:
        user32.ReleaseDC(None, hdc)
        raise OSError("CreateDIBSection failed")
    ctypes.memmove(bits, pixels, len(pixels))
    mask = gdi32.CreateBitmap(size, size, 1, 1, None)
    icon_info = ICONINFO()
    icon_info.fIcon = True
    icon_info.xHotspot = 0
    icon_info.yHotspot = 0
    icon_info.hbmMask = mask
    icon_info.hbmColor = color
    hicon = user32.CreateIconIndirect(ctypes.byref(icon_info))
    gdi32.DeleteObject(color)
    if mask:
        gdi32.DeleteObject(mask)
    user32.ReleaseDC(None, hdc)
    if not hicon:
        raise OSError("CreateIconIndirect failed")
    return int(hicon)


class TrayIcon:
    """Hidden message window plus a notification-area icon."""

    CLASS_NAME = "TokenTrayMessage"

    def __init__(self, on_left, on_right, on_show) -> None:
        self.on_left = on_left
        self.on_right = on_right
        self.on_show = on_show
        self.hwnd = None
        self._hicon = None
        self._added = False
        self._wndproc = None
        self._wc = None
        self._nid = None
        self._last_left = 0.0
        self._last_right = 0.0
        self._queued: list = []
        self._msg = MSG()

    def start(self) -> bool:
        try:
            self._create_window()
            size = user32.GetSystemMetrics(SM_CXICON) or 32
            size = max(32, min(int(size), 64))
            self._hicon = _hicon_from_rgba(size)
            return self._add_icon()
        except Exception as exc:  # noqa: BLE001
            log_exception("tray start")
            debug_log(f"tray start failed: {exc}")
            return False

    def pump(self) -> None:
        if not self.hwnd:
            return
        while user32.PeekMessageW(ctypes.byref(self._msg), self.hwnd, 0, 0, PM_REMOVE):
            if self._msg.message == WM_NULL:
                continue
            user32.TranslateMessage(ctypes.byref(self._msg))
            user32.DispatchMessageW(ctypes.byref(self._msg))
        # Run tray actions after DispatchMessage returns. Calling Tk from the
        # wndproc re-enters it with no saved thread state and aborts.
        queued = self._queued
        self._queued = []
        for action in queued:
            try:
                action()
            except Exception:
                log_exception("tray action")

    def remove(self) -> None:
        if self._added and self._nid is not None:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._added = False
        if self.hwnd:
            hwnd = self.hwnd
            self.hwnd = None
            user32.DestroyWindow(hwnd)
        if self._hicon:
            user32.DestroyIcon(self._hicon)
            self._hicon = None

    def _create_window(self) -> None:
        self._wndproc = WNDPROC(self._proc)
        instance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = instance
        wc.lpszClassName = self.CLASS_NAME
        self._wc = wc
        atom = user32.RegisterClassW(ctypes.byref(wc))
        if not atom and ctypes.get_last_error() not in (0, ERROR_CLASS_ALREADY_EXISTS):
            raise OSError(f"RegisterClassW failed ({ctypes.get_last_error()})")
        self.hwnd = user32.CreateWindowExW(
            0, self.CLASS_NAME, "Token", 0,
            0, 0, 0, 0,
            None, None, instance, None,
        )
        if not self.hwnd:
            raise OSError(f"CreateWindowExW failed ({ctypes.get_last_error()})")

    def _add_icon(self) -> bool:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self._hicon
        nid.szTip = "Token · DeepSeek / 火山引擎 / 智谱余额"
        self._nid = nid
        ok = shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        self._added = bool(ok)
        if not ok:
            debug_log(f"Shell_NotifyIcon add failed ({ctypes.get_last_error()})")
        return self._added

    def _proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                self._enqueue_notify(int(lparam) & 0xFFFFFFFF)
                return 0
            if msg == WM_SHOW_PANEL:
                self._enqueue(self.on_show)
                return 0
            if msg == WM_DESTROY:
                return 0
        except Exception:
            log_exception("tray wndproc")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _enqueue(self, action) -> None:
        if action is not None:
            self._queued.append(action)

    def _enqueue_notify(self, code: int) -> None:
        now = time.monotonic()
        if code in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
            if now - self._last_left < 0.35:
                return
            self._last_left = now
            self._enqueue(self.on_left)
            return
        if code in (WM_RBUTTONUP, WM_CONTEXTMENU):
            if now - self._last_right < 0.35:
                return
            self._last_right = now
            self._enqueue(self.on_right)
