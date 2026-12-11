import json
import os
import queue
import sys
import threading
import time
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
RULES_FILE = os.path.join(BASE_DIR, "rules.txt")
WATCHLIST_FILE = os.path.join(BASE_DIR, "watchlist.json")
WATCHLIST_MAX = 3
REFRESH_MS = 60000

LOSS_ROWS = [10, 25, 50, 60, 75]

DEFAULT_RULES = """1. Set a stop loss before entering any trade.
2. Risk no more than 1-2% of the account on a single trade.
3. Move the stop to break-even once the trade is in solid profit.
4. Use a trailing stop to lock in gains as the price rises.
5. Never let a winning trade turn into a losing trade.
6. Take partial profits at predefined targets.
7. Never add to a losing position."""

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


def load_rules():
    try:
        with open(RULES_FILE, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return DEFAULT_RULES


def save_rules(text):
    try:
        with open(RULES_FILE, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as e:
        messagebox.showerror("Error", f"Could not save rules:\n{e}")


def parse_number(entry):
    try:
        return float(entry.get().replace(",", "").strip())
    except ValueError:
        return None


def format_number(value):
    return f"{value:,.2f}"


def format_percent(value):
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return text


def format_amount(value):
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def set_entry(entry, text):
    entry.delete(0, "end")
    entry.insert(0, text)


def make_panel(parent, expand=False):
    panel = tk.Frame(parent, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
    panel.pack(fill="both" if expand else "x", expand=expand, pady=(8, 0))
    return panel


def make_scrolled_text(parent, height):
    holder = tk.Frame(parent, bg=BG_PANEL)
    scrollbar = ttk.Scrollbar(holder, orient="vertical", style="Dark.Vertical.TScrollbar")
    scrollbar.pack(side="right", fill="y")
    text = tk.Text(
        holder,
        height=height,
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
    text.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=text.yview)
    return holder, text


def load_watchlist():
    try:
        with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            items = [s for s in data if isinstance(s, dict) and {"symbol", "target", "exit"} <= s.keys()]
            return items[:WATCHLIST_MAX]
    except (OSError, json.JSONDecodeError):
        pass
    return []


def save_watchlist(items):
    try:
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2)
    except OSError as e:
        messagebox.showerror("Error", f"Could not save watchlist:\n{e}")


def fetch_prices(symbols):
    try:
        import yfinance as yf
    except Exception as e:
        return {}, f"Could not load yfinance ({e}). Run: \"{sys.executable}\" -m pip install yfinance"
    prices = {}
    failed = []
    for symbol in symbols:
        try:
            price = yf.Ticker(symbol).fast_info["last_price"]
            if price is None:
                raise ValueError("no price")
            prices[symbol] = float(price)
        except Exception:
            failed.append(symbol)
    error = f"Could not get price for: {', '.join(failed)}" if failed else None
    return prices, error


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
    style.configure("Dark.TNotebook", background=BG_BAR, borderwidth=0, bordercolor=BG_BAR, lightcolor=BG_BAR, darkcolor=BG_BAR, tabmargins=(0, 0, 0, 0))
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

        root.title("How to Grow a Small Account")
        root.configure(bg=BG_BAR)
        root.geometry("440x760")
        root.minsize(340, 520)
        root.protocol("WM_DELETE_WINDOW", self.quit)

        header = tk.Label(root, text="How to Grow a Small Account", bg=BG_BAR, fg=ACCENT, font=FONT_TITLE, anchor="w", padx=12, pady=8)
        header.pack(fill="x")

        setup_styles()
        notebook = ttk.Notebook(root, style="Dark.TNotebook")
        self.notebook = notebook
        notebook.pack(fill="both", expand=True, padx=8)

        sites_tab = tk.Frame(notebook, bg=BG_BAR)
        milestones_tab = tk.Frame(notebook, bg=BG_BAR)
        notebook.add(sites_tab, text="Sites")
        notebook.add(milestones_tab, text="Milestones")
        losses_tab = tk.Frame(notebook, bg=BG_BAR)
        protect_tab = tk.Frame(notebook, bg=BG_BAR)
        notebook.add(losses_tab, text="Losses")
        notebook.add(protect_tab, text="Protect Profits")
        position_tab = tk.Frame(notebook, bg=BG_BAR)
        self.position_tab = position_tab
        notebook.add(position_tab, text="Position Size")
        watchlist_tab = tk.Frame(notebook, bg=BG_BAR)
        notebook.add(watchlist_tab, text="Watchlist")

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

        self.build_losses_tab(losses_tab)
        self.build_protect_tab(protect_tab)
        self.build_position_tab(position_tab)
        self.build_watchlist_tab(watchlist_tab)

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

    def build_losses_tab(self, tab):
        panel = make_panel(tab)
        tk.Label(panel, text="The Math of Losing", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").pack(fill="x", padx=12, pady=(12, 0))
        tk.Label(panel, text="The deeper the hole, the harder the climb.", bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w").pack(fill="x", padx=12, pady=(2, 0))
        self.losses_canvas = tk.Canvas(panel, bg=BG_PANEL, height=28 + len(LOSS_ROWS) * 36 + 4, highlightthickness=0, bd=0)
        self.losses_canvas.pack(fill="x", padx=12, pady=12)
        self.losses_canvas.bind("<Configure>", self.draw_losses)
        tk.Label(panel, text="Gain needed = loss \u00f7 (1 \u2212 loss)", bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w").pack(fill="x", padx=12, pady=(0, 12))

        calc = make_panel(tab)
        calc.columnconfigure(1, weight=1)
        tk.Label(calc, text="Loss Calculator", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 8))
        tk.Label(calc, text="Loss %", bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=1, column=0, sticky="w", padx=12, pady=4)
        self.loss_entry = make_entry(calc)
        self.loss_entry.grid(row=1, column=1, sticky="ew", padx=(0, 12), pady=4, ipady=4)
        self.loss_entry.bind("<KeyRelease>", self.calculate_loss)
        self.loss_result = tk.Label(calc, bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w")
        self.loss_result.grid(row=2, column=0, columnspan=2, sticky="w", padx=12, pady=(4, 12))
        self.calculate_loss()

    def draw_losses(self, event=None):
        canvas = self.losses_canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        if width < 220:
            return
        top = 28
        row_height = 36
        left_column = 72
        label_space = 76
        max_loss = max(LOSS_ROWS)
        max_gain = max_loss / (100 - max_loss) * 100
        scale = (width - left_column - label_space - 8) / (max_loss + max_gain)
        axis = left_column + max_loss * scale + 4
        canvas.create_text(0, 10, text="LOSS", anchor="w", fill=FG_MUTED, font=("Segoe UI", 9, "bold"))
        canvas.create_text(axis + 2, 10, text="GAIN TO BREAK EVEN", anchor="w", fill=FG_MUTED, font=("Segoe UI", 9, "bold"))
        for index, loss in enumerate(LOSS_ROWS):
            gain = loss / (100 - loss) * 100
            y = top + index * row_height + row_height / 2
            canvas.create_text(0, y, text=f"\u2212{loss}%", anchor="w", fill=FG_TEXT, font=("Segoe UI", 15, "bold"))
            canvas.create_rectangle(axis - 2 - loss * scale, y - 9, axis - 2, y + 9, fill=FG_MUTED, outline="")
            canvas.create_rectangle(axis + 2, y - 9, axis + 2 + gain * scale, y + 9, fill=ACCENT, outline="")
            canvas.create_text(axis + gain * scale + 10, y, text=f"+{format_percent(gain)}%", anchor="w", fill=ACCENT, font=("Segoe UI", 13, "bold"))

    def calculate_loss(self, event=None):
        loss = parse_number(self.loss_entry)
        if loss is None or loss <= 0 or loss >= 100:
            self.loss_result.config(text="Enter a loss between 0 and 100.", fg=FG_MUTED)
            return
        gain = loss / (100 - loss) * 100
        self.loss_result.config(text=f"Gain needed to break even: +{format_percent(gain)}%", fg=ACCENT)

    def build_protect_tab(self, tab):
        self.rules_save_job = None
        rules_panel = make_panel(tab, expand=True)
        tk.Label(rules_panel, text="Rules", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").pack(fill="x", padx=12, pady=(12, 8))
        holder, self.rules_text = make_scrolled_text(rules_panel, 8)
        holder.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.rules_text.insert("1.0", load_rules())
        self.rules_text.edit_reset()
        self.rules_text.bind("<KeyRelease>", self.schedule_rules_save)
        self.rules_text.bind("<<Paste>>", self.schedule_rules_save, add="+")
        self.rules_text.bind("<<Cut>>", self.schedule_rules_save, add="+")

        calc = make_panel(tab)
        calc.columnconfigure(1, weight=1)
        tk.Label(calc, text="Stop / Trailing Stop Calculator", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 8))
        self.stop_inputs = {}
        fields = [
            ("entry", "Entry price"),
            ("shares", "Shares"),
            ("stop", "Stop loss %"),
            ("high", "Highest price"),
            ("trail", "Trailing stop %"),
        ]
        for row, (key, label) in enumerate(fields, start=1):
            tk.Label(calc, text=label, bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=row, column=0, sticky="w", padx=12, pady=3)
            entry = make_entry(calc)
            entry.grid(row=row, column=1, sticky="ew", padx=(0, 12), pady=3, ipady=3)
            entry.bind("<KeyRelease>", self.calculate_stops)
            self.stop_inputs[key] = entry
        self.stop_results = {}
        results = [
            ("stop_price", "Stop price"),
            ("risk", "Risk"),
            ("trail_price", "Trailing stop price"),
            ("locked", "Locked-in P/L"),
        ]
        start = len(fields) + 1
        for offset, (key, label) in enumerate(results):
            row = start + offset
            pady = (8 if offset == 0 else 2, 12 if offset == len(results) - 1 else 2)
            tk.Label(calc, text=label, bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=row, column=0, sticky="w", padx=12, pady=pady)
            value = tk.Label(calc, text="-", bg=BG_PANEL, fg=FG_TEXT, font=("Segoe UI", 10, "bold"), anchor="w")
            value.grid(row=row, column=1, sticky="w", padx=(0, 12), pady=pady)
            self.stop_results[key] = value

    def calculate_stops(self, event=None):
        entry = parse_number(self.stop_inputs["entry"])
        shares = parse_number(self.stop_inputs["shares"])
        stop = parse_number(self.stop_inputs["stop"])
        high = parse_number(self.stop_inputs["high"])
        trail = parse_number(self.stop_inputs["trail"])
        for label in self.stop_results.values():
            label.config(text="-", fg=FG_TEXT)
        if entry is not None and entry > 0 and stop is not None and 0 <= stop < 100:
            stop_price = entry * (1 - stop / 100)
            self.stop_results["stop_price"].config(text=format_number(stop_price))
            if shares is not None and shares > 0:
                self.stop_results["risk"].config(text=format_number((entry - stop_price) * shares))
        if high is not None and high > 0 and trail is not None and 0 <= trail < 100:
            trail_price = high * (1 - trail / 100)
            self.stop_results["trail_price"].config(text=format_number(trail_price), fg=ACCENT)
            if entry is not None and entry > 0:
                percent = (trail_price - entry) / entry * 100
                text = f"{percent:+.2f}%"
                if shares is not None and shares > 0:
                    text += f"  ({(trail_price - entry) * shares:+,.2f})"
                self.stop_results["locked"].config(text=text, fg=ACCENT if percent >= 0 else FG_MUTED)

    def build_position_tab(self, tab):
        self.position_symbol = None
        self.position_price = None
        inputs_panel = make_panel(tab)
        inputs_panel.columnconfigure(1, weight=1)
        tk.Label(inputs_panel, text="Risk Small. Trade Real Size.", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").grid(row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 0))
        tk.Label(inputs_panel, text="The risk % is your max loss if the stop is hit, not your position size.", bg=BG_PANEL, fg=FG_MUTED, font=FONT, anchor="w", justify="left", wraplength=380).grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 8))
        self.position_inputs = {}
        fields = [
            ("account", "Account", "10000"),
            ("risk", "Risk per trade %", "2"),
            ("stop", "Stop below entry %", "8"),
        ]
        for row, (key, label, default) in enumerate(fields, start=2):
            last = row == len(fields) + 1
            tk.Label(inputs_panel, text=label, bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=row, column=0, sticky="w", padx=12, pady=(3, 12 if last else 3))
            entry = make_entry(inputs_panel)
            entry.insert(0, default)
            entry.grid(row=row, column=1, sticky="ew", padx=(0, 12), pady=(3, 12 if last else 3), ipady=3)
            entry.bind("<KeyRelease>", self.calculate_position)
            self.position_inputs[key] = entry

        tiles_panel = make_panel(tab, expand=True)
        tiles_grid = tk.Frame(tiles_panel, bg=BG_PANEL)
        tiles_grid.pack(fill="x", padx=12, pady=12)
        tiles_grid.columnconfigure((0, 1, 2), weight=1, uniform="tile")
        tiles = [
            ("account", "ACCOUNT", FG_TEXT),
            ("risk", "RISK PER TRADE", ACCENT),
            ("max_loss", "MAX LOSS", ACCENT),
            ("stop", "STOP BELOW ENTRY", ACCENT),
            ("position", "POSITION", FG_TEXT),
            ("share", "OF THE ACCOUNT", FG_TEXT),
            ("stock", "STOCK", FG_TEXT),
            ("shares", "SHARES", ACCENT),
        ]
        self.position_tiles = {}
        for index, (key, caption, color) in enumerate(tiles):
            tile = tk.Frame(tiles_grid, bg=BG_PANEL)
            tile.grid(row=index // 3, column=index % 3, sticky="nsew", padx=(0, 8), pady=(0, 12))
            value = tk.Label(tile, text="-", bg=BG_PANEL, fg=color, font=("Segoe UI", 17, "bold"), anchor="w")
            value.pack(fill="x")
            tk.Label(tile, text=caption, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill="x")
            self.position_tiles[key] = value
        tk.Label(tiles_panel, text="Stop at 2\u00d7 the 14-day ATR. Too wide? Buy fewer shares. Don't tighten the stop.", bg=BG_PANEL, fg=FG_TEXT, font=FONT, anchor="w", justify="left", wraplength=380).pack(fill="x", padx=12, pady=(0, 12))
        self.calculate_position()

    def calculate_position(self, event=None):
        account = parse_number(self.position_inputs["account"])
        risk = parse_number(self.position_inputs["risk"])
        stop = parse_number(self.position_inputs["stop"])
        for label in self.position_tiles.values():
            label.config(text="-")
        if self.position_symbol and self.position_price:
            self.position_tiles["stock"].config(text=f"{self.position_symbol} {format_number(self.position_price)}")
        if account is not None and account > 0:
            self.position_tiles["account"].config(text=format_amount(account))
        if risk is not None and 0 < risk <= 100:
            self.position_tiles["risk"].config(text=f"{format_percent(risk)}%")
        if stop is not None and 0 < stop <= 100:
            self.position_tiles["stop"].config(text=f"{format_percent(stop)}%")
        if account is None or account <= 0 or risk is None or not 0 < risk <= 100:
            return
        max_loss = account * risk / 100
        self.position_tiles["max_loss"].config(text=format_amount(max_loss))
        if stop is None or not 0 < stop <= 100:
            return
        position = max_loss / (stop / 100)
        self.position_tiles["position"].config(text=format_amount(position))
        self.position_tiles["share"].config(text=f"{format_percent(position / account * 100)}%")
        if self.position_price:
            self.position_tiles["shares"].config(text=f"{int(position // self.position_price):,}")

    def build_watchlist_tab(self, tab):
        self.watchlist = load_watchlist()
        self.prices = {}
        self.price_queue = queue.Queue()
        self.fetching = False

        self.cards_frame = make_panel(tab, expand=True)

        add_panel = make_panel(tab)
        add_panel.columnconfigure(1, weight=1)
        self.watch_inputs = {}
        fields = [("symbol", "Symbol"), ("target", "Target price"), ("exit", "Exit price")]
        for row, (key, label) in enumerate(fields):
            tk.Label(add_panel, text=label, bg=BG_PANEL, fg=FG_MUTED, font=FONT).grid(row=row, column=0, sticky="w", padx=12, pady=(8 if row == 0 else 3, 3))
            entry = make_entry(add_panel)
            entry.grid(row=row, column=1, sticky="ew", padx=(0, 12), pady=(8 if row == 0 else 3, 3), ipady=3)
            entry.bind("<Return>", lambda e: self.add_stock())
            self.watch_inputs[key] = entry
        self.add_stock_button = make_button(add_panel, "Add", self.add_stock)
        self.add_stock_button.grid(row=len(fields), column=1, sticky="e", padx=12, pady=(4, 8))

        status_bar = tk.Frame(tab, bg=BG_BAR)
        status_bar.pack(fill="x", pady=(8, 0))
        make_button(status_bar, "Refresh", self.refresh_prices).pack(side="right")
        self.watch_status = tk.Label(status_bar, text="", bg=BG_BAR, fg=FG_MUTED, font=FONT, anchor="w", justify="left", wraplength=300)
        self.watch_status.pack(side="left", fill="x", expand=True)

        self.render_watchlist()
        self.refresh_prices()
        self.root.after(REFRESH_MS, self.auto_refresh)

    def render_watchlist(self):
        for child in self.cards_frame.winfo_children():
            child.destroy()
        tk.Label(self.cards_frame, text=f"Watchlist ({len(self.watchlist)} / {WATCHLIST_MAX})", bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE, anchor="w").pack(fill="x", padx=12, pady=(12, 4))
        if not self.watchlist:
            tk.Label(self.cards_frame, text="No stocks yet. Add one below.", bg=BG_PANEL, fg=FG_MUTED, font=FONT).pack(pady=20)
        for index, item in enumerate(self.watchlist):
            self.render_card(index, item)
        state = "disabled" if len(self.watchlist) >= WATCHLIST_MAX else "normal"
        self.add_stock_button.config(state=state)

    def render_card(self, index, item):
        price = self.prices.get(item["symbol"])
        target = item["target"]
        exit_price = item["exit"]
        status_text = ""
        status_color = FG_MUTED
        border = BG_BAR
        if price is not None:
            if price >= target:
                status_text, status_color, border = "TARGET HIT", ACCENT, ACCENT
            elif price <= exit_price:
                status_text, status_color, border = "EXIT HIT", DANGER, DANGER

        card = tk.Frame(self.cards_frame, bg=BG_PANEL, highlightthickness=1, highlightbackground=border)
        card.pack(fill="x", padx=12, pady=(4, 8))

        top = tk.Frame(card, bg=BG_PANEL)
        top.pack(fill="x", padx=10, pady=(8, 2))
        tk.Label(top, text=item["symbol"], bg=BG_PANEL, fg=FG_TEXT, font=FONT_TITLE).pack(side="left")
        make_button(top, "Delete", lambda i=index: self.delete_stock(i), fg=DANGER).pack(side="right")
        make_button(top, "Use", lambda i=index: self.use_stock(i)).pack(side="right", padx=(0, 6))
        price_text = format_number(price) if price is not None else "-"
        price_color = status_color if status_text else FG_TEXT
        tk.Label(top, text=price_text, bg=BG_PANEL, fg=price_color, font=("Segoe UI", 15, "bold")).pack(side="right", padx=(0, 10))

        bottom = tk.Frame(card, bg=BG_PANEL)
        bottom.pack(fill="x", padx=10, pady=(0, 8))
        target_text = f"Target {format_number(target)}"
        exit_text = f"Exit {format_number(exit_price)}"
        if price is not None and price > 0:
            target_text += f" ({(target - price) / price * 100:+.1f}%)"
            exit_text += f" ({(exit_price - price) / price * 100:+.1f}%)"
        tk.Label(bottom, text=target_text, bg=BG_PANEL, fg=FG_MUTED, font=FONT).pack(side="left")
        tk.Label(bottom, text=exit_text, bg=BG_PANEL, fg=FG_MUTED, font=FONT).pack(side="left", padx=(12, 0))
        if status_text:
            tk.Label(bottom, text=status_text, bg=BG_PANEL, fg=status_color, font=("Segoe UI", 9, "bold")).pack(side="right")

    def add_stock(self):
        if len(self.watchlist) >= WATCHLIST_MAX:
            messagebox.showwarning("Watchlist full", f"You can track up to {WATCHLIST_MAX} stocks.")
            return
        symbol = self.watch_inputs["symbol"].get().strip().upper()
        target = parse_number(self.watch_inputs["target"])
        exit_price = parse_number(self.watch_inputs["exit"])
        if not symbol or target is None or exit_price is None or target <= 0 or exit_price <= 0:
            messagebox.showwarning("Missing data", "Please enter a symbol, a target price and an exit price.")
            return
        if any(item["symbol"] == symbol for item in self.watchlist):
            messagebox.showwarning("Duplicate", f"{symbol} is already in the watchlist.")
            return
        self.watchlist.append({"symbol": symbol, "target": target, "exit": exit_price})
        save_watchlist(self.watchlist)
        for entry in self.watch_inputs.values():
            entry.delete(0, "end")
        self.watch_inputs["symbol"].focus_set()
        self.render_watchlist()
        self.refresh_prices()

    def delete_stock(self, index):
        item = self.watchlist[index]
        if messagebox.askyesno("Delete stock", f"Delete \"{item['symbol']}\"?"):
            del self.watchlist[index]
            save_watchlist(self.watchlist)
            self.render_watchlist()

    def use_stock(self, index):
        item = self.watchlist[index]
        symbol = item["symbol"]
        price = self.prices.get(symbol)
        if price is None or price <= 0:
            messagebox.showwarning("No price", f"No live price for {symbol} yet. Press Refresh and try again.")
            return
        if item["exit"] >= price:
            messagebox.showwarning("Exit price", f"The exit price of {symbol} must be below the current price.")
            return
        stop_percent = (price - item["exit"]) / price * 100
        self.position_symbol = symbol
        self.position_price = price
        set_entry(self.position_inputs["stop"], f"{stop_percent:.2f}")
        self.calculate_position()
        set_entry(self.stop_inputs["entry"], f"{price:.2f}")
        set_entry(self.stop_inputs["high"], f"{price:.2f}")
        shares_text = self.position_tiles["shares"].cget("text").replace(",", "")
        if shares_text.isdigit():
            set_entry(self.stop_inputs["shares"], shares_text)
        self.calculate_stops()
        self.notebook.select(self.position_tab)

    def refresh_prices(self):
        if self.fetching or not self.watchlist:
            return
        self.fetching = True
        self.watch_status.config(text="Updating prices...", fg=FG_MUTED)
        symbols = [item["symbol"] for item in self.watchlist]
        threading.Thread(target=lambda: self.price_queue.put(fetch_prices(symbols)), daemon=True).start()
        self.root.after(200, self.check_prices)

    def check_prices(self):
        try:
            prices, error = self.price_queue.get_nowait()
        except queue.Empty:
            self.root.after(200, self.check_prices)
            return
        self.fetching = False
        self.prices.update(prices)
        if error:
            self.watch_status.config(text=error, fg=DANGER)
        else:
            self.watch_status.config(text=f"Last update: {time.strftime('%H:%M:%S')}", fg=FG_MUTED)
        self.render_watchlist()

    def auto_refresh(self):
        self.refresh_prices()
        self.root.after(REFRESH_MS, self.auto_refresh)

    def schedule_rules_save(self, event=None):
        if self.rules_save_job is not None:
            self.root.after_cancel(self.rules_save_job)
        self.rules_save_job = self.root.after(800, self.save_rules_now)

    def save_rules_now(self):
        self.rules_save_job = None
        save_rules(self.rules_text.get("1.0", "end-1c"))

    def quit(self):
        if self.notes_save_job is not None:
            self.root.after_cancel(self.notes_save_job)
        self.save_notes_now()
        if self.rules_save_job is not None:
            self.root.after_cancel(self.rules_save_job)
        self.save_rules_now()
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
