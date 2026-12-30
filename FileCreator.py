import ctypes
import os
import sys
import tkinter as tk
from tkinter import filedialog, ttk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "Files")
CONTROL_CONFIG = os.path.join(OUTPUT_DIR, "Control", "config.txt")
TARGETS_FILE = os.path.join(OUTPUT_DIR, "Shared", "targets.txt")

BAR = "#121212"
PANEL = "#1e1e1e"
CONTROL = "#333333"
TEXT = "#ffffff"
MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"
FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")

INVALID_PC_CHARS = '\\/:*?"<>|,='


def viewer_config_path(pc):
    return os.path.join(OUTPUT_DIR, f"Viewer_{pc}", "config.txt")


def read_config(path):
    config = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line:
                    key, value = line.strip().split("=", 1)
                    config[key] = value.strip()
    return config


def write_config(path, updates):
    config = read_config(path)
    config.update(updates)
    write_lines(path, [f"{key}={value}" for key, value in config.items()])


def read_targets(path):
    targets = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if "|" in line:
                    name, url = line.strip().split("|", 1)
                    targets.append((name, url))
    return targets


def write_lines(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")


class FileCreatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("File Creator")
        self.root.configure(bg=BAR)
        self.root.geometry("760x720")
        self.root.minsize(640, 660)
        self.icon = tk.PhotoImage(width=16, height=16)
        self.root.iconphoto(True, self.icon)

        self.shared_path = tk.StringVar()
        self.pc_name = tk.StringVar()
        self.stream_name = tk.StringVar()
        self.stream_url = tk.StringVar()
        self.width = tk.StringVar(value="1200")
        self.height = tk.StringVar(value="800")
        self.hide_controls = tk.BooleanVar()
        self.single_screen = tk.BooleanVar()
        self.stretch_video = tk.BooleanVar()

        self.style_table()
        self.build_ui()
        self.set_dark_title_bar()
        self.load_existing_files()

    def style_table(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Treeview", background=CONTROL, fieldbackground=CONTROL,
                        foreground=TEXT, bordercolor=BAR, lightcolor=BAR,
                        darkcolor=BAR, font=FONT, rowheight=24)
        style.map("Treeview", background=[("selected", ACCENT)],
                  foreground=[("selected", BAR)])
        style.configure("Treeview.Heading", background=BAR, foreground=MUTED,
                        bordercolor=BAR, lightcolor=BAR, darkcolor=BAR,
                        relief="flat", font=FONT)
        style.map("Treeview.Heading", background=[("active", BAR)])

    def set_dark_title_bar(self):
        self.root.update_idletasks()
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
                if result == 0:
                    break
        except Exception:
            pass

    def make_panel(self, title, expand=False):
        panel = tk.Frame(self.root, bg=PANEL, highlightthickness=1,
                         highlightbackground=BAR)
        panel.pack(fill="both" if expand else "x", expand=expand, padx=10, pady=(0, 8))
        tk.Label(panel, text=title, bg=PANEL, fg=ACCENT, font=FONT_BOLD).pack(
            anchor="w", padx=10, pady=(8, 4))
        return panel

    def make_row(self, parent):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", padx=10, pady=(0, 8))
        return row

    def make_label(self, parent, text):
        tk.Label(parent, text=text, bg=PANEL, fg=TEXT, font=FONT).pack(
            side="left", padx=(0, 6))

    def make_entry(self, parent, variable, width=20, expand=False):
        entry = tk.Entry(parent, textvariable=variable, width=width, bg=CONTROL, fg=TEXT,
                         insertbackground=TEXT, selectbackground=ACCENT,
                         selectforeground=BAR, relief="flat", font=FONT,
                         highlightthickness=1, highlightbackground=BAR,
                         highlightcolor=ACCENT)
        entry.pack(side="left", fill="x", expand=expand, padx=(0, 8), ipady=4)
        return entry

    def make_button(self, parent, text, command, color=CONTROL):
        button = tk.Button(parent, text=text, command=command, bg=color, fg=TEXT,
                           activebackground=color, activeforeground=TEXT,
                           relief="flat", bd=0, padx=14, pady=4, font=FONT_BOLD,
                           highlightthickness=1, highlightbackground=BAR,
                           highlightcolor=ACCENT)
        button.pack(side="left", padx=(0, 8))
        return button

    def make_check(self, parent, text, variable):
        tk.Checkbutton(parent, text=text, variable=variable, bg=PANEL, fg=TEXT,
                       activebackground=PANEL, activeforeground=TEXT,
                       selectcolor=CONTROL, relief="flat", bd=0, font=FONT,
                       highlightthickness=1, highlightbackground=PANEL,
                       highlightcolor=ACCENT).pack(side="left", padx=(0, 16))

    def build_ui(self):
        tk.Label(self.root, text="File Creator", bg=BAR, fg=ACCENT,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=12, pady=10)

        bottom = tk.Frame(self.root, bg=BAR)
        bottom.pack(side="bottom", fill="x", padx=10, pady=(0, 10))
        self.make_button(bottom, "Create Files", self.create_files)
        self.status = tk.Label(bottom, text="", bg=BAR, fg=TEXT, font=FONT,
                               anchor="w", justify="left", wraplength=560)
        self.status.pack(side="left", fill="x", expand=True)

        panel = self.make_panel("Shared folder")
        row = self.make_row(panel)
        self.make_entry(row, self.shared_path, expand=True)
        self.make_button(row, "Browse", self.browse_shared_path)
        tk.Label(panel, text="Must work from every PC, for example \\\\SERVER\\Screens",
                 bg=PANEL, fg=MUTED, font=FONT).pack(anchor="w", padx=10, pady=(0, 8))

        panel = self.make_panel("Viewer PCs")
        row = self.make_row(panel)
        self.make_label(row, "Name")
        self.make_entry(row, self.pc_name, expand=True)
        self.make_button(row, "Add PC", self.add_pc)
        self.make_button(row, "Delete", self.delete_pc, DANGER)
        self.pc_list = tk.Listbox(panel, height=4, bg=CONTROL, fg=TEXT, font=FONT,
                                  selectbackground=ACCENT, selectforeground=BAR,
                                  relief="flat", bd=0, highlightthickness=1,
                                  highlightbackground=BAR, highlightcolor=ACCENT,
                                  activestyle="none", exportselection=False)
        self.pc_list.pack(fill="x", padx=10, pady=(0, 10))

        panel = self.make_panel("Streams", expand=True)
        row = self.make_row(panel)
        self.make_label(row, "Name")
        self.make_entry(row, self.stream_name, width=16)
        self.make_label(row, "URL")
        self.make_entry(row, self.stream_url, expand=True)
        self.make_button(row, "Add", self.add_stream)
        self.make_button(row, "Delete", self.delete_stream, DANGER)
        self.stream_table = ttk.Treeview(panel, columns=("name", "url"),
                                         show="headings", height=5)
        self.stream_table.heading("name", text="Name", anchor="w")
        self.stream_table.heading("url", text="URL", anchor="w")
        self.stream_table.column("name", width=160, stretch=False)
        self.stream_table.column("url", width=400)
        self.stream_table.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        panel = self.make_panel("Display")
        row = self.make_row(panel)
        self.make_label(row, "Width")
        self.make_entry(row, self.width, width=7)
        self.make_label(row, "Height")
        self.make_entry(row, self.height, width=7)
        self.make_check(row, "Hide controls", self.hide_controls)
        self.make_check(row, "Single screen", self.single_screen)
        self.make_check(row, "Stretch video", self.stretch_video)

    def show_message(self, text):
        self.status.config(text=text, fg=TEXT)

    def show_error(self, text):
        self.status.config(text=text, fg=ACCENT)

    def get_pcs(self):
        return list(self.pc_list.get(0, "end"))

    def get_streams(self):
        return [(self.stream_table.set(item, "name"), self.stream_table.set(item, "url"))
                for item in self.stream_table.get_children()]

    def load_existing_files(self):
        try:
            control = read_config(CONTROL_CONFIG)
            self.shared_path.set(control.get("shared_path", ""))
            pcs = [m.strip() for m in control.get("machines", "").split(",") if m.strip()]
            for pc in pcs:
                self.pc_list.insert("end", pc)
            for name, url in read_targets(TARGETS_FILE):
                self.stream_table.insert("", "end", values=(name, url))
            if pcs:
                viewer = read_config(viewer_config_path(pcs[0]))
                self.width.set(viewer.get("width", "1200"))
                self.height.set(viewer.get("height", "800"))
                self.hide_controls.set(viewer.get("hide_controls") == "True")
                self.single_screen.set(viewer.get("single_screen") == "True")
                self.stretch_video.set(viewer.get("stretch_video") == "True")
        except (OSError, UnicodeDecodeError) as error:
            self.show_error(f"Could not read existing files: {error}")

    def browse_shared_path(self):
        path = filedialog.askdirectory(parent=self.root)
        if path:
            self.shared_path.set(os.path.normpath(path))

    def add_pc(self):
        name = self.pc_name.get().strip()
        if not name:
            self.show_error("Enter a PC name.")
        elif any(char in INVALID_PC_CHARS for char in name):
            self.show_error(f"PC name cannot contain any of these: {INVALID_PC_CHARS}")
        elif name.lower() in [pc.lower() for pc in self.get_pcs()]:
            self.show_error(f"{name} is already in the list.")
        else:
            self.pc_list.insert("end", name)
            self.pc_name.set("")
            self.show_message(f"{name} added. Click Create Files to save.")

    def delete_pc(self):
        selected = self.pc_list.curselection()
        if not selected:
            self.show_error("Select a PC to delete.")
            return
        name = self.pc_list.get(selected[0])
        self.pc_list.delete(selected[0])
        self.show_message(f"{name} removed. Click Create Files to save.")

    def add_stream(self):
        name = self.stream_name.get().strip()
        url = self.stream_url.get().strip()
        if not name or not url:
            self.show_error("Enter a stream name and a URL.")
        elif "|" in name:
            self.show_error("Stream name cannot contain |")
        elif name.lower() in [stream[0].lower() for stream in self.get_streams()]:
            self.show_error(f"{name} is already in the list.")
        else:
            self.stream_table.insert("", "end", values=(name, url))
            self.stream_name.set("")
            self.stream_url.set("")
            self.show_message(f"{name} added. Click Create Files to save.")

    def delete_stream(self):
        selected = self.stream_table.selection()
        if not selected:
            self.show_error("Select a stream to delete.")
            return
        self.stream_table.delete(*selected)
        self.show_message("Stream removed. Click Create Files to save.")

    def find_problem(self):
        if not self.shared_path.get().strip():
            return "Enter the shared folder."
        if self.pc_name.get().strip():
            return "Click Add PC to add the name you typed, or clear it."
        if self.stream_name.get().strip() or self.stream_url.get().strip():
            return "Click Add to add the stream you typed, or clear it."
        if not self.get_pcs():
            return "Add at least one viewer PC."
        if not self.get_streams():
            return "Add at least one stream."
        try:
            width = int(self.width.get())
            height = int(self.height.get())
        except ValueError:
            return "Width and height must be whole numbers."
        if width < 400 or height < 300:
            return "Minimum size is 400 x 300."
        return ""

    def create_files(self):
        problem = self.find_problem()
        if problem:
            self.show_error(problem)
            return
        shared_path = self.shared_path.get().strip()
        pcs = self.get_pcs()
        try:
            write_config(CONTROL_CONFIG, {
                "shared_path": shared_path,
                "machines": ",".join(pcs)
            })
            write_lines(TARGETS_FILE, [f"{name}|{url}" for name, url in self.get_streams()])
            for pc in pcs:
                write_config(viewer_config_path(pc), {
                    "pc_id": pc,
                    "shared_path": shared_path,
                    "width": int(self.width.get()),
                    "height": int(self.height.get()),
                    "hide_controls": self.hide_controls.get(),
                    "single_screen": self.single_screen.get(),
                    "stretch_video": self.stretch_video.get()
                })
        except (OSError, UnicodeDecodeError) as error:
            self.show_error(f"Could not create files: {error}")
            return
        self.show_message(f"Files created in {OUTPUT_DIR}")


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    app = FileCreatorApp(root)
    root.mainloop()
