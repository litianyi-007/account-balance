"""Small Win32 helpers shared by the tray, credential store, and window placement."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
# WinDLL releases the GIL. SetWindowRgn / RedrawWindow / style changes deliver
# messages straight back into Tk, and Tk then calls Python with no thread state.
_user32_gil = ctypes.PyDLL("user32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203
WM_CONTEXTMENU = 0x007B
WM_DESTROY = 0x0002
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_SHOW_PANEL = WM_APP + 2

GA_ROOT = 2
MONITOR_DEFAULTTONEAREST = 2
SM_CXICON = 11

ERROR_NOT_FOUND = 1168
ERROR_ALREADY_EXISTS = 183
ERROR_CLASS_ALREADY_EXISTS = 1410


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE

user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.PeekMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
user32.CreateIconIndirect.restype = wintypes.HICON
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = wintypes.HANDLE
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
gdi32.CreateBitmap.restype = wintypes.HBITMAP
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.CreateRoundRectRgn.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
]
gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
user32.SetWindowRgn.restype = ctypes.c_int
user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HANDLE, wintypes.UINT]
user32.RedrawWindow.restype = wintypes.BOOL

shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.HRESULT


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

_dpi_ready = False
_mutex_handle = None


def enable_dpi() -> None:
    """Make the process per-monitor DPI aware before any window is created."""
    global _dpi_ready
    if _dpi_ready:
        return
    _dpi_ready = True
    try:
        shell32.SetCurrentProcessExplicitAppUserModelID("com.local.token.tray")
    except OSError:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
        shcore.SetProcessDpiAwareness.restype = ctypes.HRESULT
        shcore.SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        try:
            user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def cursor_pos() -> tuple[int, int]:
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def work_area_at(x: int, y: int) -> tuple[int, int, int, int]:
    pt = POINT(int(x), int(y))
    monitor = user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        rect = info.rcWork
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def clamp_to_work_area(x: int, y: int, width: int, height: int, area: tuple[int, int, int, int]) -> tuple[int, int]:
    left, top, right, bottom = area
    x = max(left + 4, min(int(x), right - width - 4))
    y = max(top + 4, min(int(y), bottom - height - 4))
    return x, y


def place_near_cursor(width: int, height: int) -> tuple[int, int]:
    x, y = cursor_pos()
    area = work_area_at(x, y)
    left, top, right, bottom = area
    px = x - width // 2
    py = y - height - 12
    if py < top + 4:
        py = min(y + 16, bottom - height - 4)
    return clamp_to_work_area(px, py, width, height, area)


def place_center(width: int, height: int) -> tuple[int, int]:
    x, y = cursor_pos()
    left, top, right, bottom = work_area_at(x, y)
    px = left + max(0, (right - left - width) // 2)
    py = top + max(0, (bottom - top - height) // 2)
    return clamp_to_work_area(px, py, width, height, (left, top, right, bottom))


def foreground_root() -> int:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    root = user32.GetAncestor(hwnd, GA_ROOT)
    return int(root or hwnd)


def window_root(hwnd: int) -> int:
    if not hwnd:
        return 0
    root = user32.GetAncestor(wintypes.HWND(hwnd), GA_ROOT)
    return int(root or hwnd)


_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000


def _gil_user32(name: str, argtypes, restype):
    function = getattr(_user32_gil, name)
    function.argtypes = argtypes
    function.restype = restype
    return function


_GetWindowLongPtrW = _gil_user32(
    "GetWindowLongPtrW", [wintypes.HWND, ctypes.c_int], ctypes.c_ssize_t,
)
_SetWindowLongPtrW = _gil_user32(
    "SetWindowLongPtrW", [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t,
)
_SetWindowRgn = _gil_user32(
    "SetWindowRgn", [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL], ctypes.c_int,
)
_RedrawWindow = _gil_user32(
    "RedrawWindow", [wintypes.HWND, ctypes.c_void_p, wintypes.HANDLE, wintypes.UINT], wintypes.BOOL,
)
_CallWindowProcW = _gil_user32(
    "CallWindowProcW",
    [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
    ctypes.c_ssize_t,
)

_taskbar = None


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8),
    ]


def _delete_taskbar_tab(hwnd: int) -> None:
    """Remove a button the shell already created, without hiding the window."""
    global _taskbar
    try:
        if _taskbar is None:
            import uuid

            ole32 = ctypes.PyDLL("ole32", use_last_error=True)
            ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            ole32.CoInitializeEx.restype = ctypes.HRESULT
            ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(_GUID), ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = ctypes.HRESULT
            hr = int(ole32.CoInitializeEx(None, 2)) & 0xFFFFFFFF
            # S_OK, S_FALSE, or RPC_E_CHANGED_MODE (already initialized).
            if hr not in (0, 1, 0x80010106):
                return
            clsid = _GUID.from_buffer_copy(uuid.UUID("{56FDF344-FD6D-11d0-958A-006097C9A090}").bytes_le)
            iid = _GUID.from_buffer_copy(uuid.UUID("{56FDF342-FD6D-11d0-958A-006097C9A090}").bytes_le)
            punk = ctypes.c_void_p()
            created = int(ole32.CoCreateInstance(
                ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(punk),
            )) & 0xFFFFFFFF
            if created != 0 or not punk.value:
                return
            vtable = ctypes.cast(punk, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            hr_init = ctypes.PYFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(vtable[3])
            if int(hr_init(punk)) & 0xFFFFFFFF:
                ctypes.PYFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtable[2])(punk)
                return
            _taskbar = punk
        vtable = ctypes.cast(_taskbar, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        delete_tab = ctypes.PYFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND)(vtable[5])
        delete_tab(_taskbar, wintypes.HWND(hwnd))
    except (OSError, TypeError, ValueError, ctypes.ArgumentError):
        return


def window_exstyle(hwnd: int) -> int:
    root = window_root(int(hwnd)) or int(hwnd)
    if root <= 0:
        return 0
    return int(_GetWindowLongPtrW(wintypes.HWND(root), _GWL_EXSTYLE)) & 0xFFFFFFFF


def exclude_from_taskbar(hwnd: int) -> None:
    """Drop the taskbar button. The notification icon is separate and stays."""
    root = window_root(int(hwnd)) or int(hwnd)
    if root <= 0:
        return
    handle = wintypes.HWND(root)
    style = int(_GetWindowLongPtrW(handle, _GWL_EXSTYLE)) & 0xFFFFFFFF
    updated = (style | _WS_EX_TOOLWINDOW) & ~_WS_EX_APPWINDOW
    changed = updated != style
    if changed:
        _SetWindowLongPtrW(handle, _GWL_EXSTYLE, updated)
    if changed and user32.IsWindowVisible(handle):
        _delete_taskbar_tab(int(root))


def apply_fluent_window(hwnd: int) -> None:
    """Windows 11 frame: dark caption, rounded corners, mica backdrop.

    A borderless panel still clips itself with a region. This is for framed windows
    such as settings, where DWM can draw the system materials.
    """
    root = window_root(int(hwnd)) or int(hwnd)
    if not root:
        return
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        return
    dwm.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
    ]
    dwm.DwmSetWindowAttribute.restype = ctypes.c_long

    def set_int(attr: int, value: int) -> None:
        number = ctypes.c_int(int(value))
        dwm.DwmSetWindowAttribute(root, attr, ctypes.byref(number), ctypes.sizeof(number))

    def set_color(attr: int, rgb: int) -> None:
        red = (int(rgb) >> 16) & 255
        green = (int(rgb) >> 8) & 255
        blue = int(rgb) & 255
        color = ctypes.c_uint(blue | (green << 8) | (red << 16))
        dwm.DwmSetWindowAttribute(root, attr, ctypes.byref(color), ctypes.sizeof(color))

    set_int(20, 1)  # DWMWA_USE_IMMERSIVE_DARK_MODE
    set_int(33, 2)  # DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND
    set_color(34, 0x3A3A3A)  # border
    set_color(35, 0x202020)  # caption
    set_color(36, 0xFFFFFF)  # caption text
    set_int(38, 2)  # DWMWA_SYSTEMBACKDROP_TYPE = mica


def _set_round_region(hwnd: int, width: int, height: int, radius: int, x: int = 0, y: int = 0) -> None:
    """Clip this exact hwnd. The system owns the region after a successful call."""
    hwnd = int(hwnd)
    width = int(width)
    height = int(height)
    x, y = int(x), int(y)
    if hwnd <= 0 or width < 4 or height < 4:
        return
    radius = max(0, min(int(radius), width // 2, height // 2))
    region = gdi32.CreateRoundRectRgn(x, y, x + width + 1, y + height + 1, radius * 2, radius * 2)
    if not region:
        return
    # FALSE: a synchronous redraw re-enters Tk while tcl_tstate is NULL and aborts.
    if not _SetWindowRgn(wintypes.HWND(hwnd), region, False):
        gdi32.DeleteObject(region)


def apply_round_region(hwnd: int, width: int, height: int, radius: int, x: int = 0, y: int = 0) -> None:
    """Clip a borderless window to a rounded rect. radius >= height/2 makes a capsule."""
    root = window_root(int(hwnd)) or int(hwnd)
    _set_round_region(root, width, height, radius, x, y)


def redraw_window(hwnd: int) -> None:
    """Mark the top-level window dirty. Paint later, on Tk's own event turn."""
    root = window_root(int(hwnd)) or int(hwnd)
    if root:
        # No RDW_UPDATENOW. An immediate paint runs inside this ctypes call and
        # Tk then enters Python with a NULL saved thread state.
        _RedrawWindow(wintypes.HWND(root), None, None, 0x0001 | 0x0080)


