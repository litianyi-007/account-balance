"""Tray panel and settings window. Dark popover that collapses into a floating capsule."""

from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser

from TokenTray.credentials import DEEPSEEK, VOLC_AK, VOLC_SK, ZHIPU, mask_key
from TokenTray.iconart import render_rgba
from TokenTray.logutil import debug_log, log_exception
from TokenTray.motion import (
    anchored_capsule,
    corner_radius,
    dragged_origin,
    ease_out_cubic,
    ease_out_fluent,
    lerp,
    lerp_rect,
    mix_hex,
    snap_point,
)
from TokenTray.present import (
    FILTERS,
    GRAY,
    GREEN,
    ORANGE,
    RED,
    CardView,
    card_view,
    format_updated,
    status_line,
    summary_rows,
    total_text,
)
from TokenTray.store import LOADING, PROVIDERS, make_store, zhipu_cash
from TokenTray.usage import load_usage, sample_usage
from TokenTray.tray import TrayIcon
from TokenTray.winutil import (
    apply_fluent_window,
    apply_round_region,
    clip_child_round,
    exclude_from_taskbar,
    guard_display_changes,
    redraw_window,
    take_display_change,
    clamp_to_work_area,
    cursor_pos,
    enable_dpi,
    foreground_root,
    place_center,
    place_near_cursor,
    user32,
    window_root,
    work_area_at,
)

enable_dpi()

# WinUI 3 dark tokens. These are the solid fallbacks Windows 11 uses under mica.
BG = "#202020"
CARD = "#2C2C2C"
ACCENT = "#60CDFF"
ACCENT_INK = "#04202B"
ACCENT_HOVER = "#8AD7FF"
BORDER = "#3A3A3A"
EDGE = "#525252"
PRIMARY = "#FFFFFF"
SECONDARY = "#CECECE"
TERTIARY = "#9B9B9B"
FIELD = "#1A1A1A"
HOVER = "#383838"
WIDTH = 400
CAPSULE_W = 372
CAPSULE_H = 76
CAPSULE_RADIUS = 10
CAPSULE_IDLE_ALPHA = 0.2
CAPSULE_DIM_MS = 180
RADIUS_CARD = 8
INTRO_MS = 460
MORPH_MS = 420
FADE_MS = 200
GLIDE_MS = 280
DRAG_SLOP = 4
_SPIN_FRAMES = ("\u25d0", "\u25d3", "\u25d1", "\u25d2")


class Animator:
    """Short UI tweens driven by Tk's event loop. A new play() cancels the previous one."""

    def __init__(self, widget: tk.Misc) -> None:
        self.widget = widget
        self.generation = 0
        self._after = None

    def cancel(self) -> None:
        self.generation += 1
        after = self._after
        self._after = None
        if after is not None:
            try:
                self.widget.after_cancel(after)
            except tk.TclError:
                pass

    def play(self, duration_ms: int, tick, done=None) -> None:
        self.cancel()
        generation = self.generation
        started = time.perf_counter()
        duration = max(int(duration_ms), 1) / 1000

        def step() -> None:
            self._after = None
            if generation != self.generation:
                return
            try:
                if not self.widget.winfo_exists():
                    return
            except tk.TclError:
                return
            raw = min(1.0, (time.perf_counter() - started) / duration)
            try:
                tick(ease_out_fluent(raw))
            except tk.TclError:
                return
            if raw < 1:
                try:
                    self._after = self.widget.after(16, step)
                except tk.TclError:
                    return
                return
            if done:
                try:
                    done()
                except tk.TclError:
                    return

        step()


def pick_font(root: tk.Misc) -> str:
    families = set(tkfont.families(root))
    for name in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"):
        if name in families:
            return name
    return "TkDefaultFont"


def pick_symbol_font(root: tk.Misc) -> str:
    families = set(tkfont.families(root))
    if "Segoe UI Symbol" in families:
        return "Segoe UI Symbol"
    return pick_font(root)


def pick_amount_font(root: tk.Misc) -> str:
    families = set(tkfont.families(root))
    for name in ("Segoe UI Variable Display", "Segoe UI Variable", "Segoe UI"):
        if name in families:
            return name
    return pick_font(root)


def photo_from_rgba(rgba: bytes, size: int, background: str) -> tk.PhotoImage:
    image = tk.PhotoImage(width=size, height=size)
    for y in range(size):
        row = []
        for x in range(size):
            i = (y * size + x) * 4
            r, g, b, a = rgba[i:i + 4]
            if a < 16:
                row.append(background)
            else:
                row.append(f"#{r:02x}{g:02x}{b:02x}")
        image.put("{" + " ".join(row) + "}", to=(0, y))
    return image


def _dark_titlebar(hwnd: int) -> None:
    import ctypes
    from ctypes import wintypes

    try:
        dwm = ctypes.WinDLL("dwmapi")
        dwm.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
        ]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        value = ctypes.c_int(1)
        root = window_root(hwnd) or hwnd
        for attr in (20, 19):
            if dwm.DwmSetWindowAttribute(root, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                return
    except (OSError, AttributeError):
        pass


def _paint(widget: tk.Misc, color: str) -> None:
    for child in widget.winfo_children():
        if isinstance(child, (tk.Frame, tk.Label, tk.Canvas)):
            try:
                child.configure(bg=color)
            except tk.TclError:
                pass
        _paint(child, color)


def _cursor_tree(widget: tk.Misc) -> None:
    try:
        widget.configure(cursor="hand2")
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        _cursor_tree(child)


def _bind_tree(widget: tk.Misc, sequence: str, handler) -> None:
    widget.bind(sequence, handler)
    for child in widget.winfo_children():
        _bind_tree(child, sequence, handler)


def keep_off_taskbar(widget: tk.Misc) -> None:
    """Tool-window style: no taskbar button. Re-applied after Tk maps the window."""
    try:
        widget.attributes("-toolwindow", True)
    except tk.TclError:
        pass
    try:
        exclude_from_taskbar(int(widget.winfo_id()))
    except (OSError, ValueError, tk.TclError):
        return
    try:
        widget.after_idle(lambda: exclude_from_taskbar(int(widget.winfo_id())))
    except tk.TclError:
        pass


class TokenApp:
    def __init__(self, *, preview: bool = False, open_settings: bool = False, initial_filter: str | None = None) -> None:
        self.preview = preview
        self.queue: queue.Queue = queue.Queue()
        self.root = tk.Tk()
        self.root.withdraw()
        keep_off_taskbar(self.root)
        guard_display_changes(int(self.root.winfo_id()))
        self.font = pick_font(self.root)
        self.symbol_font = pick_symbol_font(self.root)
        self.amount_font = pick_amount_font(self.root)
        self._icon = photo_from_rgba(render_rgba(32), 32, BG)
        self._icon_sm = photo_from_rgba(render_rgba(22), 22, BG)
        self.root.iconphoto(True, self._icon)
        self.store = make_store(preview=preview)
        if initial_filter in {key for key, _title in FILTERS}:
            self.store.filter = initial_filter
        self.store.on_change = lambda: self.queue.put(("store",))
        self.queries = self.store.queries
        self.panel = Panel(self)
        self.settings: SettingsWindow | None = None
        self.tray: TrayIcon | None = None
        self._quitting = False
        self._open_settings = open_settings
        self._auto_center = preview

    def run(self) -> None:
        if not self.preview:
            self.tray = TrayIcon(self.panel.toggle, self.popup_menu, self._show_from_tray)
            if not self.tray.start():
                self._auto_center = True
                debug_log("tray unavailable; opening the panel directly")
            else:
                self.store.prime()
                if not self.store.any_configured:
                    self._auto_center = True
        self.root.after(40, self._tick)
        self.root.after(120, self._present_on_start)
        if self._open_settings:
            self.root.after(240, self.open_settings)
        self.root.mainloop()

    def _present_on_start(self) -> None:
        if self._quitting or self.panel.visible:
            return
        self.panel.present_capsule(
            refresh=not self.preview,
            center=self.preview or self._auto_center,
        )

    def _show_from_tray(self) -> None:
        self.panel.show(refresh=not self.preview, center=False)

    def _tick(self) -> None:
        if self._quitting:
            return
        if self.tray:
            try:
                self.tray.pump()
            except Exception:
                log_exception("pump")
        if take_display_change():
            self.panel.settle_after_display_change()
        self._drain()
        try:
            self.root.after(50, self._tick)
        except tk.TclError:
            return

    def _drain(self) -> None:
        saw_store = False
        tests = []
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            if item[0] == "store":
                saw_store = True
            elif item[0] == "usage":
                self.panel._apply_usage(item[1], item[2])
            elif item[0] == "test":
                tests.append(item)
        if saw_store and self.panel.visible:
            self.panel.render_dynamic()
        if saw_store and self.settings and self.settings.visible:
            self.settings.refresh_configured()
        for _kind, which, ok, message in tests:
            if self.settings:
                self.settings.show_test_result(which, ok, message)

    def popup_menu(self) -> None:
        x, y = cursor_pos()
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="打开面板", command=lambda: self.panel.show(refresh=not self.preview))
        menu.add_command(label="设置", command=self.open_settings)
        menu.add_separator()
        menu.add_command(label="退出", command=self.quit)
        try:
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def open_settings(self, hide_panel: bool = True) -> None:
        if hide_panel:
            self.panel.hide()
        if self.settings and self.settings.alive():
            self.settings.show()
            return
        self.settings = SettingsWindow(self)
        self.settings.show()

    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        debug_log("quit")
        if self.tray:
            try:
                self.tray.remove()
            except Exception:
                log_exception("tray remove")
            self.tray = None
        try:
            self.panel._cancel_watch()
            self.panel._stop_capsule_dim()
            self.panel.motion.cancel()
            self.panel._spin_gen += 1
        except (tk.TclError, AttributeError):
            pass
        try:
            self.root.quit()
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass


