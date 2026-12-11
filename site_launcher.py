import json
import os
import sys
import webbrowser
import tkinter as tk
from tkinter import messagebox, ttk

BG_BAR = "#121212"
BG_PANEL = "#1e1e1e"
BG_BUTTON = "#333333"
FG_TEXT = "#ffffff"
FG_MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"
FONT = ("Segoe UI", 10)
FONT_TITLE = ("Segoe UI", 12, "bold")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "sites.json")
NOTES_FILE = os.path.join(BASE_DIR, "notes.txt")
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")

DEFAULT_SITES = [
    {"name": "Google", "url": "https://www.google.com"},
    {"name": "YouTube", "url": "https://www.youtube.com"},
    {"name": "Gmail", "url": "https://mail.google.com"},
    {"name": "Wikipedia", "url": "https://www.wikipedia.org"},
]

MILESTONES = [
    ("\u20aa10K", "STEP 1"),
    ("$10K", "STEP 2"),
    ("\u20aa50K", "STEP 3"),
    ("$20K", "STEP 4"),
]

SHORTCUT_KEYCODES = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>"}
SELECT_ALL_KEYCODE = 65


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


def load_notes():
    try:
        with open(NOTES_FILE, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def save_notes(text):
    try:
        with open(NOTES_FILE, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as e:
        messagebox.showerror("Error", f"Could not save notes:\n{e}")


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_settings(settings):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except OSError:
        pass


def setup_styles():
    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Dark.TNotebook", background=BG_BAR, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure(
        "Dark.TNotebook.Tab",
        background=BG_BUTTON,
        foreground=FG_MUTED,
        bordercolor=BG_BAR,
        lightcolor=BG_BUTTON,
        darkcolor=BG_BUTTON,
        focuscolor=BG_PANEL,
        padding=(14, 6),
        font=FONT,
    )
    style.map(
        "Dark.TNotebook.Tab",
        background=[("selected", BG_PANEL), ("active", BG_BUTTON)],
        foreground=[("selected", ACCENT), ("active", FG_TEXT)],
        lightcolor=[("selected", BG_PANEL)],
        darkcolor=[("selected", BG_PANEL)],
        focuscolor=[("selected", BG_PANEL)],
    )
    style.configure(
        "Dark.Vertical.TScrollbar",
        background=BG_BUTTON,
        troughcolor=BG_PANEL,
        bordercolor=BG_PANEL,
        lightcolor=BG_BUTTON,
        darkcolor=BG_BUTTON,
        arrowcolor=FG_MUTED,
        relief="flat",
    )
    style.map(
        "Dark.Vertical.TScrollbar",
        background=[("active", ACCENT), ("pressed", ACCENT)],
        arrowcolor=[("active", FG_TEXT)],
    )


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


def entry_shortcut(event):
    if event.keysym.lower() in ("v", "c", "x", "a"):
        return None
    widget = event.widget
    if event.keycode in SHORTCUT_KEYCODES:
        widget.event_generate(SHORTCUT_KEYCODES[event.keycode])
        return "break"
    if event.keycode == SELECT_ALL_KEYCODE:
        widget.select_range(0, "end")
        widget.icursor("end")
        return "break"
    return None


def select_all_entry(widget):
    widget.focus_set()
    widget.select_range(0, "end")
    widget.icursor("end")


def show_entry_menu(event):
    widget = event.widget
    widget.focus_set()
    menu = tk.Menu(
        widget,
        tearoff=0,
        bg=BG_BUTTON,
        fg=FG_TEXT,
        activebackground=BG_BAR,
        activeforeground=ACCENT,
        relief="flat",
        bd=1,
        font=FONT,
    )
    menu.add_command(label="Cut", command=lambda: widget.event_generate("<<Cut>>"))
    menu.add_command(label="Copy", command=lambda: widget.event_generate("<<Copy>>"))
    menu.add_command(label="Paste", command=lambda: widget.event_generate("<<Paste>>"))
    menu.add_separator()
    menu.add_command(label="Select All", command=lambda: select_all_entry(widget))
    try:
        menu.tk_popup(event.x_root, event.y_root)
    finally:
        menu.grab_release()


def make_entry(parent):
    entry = tk.Entry(
        parent,
        bg=BG_BUTTON,
        fg=FG_TEXT,
        insertbackground=FG_TEXT,
        selectbackground=ACCENT,
        selectforeground=FG_TEXT,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BG_BAR,
        highlightcolor=ACCENT,
        font=FONT,
    )
    entry.bind("<Control-KeyPress>", entry_shortcut)
    entry.bind("<Button-3>", show_entry_menu)
    return entry


class SiteLauncher:
    def __init__(self, root):
        self.root = root
        self.sites = load_sites()
        self.notes_save_job = None
        self.settings = load_settings()
        self.notes_collapsed = bool(self.settings.get("notes_collapsed", False))
        saved = self.settings.get("milestones", [])
        self.milestones = [bool(saved[i]) if i < len(saved) else False for i in range(len(MILESTONES))]

        root.title("Site Launcher")
        root.configure(bg=BG_BAR)
        root.geometry("440x760")
        root.minsize(340, 520)
        root.protocol("WM_DELETE_WINDOW", self.quit)

        header = tk.Label(root, text="Site Launcher", bg=BG_BAR, fg=ACCENT, font=FONT_TITLE, anchor="w", padx=12, pady=8)
        header.pack(fill="x")

        setup_styles()
        notebook = ttk.Notebook(root, style="Dark.TNotebook")
        notebook.pack(fill="both", expand=True, padx=8)

        sites_tab = tk.Frame(notebook, bg=BG_BAR)
        milestones_tab = tk.Frame(notebook, bg=BG_BAR)
        notebook.add(sites_tab, text="Sites")
        notebook.add(milestones_tab, text="Milestones")

        self.list_frame = tk.Frame(sites_tab, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        self.list_frame.pack(fill="both", expand=True, pady=(8, 0))

        add_frame = tk.Frame(sites_tab, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        add_frame.pack(fill="x", pady=(8, 0))
        add_frame.columnconfigure(1, weight=1)

        tk.Label(add_frame, text="Name", bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 4))
        self.name_entry = make_entry(add_frame)
        self.name_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(8, 4), ipady=4)

        tk.Label(add_frame, text="URL", bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=1, column=0, sticky="w", padx=8, pady=4)
        self.url_entry = make_entry(add_frame)
        self.url_entry.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=4, ipady=4)
        self.url_entry.bind("<Return>", lambda e: self.add_site())

        make_button(add_frame, "Add", self.add_site).grid(row=2, column=1, sticky="e", padx=8, pady=(4, 8))

        self.notes_frame = tk.Frame(sites_tab, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        self.notes_frame.pack(fill="both", expand=True, pady=(8, 0))

        self.notes_header = tk.Label(self.notes_frame, bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w", cursor="hand2")
        self.notes_header.pack(fill="x", padx=8, pady=8)
        self.notes_header.bind("<Button-1>", self.toggle_notes)
        self.notes_header.bind("<Enter>", lambda e: self.notes_header.config(fg=ACCENT))
        self.notes_header.bind("<Leave>", lambda e: self.notes_header.config(fg=FG_MUTED))

        self.text_holder = tk.Frame(self.notes_frame, bg=BG_PANEL)
        text_holder = self.text_holder

        scrollbar = ttk.Scrollbar(text_holder, orient="vertical", style="Dark.Vertical.TScrollbar")
        scrollbar.pack(side="right", fill="y")

        self.notes_text = tk.Text(
            text_holder,
            height=8,
            wrap="word",
            undo=True,
            bg=BG_BUTTON,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            selectbackground=ACCENT,
            selectforeground=FG_TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BG_BAR,
            highlightcolor=ACCENT,
            font=FONT,
            padx=6,
            pady=6,
            yscrollcommand=scrollbar.set,
        )
        self.notes_text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.notes_text.yview)
        self.notes_text.insert("1.0", load_notes())
        self.notes_text.edit_reset()
        self.notes_text.bind("<KeyRelease>", self.schedule_notes_save)
        self.notes_text.bind("<<Paste>>", self.schedule_notes_save, add="+")
        self.notes_text.bind("<<Cut>>", self.schedule_notes_save, add="+")

        ladder_frame = tk.Frame(milestones_tab, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        ladder_frame.pack(fill="both", expand=True, pady=(8, 0))

        tk.Label(ladder_frame, text="Account Milestones", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(ladder_frame, text="Click a step to mark it as reached.", bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w").pack(fill="x", padx=12, pady=(2, 0))

        self.ladder = tk.Canvas(ladder_frame, bg=BG_PANEL, highlightthickness=0, bd=0)
        self.ladder.pack(fill="both", expand=True, padx=12, pady=12)
        self.ladder.bind("<Configure>", self.draw_ladder)

        self.progress_label = tk.Label(ladder_frame, bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w")
        self.progress_label.pack(fill="x", padx=12, pady=(0, 12))

        bottom = tk.Frame(root, bg=BG_BAR)
        bottom.pack(fill="x", padx=8, pady=8)
        make_button(bottom, "Quit", self.quit, fg=DANGER).pack(side="right")

        self.apply_notes_state()
        self.render_list()

    def apply_notes_state(self):
        if self.notes_collapsed:
            self.text_holder.pack_forget()
            self.notes_header.config(text="Notes \u25b8")
            self.notes_header.pack_configure(pady=8)
            self.notes_frame.pack_configure(fill="x", expand=False)
        else:
            self.notes_header.config(text="Notes \u25be")
            self.notes_header.pack_configure(pady=(8, 4))
            self.text_holder.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self.notes_frame.pack_configure(fill="both", expand=True)

    def toggle_notes(self, event=None):
        self.notes_collapsed = not self.notes_collapsed
        self.apply_notes_state()
        self.settings["notes_collapsed"] = self.notes_collapsed
        save_settings(self.settings)

    def draw_ladder(self, event=None):
        canvas = self.ladder
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        count = len(MILESTONES)
        gap = 8
        label_space = 36
        if width < 80 or height < label_space + 60:
            return
        bar_width = (width - gap * (count - 1)) / count
        step_height = (height - label_space) / count
        amount_size = max(10, min(18, int(bar_width / 5)))
        for index, (amount, step) in enumerate(MILESTONES):
            reached = self.milestones[index]
            tag = f"step{index}"
            x0 = index * (bar_width + gap)
            x1 = x0 + bar_width
            y0 = height - step_height * (index + 1)
            canvas.create_rectangle(x0, y0, x1, height, fill=ACCENT if reached else BG_BUTTON, outline=BG_BAR, tags=tag)
            canvas.create_line(x0, y0, x1, y0, fill=ACCENT if reached else FG_TEXT, width=2, tags=tag)
            canvas.create_text(x0 + 6, y0 - 6, text=amount, anchor="sw", fill=ACCENT if reached else FG_TEXT, font=("Segoe UI", amount_size, "bold"), tags=tag)
            canvas.create_text(x0 + 8, y0 + 10, text=step, anchor="nw", fill=FG_TEXT if reached else FG_MUTED, font=("Segoe UI", 9, "bold"), tags=tag)
            canvas.tag_bind(tag, "<Button-1>", lambda e, i=index: self.toggle_milestone(i))
            canvas.tag_bind(tag, "<Enter>", lambda e: canvas.config(cursor="hand2"))
            canvas.tag_bind(tag, "<Leave>", lambda e: canvas.config(cursor=""))
        self.progress_label.config(text=f"{sum(self.milestones)} / {count} reached")

    def toggle_milestone(self, index):
        self.milestones[index] = not self.milestones[index]
        self.settings["milestones"] = self.milestones
        save_settings(self.settings)
        self.draw_ladder()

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

    def schedule_notes_save(self, event=None):
        if self.notes_save_job is not None:
            self.root.after_cancel(self.notes_save_job)
        self.notes_save_job = self.root.after(800, self.save_notes_now)

    def save_notes_now(self):
        self.notes_save_job = None
        save_notes(self.notes_text.get("1.0", "end-1c"))

    def quit(self):
        if self.notes_save_job is not None:
            self.root.after_cancel(self.notes_save_job)
        self.save_notes_now()
        self.root.destroy()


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