_WM_DISPLAYCHANGE = 0x007E
_WM_DPICHANGED = 0x02E0
_WM_GETDPISCALEDSIZE = 0x02E4
_GWLP_WNDPROC = -4
_display_changed = False
_display_guards: dict[int, int] = {}


def _display_proc(hwnd, msg, wparam, lparam):
    """Keep resolution changes out of Tk. Handling them there aborts Python."""
    global _display_changed
    old = _display_guards.get(int(hwnd))
    if msg in (_WM_DISPLAYCHANGE, _WM_DPICHANGED, _WM_GETDPISCALEDSIZE):
        _display_changed = True
        return 0
    if not old:
        return 0
    return int(_CallWindowProcW(ctypes.c_void_p(old), hwnd, msg, wparam, lparam))


_display_proc_cb = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
)(_display_proc)


def guard_display_changes(hwnd: int) -> None:
    """Ignore DPI and resolution messages on this top-level window."""
    root = window_root(int(hwnd)) or int(hwnd)
    if root <= 0 or root in _display_guards:
        return
    old = int(_GetWindowLongPtrW(wintypes.HWND(root), _GWLP_WNDPROC))
    _display_guards[root] = old
    _SetWindowLongPtrW(
        wintypes.HWND(root),
        _GWLP_WNDPROC,
        int(ctypes.cast(_display_proc_cb, ctypes.c_void_p).value or 0),
    )


def take_display_change() -> bool:
    global _display_changed
    changed = _display_changed
    _display_changed = False
    return changed


def clip_child_round(hwnd: int, width: int, height: int, radius: int) -> None:
    """Clip a child window so the parent's border can show along the corner arcs."""
    _set_round_region(int(hwnd), width, height, radius)


def acquire_single_instance() -> bool:
    """Return False when another Token tray is already running.

    The existing instance is asked to open its panel.
    """
    global _mutex_handle
    _mutex_handle = kernel32.CreateMutexW(None, False, "Local\\com.local.token.tray")
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        hwnd = user32.FindWindowW("TokenTrayMessage", "Token")
        if hwnd:
            user32.PostMessageW(hwnd, WM_SHOW_PANEL, 0, 0)
        return False
    return True
