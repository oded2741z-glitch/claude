import json
import os
import sys
import webbrowser
import tkinter as tk
from tkinter import messagebox

BG_BAR = "#121212"
BG_PANEL = "#1e1e1e"
BG_BUTTON = "#333333"
FG_TEXT = "#ffffff"
FG_MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"
FONT = ("Segoe UI", 10)
FONT_TITLE = ("Segoe UI", 12, "bold")

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sites.json")

DEFAULT_SITES = [
    {"name": "Google", "url": "https://www.google.com"},
    {"name": "YouTube", "url": "https://www.youtube.com"},
    {"name": "Gmail", "url": "https://mail.google.com"},
    {"name": "Wikipedia", "url": "https://www.wikipedia.org"},
]


def load_sites():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return [s for s in data if isinstance(s, dict) and "name" in s and "url" in s]
        except (OSError, json.JSONDecodeError):
            pass
    return [dict(s) for s in DEFAULT_SITES]


def save_sites(sites):
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(sites, f, indent=2, ensure_ascii=False)
    except OSError as e:
        messagebox.showerror("Error", f"Could not save sites:\n{e}")


def make_button(parent, text, command, fg=FG_TEXT):
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=BG_BUTTON,
        fg=fg,
        activebackground=BG_BUTTON,
        activeforeground=ACCENT if fg == FG_TEXT else fg,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BG_BAR,
        highlightcolor=ACCENT,
        font=FONT,
        padx=10,
        pady=6,
        cursor="hand2",
    )


def make_entry(parent):
    return tk.Entry(
        parent,
        bg=BG_BUTTON,
        fg=FG_TEXT,
        insertbackground=FG_TEXT,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BG_BAR,
        highlightcolor=ACCENT,
        font=FONT,
    )


class SiteLauncher:
    def __init__(self, root):
        self.root = root
        self.sites = load_sites()

        root.title("Site Launcher")
        root.configure(bg=BG_BAR)
        root.geometry("420x520")
        root.minsize(320, 360)

        header = tk.Label(root, text="Site Launcher", bg=BG_BAR, fg=ACCENT, font=FONT_TITLE, anchor="w", padx=12, pady=8)
        header.pack(fill="x")

        self.list_frame = tk.Frame(root, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        self.list_frame.pack(fill="both", expand=True, padx=8)

        add_frame = tk.Frame(root, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        add_frame.pack(fill="x", padx=8, pady=(8, 0))
        add_frame.columnconfigure(1, weight=1)

        tk.Label(add_frame, text="Name", bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 4))
        self.name_entry = make_entry(add_frame)
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(8, 4), ipady=4)

        tk.Label(add_frame, text="URL", bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=1, column=0, sticky="w", padx=8, pady=4)
        self.url_entry = make_entry(add_frame)
        self.url_entry.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=4, ipady=4)
        self.url_entry.bind("<Return>", lambda e: self.add_site())

        make_button(add_frame, "Add", self.add_site).grid(row=2, column=1, sticky="e", padx=8, pady=(4, 8))

        bottom = tk.Frame(root, bg=BG_BAR)
        bottom.pack(fill="x", padx=8, pady=8)
        make_button(bottom, "Quit", root.destroy, fg=DANGER).pack(side="right")

        self.render_list()

    def render_list(self):
        for child in self.list_frame.winfo_children():
            child.destroy()
        if not self.sites:
            tk.Label(self.list_frame, text="No sites yet. Add one below.", bg=BG_PANEL, fg=FG_MUTED, font=FONT).pack(pady=20)
            return
        for index, site in enumerate(self.sites):
            row = tk.Frame(self.list_frame, bg=BG_PANEL)
            row.pack(fill="x", padx=8, pady=(8 if index == 0 else 4, 0))
            make_button(row, "Delete", lambda i=index: self.delete_site(i), fg=DANGER).pack(side="right", padx=(6, 0))
            make_button(row, site["name"], lambda u=site["url"]: self.open_site(u)).pack(side="left", fill="x", expand=True)

    def open_site(self, url):
        webbrowser.open(url)

    def add_site(self):
        name = self.name_entry.get().strip()
        url = self.url_entry.get().strip()
        if not name or not url:
            messagebox.showwarning("Missing data", "Please enter both a name and a URL.")
            return
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        self.sites.append({"name": name, "url": url})
        save_sites(self.sites)
        self.name_entry.delete(0, "end")
        self.url_entry.delete(0, "end")
        self.name_entry.focus_set()
        self.render_list()

    def delete_site(self, index):
        site = self.sites[index]
        if messagebox.askyesno("Delete site", f"Delete \"{site['name']}\"?"):
            del self.sites[index]
            save_sites(self.sites)
            self.render_list()


def apply_dark_title_bar(root):
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def apply_blank_icon(root):
    try:
        icon = tk.PhotoImage(width=16, height=16)
        icon.put(BG_BAR, to=(0, 0, 16, 16))
        icon.put(ACCENT, to=(4, 4, 12, 12))
        root.iconphoto(True, icon)
        root._icon = icon
    except Exception:
        pass


def main():
    root = tk.Tk()
    apply_blank_icon(root)
    SiteLauncher(root)
    root.update_idletasks()
    apply_dark_title_bar(root)
    root.mainloop()


if __name__ == "__main__":
    main()
