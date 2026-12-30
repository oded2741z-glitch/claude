import ctypes
import json
import os
import sys
import tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import ttk

APP_NAME = "Window Station"

BG = "#121212"
PANEL = "#1e1e1e"
CONTROL = "#333333"
TEXT = "#ffffff"
MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

FONT = ("Segoe UI", 10)
FONT_TITLE = ("Segoe UI", 14, "bold")

REFRESH_MS = 2000
MIN_VISIBLE = 100
STORE_APP_HOST = "applicationframehost.exe"
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd"}


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", wintypes.POINT),
        ("ptMaxPosition", wintypes.POINT),
        ("rcNormalPosition", wintypes.RECT),
    ]


class WindowsDesktop:
    GW_OWNER = 4
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_APPWINDOW = 0x00040000
    WS_EX_NOACTIVATE = 0x08000000
    DWMWA_CLOAKED = 14
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    SPI_GETWORKAREA = 0x0030
    SW_SHOWMAXIMIZED = 3
    SW_SHOWNOACTIVATE = 4
    SW_SHOWMINNOACTIVE = 7
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.dwmapi = ctypes.WinDLL("dwmapi")
        self.enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self._declare()

    def _declare(self):
        u = self.user32
        k = self.kernel32
        hwnd = wintypes.HWND
        signatures = [
            (u.EnumWindows, wintypes.BOOL, [self.enum_proc_type, wintypes.LPARAM]),
            (u.IsWindowVisible, wintypes.BOOL, [hwnd]),
            (u.IsIconic, wintypes.BOOL, [hwnd]),
            (u.IsZoomed, wintypes.BOOL, [hwnd]),
            (u.IsHungAppWindow, wintypes.BOOL, [hwnd]),
            (u.GetWindow, hwnd, [hwnd, wintypes.UINT]),
            (u.GetWindowLongW, wintypes.LONG, [hwnd, ctypes.c_int]),
            (u.GetWindowTextLengthW, ctypes.c_int, [hwnd]),
            (u.GetWindowTextW, ctypes.c_int, [hwnd, wintypes.LPWSTR, ctypes.c_int]),
            (u.GetClassNameW, ctypes.c_int, [hwnd, wintypes.LPWSTR, ctypes.c_int]),
            (u.GetWindowThreadProcessId, wintypes.DWORD, [hwnd, ctypes.POINTER(wintypes.DWORD)]),
            (u.GetWindowRect, wintypes.BOOL, [hwnd, ctypes.POINTER(wintypes.RECT)]),
            (u.GetWindowPlacement, wintypes.BOOL, [hwnd, ctypes.POINTER(WINDOWPLACEMENT)]),
            (u.SetWindowPlacement, wintypes.BOOL, [hwnd, ctypes.POINTER(WINDOWPLACEMENT)]),
            (u.SetWindowPos, wintypes.BOOL,
             [hwnd, hwnd, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]),
            (u.SystemParametersInfoW, wintypes.BOOL,
             [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]),
            (k.OpenProcess, wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
            (k.CloseHandle, wintypes.BOOL, [wintypes.HANDLE]),
            (k.QueryFullProcessImageNameW, wintypes.BOOL,
             [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]),
            (self.dwmapi.DwmGetWindowAttribute, ctypes.c_long,
             [hwnd, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]),
        ]
        for function, result, arguments in signatures:
            function.restype = result
            function.argtypes = arguments

    def work_area(self):
        rect = wintypes.RECT()
        self.user32.SystemParametersInfoW(self.SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
        return [rect.left, rect.top, rect.right, rect.bottom]

    def list_windows(self):
        handles = []

        def collect(hwnd, _):
            handles.append(hwnd)
            return True

        self.user32.EnumWindows(self.enum_proc_type(collect), 0)
        windows = []
        for hwnd in handles:
            window = self._describe(hwnd)
            if window:
                windows.append(window)
        return windows

    def _describe(self, hwnd):
        u = self.user32
        if not u.IsWindowVisible(hwnd):
            return None
        length = u.GetWindowTextLengthW(hwnd)
        if not length:
            return None
        style = u.GetWindowLongW(hwnd, self.GWL_EXSTYLE)
        if not style & self.WS_EX_APPWINDOW:
            if style & (self.WS_EX_TOOLWINDOW | self.WS_EX_NOACTIVATE) or u.GetWindow(hwnd, self.GW_OWNER):
                return None
        cloaked = wintypes.DWORD()
        self.dwmapi.DwmGetWindowAttribute(hwnd, self.DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        if cloaked.value:
            return None
        class_name = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(hwnd, class_name, 256)
        if class_name.value in SHELL_CLASSES:
            return None
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None
        title = ctypes.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, title, length + 1)

        placement = WINDOWPLACEMENT()
        placement.length = ctypes.sizeof(placement)
        if not u.GetWindowPlacement(hwnd, ctypes.byref(placement)):
            return None
        rect = placement.rcNormalPosition
        if u.IsIconic(hwnd):
            state = "minimized"
        elif u.IsZoomed(hwnd):
            state = "maximized"
        else:
            state = "normal"
            rect = wintypes.RECT()
            if not u.GetWindowRect(hwnd, ctypes.byref(rect)):
                return None
        return {
            "hwnd": hwnd,
            "pid": pid.value,
            "exe": self._exe_name(pid.value),
            "class": class_name.value,
            "title": title.value,
            "state": state,
            "rect": [rect.left, rect.top, rect.right, rect.bottom],
        }

    def _exe_name(self, pid):
        handle = self.kernel32.OpenProcess(self.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            if not self.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return ""
            return buffer.value.rsplit("\\", 1)[-1]
        finally:
            self.kernel32.CloseHandle(handle)

    def place(self, hwnd, state, rect):
        u = self.user32
        if u.IsHungAppWindow(hwnd):
            return False
        left, top, right, bottom = rect
        if state != "normal" or u.IsIconic(hwnd) or u.IsZoomed(hwnd):
            placement = WINDOWPLACEMENT()
            placement.length = ctypes.sizeof(placement)
            if not u.GetWindowPlacement(hwnd, ctypes.byref(placement)):
                return False
            placement.flags = 0
            placement.showCmd = {
                "normal": self.SW_SHOWNOACTIVATE,
                "maximized": self.SW_SHOWMAXIMIZED,
                "minimized": self.SW_SHOWMINNOACTIVE,
            }[state]
            placement.rcNormalPosition = wintypes.RECT(left, top, right, bottom)
            if not u.SetWindowPlacement(hwnd, ctypes.byref(placement)):
                return False
        if state == "minimized":
            return True
        flags = self.SWP_NOACTIVATE
        if state == "maximized":
            flags |= self.SWP_NOMOVE | self.SWP_NOSIZE
        return bool(u.SetWindowPos(hwnd, None, left, top, right - left, bottom - top, flags))


def match_windows(saved, current):
    def same_handle(s, c):
        return (s["hwnd"], s["pid"], s["exe"], s["class"]) == (c["hwnd"], c["pid"], c["exe"], c["class"])

    def same_title(s, c):
        return (s["exe"], s["class"], s["title"]) == (c["exe"], c["class"], c["title"])

    def same_program(s, c):
        return bool(s["exe"]) and s["exe"].lower() != STORE_APP_HOST and (s["exe"], s["class"]) == (c["exe"], c["class"])

    found = [None] * len(saved)
    free = list(current)
    for rule in (same_handle, same_title, same_program):
        for index, wanted in enumerate(saved):
            if found[index] is None:
                candidate = next((c for c in free if rule(wanted, c)), None)
                if candidate:
                    found[index] = candidate
                    free.remove(candidate)
    return found


def fit_to_screen(rect, area):
    left, top, right, bottom = rect
    area_left, area_top, area_right, area_bottom = area
    visible_width = min(right, area_right) - max(left, area_left)
    title_reachable = area_top - 20 <= top <= area_bottom - 40
    if visible_width >= min(MIN_VISIBLE, right - left) and title_reachable:
        return list(rect)
    width = min(right - left, area_right - area_left)
    height = min(bottom - top, area_bottom - area_top)
    left = min(max(left, area_left), area_right - width)
    top = min(max(top, area_top), area_bottom - height)
    return [left, top, left + width, top + height]


def program_name(window):
    exe = window["exe"]
    if not exe or exe.lower() == STORE_APP_HOST:
        return window["title"]
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def restore_layout(desktop, saved):
    area = desktop.work_area()
    found = match_windows(saved, desktop.list_windows())
    missing = []
    blocked = []
    placed = 0
    for wanted, window in reversed(list(zip(saved, found))):
        if window is None:
            missing.append(program_name(wanted))
        elif desktop.place(window["hwnd"], wanted["state"], fit_to_screen(wanted["rect"], area)):
            placed += 1
        else:
            blocked.append(program_name(wanted))
    return placed, missing, blocked


class LayoutStore:
    def __init__(self, path):
        self.path = Path(path)
        self.layouts = {}
        self.problem = ""
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("unexpected content")
            self.layouts = data
        except ValueError:
            broken = self.path.with_suffix(".broken.json")
            os.replace(self.path, broken)
            self.problem = f"Saved layouts could not be read. The old file was kept as {broken.name}."

    def write(self, layouts):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(layouts, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)
        self.layouts = layouts


class App:
    def __init__(self, root, desktop, store):
        self.root = root
        self.desktop = desktop
        self.store = store
        self.pending = None
        self.names = []
        self.open_lines = None

        root.title(APP_NAME)
        root.configure(bg=BG)
        scale = max(1.0, root.winfo_fpixels("1i") / 96)
        root.geometry(f"{int(780 * scale)}x{int(460 * scale)}")
        root.minsize(int(560 * scale), int(320 * scale))
        self._set_icon()
        self._style_scrollbar()
        self._build()
        self._show_layouts()
        self._refresh_open()
        self.say(store.problem or "Arrange your windows, type a name and press Save.")

    def _set_icon(self):
        self.icon = tk.PhotoImage(width=32, height=32)
        self.icon.put(BG, to=(0, 0, 32, 32))
        self.icon.put(ACCENT, to=(3, 3, 15, 29))
        self.icon.put(ACCENT, to=(17, 3, 29, 15))
        self.icon.put(ACCENT, to=(17, 17, 29, 29))
        self.root.iconphoto(True, self.icon)

    def _style_scrollbar(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Vertical.TScrollbar", background=CONTROL, troughcolor=PANEL, bordercolor=BG,
                        lightcolor=CONTROL, darkcolor=CONTROL, arrowcolor=TEXT, relief="flat")
        style.map("Vertical.TScrollbar", background=[("disabled", PANEL), ("active", CONTROL)],
                  lightcolor=[("disabled", PANEL)], darkcolor=[("disabled", PANEL)],
                  arrowcolor=[("disabled", PANEL)])

    def _build(self):
        tk.Label(self.root, text=APP_NAME, bg=BG, fg=ACCENT, font=FONT_TITLE, anchor="w").pack(
            side="top", fill="x", padx=12, pady=(10, 6))

        self.status = tk.Label(self.root, bg=BG, fg=MUTED, font=FONT, anchor="w", justify="left")
        self.status.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
        self.status.bind("<Configure>", lambda event: self.status.configure(wraplength=event.width - 4))

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(side="bottom", fill="x", padx=12, pady=(8, 0))
        self._button(bar, "Quit", self.root.destroy, DANGER).pack(side="right")
        self._button(bar, "Delete", self.delete, DANGER).pack(side="right", padx=(0, 6))
        self._button(bar, "Restore", self.restore).pack(side="right", padx=(0, 6))
        self._button(bar, "Save", self.save).pack(side="right", padx=(0, 6))
        tk.Label(bar, text="Layout name", bg=BG, fg=TEXT, font=FONT).pack(side="left")
        self.name_entry = tk.Entry(bar, bg=CONTROL, fg=TEXT, insertbackground=TEXT, font=FONT, relief="flat",
                                   selectbackground=ACCENT, selectforeground=TEXT,
                                   highlightthickness=1, highlightbackground=BG, highlightcolor=ACCENT)
        self.name_entry.pack(side="left", fill="x", expand=True, padx=8, ipady=5)
        self.name_entry.bind("<Return>", lambda event: self.save())

        body = tk.Frame(self.root, bg=BG)
        body.pack(side="top", fill="both", expand=True, padx=12)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=2, uniform="body")
        body.columnconfigure(1, weight=3, uniform="body")
        self.layout_list = self._list(body, "Saved layouts", 0, (0, 4))
        self.open_list = self._list(body, "Open programs", 1, (4, 0))
        self.layout_list.bind("<<ListboxSelect>>", self._layout_selected)
        self.layout_list.bind("<Double-Button-1>", lambda event: self.restore())
        self.layout_list.bind("<Return>", lambda event: self.restore())

    def _button(self, parent, text, command, color=TEXT):
        return tk.Button(parent, text=text, command=command, bg=CONTROL, fg=color, font=FONT, relief="flat",
                         bd=0, padx=14, pady=5, activebackground=PANEL, activeforeground=color,
                         highlightthickness=1, highlightbackground=BG, highlightcolor=ACCENT)

    def _list(self, parent, title, column, padx):
        frame = tk.Frame(parent, bg=PANEL)
        frame.grid(row=0, column=column, sticky="nsew", padx=padx)
        tk.Label(frame, text=title, bg=PANEL, fg=MUTED, font=FONT, anchor="w").pack(fill="x", padx=8, pady=(8, 4))
        scrollbar = ttk.Scrollbar(frame, orient="vertical")
        scrollbar.pack(side="right", fill="y")
        listbox = tk.Listbox(frame, bg=PANEL, fg=TEXT, font=FONT, relief="flat", bd=0, activestyle="none",
                             selectbackground=ACCENT, selectforeground=TEXT, exportselection=False,
                             highlightthickness=1, highlightbackground=PANEL, highlightcolor=ACCENT,
                             yscrollcommand=scrollbar.set)
        listbox.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=(0, 8))
        scrollbar.configure(command=listbox.yview)
        return listbox

    def say(self, text):
        self.status.configure(text=text)

    def _show_layouts(self, select=None):
        self.names = sorted(self.store.layouts, key=str.casefold)
        self.layout_list.delete(0, "end")
        for name in self.names:
            self.layout_list.insert("end", name)
        if select in self.names:
            index = self.names.index(select)
            self.layout_list.selection_set(index)
            self.layout_list.see(index)

    def _selected(self):
        chosen = self.layout_list.curselection()
        return self.names[chosen[0]] if chosen else None

    def _layout_selected(self, event=None):
        name = self._selected()
        if name:
            self.pending = None
            self.name_entry.delete(0, "end")
            self.name_entry.insert(0, name)
            self.say(f'"{name}" has {len(self.store.layouts[name])} windows. Press Restore to arrange them.')

    def _refresh_open(self):
        lines = [f'{program_name(w)}  -  {w["title"]}' for w in self.desktop.list_windows()]
        lines.sort(key=str.casefold)
        if lines != self.open_lines:
            self.open_lines = lines
            position = self.open_list.yview()[0]
            self.open_list.delete(0, "end")
            self.open_list.insert("end", *lines)
            self.open_list.yview_moveto(position)
        self.root.after(REFRESH_MS, self._refresh_open)

    def _confirmed(self, action, name, message):
        if self.pending == (action, name):
            self.pending = None
            return True
        self.pending = (action, name)
        self.say(message)
        return False

    def _write(self, layouts):
        try:
            self.store.write(layouts)
            return True
        except OSError as error:
            self.say(f"Could not write the layouts file: {error}")
            return False

    def save(self):
        name = self.name_entry.get().strip()
        if not name:
            self.say("Type a layout name first.")
            self.name_entry.focus_set()
            return
        if name in self.store.layouts and not self._confirmed(
                "save", name, f'"{name}" already exists. Press Save again to replace it.'):
            return
        self.pending = None
        windows = self.desktop.list_windows()
        if not windows:
            self.say("There are no open windows to save.")
            return
        if self._write({**self.store.layouts, name: windows}):
            self._show_layouts(name)
            self.say(f'Saved "{name}" with {len(windows)} windows.')

    def restore(self):
        self.pending = None
        name = self._selected()
        if not name:
            self.say("Select a saved layout first.")
            return
        saved = self.store.layouts[name]
        placed, missing, blocked = restore_layout(self.desktop, saved)
        message = f'Restored {placed} of {len(saved)} windows from "{name}".'
        if missing:
            message += " Not open: " + ", ".join(sorted(missing, key=str.casefold)) + "."
        if blocked:
            message += " Could not move: " + ", ".join(sorted(blocked, key=str.casefold)) + "."
        self.say(message)
        self.root.lift()
        self.root.focus_force()

    def delete(self):
        name = self._selected()
        if not name:
            self.say("Select a saved layout first.")
            return
        if not self._confirmed("delete", name, f'Press Delete again to delete "{name}".'):
            return
        if self._write({key: value for key, value in self.store.layouts.items() if key != name}):
            self._show_layouts()
            self.name_entry.delete(0, "end")
            self.say(f'Deleted "{name}".')


def prepare_process():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("WindowStation"))
    except Exception:
        pass


def dark_title_bar(root):
    root.update_idletasks()
    try:
        user32 = ctypes.windll.user32
        user32.GetParent.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        hwnd = wintypes.HWND(user32.GetParent(root.winfo_id()))
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def main():
    if sys.platform != "win32":
        sys.exit("Window Station runs on Windows only.")
    prepare_process()
    root = tk.Tk()
    data_folder = Path(os.environ.get("APPDATA") or Path.home()) / "WindowStation"
    App(root, WindowsDesktop(), LayoutStore(data_folder / "layouts.json"))
    dark_title_bar(root)
    root.mainloop()


if __name__ == "__main__":
    main()