class Panel:
    def __init__(self, app: TokenApp) -> None:
        self.app = app
        self.visible = False
        self.preview = app.preview
        self.expanded: set[str] = set()
        self._positioned = False
        self._center = False
        self._watch_gen = 0
        self._scroll_packed = False
        self._geom_printed = False
        self.mode = "hidden"
        self.pinned = False
        self._motion = not app.preview
        self._mode_anim = False
        self._user_placed = False
        self._drag_active = False
        self._drag_moved = False
        self._drag_start_pointer = (0, 0)
        self._drag_start_origin = (0, 0)
        self._pending_click = None
        self._suppress_double = False
        self._spinning = False
        self._spin_gen = 0
        self._region_key = None
        self._face_key = None
        self._face_applied = {}
        self._face_clip_queued = None
        self._clipping = False
        self._placed_size = (WIDTH, 640, RADIUS_CARD)
        self._usage_provider = None
        self._usage_report = None
        self._usage_loading = False
        self._usage_gen = 0
        self._usage_cache = {}
        self._shell_frozen = False
        self._shell_size = (0, 0)
        self._watch_after = None
        self._capsule_hot = False
        self._alpha_target = None
        self._alpha_gen = 0
        self._alpha_after = None
        self._dim_gen = 0
        self._dim_after = None
        self._focus_after = None
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BORDER)
        self.win.pack_propagate(False)
        self.win.geometry(f"{WIDTH}x640+0+0")
        self.win.withdraw()
        guard_display_changes(int(self.win.winfo_id()))
        self.motion = Animator(self.win)
        self.fx = Animator(self.win)
        self._amount_text = None
        self._build()
        self.win.bind("<Escape>", lambda _e: self.hide())
        self.win.bind("<Control-r>", lambda _e: self.app.store.kick_refresh())
        self.win.bind("<Control-comma>", lambda _e: self.app.open_settings())
        self.win.bind("<FocusIn>", self._on_capsule_focus, add="+")
        self.win.bind("<FocusOut>", self._on_capsule_focus, add="+")
        keep_off_taskbar(self.win)

    def _build(self) -> None:
        font = self.app.font
        self.shell = tk.Frame(self.win, bg=BG)
        self.shell.pack(fill="both", expand=True, padx=1, pady=1)

        header = tk.Frame(self.shell, bg=BG)
        header.pack(fill="x", padx=14, pady=(12, 4))
        self.header = header
        tk.Label(header, image=self.app._icon_sm, bg=BG).pack(side="left", pady=(2, 0))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", padx=(8, 0))
        tk.Label(titles, text="Token", bg=BG, fg=PRIMARY, font=(font, 16, "bold"), anchor="w").pack(anchor="w")
        self.subtitle = tk.Label(titles, text="", bg=BG, fg=SECONDARY, font=(font, 9), anchor="w")
        self.subtitle.pack(anchor="w")
        self.close_btn = self._icon_button(header, "\u00d7", self.hide)
        self.close_btn.pack(side="right")
        self.collapse_btn = self._icon_button(header, "\u25b4", self.collapse)
        self.collapse_btn.pack(side="right", padx=(0, 2))

        self.host = tk.Frame(self.shell, bg=BG)
        self.host.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.host, bg=BG, highlightthickness=0, bd=0, width=WIDTH - 2, height=200)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar = tk.Scrollbar(self.host, command=self.canvas.yview, width=12)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self._window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

        tk.Frame(self.shell, bg=BORDER, height=1).pack(fill="x", padx=16)
        footer = tk.Frame(self.shell, bg=BG)
        footer.pack(fill="x", padx=12, pady=(8, 12))
        foot_top = tk.Frame(footer, bg=BG)
        foot_top.pack(fill="x")
        self.refresh_btn = tk.Button(
            foot_top, text="刷新", command=self.app.store.kick_refresh,
            bg=ACCENT, fg=ACCENT_INK, activebackground=ACCENT_HOVER, activeforeground=ACCENT_INK,
            relief="flat", bd=0, highlightthickness=0, font=(font, 9, "bold"), cursor="hand2", padx=16, pady=5,
        )
        self.refresh_btn.pack(side="left")
        self.refresh_btn.bind("<Enter>", lambda _e: self._glide_bg(self.refresh_btn, ACCENT_HOVER))
        self.refresh_btn.bind("<Leave>", lambda _e: self._glide_bg(self.refresh_btn, ACCENT))
        self.updated = tk.Label(foot_top, bg=BG, fg=TERTIARY, font=(font, 8), anchor="w")
        self.updated.pack(side="left", padx=(8, 0))
        self.settings_btn = self._text_button(foot_top, "设置", self.app.open_settings)
        self.settings_btn.pack(side="right")
        self.power = self._text_button(foot_top, "退出", self.app.quit)
        self.power.pack(side="right", padx=(0, 4))
        self.hint = tk.Label(footer, bg=BG, fg=ORANGE, font=(font, 8), anchor="w", wraplength=WIDTH - 36, justify="left")
        self._build_capsule()
        self.shell.bind("<Configure>", self._on_inner_configure)
        self._capsule_face.bind("<Configure>", self._on_inner_configure)
        self._bind_movable(self.shell)
        self._bind_header_double(header)
        self.win.bind("<Configure>", self._on_configure)

    def _icon_button(self, parent, text, command) -> tk.Button:
        btn = tk.Button(
            parent, text=text, command=command,
            bg=BG, fg=SECONDARY, activebackground=BG, activeforeground=PRIMARY,
            relief="flat", bd=0, highlightthickness=0, font=(self.app.symbol_font, 13),
            cursor="hand2", width=2, height=1,
        )
        btn.bind("<Enter>", lambda _e, b=btn: (b.configure(fg=PRIMARY), self._glide_bg(b, HOVER)))
        btn.bind("<Leave>", lambda _e, b=btn: (b.configure(fg=SECONDARY), self._glide_bg(b, BG)))
        return btn

    def _text_button(self, parent, text, command) -> tk.Button:
        btn = tk.Button(
            parent, text=text, command=command,
            bg=BG, fg=SECONDARY, activebackground=BG, activeforeground=PRIMARY,
            relief="flat", bd=0, highlightthickness=0, font=(self.app.font, 9),
            cursor="hand2", padx=4, pady=2,
        )
        btn.bind("<Enter>", lambda _e, b=btn: b.configure(fg=PRIMARY))
        btn.bind("<Leave>", lambda _e, b=btn: b.configure(fg=SECONDARY))
        return btn

    def _glide_bg(self, widget, target: str, ms: int = 167) -> None:
        try:
            start = str(widget.cget("bg"))
        except tk.TclError:
            return
        if start == target or not self._motion or not (start.startswith("#") and len(start) == 7):
            try:
                widget.configure(bg=target)
            except tk.TclError:
                pass
            return
        generation = getattr(widget, "_bg_gen", 0) + 1
        widget._bg_gen = generation
        steps = max(4, int(ms) // 16)

        def step(index: int = 1) -> None:
            if getattr(widget, "_bg_gen", 0) != generation:
                return
            try:
                if not widget.winfo_exists():
                    return
                widget.configure(bg=mix_hex(start, target, ease_out_fluent(index / steps)))
            except (tk.TclError, ValueError):
                return
            if index < steps:
                try:
                    widget.after(16, lambda: step(index + 1))
                except tk.TclError:
                    return

        step()

    def _select(self, key: str) -> None:
        self.app.store.filter = key
        self.render_dynamic()

    def _toggle_details(self, provider: str) -> None:
        if provider in self.expanded:
            self.expanded.discard(provider)
        else:
            self.expanded.add(provider)
        self.render_dynamic()

    def show(self, refresh: bool = True, center: bool = False) -> None:
        if self.visible and self.mode == "capsule":
            self.expand()
            if refresh and not self.preview:
                self.app.store.kick_refresh()
            return
        was_visible = self.visible
        self.visible = True
        self.mode = "expanded"
        self._center = center or self.preview
        if os.environ.get("TOKEN_TRAY_EXPAND") == "1":
            self.expanded.update(PROVIDERS)
        if not was_visible and not self._user_placed:
            self._positioned = False
            self._geom_printed = False
        self.motion.cancel()
        self.fx.cancel()
        self._reset_slide()
        self._stop_capsule_dim()
        self._thaw_shell()
        intro = self._motion and not was_visible
        self._mode_anim = intro
        if not intro:
            self._hide_capsule()
        try:
            self.win.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self.render_dynamic()
        if intro:
            final = self._measure_expanded()
            start = self._clamp_rect(anchored_capsule(final, CAPSULE_W, CAPSULE_H))
            self._place(*start, self._radius_for(start[3], pill=True))
            self._show_capsule()
            self._reveal()
            self._morph(start, final, opening=True)
        else:
            self._reveal()
            self._after_visible()
        debug_log(f"panel show refresh={refresh} center={self._center}")
        if refresh and not self.preview:
            self.app.store.kick_refresh()

    def hide(self) -> None:
        try:
            viewable = bool(self.win.winfo_viewable())
        except tk.TclError:
            viewable = False
        if not self.visible and not viewable:
            self.visible = False
            self.mode = "hidden"
            return
        self.visible = False
        self.mode = "hidden"
        self.pinned = False
        self._watch_gen += 1
        self._cancel_watch()
        self._stop_capsule_dim()
        self._clear_grab()
        if self._face_clip_queued:
            try:
                self.win.after_cancel(self._face_clip_queued)
            except tk.TclError:
                pass
            self._face_clip_queued = None
        self.motion.cancel()
        self.fx.cancel()
        self._reset_slide()
        self._mode_anim = False
        try:
            self.win.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass
        self._hide_capsule()
        if not self._motion:
            self._thaw_shell()
            try:
                self.win.attributes("-alpha", 1.0)
                self.win.withdraw()
            except tk.TclError:
                pass
            return
        try:
            start_alpha = float(self.win.attributes("-alpha"))
        except (tk.TclError, TypeError, ValueError):
            start_alpha = 1.0

        def tick(t: float) -> None:
            if self.visible:
                return
            try:
                self.win.attributes("-alpha", lerp(start_alpha, 0.0, t))
            except tk.TclError:
                pass

        def done() -> None:
            if self.visible:
                return
            self._thaw_shell()
            try:
                self.win.withdraw()
                self.win.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

        self.motion.play(FADE_MS, tick, done)

    def toggle(self) -> None:
        if self.visible:
            self.hide()
        else:
            self.show(refresh=not self.preview, center=False)

    def _wheel(self, event) -> None:
        if not self.visible or self.mode != "expanded":
            return
        x, y = self.win.winfo_pointerxy()
        left, top = self.win.winfo_rootx(), self.win.winfo_rooty()
        if not (left <= x < left + self.win.winfo_width() and top <= y < top + self.win.winfo_height()):
            return
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _watch(self) -> None:
        self._watch_gen += 1
        gen = self._watch_gen
        self._took_focus = False
        self._schedule_watch(gen)

    def _schedule_watch(self, gen: int) -> None:
        self._cancel_watch()
        try:
            self._watch_after = self.win.after(180, lambda: self._watch_step(gen))
        except tk.TclError:
            self._watch_after = None

    def _cancel_watch(self) -> None:
        after_id = self._watch_after
        self._watch_after = None
        if not after_id:
            return
        try:
            self.win.after_cancel(after_id)
        except tk.TclError:
            pass

    def _watch_step(self, gen: int) -> None:
        if gen != self._watch_gen or not self.visible or self.preview:
            return
        try:
            panel_root = window_root(self.win.winfo_id())
        except tk.TclError:
            return
        ours = {panel_root}
        if self.app.settings and self.app.settings.visible:
            try:
                ours.add(window_root(self.app.settings.win.winfo_id()))
            except tk.TclError:
                pass
        current = foreground_root()
        if self.mode != "expanded" or self._mode_anim:
            return
        if current in ours:
            self._took_focus = True
        elif self._took_focus:
            self.collapse()
            return
        self._schedule_watch(gen)

    def render_dynamic(self) -> None:
        y0 = self.canvas.yview()[0] if self._positioned else 0
        for child in self.inner.winfo_children():
            child.destroy()
        if self._usage_provider:
            self._render_usage()
        else:
            self._render_cards()
        self._render_footer()
        self._sync_capsule()
        self._sync_spinner()
        if self.mode == "expanded" and not self._mode_anim:
            self._layout()
        if y0 and self.mode == "expanded":
            self.canvas.yview_moveto(y0)

    def _render_cards(self) -> None:
        store = self.app.store
        self._hero()
        order = ["deepseek", "volc", "zhipu"]
        chosen = store.filter if store.filter in order else ""
        if chosen:
            order = [chosen] + [name for name in order if name != chosen]
        for name in order:
            self._provider_card(card_view(store, name), emphasis=name == chosen)
        if not store.any_configured:
            self._welcome()

    def _hero(self) -> None:
        block = tk.Frame(self.inner, bg=BG)
        block.pack(fill="x", padx=20, pady=(6, 12))
        total = total_text(self.app.store)
        shown = total if str(total).startswith("—") else f"¥{total}"
        self._hero_amount = tk.Label(
            block, text=shown, bg=BG, fg=PRIMARY,
            font=(self.app.amount_font, 32), anchor="w",
        )
        self._hero_amount.pack(anchor="w")
        tk.Label(block, text="可用余额", bg=BG, fg=TERTIARY, font=(self.app.font, 10), anchor="w").pack(anchor="w", pady=(2, 0))
        self._bind_movable(block)

    def _arrive(self) -> None:
        """After the window lands: content rises into place and the total counts up."""
        if not self._motion or self.mode != "expanded":
            return
        label = getattr(self, "_hero_amount", None)
        total = total_text(self.app.store)
        shown = total if str(total).startswith("—") else f"¥{total}"
        target = None
        if shown.startswith("¥"):
            try:
                target = float(shown[1:])
            except ValueError:
                target = None

        def tick(t: float) -> None:
            try:
                self.canvas.coords(self._window_id, 0, int(round(lerp(20, 0, t))))
            except tk.TclError:
                return
            if label is None or target is None:
                return
            try:
                if not label.winfo_exists():
                    return
                label.configure(text=f"¥{lerp(0.0, target, t):.2f}", fg=mix_hex(ACCENT, PRIMARY, t))
            except tk.TclError:
                return

        def done() -> None:
            self._reset_slide()
            self._amount_text = shown
            if label is None:
                return
            try:
                label.configure(text=shown, fg=PRIMARY)
            except tk.TclError:
                pass

        self.fx.play(480, tick, done)

    def _reset_slide(self) -> None:
        try:
            self.canvas.coords(self._window_id, 0, 0)
        except tk.TclError:
            pass

    def _rim(self, outer, resting: str) -> None:
        def enter(_event):
            self._glide_bg(outer, EDGE)

        def leave(_event):
            if self._pointer_inside(outer):
                return
            self._glide_bg(outer, resting)

        _bind_tree(outer, "<Enter>", enter)
        _bind_tree(outer, "<Leave>", leave)

    def _welcome(self) -> None:
        font = self.app.font
        _outer, inner = self._card()
        _outer.pack(fill="x", padx=12, pady=4)
        tk.Label(inner, text="尚未配置任何令牌", bg=CARD, fg=PRIMARY, font=(font, 12, "bold")).pack(pady=(8, 4))
        tk.Label(
            inner,
            text="点底部的「设置」，把 DeepSeek API Key、火山引擎 AK/SK 与智谱 API Key 存入 Windows 凭据管理器。",
            bg=CARD, fg=SECONDARY, font=(font, 9), wraplength=390, justify="center",
        ).pack(pady=(0, 10))
        self._bind_movable(_outer)

    def _provider_card(self, card: CardView, emphasis: bool = False) -> None:
        font = self.app.font
        outer, inner = self._card()
        resting = ACCENT if emphasis else BORDER
        outer.configure(bg=resting)
        outer.pack(fill="x", padx=14, pady=4)
        top = tk.Frame(inner, bg=CARD)
        top.pack(fill="x")
        dot = tk.Canvas(top, width=10, height=10, bg=CARD, highlightthickness=0, bd=0)
        dot.create_oval(1, 1, 9, 9, fill=card.dot or GRAY, outline=card.dot or GRAY)
        dot.pack(side="left", padx=(0, 8))
        tk.Label(top, text=card.title, bg=CARD, fg=PRIMARY, font=(font, 11, "bold")).pack(side="left")
        tk.Label(top, text=card.dot_label, bg=CARD, fg=card.dot or SECONDARY, font=(font, 8)).pack(side="right")
        if card.subtitle:
            tk.Label(inner, text=card.subtitle, bg=CARD, fg=TERTIARY, font=(font, 8), anchor="w").pack(fill="x", pady=(4, 0))
        if card.kind == "ready":
            amount_row = tk.Frame(inner, bg=CARD)
            amount_row.pack(fill="x", pady=(8, 0))
            if card.symbol:
                tk.Label(amount_row, text=card.symbol, bg=CARD, fg=SECONDARY, font=(self.app.amount_font, 16, "bold")).pack(side="left")
            tk.Label(amount_row, text=card.amount, bg=CARD, fg=PRIMARY, font=(self.app.amount_font, 20, "bold")).pack(side="left", padx=(4, 8))
            tk.Label(amount_row, text=card.caption, bg=CARD, fg=SECONDARY, font=(font, 9)).pack(side="right")
            if card.chips:
                tk.Label(
                    inner, text="  ·  ".join(card.chips), bg=CARD, fg=SECONDARY, font=(font, 9),
                    anchor="w", wraplength=320, justify="left",
                ).pack(fill="x", pady=(6, 0))
            if card.extra:
                tk.Label(inner, text=card.extra, bg=CARD, fg=TERTIARY, font=(font, 8), anchor="w").pack(fill="x", pady=(4, 0))
        else:
            tk.Label(
                inner, text=card.message, bg=CARD, fg=SECONDARY, font=(font, 10),
                wraplength=400, justify="left", anchor="w",
            ).pack(fill="x", pady=(8, 0))
            if card.kind == "unconfigured":
                jump = tk.Button(
                    inner, text="去设置", command=self.app.open_settings,
                    bg=ACCENT, fg=ACCENT_INK, activebackground=ACCENT_HOVER, activeforeground=ACCENT_INK,
                    relief="flat", bd=0, highlightthickness=0, font=(font, 9), cursor="hand2", padx=10, pady=4,
                )
                jump.pack(anchor="w", pady=(8, 0))
            elif card.kind == "failed":
                retry = tk.Button(
                    inner, text="重试", command=self.app.store.kick_refresh,
                    bg=CARD, fg=PRIMARY, activebackground=HOVER, activeforeground=PRIMARY,
                    relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER,
                    font=(font, 9), cursor="hand2", padx=10, pady=4,
                )
                retry.pack(anchor="w", pady=(8, 0))
        show_note_now = bool(card.note) and card.note_color not in ("", GRAY)
        if show_note_now:
            tk.Label(inner, text=card.note, bg=CARD, fg=card.note_color or ORANGE, font=(font, 8), anchor="w", wraplength=400, justify="left").pack(fill="x", pady=(6, 0))
        if card.details or (card.note and not show_note_now) or card.kind in ("ready", "failed"):
            bar = tk.Frame(inner, bg=CARD)
            bar.pack(fill="x", pady=(6, 0))
            opened = card.provider in self.expanded
            if card.details or (card.note and not show_note_now):
                toggle = tk.Button(
                    bar, text="明细  ▴" if opened else "明细  ▾",
                    command=lambda p=card.provider: self._toggle_details(p),
                    bg=CARD, fg=SECONDARY, activebackground=CARD, activeforeground=PRIMARY,
                    relief="flat", bd=0, highlightthickness=0, font=(font, 9), cursor="hand2", anchor="w",
                )
                toggle.pack(side="left")
            if card.kind in ("ready", "failed"):
                tk.Button(
                    bar, text="近 24 小时",
                    command=lambda p=card.provider: self._open_usage(p),
                    bg=CARD, fg=ACCENT, activebackground=CARD, activeforeground=ACCENT_HOVER,
                    relief="flat", bd=0, highlightthickness=0, font=(font, 9), cursor="hand2",
                ).pack(side="right")
            if opened:
                if card.note and not show_note_now:
                    tk.Label(inner, text=card.note, bg=CARD, fg=TERTIARY, font=(font, 8), anchor="w", wraplength=400, justify="left").pack(fill="x", pady=(4, 0))
                table = tk.Frame(inner, bg=CARD)
                table.pack(fill="x", pady=(4, 0))
                table.grid_columnconfigure(1, weight=1)
                for index, (label, value) in enumerate(card.details):
                    tk.Label(table, text=label, bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w").grid(row=index, column=0, sticky="nw", pady=1)
                    tk.Label(
                        table, text=value, bg=CARD, fg=PRIMARY, font=(font, 8),
                        anchor="e", justify="right", wraplength=210,
                    ).grid(row=index, column=1, sticky="ne", padx=(12, 0), pady=1)
        self._rim(outer, resting)
        self._bind_movable(outer)

    def _open_usage(self, provider: str) -> None:
        self._usage_provider = provider
        cached = self._usage_cache.get(provider)
        if cached is not None:
            self._usage_report = cached
            self._usage_loading = False
            self.render_dynamic()
            return
        self._usage_report = None
        self._usage_loading = True
        self._usage_gen += 1
        generation = self._usage_gen
        self.render_dynamic()
        if self.preview:
            self._apply_usage(generation, sample_usage(provider))
            return
        threading.Thread(
            target=self._load_usage, args=(generation, provider), name="token-usage", daemon=True,
        ).start()

    def _reload_usage(self) -> None:
        provider = self._usage_provider
        if not provider:
            return
        self._usage_cache.pop(provider, None)
        self._open_usage(provider)

    def _close_usage(self) -> None:
        self._usage_provider = None
        self._usage_loading = False
        self.render_dynamic()

    def _load_usage(self, generation: int, provider: str) -> None:
        try:
            _info, secret = self.app.store.resolve(provider)
            report = load_usage(provider, secret)
        except Exception as exc:  # noqa: BLE001 - one message for the panel
            from TokenTray.usage import UsageReport
            report = UsageReport(
                provider, "没有读到近 24 小时的记录。", (), (), (),
                error=str(exc) or "查询失败",
            )
        try:
            self.app.queue.put(("usage", generation, report))
        except Exception:
            log_exception("usage queue")

    def _apply_usage(self, generation: int, report) -> None:
        if generation != self._usage_gen or report.provider != self._usage_provider:
            return
        self._usage_cache[report.provider] = report
        self._usage_report = report
        self._usage_loading = False
        if self.visible and self.mode == "expanded":
            self.render_dynamic()

    def _render_usage(self) -> None:
        font = self.app.font
        provider = self._usage_provider
        head = tk.Frame(self.inner, bg=BG)
        head.pack(fill="x", padx=16, pady=(2, 8))
        tk.Button(
            head, text="‹  返回", command=self._close_usage,
            bg=BG, fg=ACCENT, activebackground=BG, activeforeground=ACCENT_HOVER,
            relief="flat", bd=0, highlightthickness=0, font=(font, 10), cursor="hand2",
        ).pack(side="left")
        tk.Label(head, text="近 24 小时", bg=BG, fg=PRIMARY, font=(font, 16, "bold")).pack(side="left", padx=(10, 0))
        tk.Button(
            head, text="重新查询", command=self._reload_usage,
            bg=BG, fg=SECONDARY, activebackground=BG, activeforeground=PRIMARY,
            relief="flat", bd=0, highlightthickness=0, font=(font, 9), cursor="hand2",
        ).pack(side="right")
        self._bind_movable(head)

        switch = tk.Frame(self.inner, bg=BG)
        switch.pack(fill="x", padx=16, pady=(0, 10))
        for name, title in (("deepseek", "DeepSeek"), ("volc", "火山"), ("zhipu", "智谱")):
            selected = name == provider
            tk.Button(
                switch, text=title, command=lambda n=name: self._open_usage(n),
                bg=ACCENT if selected else CARD,
                fg=ACCENT_INK if selected else SECONDARY,
                activebackground=ACCENT_HOVER if selected else HOVER,
                activeforeground=ACCENT_INK if selected else PRIMARY,
                relief="flat", bd=0, highlightthickness=0, font=(font, 9), cursor="hand2",
                padx=12, pady=4,
            ).pack(side="left", padx=(0, 6))

        if self._usage_loading or self._usage_report is None:
            tk.Label(self.inner, text="正在查询…", bg=BG, fg=SECONDARY, font=(font, 10), anchor="w").pack(fill="x", padx=16, pady=12)
            return
        report = self._usage_report
        if report.error:
            tk.Label(
                self.inner, text=report.error, bg=BG, fg=ORANGE, font=(font, 9),
                anchor="w", justify="left", wraplength=360,
            ).pack(fill="x", padx=16, pady=(0, 8))
        if report.note:
            tk.Label(
                self.inner, text=report.note, bg=BG, fg=TERTIARY, font=(font, 8),
                anchor="w", justify="left", wraplength=360,
            ).pack(fill="x", padx=16, pady=(0, 10))
        if report.summary:
            tk.Label(
                self.inner, text="   ".join(f"{label}  {value}" for label, value in report.summary),
                bg=BG, fg=PRIMARY, font=(font, 10), anchor="w", wraplength=360, justify="left",
            ).pack(fill="x", padx=16, pady=(0, 10))
        if report.prices:
            tk.Label(self.inner, text="请求单价", bg=BG, fg=SECONDARY, font=(font, 9), anchor="w").pack(fill="x", padx=16)
            for price in report.prices:
                _outer, inner = self._card()
                _outer.pack(fill="x", padx=14, pady=3)
                tk.Label(inner, text=price.model, bg=CARD, fg=PRIMARY, font=(font, 10, "bold"), anchor="w").pack(fill="x")
                tk.Label(
                    inner, text="\n".join(f"{label}   {value}" for label, value in price.lines),
                    bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w", justify="left",
                ).pack(fill="x", pady=(4, 0))
                self._bind_movable(_outer)
        tk.Label(self.inner, text="调用记录", bg=BG, fg=SECONDARY, font=(font, 9), anchor="w").pack(fill="x", padx=16, pady=(10, 0))
        if not report.records:
            tk.Label(
                self.inner, text=report.empty or "没有记录。", bg=BG, fg=TERTIARY, font=(font, 9),
                anchor="w", justify="left", wraplength=360,
            ).pack(fill="x", padx=16, pady=(6, 12))
            return
        for record in report.records[:40]:
            _outer, inner = self._card()
            _outer.pack(fill="x", padx=14, pady=3)
            top = tk.Frame(inner, bg=CARD)
            top.pack(fill="x")
            tk.Label(top, text=record.when, bg=CARD, fg=TERTIARY, font=(font, 8)).pack(side="left")
            tk.Label(top, text=record.amount, bg=CARD, fg=PRIMARY, font=(font, 9)).pack(side="right")
            tk.Label(inner, text=record.title, bg=CARD, fg=PRIMARY, font=(font, 10, "bold"), anchor="w").pack(fill="x", pady=(2, 0))
            if record.detail:
                tk.Label(inner, text=record.detail, bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w", wraplength=330, justify="left").pack(fill="x")
            self._bind_movable(_outer)

    def _card(self, parent=None) -> tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(parent or self.inner, bg=BORDER)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        pad = tk.Frame(inner, bg=CARD)
        pad.pack(fill="both", expand=True, padx=12, pady=10)
        return outer, pad

    def _render_footer(self) -> None:
        store = self.app.store
        updated = format_updated(store.last_updated, store.background)
        if updated.startswith("上次更新 "):
            updated = "更新于 " + updated[len("上次更新 "):]
        self.subtitle.configure(text=status_line(store))
        self.updated.configure(text=updated)
        if store.last_refresh_failed:
            self.hint.configure(text=store.last_refresh_failed)
            self.hint.pack(fill="x", pady=(4, 0))
        else:
            self.hint.pack_forget()

    def _layout(self) -> None:
        if self.mode != "expanded" or self._mode_anim:
            return
        rect = self._measure_expanded()
        current = self._window_rect()
        radius = self._radius_for(rect[3], pill=False)
        if (
            self._motion
            and self._positioned
            and current[2] > 80
            and (abs(current[2] - rect[2]) > 4 or abs(current[3] - rect[3]) > 4)
        ):
            self._glide(current, rect, radius, lambda: self._place(*rect, radius))
            return
        self._place(*rect, radius)
        self._positioned = True

    def _build_capsule(self) -> None:
        font = self.app.font
        self.capsule = tk.Frame(self.win, bg=BORDER, width=CAPSULE_W, height=CAPSULE_H)
        inner = tk.Frame(self.capsule, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self._capsule_face = inner
        # Fixed band. The capsule widget can be covered by a growing window, but
        # this row stays the same size so its labels do not reflow mid-morph.
        band = tk.Frame(inner, bg=BG, width=CAPSULE_W - 2, height=CAPSULE_H - 2)
        band.place(relx=0.5, y=0, anchor="n", width=CAPSULE_W - 2, height=CAPSULE_H - 2)
        band.pack_propagate(False)
        row = tk.Frame(band, bg=BG)
        # Extra space above the glyphs. The band is fixed, so this padding does not reflow mid-morph.
        row.pack(expand=True, fill="x", padx=10, pady=(18, 10))
        self._capsule_icon = tk.Label(row, image=self.app._icon_sm, bg=BG)
        self._capsule_icon.pack(side="left")
        self.capsule_close = tk.Label(row, text="\u00d7", bg=BG, fg=SECONDARY, font=(font, 11), cursor="hand2")
        self.capsule_close.pack(side="right", padx=(8, 0))
        self.capsule_mark = tk.Label(row, text="\u25b4", bg=BG, fg=SECONDARY, font=(self.app.symbol_font, 9))
        self.capsule_mark.pack(side="right", padx=(8, 0))
        self.capsule_total = tk.Label(
            row, text="——", bg=BG, fg=PRIMARY, font=(self.app.amount_font, 15),
        )
        self.capsule_total.pack(side="left", padx=(8, 0))
        tk.Frame(row, bg=BORDER, width=1).pack(side="left", fill="y", padx=8, pady=2)
        slots = tk.Frame(row, bg=BG)
        slots.pack(side="left")
        self._capsule_slots = []
        for index in range(3):
            column = tk.Frame(slots, bg=BG)
            column.pack(side="left", padx=(0 if index == 0 else 8, 0))
            name = tk.Label(column, text="—", bg=BG, fg=TERTIARY, font=(font, 8), anchor="w")
            name.pack(anchor="w")
            value = tk.Label(column, text="—", bg=BG, fg=PRIMARY, font=(self.app.amount_font, 10, "bold"), anchor="w")
            value.pack(anchor="w")
            self._capsule_slots.append((name, value))
        self._bind_movable(self.capsule)
        self._bind_capsule_hover(self.capsule)
        self.capsule_close.bind("<Enter>", self._close_enter)
        self.capsule_close.bind("<Leave>", self._close_leave)
        self.capsule_close.bind("<Button-1>", lambda _e: self.hide())

    def _bind_header_double(self, header) -> None:
        header.bind("<Double-Button-1>", self._on_double)
        for child in header.winfo_children():
            try:
                if child.winfo_class() == "Label":
                    child.bind("<Double-Button-1>", self._on_double)
            except tk.TclError:
                continue

    def _bind_movable(self, widget, on_click=None) -> None:
        try:
            if widget is getattr(self, "capsule_close", None):
                return
            klass = widget.winfo_class()
        except tk.TclError:
            return
        if klass not in {"Button", "Entry", "Scrollbar"}:
            widget.bind("<ButtonPress-1>", lambda event, cb=on_click: self._on_press(event, cb))
        for child in widget.winfo_children():
            self._bind_movable(child, on_click)

    def _bind_capsule_hover(self, widget) -> None:
        if widget is getattr(self, "capsule_close", None):
            return
        widget.bind("<Enter>", self._capsule_enter, add="+")
        widget.bind("<Leave>", self._capsule_leave, add="+")
        for child in widget.winfo_children():
            self._bind_capsule_hover(child)

    def _on_configure(self, event) -> None:
        if event.widget is not self.win or not hasattr(self, "capsule"):
            return
        try:
            if not self.capsule.winfo_ismapped():
                return
            self._place_capsule_band()
        except tk.TclError:
            return

    def _on_double(self, _event) -> None:
        if self._suppress_double or self._drag_active:
            self._suppress_double = False
            return
        if self.mode == "expanded" and not self._mode_anim:
            self.collapse()

    def _on_press(self, event, on_click=None) -> None:
        if not self._begin_drag(event.x_root, event.y_root):
            return
        self._pending_click = on_click
        self.win.bind_all("<B1-Motion>", self._on_motion)
        self.win.bind_all("<ButtonRelease-1>", self._on_release_grabbed)
        try:
            self.win.focus_force()
        except tk.TclError:
            pass

    def _on_motion(self, event) -> None:
        self._update_drag(event.x_root, event.y_root)

    def _on_release_grabbed(self, _event) -> None:
        action = self._pending_click
        self._pending_click = None
        self._clear_grab()
        if not self._end_drag():
            return
        if action:
            action()
            return
        if self.mode == "capsule":
            self.expand()

    def _clear_grab(self) -> None:
        for sequence in ("<B1-Motion>", "<ButtonRelease-1>"):
            try:
                self.win.unbind_all(sequence)
            except tk.TclError:
                pass

    def _begin_drag(self, pointer_x: int, pointer_y: int) -> bool:
        if self._mode_anim or not self.visible:
            return False
        self.motion.cancel()
        self.win.update_idletasks()
        self._drag_active = True
        self._drag_moved = False
        self._drag_start_pointer = (int(pointer_x), int(pointer_y))
        self._drag_start_origin = (int(self.win.winfo_x()), int(self.win.winfo_y()))
        try:
            self.win.lift()
        except tk.TclError:
            pass
        return True

    def _update_drag(self, pointer_x: int, pointer_y: int) -> None:
        if not self._drag_active:
            return
        origin = dragged_origin(self._drag_start_origin, self._drag_start_pointer, (int(pointer_x), int(pointer_y)))
        dx = origin[0] - self._drag_start_origin[0]
        dy = origin[1] - self._drag_start_origin[1]
        if abs(dx) < DRAG_SLOP and abs(dy) < DRAG_SLOP:
            return
        self._drag_moved = True
        width = max(int(self.win.winfo_width()), 1)
        height = max(int(self.win.winfo_height()), 1)
        x, y = self._clamp_origin(origin[0], origin[1], width, height)
        self._user_placed = True
        self._positioned = True
        self._place(x, y, width, height, self._radius_for(height, pill=self.mode == "capsule"))

    def _end_drag(self) -> bool:
        if not self._drag_active:
            return False
        moved = self._drag_moved
        self._drag_active = False
        self._drag_moved = False
        self._suppress_double = moved
        if moved:
            self._finish_drag_snap()
            if self.mode == "capsule" and not self._mode_anim:
                self._capsule_hot = self._pointer_inside(self.capsule)
                self._alpha_target = None
                self._apply_capsule_opacity()
            return False
        return True

    def _finish_drag_snap(self) -> None:
        rect = self._window_rect()
        x, y, width, height = rect
        area = work_area_at(x, y)
        sx, sy = snap_point(x, y, width, height, area)
        sx, sy = self._clamp_origin(sx, sy, width, height)
        target = (sx, sy, width, height)
        radius = self._radius_for(height, pill=self.mode == "capsule")
        if (sx, sy) == (x, y) or not self._motion:
            self._place(*target, radius)
            return
        self._glide(rect, target, radius, lambda: self._place(*target, radius))

    def _busy(self) -> bool:
        store = self.app.store
        return bool(store.background) or any(store.get(name).kind == LOADING for name in PROVIDERS)

    def _sync_spinner(self) -> None:
        if self._busy():
            if not self._spinning:
                self._spinning = True
                self._spin()
            return
        self._spinning = False
        self._spin_gen += 1
        try:
            self.refresh_btn.configure(text="刷新", bg=ACCENT, fg=ACCENT_INK)
            if hasattr(self, "capsule_mark"):
                self.capsule_mark.configure(text="\u25b4")
        except tk.TclError:
            pass

    def _spin(self) -> None:
        self._spin_gen += 1
        generation = self._spin_gen

        def step(index: int = 0) -> None:
            if generation != self._spin_gen:
                return
            try:
                if not self.win.winfo_exists():
                    return
            except tk.TclError:
                return
            if not self._busy():
                self._sync_spinner()
                return
            glyph = _SPIN_FRAMES[index % len(_SPIN_FRAMES)]
            self.refresh_btn.configure(text=glyph)
            if self.mode == "capsule":
                self.capsule_mark.configure(text=glyph)
            self.win.after(120, lambda: step(index + 1))

        step()

    def _sync_capsule(self) -> None:
        if not self._busy():
            self.capsule_mark.configure(text="\u25b4")
        total = total_text(self.app.store)
        self.capsule_total.configure(text=total if str(total).startswith("—") else f"¥{total}")
        short = {"deepseek": "DeepSeek", "volc": "火山", "zhipu": "智谱"}
        for row, slot in zip(summary_rows(self.app.store), self._capsule_slots):
            slot[0].configure(text=short[row.provider])
            slot[1].configure(text=row.amount, fg=row.color)

    def _show_capsule(self) -> None:
        self._sync_capsule()
        self._place_capsule_band()
        self._queue_face_clip()

    def _place_capsule_band(self) -> None:
        """Keep the capsule a fixed bar, centered on the window's top edge."""
        win_w = int(self._placed_size[0]) if self._placed_size else CAPSULE_W
        x = (win_w - CAPSULE_W) // 2
        self.capsule.place(x=x, y=0, width=CAPSULE_W, height=CAPSULE_H)
        self.capsule.lift()

    def present_capsule(self, refresh: bool = True, center: bool = False) -> None:
        """Show the floating capsule without opening the full panel."""
        if self.visible and self.mode == "expanded":
            self.collapse()
            return
        if self.visible and self.mode == "capsule":
            if refresh and not self.preview:
                self.app.store.kick_refresh()
            return
        self.visible = True
        self.mode = "capsule"
        self.pinned = True
        self._center = center
        self._mode_anim = False
        self.motion.cancel()
        self.fx.cancel()
        self._reset_slide()
        self._stop_capsule_dim()
        self.render_dynamic()
        self._sync_capsule()
        # Sit on the top edge of the expanded panel so opening does not slide the bar.
        self._mode_anim = True
        final = self._measure_expanded()
        self._mode_anim = False
        if self._user_placed or self._positioned:
            x, y = self._origin_for(CAPSULE_W, CAPSULE_H)
            rect = (x, y, CAPSULE_W, CAPSULE_H)
        else:
            rect = anchored_capsule(final, CAPSULE_W, CAPSULE_H)
        x, y, width, height = self._clamp_rect(rect)
        self._place(x, y, width, height, self._radius_for(height, pill=True))
        self._show_capsule()
        self.win.update_idletasks()
        self._capsule_hot = self._pointer_inside(self.capsule)
        self._alpha_target = None
        self._apply_capsule_opacity(animate=False)
        keep_off_taskbar(self.win)
        self.win.deiconify()
        self.win.lift()
        keep_off_taskbar(self.win)
        self._positioned = True
        self._arm_capsule_dim()
        debug_log("panel present capsule")
        if refresh and not self.preview:
            self.app.store.kick_refresh()

    def _hide_capsule(self) -> None:
        try:
            self.capsule.place_forget()
        except tk.TclError:
            pass

    def _capsule_enter(self, _event=None) -> None:
        self._capsule_hot = True
        try:
            self._glide_bg(self.capsule, EDGE)
        except tk.TclError:
            pass
        if self.mode == "capsule" and not self._mode_anim:
            self._apply_capsule_opacity()

    def _capsule_leave(self, _event=None) -> None:
        if self._drag_active or self._pointer_inside(self.capsule):
            return
        self._capsule_hot = False
        try:
            self._glide_bg(self.capsule, BORDER)
        except tk.TclError:
            pass
        if self.mode == "capsule" and not self._mode_anim:
            self._apply_capsule_opacity()

    def _on_capsule_focus(self, _event=None) -> None:
        if self.mode != "capsule" or not self.visible or self._mode_anim:
            return
        after = self._focus_after
        self._focus_after = None
        if after is not None:
            try:
                self.win.after_cancel(after)
            except tk.TclError:
                pass
        try:
            self._focus_after = self.win.after(40, self._apply_focus_alpha)
        except tk.TclError:
            self._focus_after = None

    def _apply_focus_alpha(self) -> None:
        self._focus_after = None
        self._apply_capsule_opacity()

    def _capsule_focused(self) -> bool:
        try:
            return foreground_root() == window_root(int(self.win.winfo_id()))
        except (OSError, tk.TclError, ValueError):
            return False

    def _apply_capsule_opacity(self, *, focused: bool | None = None, animate: bool | None = None) -> None:
        """Idle capsule is 20% opaque. Hover or focus brings it back to solid."""
        if self.mode != "capsule" or not self.visible or self._mode_anim:
            return
        if focused is None:
            focused = self._capsule_focused()
        target = 1.0 if (self._capsule_hot or self._drag_active or focused) else CAPSULE_IDLE_ALPHA
        if self._alpha_target == target and self._alpha_after is None:
            return
        if animate is None:
            animate = bool(self._motion)
        self._alpha_target = target
        self._fade_alpha(target, animate=animate)

    def _fade_alpha(self, target: float, *, animate: bool) -> None:
        self._cancel_alpha_fade()
        try:
            start = float(self.win.attributes("-alpha"))
        except (tk.TclError, TypeError, ValueError):
            return
        if (not animate) or abs(start - target) < 0.02:
            try:
                self.win.attributes("-alpha", target)
            except tk.TclError:
                pass
            return
        self._alpha_gen += 1
        generation = self._alpha_gen
        started = time.perf_counter()
        duration = CAPSULE_DIM_MS / 1000

        def step() -> None:
            self._alpha_after = None
            if generation != self._alpha_gen:
                return
            if self._mode_anim or self.mode != "capsule" or not self.visible:
                return
            try:
                if not self.win.winfo_exists():
                    return
            except tk.TclError:
                return
            elapsed = min(1.0, (time.perf_counter() - started) / duration)
            try:
                self.win.attributes("-alpha", lerp(start, target, ease_out_fluent(elapsed)))
            except tk.TclError:
                return
            if elapsed < 1.0:
                try:
                    self._alpha_after = self.win.after(16, step)
                except tk.TclError:
                    return

        step()

    def _cancel_alpha_fade(self) -> None:
        self._alpha_gen += 1
        after = self._alpha_after
        self._alpha_after = None
        if after is not None:
            try:
                self.win.after_cancel(after)
            except tk.TclError:
                pass

    def _arm_capsule_dim(self) -> None:
        self._dim_gen += 1
        self._schedule_dim(self._dim_gen)

    def _schedule_dim(self, gen: int) -> None:
        self._cancel_dim_watch()
        try:
            self._dim_after = self.win.after(160, lambda: self._dim_step(gen))
        except tk.TclError:
            self._dim_after = None

    def _cancel_dim_watch(self) -> None:
        after = self._dim_after
        self._dim_after = None
        if after is not None:
            try:
                self.win.after_cancel(after)
            except tk.TclError:
                pass

    def _stop_capsule_dim(self) -> None:
        self._dim_gen += 1
        self._cancel_dim_watch()
        self._cancel_alpha_fade()
        after = self._focus_after
        self._focus_after = None
        if after is not None:
            try:
                self.win.after_cancel(after)
            except tk.TclError:
                pass

    def _dim_step(self, gen: int) -> None:
        if gen != self._dim_gen or not self.visible or self.mode != "capsule":
            return
        if not self._mode_anim and not self._drag_active:
            if self._capsule_hot and not self._pointer_inside(self.capsule):
                self._capsule_hot = False
            self._apply_capsule_opacity()
        self._schedule_dim(gen)

    def _close_enter(self, _event=None) -> None:
        self.capsule_close.configure(fg=RED)
        self._capsule_enter()

    def _close_leave(self, _event=None) -> None:
        self.capsule_close.configure(fg=SECONDARY)
        self._capsule_leave()

    def _paint_towards(self, frame, color: str) -> None:
        if not self._motion:
            frame._tone = color
            _paint(frame, color)
            return
        generation = getattr(frame, "_tone_gen", 0) + 1
        frame._tone_gen = generation
        start = getattr(frame, "_tone", CARD)
        steps = 6

        def step(index: int = 1) -> None:
            if getattr(frame, "_tone_gen", 0) != generation:
                return
            try:
                if not frame.winfo_exists():
                    return
            except tk.TclError:
                return
            current = mix_hex(start, color, ease_out_cubic(index / steps))
            frame._tone = current
            _paint(frame, current)
            if index < steps:
                frame.after(16, lambda: step(index + 1))

        step()

    def _pointer_inside(self, widget) -> bool:
        try:
            px, py = widget.winfo_pointerxy()
            rx, ry = widget.winfo_rootx(), widget.winfo_rooty()
            return rx <= px < rx + widget.winfo_width() and ry <= py < ry + widget.winfo_height()
        except tk.TclError:
            return False

    def _window_rect(self) -> tuple[int, int, int, int]:
        self.win.update_idletasks()
        return (
            int(self.win.winfo_x()),
            int(self.win.winfo_y()),
            max(int(self.win.winfo_width()), 1),
            max(int(self.win.winfo_height()), 1),
        )

    def _clamp_origin(self, x: int, y: int, width: int, height: int) -> tuple[int, int]:
        return clamp_to_work_area(int(x), int(y), int(width), int(height), work_area_at(int(x), int(y)))

    def _clamp_rect(self, rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        x, y, width, height = rect
        x, y = self._clamp_origin(x, y, width, height)
        return x, y, int(width), int(height)

    def settle_after_display_change(self) -> None:
        """Pull a visible window back onto the work area after a resolution change."""
        if not self.visible or self._mode_anim:
            return
        try:
            rect = self._window_rect()
        except tk.TclError:
            return
        x, y, width, height = self._clamp_rect(rect)
        self._place(x, y, width, height, self._radius_for(height, pill=self.mode == "capsule"))

    def _radius_for(self, height: int, *, pill: bool) -> int:
        return corner_radius(height, pill=pill, card=CAPSULE_RADIUS if pill else RADIUS_CARD)

    def _place(self, x: int, y: int, width: int, height: int, radius: int) -> None:
        width = max(int(width), 48)
        height = max(int(height), 36)
        x, y = int(x), int(y)
        # SetWindowRgn makes Tk re-read the current position, so the region has to
        # be applied before the geometry change or the window snaps backward.
        region_key = (width, height, int(radius))
        if region_key != self._region_key:
            try:
                apply_round_region(int(self.win.winfo_id()), width, height, int(radius))
            except (OSError, ValueError, tk.TclError):
                pass
            self._region_key = region_key
        self._placed_size = (width, height, int(radius))
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        try:
            if self.capsule.winfo_ismapped():
                if self.mode == "expanded" and not self._mode_anim:
                    self.capsule.place_forget()
                else:
                    self._place_capsule_band()
        except tk.TclError:
            pass
        if self._shell_frozen:
            self._stick_frozen_shell(width)
            try:
                if self.capsule.winfo_ismapped():
                    self.capsule.lift()
            except tk.TclError:
                pass
        self._queue_face_clip()

    def _freeze_shell(self, width: int, height: int) -> None:
        """Hold the expanded layout still so the morph only changes the window clip."""
        size = (max(int(width) - 2, 8), max(int(height) - 2, 8))
        if self._shell_frozen:
            size = (max(self._shell_size[0], size[0]), max(self._shell_size[1], size[1]))
        self._shell_size = size
        if not self._shell_frozen:
            try:
                self.shell.pack_forget()
            except tk.TclError:
                pass
            self._shell_frozen = True
        self._stick_frozen_shell(self._placed_size[0])

    def _stick_frozen_shell(self, window_width: int) -> None:
        shell_w, shell_h = self._shell_size
        x = (int(window_width) - shell_w) // 2
        try:
            self.shell.place(x=x, y=1, width=shell_w, height=shell_h)
        except tk.TclError:
            pass

    def _thaw_shell(self) -> None:
        if not self._shell_frozen:
            return
        try:
            self.shell.place_forget()
        except tk.TclError:
            pass
        self.shell.pack(fill="both", expand=True, padx=1, pady=1)
        self._shell_frozen = False

    def _morph(self, start: tuple[int, int, int, int], target: tuple[int, int, int, int], *, opening: bool) -> None:
        """Resize between capsule and panel without reflowing either layout."""

        def finish() -> None:
            self._mode_anim = False
            self._thaw_shell()
            if opening:
                self._hide_capsule()
                self._place(*target, self._radius_for(target[3], pill=False))
                self._positioned = True
                self._alpha_target = 1.0
                try:
                    self.win.attributes("-alpha", 1.0)
                except tk.TclError:
                    pass
                self._arm_input()
                self._watch()
            else:
                self._place(*target, self._radius_for(target[3], pill=True))
                self._show_capsule()
                self._positioned = True
                self._capsule_hot = self._pointer_inside(self.capsule)
                self._alpha_target = None
                self._apply_capsule_opacity()
                self._arm_capsule_dim()

        if not self._motion:
            finish()
            return
        # Paint the expanded layout once, then reveal or cover it with the window
        # region. Resizing a child that already sticks out of its parent leaves
        # unpainted holes, and unmapping it every frame stops the text from drawing.
        left = min(start[0], target[0])
        top = min(start[1], target[1])
        right = max(start[0] + start[2], target[0] + target[2])
        bottom = max(start[1] + start[3], target[1] + target[3])
        union = (left, top, right - left, bottom - top)
        held = target if opening else start
        self._mode_anim = True
        self._shell_size = (max(int(held[2]) - 2, 8), max(int(held[3]) - 2, 8))
        try:
            self.shell.pack_forget()
        except tk.TclError:
            pass
        self._shell_frozen = True
        try:
            self.win.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self._place(*union, self._radius_for(union[3], pill=False))
        try:
            self.win.update_idletasks()
            redraw_window(int(self.win.winfo_id()))
        except tk.TclError:
            pass
        self._show_capsule()
        self._clip_visible(union, start, self._radius_for(start[3], pill=opening))
        try:
            self.win.geometry(f"{union[2]}x{union[3]}+{union[0]}+{union[1]}")
            self.win.attributes("-alpha", 1.0)
        except tk.TclError:
            pass

        def tick(t: float) -> None:
            rect = lerp_rect(start, target, t)
            radius = int(round(lerp(
                self._radius_for(start[3], pill=opening),
                self._radius_for(target[3], pill=not opening),
                t,
            )))
            self._clip_visible(union, rect, radius)
            try:
                self.win.geometry(f"{union[2]}x{union[3]}+{union[0]}+{union[1]}")
            except tk.TclError:
                pass

        self.motion.play(MORPH_MS, tick, finish)

    def _clip_visible(self, union: tuple[int, int, int, int], rect: tuple[int, int, int, int], radius: int) -> None:
        try:
            apply_round_region(
                int(self.win.winfo_id()),
                int(rect[2]),
                int(rect[3]),
                int(radius),
                int(rect[0] - union[0]),
                int(rect[1] - union[1]),
            )
            redraw_window(int(self.win.winfo_id()))
        except (OSError, ValueError, tk.TclError):
            pass
        self._region_key = None

    def _on_inner_configure(self, event) -> None:
        if self._clipping:
            return
        face = getattr(self, "_capsule_face", None)
        if event.widget is not self.shell and event.widget is not face:
            return
        self._queue_face_clip()

    def _queue_face_clip(self) -> None:
        """Re-queue so the clip runs after the geometry change that just landed."""
        if self._face_clip_queued:
            try:
                self.win.after_cancel(self._face_clip_queued)
            except tk.TclError:
                pass
            self._face_clip_queued = None
        try:
            self._face_clip_queued = self.win.after_idle(self._apply_face_clip)
        except tk.TclError:
            self._face_clip_queued = None

    def _apply_face_clip(self) -> None:
        """Clip the inner frames to the settled size so the border stays on the arcs."""
        self._face_clip_queued = None
        try:
            if not self.win.winfo_exists():
                return
            root = window_root(int(self.win.winfo_id()))
            win_h = int(self.win.winfo_height())
            capsule_on = bool(self.capsule.winfo_ismapped())
        except (OSError, ValueError, tk.TclError):
            return
        _width, placed_h, placed_r = self._placed_size
        radius = placed_r if abs(int(placed_h) - win_h) <= 2 else self._radius_for(win_h, pill=self.mode == "capsule")
        inner_r = max(0, int(radius) - 1)
        widgets = [self.shell]
        if capsule_on and getattr(self, "_capsule_face", None) is not None:
            widgets.append(self._capsule_face)
        self._clipping = True
        try:
            for widget in widgets:
                self._clip_widget(widget, root, inner_r)
        finally:
            self._clipping = False

    def _clip_widget(self, widget, root: int, radius: int) -> None:
        try:
            if not widget.winfo_ismapped():
                return
            hwnd = int(widget.winfo_id())
            face_w = int(widget.winfo_width())
            face_h = int(widget.winfo_height())
        except (OSError, ValueError, tk.TclError):
            return
        if hwnd <= 0 or hwnd == root or face_w < 8 or face_h < 8:
            return
        signature = (face_w, face_h, int(radius))
        if self._face_applied.get(hwnd) == signature:
            return
        try:
            clip_child_round(hwnd, face_w, face_h, int(radius))
        except (OSError, ValueError):
            return
        self._face_applied[hwnd] = signature

    def _origin_for(self, width: int, height: int) -> tuple[int, int]:
        if self._user_placed or (self._positioned and not self._center):
            x, y = int(self.win.winfo_x()), int(self.win.winfo_y())
            if self._user_placed:
                return self._clamp_origin(x, y, width, height)
            _left, top, _right, bottom = work_area_at(x, y)
            if y + height > bottom - 4:
                y = max(top + 4, bottom - height - 4)
            return x, y
        if self._center:
            return place_center(width, height)
        if not self._positioned:
            return place_near_cursor(width, height)
        return self._clamp_origin(int(self.win.winfo_x()), int(self.win.winfo_y()), width, height)

    def _measure_expanded(self) -> tuple[int, int, int, int]:
        self.win.update_idletasks()
        content_h = max(self.inner.winfo_reqheight(), 1)
        _x, top, _r, bottom = work_area_at(*cursor_pos())
        work_h = max(320, bottom - top)
        max_canvas = max(160, int(work_h * 0.62))
        canvas_h = min(content_h, max_canvas)
        need_scroll = content_h > canvas_h + 2
        if need_scroll and not self._scroll_packed:
            self.scrollbar.pack(side="right", fill="y")
            self._scroll_packed = True
        elif not need_scroll and self._scroll_packed:
            self.scrollbar.pack_forget()
            self._scroll_packed = False
            self.canvas.yview_moveto(0)
        canvas_w = WIDTH - (20 if need_scroll else 2)
        self.canvas.configure(height=canvas_h, width=canvas_w)
        self.canvas.itemconfigure(self._window_id, width=canvas_w)
        self.canvas.configure(scrollregion=(0, 0, canvas_w, content_h))
        self.win.update_idletasks()
        total_h = max(self.shell.winfo_reqheight() + 2, 120)
        x, y = self._origin_for(WIDTH, total_h)
        return x, y, WIDTH, total_h

    def _glide(self, start, end, radius: int, done) -> None:
        def tick(t: float) -> None:
            rect = lerp_rect(start, end, t)
            self._place(*rect, radius)

        self.motion.play(GLIDE_MS, tick, done)

    def _reveal(self) -> None:
        keep_off_taskbar(self.win)
        self.win.deiconify()
        self.win.lift()
        keep_off_taskbar(self.win)
        self._arm_input()
        rect = self._window_rect()
        self._region_key = None
        self._face_key = None
        self._face_applied.clear()
        self._place(*rect, self._radius_for(rect[3], pill=self.mode == "capsule"))

    def _arm_input(self) -> None:
        try:
            self.win.unbind_all("<MouseWheel>")
            self.win.bind_all("<MouseWheel>", self._wheel)
        except tk.TclError:
            pass
        try:
            self.win.focus_force()
        except tk.TclError:
            pass

    def _after_visible(self) -> None:
        self._print_geometry()
        self._watch()

    def collapse(self) -> None:
        if not self.visible or self.mode != "expanded":
            return
        self.motion.cancel()
        self.fx.cancel()
        self._reset_slide()
        self._clear_grab()
        self._stop_capsule_dim()
        self.pinned = True
        self._watch_gen += 1
        self._cancel_watch()
        start = self._window_rect()
        target = self._clamp_rect(anchored_capsule(start, CAPSULE_W, CAPSULE_H))
        self.mode = "capsule"
        self._sync_capsule()
        debug_log("panel collapse")
        self._morph(start, target, opening=False)

    def expand(self) -> None:
        if not self.visible or self.mode != "capsule":
            return
        self.motion.cancel()
        self.fx.cancel()
        self._reset_slide()
        self._clear_grab()
        self._stop_capsule_dim()
        self._alpha_target = 1.0
        try:
            self.win.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        start = self._window_rect()
        self.mode = "expanded"
        self._mode_anim = True
        self.render_dynamic()
        measured = self._measure_expanded()
        nx = start[0] + start[2] // 2 - measured[2] // 2
        ny = start[1]
        nx, ny = self._clamp_origin(nx, ny, measured[2], measured[3])
        target = (nx, ny, measured[2], measured[3])
        debug_log("panel expand")
        self._morph(start, target, opening=True)

    def _print_geometry(self) -> None:
        if self._geom_printed:
            return
        if os.environ.get("TOKEN_TRAY_GEOMETRY") != "1":
            return
        self.win.update_idletasks()
        print(
            f"TOKEN_PANEL {self.win.winfo_rootx()} {self.win.winfo_rooty()} {self.win.winfo_width()} {self.win.winfo_height()}",
            flush=True,
        )
        self._geom_printed = True


class SettingsWindow:
    def __init__(self, app: TokenApp) -> None:
        self.app = app
        self.visible = False
        self.win = tk.Toplevel(app.root)
        self.win.title("Token 设置")
        self.win.configure(bg=BG)
        self.win.withdraw()
        keep_off_taskbar(self.win)
        guard_display_changes(int(self.win.winfo_id()))
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self._results = {}
        self._configured = {}
        self._clear_buttons = {}
        self._entries = {}
        self.note = tk.StringVar(value="")
        self._build()

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def _build(self) -> None:
        font = self.app.font
        self.canvas = tk.Canvas(self.win, bg=BG, highlightthickness=0, bd=0, width=504)
        self.scrollbar = tk.Scrollbar(self.win, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        self._body_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._body_id, width=e.width))
        body = tk.Frame(self.body, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(body, text="Token 设置", bg=BG, fg=PRIMARY, font=(font, 16, "bold"), anchor="w").pack(fill="x")
        tk.Label(
            body,
            text="令牌只保存在 Windows 凭据管理器（本机用户凭据，相当于 macOS 钥匙串），不写入磁盘明文。环境变量仍然优先。",
            bg=BG, fg=SECONDARY, font=(font, 9), wraplength=470, justify="left", anchor="w",
        ).pack(fill="x", pady=(6, 10))
        self._section(
            body, "deepseek", "DeepSeek 开放平台",
            [("key", "DeepSeek API Key")],
            "API Key 在 platform.deepseek.com 的 API Keys 页面创建。",
            "https://platform.deepseek.com",
        )
        self._section(
            body, "volc", "火山引擎",
            [("ak", "AccessKey ID"), ("sk", "Secret Key")],
            "AK/SK 在火山引擎访问控制里创建；查询余额需要费用中心只读权限。",
            "https://console.volcengine.com/iam/keymanage",
        )
        self._section(
            body, "zhipu", "智谱开放平台",
            [("key", "API Key")],
            "API Key 在 bigmodel.cn 的 API Key 页面创建。",
            "https://open.bigmodel.cn/userkey/apikey",
        )
        tk.Label(body, textvariable=self.note, bg=BG, fg=ACCENT, font=(font, 9), anchor="w", wraplength=470, justify="left").pack(fill="x", pady=(4, 8))
        self.refresh_configured()
        _bind_tree(self.body, "<MouseWheel>", self._wheel)

    def _section(self, parent, key: str, title: str, fields, footer: str, url: str) -> None:
        font = self.app.font
        box = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="x", pady=6)
        inner = tk.Frame(box, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        tk.Label(inner, text=title, bg=CARD, fg=PRIMARY, font=(font, 11, "bold"), anchor="w").pack(fill="x")
        entries = {}
        for name, label in fields:
            tk.Label(inner, text=label, bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w").pack(fill="x", pady=(8, 2))
            entry = tk.Entry(
                inner, show="*", bg=FIELD, fg=PRIMARY, insertbackground=PRIMARY,
                relief="flat", highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                font=(font, 10),
            )
            entry.pack(fill="x", ipady=3)
            entries[name] = entry
        self._entries[key] = entries
        configured = tk.Label(inner, text="", bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w")
        configured.pack(fill="x", pady=(8, 2))
        self._configured[key] = configured
        result = tk.Label(inner, text="", bg=CARD, fg=SECONDARY, font=(font, 8), anchor="w", wraplength=460, justify="left")
        result.pack(fill="x")
        self._results[key] = result
        buttons = tk.Frame(inner, bg=CARD)
        buttons.pack(fill="x", pady=(8, 2))
        self._button(buttons, "测试连接", lambda k=key: self._test(k)).pack(side="left")
        self._button(buttons, "保存", lambda k=key: self._save(k), fill=True).pack(side="left", padx=8)
        clear = self._button(buttons, "清除", lambda k=key: self._clear(k), fg=RED)
        self._clear_buttons[key] = clear
        link = tk.Label(inner, text=footer, bg=CARD, fg=ACCENT, font=(font, 8), anchor="w", cursor="hand2", wraplength=460, justify="left")
        link.pack(fill="x", pady=(6, 0))
        link.bind("<Button-1>", lambda _e, target=url: webbrowser.open(target))

    def _button(self, parent, text, command, fg=PRIMARY, fill: bool = False) -> tk.Button:
        if fill:
            return tk.Button(
                parent, text=text, command=command,
                bg=ACCENT, fg=ACCENT_INK, activebackground=ACCENT_HOVER, activeforeground=ACCENT_INK,
                relief="flat", bd=0, highlightthickness=0, font=(self.app.font, 9, "bold"),
                cursor="hand2", padx=14, pady=4,
            )
        return tk.Button(
            parent, text=text, command=command,
            bg=HOVER, fg=fg, activebackground=EDGE, activeforeground=fg,
            relief="flat", bd=0, highlightthickness=0, font=(self.app.font, 9), cursor="hand2", padx=12, pady=4,
        )

    def _wheel(self, event) -> None:
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def show(self) -> None:
        self.visible = True
        self.refresh_configured()
        self.win.update_idletasks()
        width = 520
        content_h = max(self.body.winfo_reqheight(), 320)
        _x, top, _r, bottom = work_area_at(*cursor_pos())
        max_h = max(480, (bottom - top) - 72)
        height = min(content_h, max_h)
        if content_h > height + 4:
            if not self.scrollbar.winfo_ismapped():
                self.scrollbar.pack(side="right", fill="y", before=self.canvas)
        elif self.scrollbar.winfo_ismapped():
            self.scrollbar.pack_forget()
        x, y = place_center(width, height)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.attributes("-topmost", True)
        if not self.app.preview:
            try:
                self.win.attributes("-alpha", 0.0)
            except tk.TclError:
                pass
        keep_off_taskbar(self.win)
        self.win.deiconify()
        self.win.lift()
        keep_off_taskbar(self.win)
        self._fade_in()
        try:
            self.win.focus_force()
        except tk.TclError:
            pass
        user32.SetForegroundWindow(window_root(self.win.winfo_id()))
        self.win.after(500, self._drop_topmost)
        apply_fluent_window(self.win.winfo_id())
        self.win.update_idletasks()
        if os.environ.get("TOKEN_TRAY_GEOMETRY") == "1":
            print(
                f"TOKEN_SETTINGS {self.win.winfo_rootx()} {self.win.winfo_rooty()} {self.win.winfo_width()} {self.win.winfo_height()}",
                flush=True,
            )

    def _fade_in(self) -> None:
        if self.app.preview:
            return
        started = time.perf_counter()

        def step() -> None:
            if not self.visible or not self.alive():
                return
            t = min(1.0, (time.perf_counter() - started) / 0.28)
            try:
                self.win.attributes("-alpha", ease_out_fluent(t))
            except tk.TclError:
                return
            if t < 1:
                self.win.after(16, step)

        step()

    def _drop_topmost(self) -> None:
        try:
            if self.alive() and self.visible:
                self.win.attributes("-topmost", False)
        except tk.TclError:
            pass

    def hide(self) -> None:
        self.visible = False
        try:
            self.win.attributes("-topmost", False)
            self.win.withdraw()
        except tk.TclError:
            pass

    def refresh_configured(self) -> None:
        creds = self.app.store.credentials
        volc_ak = creds.load(VOLC_AK)
        volc_sk = creds.load(VOLC_SK)
        if volc_ak and volc_sk:
            volc_text = f"已配置 {mask_key(volc_ak)} / {mask_key(volc_sk)}"
        else:
            volc_text = "未配置"
        texts = {
            "deepseek": _configured_text(creds.load(DEEPSEEK)),
            "volc": volc_text,
            "zhipu": _configured_text(creds.load(ZHIPU)),
        }
        for key, label in self._configured.items():
            text = texts[key]
            label.configure(text=text, fg=GREEN if text.startswith("已配置") else SECONDARY)
            button = self._clear_buttons[key]
            if text.startswith("已配置"):
                button.pack(side="left")
            else:
                button.pack_forget()

    def show_test_result(self, which: str, ok: bool, message: str) -> None:
        label = self._results.get(which)
        if not label:
            return
        label.configure(text=message[:240], fg=GREEN if ok else RED)

    def _typed(self, which: str, name: str) -> str:
        return self._entries[which][name].get().strip()

    def _test(self, which: str) -> None:
        self.show_test_result(which, True, "测试中…")
        self._results[which].configure(fg=SECONDARY)
        try:
            job = self._build_test(which)
        except ValueError as exc:
            self.show_test_result(which, False, str(exc))
            return

        def work():
            try:
                message = job()
                self.app.queue.put(("test", which, True, message))
            except Exception as exc:  # noqa: BLE001
                self.app.queue.put(("test", which, False, str(exc) or "连接失败"))

        threading.Thread(target=work, name=f"token-test-{which}", daemon=True).start()

    def _build_test(self, which: str):
        creds = self.app.store.credentials
        if which == "deepseek":
            key = self._typed(which, "key") or creds.load(DEEPSEEK) or ""
            if not key:
                raise ValueError("请先填写 API Key")
            def run():
                data = self.app.queries.deepseek(key)
                infos = data.get("balance_infos") or []
                first = next((item for item in infos if item.get("currency") == "CNY"), infos[0] if infos else None)
                if not first:
                    return "连接成功"
                return f"连接成功，余额 {first.get('total_balance')} {first.get('currency')}"
            return run
        if which == "volc":
            ak = self._typed(which, "ak") or creds.load(VOLC_AK) or ""
            sk = self._typed(which, "sk") or creds.load(VOLC_SK) or ""
            if not ak or not sk:
                raise ValueError("请先填写 AK / SK")
            def run():
                data = self.app.queries.volc(ak, sk)
                return f"连接成功，可用余额 {data.get('AvailableBalance', '—')}"
            return run
        key = self._typed(which, "key") or creds.load(ZHIPU) or ""
        if not key:
            raise ValueError("请先填写 API Key")
        def run():
            data = self.app.queries.zhipu(key)
            cash = zhipu_cash(data)
            if cash is None:
                return "连接成功"
            return f"连接成功，现金余额 {cash:.2f}"
        return run

    def _save(self, which: str) -> None:
        creds = self.app.store.credentials
        if which == "deepseek":
            value = self._typed(which, "key")
            if not value:
                self.note.set("DeepSeek API Key 为空，未保存")
                return
            ok = creds.save(DEEPSEEK, value)
            self.note.set("DeepSeek 令牌已保存到凭据管理器" if ok else (creds.last_error or "保存失败"))
        elif which == "volc":
            ak = self._typed(which, "ak")
            sk = self._typed(which, "sk")
            if not ak or not sk:
                self.note.set("火山引擎 AK / SK 不完整，未保存")
                return
            ok = creds.save(VOLC_AK, ak) and creds.save(VOLC_SK, sk)
            self.note.set("火山引擎令牌已保存到凭据管理器" if ok else (creds.last_error or "保存失败"))
        else:
            value = self._typed(which, "key")
            if not value:
                self.note.set("智谱 API Key 为空，未保存")
                return
            ok = creds.save(ZHIPU, value)
            self.note.set("智谱令牌已保存到凭据管理器" if ok else (creds.last_error or "保存失败"))
        if self.note.get().startswith("已") or "已保存" in self.note.get():
            for entry in self._entries[which].values():
                entry.delete(0, "end")
        self.refresh_configured()
        self.app.store.kick_refresh()

    def _clear(self, which: str) -> None:
        creds = self.app.store.credentials
        if which == "deepseek":
            creds.delete(DEEPSEEK)
            self.note.set("已清除 DeepSeek 令牌")
        elif which == "volc":
            creds.delete(VOLC_AK)
            creds.delete(VOLC_SK)
            self.note.set("已清除火山引擎令牌")
        else:
            creds.delete(ZHIPU)
            self.note.set("已清除智谱令牌")
        self.refresh_configured()
        self.app.store.kick_refresh()


def _configured_text(value: str | None) -> str:
    if not value:
        return "未配置"
    return f"已配置 {mask_key(value)}"
