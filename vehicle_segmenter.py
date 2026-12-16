import os
import sys

for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w"))

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

if getattr(sys, "frozen", False):
    import types

    os.environ["TORCHDYNAMO_DISABLE"] = "1"

    class _DummyModule(types.ModuleType):
        __all__ = []

        def __getattr__(self, name):
            if name.startswith("__") and name.endswith("__"):
                raise AttributeError(name)
            sub = _DummyModule(f"{self.__name__}.{name}")
            setattr(self, name, sub)
            return sub

    sys.modules.setdefault("torch._numpy", _DummyModule("torch._numpy"))

import configparser
import queue
import socket
import threading
import time
import traceback
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk
import supervision as sv
from trackers import ByteTrackTracker

BG_BAR = "#121212"
BG_PANEL = "#1e1e1e"
BG_BUTTON = "#333333"
FG_TEXT = "#ffffff"
FG_MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

TARGET_COLOR = (255, 102, 0)
MASK_ALPHA = 0.4
MIN_BLOB_PIXELS = 30
THRESHOLD = 0.5
DEFAULT_FOV = 70.0
DEFAULT_TARGET_WIDTH = 1.8
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
LOST_GRACE_SECONDS = 1.0
TRACK_MEMORY_SECONDS = 10.0
UDP_HOST = "127.0.0.1"
UDP_PORT = 5005
REID_MAX_COLOR_DISTANCE = 0.5
REID_SIZE_RATIO = 2.0
REID_BASE_RADIUS = 0.15
REID_RADIUS_GROWTH = 0.1
CONFIG_FILE = os.path.join(APP_DIR, "vehicle_segmenter.ini")
CONFIG_DEFAULTS = {
    "fov": DEFAULT_FOV, "detect_every": 0, "target_width": DEFAULT_TARGET_WIDTH,
    "input_size": 0, "confidence": THRESHOLD,
    "crop_enabled": False, "crop_scale": 4.0, "crop_min": 640, "full_every": 0,
    "camera_source": "0", "camera_width": 0, "camera_height": 0,
    "intrinsics_enabled": False, "fx": 0.0, "fy": 0.0, "cx": 0.0, "cy": 0.0,
    "k1": 0.0, "k2": 0.0, "p1": 0.0, "p2": 0.0, "k3": 0.0, "calib_width": 0, "calib_height": 0,
}
DETECTION_KEYS = ("fov", "detect_every", "target_width", "input_size", "confidence")
CROP_KEYS = ("crop_enabled", "crop_scale", "crop_min", "full_every")
CAMERA_KEYS = ("camera_source", "camera_width", "camera_height")
INTRINSIC_PARAMS = ("fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3")
INTRINSIC_KEYS = ("intrinsics_enabled",) + INTRINSIC_PARAMS + ("calib_width", "calib_height")
MIN_CALIBRATION_CAPTURES = 10


class VehicleSegmenterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Vehicle Segmenter")
        self.root.configure(bg=BG_BAR)
        self.root.geometry("1300x720")
        self.root.minsize(640, 420)
        self._set_blank_icon()

        self.model = None
        self.loading = False
        self.load_result = None
        self.model_device = None
        self.gpu_available = None
        self.gpu_checked = False
        self.video_finished = False
        self.tags = []
        self.img_size = 512
        self.torch_device = "cpu"
        self.target_index = None
        self.target_name = ""
        self.shown_lock = None
        self.source = None
        self.is_camera = False
        self.camera_opening = False
        self.camera_result = None
        self.running = False
        self.worker = None
        self.frames = queue.Queue(maxsize=2)
        self.photo = None
        self.view = None
        self.last_tracks = []
        self.locked_id = None
        self.focal = None
        self.center_x = None
        self.config = self._load_config()
        self.fov = self.config["fov"]
        self.detect_every = self.config["detect_every"]
        self.console_mode = False
        self.restore_requested = False
        self.quit_requested = False
        self.status_text = ""
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self._build_ui()
        self.root.update_idletasks()
        self._dark_title_bar()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(30, self._poll_frames)
        threading.Thread(target=self._check_gpu, daemon=True).start()

    def _set_blank_icon(self):
        icon = tk.PhotoImage(width=16, height=16)
        icon.put(BG_BAR, to=(0, 0, 16, 16))
        self.root.iconphoto(True, icon)
        self._icon = icon

    def _dark_title_bar(self, window=None):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent((window or self.root).winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
                ) == 0:
                    break
        except Exception:
            pass

    def _button(self, parent, text, command, fg=FG_TEXT):
        return tk.Button(
            parent, text=text, command=command,
            bg=BG_BUTTON, fg=fg, activebackground=BG_BUTTON, activeforeground=ACCENT,
            disabledforeground=FG_MUTED, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BG_BAR, highlightcolor=ACCENT,
            padx=14, pady=6, font=("Segoe UI", 10), cursor="hand2",
        )

    def _build_ui(self):
        toolbar = tk.Frame(self.root, bg=BG_BAR)
        toolbar.pack(side="top", fill="x", padx=8, pady=8)

        tk.Label(
            toolbar, text="Vehicle Segmenter", bg=BG_BAR, fg=ACCENT,
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left", padx=(0, 16))

        tk.Label(toolbar, text="Device", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(0, 4))
        self.device_var = tk.StringVar(value="CPU")
        self.device_var.trace_add("write", lambda *a: self._update_buttons())
        self.device_menu = tk.OptionMenu(toolbar, self.device_var, "CPU", "GPU")
        self.device_menu.config(
            bg=BG_BUTTON, fg=FG_TEXT, activebackground=BG_BUTTON, activeforeground=ACCENT,
            disabledforeground=FG_MUTED, relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BG_BAR, font=("Segoe UI", 10), width=4, cursor="hand2",
        )
        self.device_menu["menu"].config(
            bg=BG_BUTTON, fg=FG_TEXT, activebackground=BG_BAR, activeforeground=ACCENT,
            disabledforeground=FG_MUTED, bd=0, font=("Segoe UI", 10),
        )
        self.device_menu["menu"].entryconfig("GPU", state="disabled")
        self.device_menu.pack(side="left", padx=(0, 8), ipady=2)
        self.load_btn = self._button(toolbar, "Load Model", self.load_model)
        self.load_btn.pack(side="left", padx=4)
        tk.Label(toolbar, text="Tag", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(8, 4))
        self.tag_var = tk.StringVar(value="-")
        self.tag_menu = tk.OptionMenu(toolbar, self.tag_var, "-")
        self.tag_menu.config(
            bg=BG_BUTTON, fg=FG_TEXT, activebackground=BG_BUTTON, activeforeground=ACCENT,
            disabledforeground=FG_MUTED, relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BG_BAR, font=("Segoe UI", 10), width=12, cursor="hand2",
        )
        self.tag_menu["menu"].config(
            bg=BG_BUTTON, fg=FG_TEXT, activebackground=BG_BAR, activeforeground=ACCENT,
            disabledforeground=FG_MUTED, bd=0, font=("Segoe UI", 10),
        )
        self.tag_menu.pack(side="left", padx=(0, 8), ipady=2)
        self.open_btn = self._button(toolbar, "Open Video", self.open_video)
        self.open_btn.pack(side="left", padx=4)
        self.camera_btn = self._button(toolbar, "Open Camera", self.open_camera)
        self.camera_btn.pack(side="left", padx=4)
        self.start_btn = self._button(toolbar, "Start", self.start)
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = self._button(toolbar, "Stop", self.stop)
        self.stop_btn.pack(side="left", padx=4)
        self.unlock_btn = self._button(toolbar, "Unlock", self.unlock)
        self.unlock_btn.pack(side="left", padx=4)

        self._button(toolbar, "Quit", self.quit, fg=DANGER).pack(side="right", padx=4)
        self._button(toolbar, "Config", self.open_config).pack(side="right", padx=4)
        self._button(toolbar, "Console", self.enter_console).pack(side="right", padx=4)

        self.canvas = tk.Canvas(
            self.root, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR,
        )
        self.canvas.pack(side="top", fill="both", expand=True, padx=8)
        self.canvas.bind("<Configure>", lambda e: self._draw_prompt() if self.photo is None else None)
        self.canvas.bind("<Button-1>", self._on_click)

        status = tk.Frame(self.root, bg=BG_BAR)
        status.pack(side="bottom", fill="x", padx=8, pady=6)
        self.file_label = tk.Label(status, text="No file selected", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 9))
        self.file_label.pack(side="left")
        self.count_label = tk.Label(status, text="", bg=BG_BAR, fg=FG_TEXT, font=("Segoe UI", 10))
        self.count_label.pack(side="right")

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Accent.Horizontal.TProgressbar",
            background=ACCENT, troughcolor=BG_PANEL, bordercolor=BG_BAR,
            lightcolor=ACCENT, darkcolor=ACCENT,
        )
        self.progress = ttk.Progressbar(
            status, mode="indeterminate", length=220, style="Accent.Horizontal.TProgressbar",
        )

        self._update_buttons()

    def _draw_prompt(self):
        self.canvas.delete("all")
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.create_text(
            w // 2, h // 2, text="Open a video or camera to begin",
            fill=ACCENT, font=("Segoe UI", 14),
        )

    def _update_buttons(self):
        opening = "disabled" if self.running or self.camera_opening else "normal"
        self.open_btn.config(state=opening)
        self.camera_btn.config(state=opening)
        needs_load = self.model is None or self.device_var.get() != self.model_device
        busy = self.loading or self.running
        self.load_btn.config(state="normal" if needs_load and not busy else "disabled")
        self.device_menu.config(state="disabled" if busy else "normal")
        self.tag_menu.config(state="normal" if self.tags and not busy else "disabled")
        ready = self.source is not None and not self.camera_opening and self.model is not None and not self.running
        self.start_btn.config(state="normal" if ready else "disabled")
        self.stop_btn.config(state="normal" if self.running else "disabled")
        self.shown_lock = self.locked_id
        self.unlock_btn.config(state="normal" if self.locked_id is not None else "disabled")

    def _on_click(self, event):
        if not self.running or self.view is None:
            return
        scale, ox, oy = self.view
        fx = (event.x - ox) / scale
        fy = (event.y - oy) / scale
        best = None
        for tid, box in self.last_tracks:
            x1, y1, x2, y2 = box
            if x1 <= fx <= x2 and y1 <= fy <= y2:
                area = (x2 - x1) * (y2 - y1)
                if best is None or area < best[0]:
                    best = (area, tid)
        if best is not None:
            self.locked_id = best[1]
            self._update_buttons()

    def _event(self, message):
        if self.console_mode:
            print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)

    def enter_console(self):
        if self.console_mode:
            return
        if sys.stdin is None or not hasattr(sys.stdin, "readline"):
            self.count_label.config(text="Console mode needs a console window", fg=DANGER)
            return
        self.console_mode = True
        self.root.withdraw()
        self._event("Console mode - press Enter to return to the window, or type q and Enter to quit")
        if self.status_text:
            self._event(f"Status: {self.status_text}")
        threading.Thread(target=self._console_input, daemon=True).start()

    def _console_input(self):
        try:
            line = sys.stdin.readline()
        except Exception:
            line = ""
        if line.strip().lower() == "q":
            self.quit_requested = True
        else:
            self.restore_requested = True

    def _leave_console(self):
        self._event("Window mode")
        self.console_mode = False
        self.root.deiconify()
        self.root.lift()

    @staticmethod
    def _load_config():
        config = dict(CONFIG_DEFAULTS)
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(CONFIG_FILE, encoding="utf-8")
            detection = parser["detection"] if parser.has_section("detection") else {}
            if "fov" in detection:
                config["fov"] = min(max(parser.getfloat("detection", "fov"), 1.0), 179.0)
            if "detect_every" in detection:
                config["detect_every"] = min(max(parser.getint("detection", "detect_every"), 0), 30)
            if "target_width" in detection:
                config["target_width"] = min(max(parser.getfloat("detection", "target_width"), 0.1), 50.0)
            if "input_size" in detection:
                size = parser.getint("detection", "input_size")
                config["input_size"] = min(size, 4096) if size >= 64 else 0
            if "confidence" in detection:
                config["confidence"] = min(max(parser.getfloat("detection", "confidence"), 0.05), 0.95)
            section = parser["crop"] if parser.has_section("crop") else {}
            if "crop_enabled" in section:
                config["crop_enabled"] = parser.getboolean("crop", "crop_enabled")
            if "crop_scale" in section:
                config["crop_scale"] = min(max(parser.getfloat("crop", "crop_scale"), 1.5), 20.0)
            if "crop_min" in section:
                config["crop_min"] = min(max(parser.getint("crop", "crop_min"), 64), 8192)
            if "full_every" in section:
                config["full_every"] = min(max(parser.getint("crop", "full_every"), 0), 1000)
            camera = parser["camera"] if parser.has_section("camera") else {}
            if "camera_source" in camera and camera["camera_source"].strip():
                config["camera_source"] = camera["camera_source"].strip()
            width = parser.getint("camera", "camera_width") if "camera_width" in camera else 0
            height = parser.getint("camera", "camera_height") if "camera_height" in camera else 0
            if 1 <= width <= 8192 and 1 <= height <= 8192:
                config["camera_width"], config["camera_height"] = width, height
            intrinsics = parser["intrinsics"] if parser.has_section("intrinsics") else {}
            if "intrinsics_enabled" in intrinsics:
                config["intrinsics_enabled"] = parser.getboolean("intrinsics", "intrinsics_enabled")
            for key in INTRINSIC_PARAMS:
                if key in intrinsics:
                    config[key] = parser.getfloat("intrinsics", key)
            width = parser.getint("intrinsics", "calib_width") if "calib_width" in intrinsics else 0
            height = parser.getint("intrinsics", "calib_height") if "calib_height" in intrinsics else 0
            if 1 <= width <= 8192 and 1 <= height <= 8192:
                config["calib_width"], config["calib_height"] = width, height
        except (configparser.Error, ValueError):
            return dict(CONFIG_DEFAULTS)
        return config

    def _save_config(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser["detection"] = {key: str(self.config[key]) for key in DETECTION_KEYS}
        parser["crop"] = {key: str(self.config[key]) for key in CROP_KEYS}
        parser["camera"] = {key: str(self.config[key]) for key in CAMERA_KEYS}
        parser["intrinsics"] = {key: str(self.config[key]) for key in INTRINSIC_KEYS}
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                parser.write(f)
            return None
        except OSError as exc:
            return str(exc)

    def open_config(self):
        if getattr(self, "config_window", None) is not None and self.config_window.winfo_exists():
            self.config_window.lift()
            return
        win = tk.Toplevel(self.root)
        self.config_window = win
        win.title("Config")
        win.configure(bg=BG_BAR)
        win.resizable(False, False)
        win.transient(self.root)

        panel = tk.Frame(win, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        panel.pack(fill="both", expand=True, padx=8, pady=8)
        tk.Label(panel, text="Config", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 8),
        )

        tk.Label(panel, text="Detection", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold")).grid(
            row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(4, 4),
        )
        detection_fields = [
            ("FOV (degrees)", "fov", f"{self.config['fov']:g}"),
            ("Detect every N frames (0 = Auto)", "detect_every", str(self.config["detect_every"])),
            ("Target width (m)", "target_width", f"{self.config['target_width']:g}"),
            ("Input size (px, 0 = model default)", "input_size", str(self.config["input_size"])),
            ("Confidence (0.05 - 0.95)", "confidence", f"{self.config['confidence']:g}"),
        ]
        detection_vars = {}
        for row, (label, key, value) in enumerate(detection_fields, start=2):
            tk.Label(panel, text=label, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
                row=row, column=0, sticky="w", padx=12, pady=4,
            )
            var = tk.StringVar(value=value)
            tk.Entry(
                panel, textvariable=var, width=8, justify="center",
                bg=BG_BUTTON, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", bd=0,
                highlightthickness=1, highlightbackground=BG_BAR, highlightcolor=ACCENT,
                font=("Segoe UI", 10),
            ).grid(row=row, column=1, sticky="e", padx=12, pady=4, ipady=4)
            detection_vars[key] = var

        crop_var = tk.BooleanVar(value=self.config["crop_enabled"])
        tk.Checkbutton(
            panel, text="Crop around target", variable=crop_var,
            bg=BG_PANEL, fg=FG_TEXT, activebackground=BG_PANEL, activeforeground=ACCENT,
            selectcolor=BG_BUTTON, highlightthickness=0, bd=0, font=("Segoe UI", 10), cursor="hand2",
        ).grid(row=7, column=0, columnspan=2, sticky="w", padx=12, pady=4)

        fields = [
            ("Crop scale (x target size)", "crop_scale", f"{self.config['crop_scale']:g}"),
            ("Min crop size (px)", "crop_min", str(self.config["crop_min"])),
            ("Full frame every N detections (0 = off)", "full_every", str(self.config["full_every"])),
        ]
        variables = {}
        for row, (label, key, value) in enumerate(fields, start=8):
            tk.Label(panel, text=label, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
                row=row, column=0, sticky="w", padx=12, pady=4,
            )
            var = tk.StringVar(value=value)
            tk.Entry(
                panel, textvariable=var, width=8, justify="center",
                bg=BG_BUTTON, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", bd=0,
                highlightthickness=1, highlightbackground=BG_BAR, highlightcolor=ACCENT,
                font=("Segoe UI", 10),
            ).grid(row=row, column=1, sticky="e", padx=12, pady=4, ipady=4)
            variables[key] = var

        entry_style = dict(
            bg=BG_BUTTON, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BG_BAR, highlightcolor=ACCENT,
            font=("Segoe UI", 10),
        )
        tk.Label(panel, text="Camera", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold")).grid(
            row=11, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 4),
        )
        tk.Label(panel, text="Camera (USB index or RTSP URL)", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
            row=12, column=0, sticky="w", padx=12, pady=4,
        )
        source_var = tk.StringVar(value=self.config["camera_source"])
        tk.Entry(panel, textvariable=source_var, width=34, **entry_style).grid(
            row=12, column=1, sticky="e", padx=12, pady=4, ipady=4,
        )
        tk.Label(panel, text="Resolution (empty = camera default)", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
            row=13, column=0, sticky="w", padx=12, pady=4,
        )
        resolution = tk.Frame(panel, bg=BG_PANEL)
        resolution.grid(row=13, column=1, sticky="e", padx=12, pady=4)
        width_var = tk.StringVar(value=str(self.config["camera_width"]) if self.config["camera_width"] else "")
        height_var = tk.StringVar(value=str(self.config["camera_height"]) if self.config["camera_height"] else "")
        tk.Entry(resolution, textvariable=width_var, width=7, justify="center", **entry_style).pack(side="left", ipady=4)
        tk.Label(resolution, text="x", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=4)
        tk.Entry(resolution, textvariable=height_var, width=7, justify="center", **entry_style).pack(side="left", ipady=4)

        tk.Label(panel, text="Intrinsics", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 10, "bold")).grid(
            row=14, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 4),
        )
        intrinsics_var = tk.BooleanVar(value=self.config["intrinsics_enabled"])
        tk.Checkbutton(
            panel, text="Use intrinsics (camera only)", variable=intrinsics_var,
            bg=BG_PANEL, fg=FG_TEXT, activebackground=BG_PANEL, activeforeground=ACCENT,
            selectcolor=BG_BUTTON, highlightthickness=0, bd=0, font=("Segoe UI", 10), cursor="hand2",
        ).grid(row=15, column=0, columnspan=2, sticky="w", padx=12, pady=4)
        params = tk.Frame(panel, bg=BG_PANEL)
        params.grid(row=16, column=0, columnspan=2, sticky="we", padx=12, pady=4)
        param_vars = {}
        for i, key in enumerate(INTRINSIC_PARAMS):
            value = self.config[key]
            param_vars[key] = tk.StringVar(value=f"{value:.8g}" if value else "")
            tk.Label(params, text=key, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
                row=i // 3, column=(i % 3) * 2, sticky="e", padx=(0 if i % 3 == 0 else 12, 4), pady=3,
            )
            tk.Entry(params, textvariable=param_vars[key], width=12, justify="center", **entry_style).grid(
                row=i // 3, column=(i % 3) * 2 + 1, sticky="w", pady=3, ipady=4,
            )
        tk.Label(panel, text="Calibration resolution (empty = camera resolution)", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).grid(
            row=17, column=0, sticky="w", padx=12, pady=4,
        )
        calib_res = tk.Frame(panel, bg=BG_PANEL)
        calib_res.grid(row=17, column=1, sticky="e", padx=12, pady=4)
        calib_w_var = tk.StringVar(value=str(self.config["calib_width"]) if self.config["calib_width"] else "")
        calib_h_var = tk.StringVar(value=str(self.config["calib_height"]) if self.config["calib_height"] else "")
        tk.Entry(calib_res, textvariable=calib_w_var, width=7, justify="center", **entry_style).pack(side="left", ipady=4)
        tk.Label(calib_res, text="x", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=4)
        tk.Entry(calib_res, textvariable=calib_h_var, width=7, justify="center", **entry_style).pack(side="left", ipady=4)

        message = tk.Label(panel, text="", bg=BG_PANEL, fg=DANGER, font=("Segoe UI", 9))
        message.grid(row=19, column=0, columnspan=2, sticky="w", padx=12)

        def parse_resolution(width_text, height_text, name):
            width_text, height_text = width_text.strip(), height_text.strip()
            if not width_text and not height_text:
                return 0, 0
            if width_text.isdigit() and height_text.isdigit() and 1 <= int(width_text) <= 8192 and 1 <= int(height_text) <= 8192:
                return int(width_text), int(height_text)
            message.config(text=f"{name} must be two numbers between 1 and 8192, or empty")
            return None

        def apply_calibration(values):
            for key in INTRINSIC_PARAMS:
                param_vars[key].set(f"{values[key]:.8g}")
            calib_w_var.set(str(values["calib_width"]))
            calib_h_var.set(str(values["calib_height"]))
            intrinsics_var.set(True)
            message.config(text="")

        def calibrate():
            if self.running or self.camera_opening:
                message.config(text="Stop the video or camera before calibrating")
                return
            source = source_var.get().strip()
            if not source:
                message.config(text="Please enter a camera index or RTSP URL")
                return
            resolution_value = parse_resolution(width_var.get(), height_var.get(), "Resolution")
            if resolution_value is None:
                return
            message.config(text="")
            win.grab_release()
            self.open_calibration(win, source, resolution_value[0], resolution_value[1], apply_calibration)

        calibrate_row = tk.Frame(panel, bg=BG_PANEL)
        calibrate_row.grid(row=18, column=0, columnspan=2, sticky="e", padx=12, pady=4)
        self._button(calibrate_row, "Calibrate", calibrate).pack(side="left", padx=4)

        def save():
            try:
                fov = float(detection_vars["fov"].get())
                detect_every = int(detection_vars["detect_every"].get())
                target_width = float(detection_vars["target_width"].get())
                input_size = int(detection_vars["input_size"].get())
                confidence = float(detection_vars["confidence"].get())
            except ValueError:
                message.config(text="Please enter valid numbers")
                return
            if not (1 <= fov <= 179):
                message.config(text="FOV must be between 1 and 179")
                return
            if not (0 <= detect_every <= 30):
                message.config(text="Detect every must be between 0 and 30")
                return
            if not (0.1 <= target_width <= 50):
                message.config(text="Target width must be between 0.1 and 50")
                return
            if input_size != 0 and not (64 <= input_size <= 4096):
                message.config(text="Input size must be 0 or between 64 and 4096")
                return
            if not (0.05 <= confidence <= 0.95):
                message.config(text="Confidence must be between 0.05 and 0.95")
                return
            try:
                scale = float(variables["crop_scale"].get())
                minimum = int(variables["crop_min"].get())
                every = int(variables["full_every"].get())
            except ValueError:
                message.config(text="Please enter valid numbers")
                return
            if not (1.5 <= scale <= 20):
                message.config(text="Crop scale must be between 1.5 and 20")
                return
            if not (64 <= minimum <= 8192):
                message.config(text="Min crop size must be between 64 and 8192")
                return
            if not (0 <= every <= 1000):
                message.config(text="Full frame every must be between 0 and 1000")
                return
            source = source_var.get().strip()
            if not source:
                message.config(text="Please enter a camera index or RTSP URL")
                return
            resolution_value = parse_resolution(width_var.get(), height_var.get(), "Resolution")
            if resolution_value is None:
                return
            cam_w, cam_h = resolution_value
            intrinsics = {}
            try:
                for key in INTRINSIC_PARAMS:
                    text = param_vars[key].get().strip()
                    intrinsics[key] = float(text) if text else 0.0
            except ValueError:
                message.config(text="Intrinsics must be numbers")
                return
            if not all(np.isfinite(v) for v in intrinsics.values()):
                message.config(text="Intrinsics must be numbers")
                return
            if intrinsics_var.get() and (intrinsics["fx"] <= 0 or intrinsics["fy"] <= 0):
                message.config(text="fx and fy must be greater than 0 to use intrinsics")
                return
            calib_value = parse_resolution(calib_w_var.get(), calib_h_var.get(), "Calibration resolution")
            if calib_value is None:
                return
            self.config = {
                "fov": fov, "detect_every": detect_every, "target_width": target_width,
                "input_size": input_size, "confidence": confidence,
                "crop_enabled": bool(crop_var.get()), "crop_scale": scale, "crop_min": minimum, "full_every": every,
                "camera_source": source, "camera_width": cam_w, "camera_height": cam_h,
                "intrinsics_enabled": bool(intrinsics_var.get()), **intrinsics,
                "calib_width": calib_value[0], "calib_height": calib_value[1],
            }
            self.fov = fov
            self.detect_every = detect_every
            error = self._save_config()
            if error:
                message.config(text=f"Could not save: {error}"[:60])
                return
            win.destroy()

        buttons = tk.Frame(panel, bg=BG_PANEL)
        buttons.grid(row=20, column=0, columnspan=2, sticky="e", padx=12, pady=(8, 12))
        self._button(buttons, "Save", save).pack(side="left", padx=4)
        self._button(buttons, "Cancel", win.destroy).pack(side="left", padx=4)

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self._dark_title_bar(win)
        win.grab_set()

    def open_calibration(self, parent, source, width, height, on_save):
        win = tk.Toplevel(parent)
        win.title("Calibration")
        win.configure(bg=BG_BAR)
        win.resizable(False, False)
        win.transient(parent)

        lock = threading.Lock()
        state = {
            "frame": None, "gray": None, "corners": None, "corners_board": None, "board": (9, 6),
            "running": True, "error": None, "busy": False, "result": None, "failed": None,
        }
        captures = []
        image_size = [None]
        photo = [None]

        panel = tk.Frame(win, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        panel.pack(fill="both", expand=True, padx=8, pady=8)
        tk.Label(panel, text="Calibration", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=12, pady=(10, 8),
        )
        canvas_w, canvas_h = 800, 450
        canvas = tk.Canvas(panel, width=canvas_w, height=canvas_h, bg=BG_BAR, highlightthickness=1, highlightbackground=BG_BAR)
        canvas.pack(padx=12)
        canvas.create_text(canvas_w // 2, canvas_h // 2, text=f"Opening camera {source}..."[:80], fill=ACCENT, font=("Segoe UI", 12))

        controls = tk.Frame(panel, bg=BG_PANEL)
        controls.pack(fill="x", padx=12, pady=8)
        entry_style = dict(
            bg=BG_BUTTON, fg=FG_TEXT, insertbackground=FG_TEXT, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BG_BAR, highlightcolor=ACCENT,
            font=("Segoe UI", 10),
        )
        tk.Label(controls, text="Board (inner corners)", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=(0, 6))
        cols_var = tk.StringVar(value="9")
        rows_var = tk.StringVar(value="6")
        tk.Entry(controls, textvariable=cols_var, width=4, justify="center", **entry_style).pack(side="left", ipady=4)
        tk.Label(controls, text="x", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side="left", padx=4)
        tk.Entry(controls, textvariable=rows_var, width=4, justify="center", **entry_style).pack(side="left", ipady=4)
        counter = tk.Label(controls, text="Captured 0", bg=BG_PANEL, fg=FG_TEXT, font=("Segoe UI", 10))
        counter.pack(side="left", padx=16)

        status = tk.Label(panel, text="Show the chessboard to the camera", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10))
        status.pack(anchor="w", padx=12)

        buttons = tk.Frame(panel, bg=BG_PANEL)
        buttons.pack(anchor="e", padx=12, pady=(8, 12))

        def board_size():
            try:
                cols, rows = int(cols_var.get()), int(rows_var.get())
            except ValueError:
                return None
            if 3 <= cols <= 30 and 3 <= rows <= 30:
                return cols, rows
            return None

        def board_changed(*args):
            with lock:
                state["board"] = board_size()
                state["result"] = None
            captures.clear()
            counter.config(text="Captured 0")
            status.config(text="Show the chessboard to the camera" if board_size() else "Board size must be between 3 and 30", fg=FG_MUTED if board_size() else DANGER)

        cols_var.trace_add("write", board_changed)
        rows_var.trace_add("write", board_changed)

        def reader():
            try:
                cap = self._open_device(source, width, height)
            except Exception:
                cap = None
            if cap is None or not cap.isOpened():
                if cap is not None:
                    cap.release()
                with lock:
                    state["error"] = f"Could not open camera {source}"
                return
            flags = cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_FAST_CHECK
            while state["running"]:
                ok, frame = cap.read()
                if not ok:
                    with lock:
                        state["error"] = "Camera disconnected"
                    break
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                with lock:
                    board = state["board"]
                corners = None
                if board is not None:
                    found, points = cv2.findChessboardCorners(gray, board, flags)
                    if found:
                        corners = points
                with lock:
                    state.update(frame=frame, gray=gray, corners=corners, corners_board=board)
            cap.release()

        def capture():
            with lock:
                gray, corners, board = state["gray"], state["corners"], state["corners_board"]
            if corners is None or board is None or board != board_size():
                return
            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
            refined = cv2.cornerSubPix(gray, corners.copy(), (11, 11), (-1, -1), criteria)
            objp = np.zeros((board[0] * board[1], 3), np.float32)
            objp[:, :2] = np.mgrid[0:board[0], 0:board[1]].T.reshape(-1, 2)
            size = (gray.shape[1], gray.shape[0])
            if image_size[0] != size:
                captures.clear()
                image_size[0] = size
            captures.append((objp, refined))
            with lock:
                state["result"] = None
            counter.config(text=f"Captured {len(captures)}")
            if len(captures) < MIN_CALIBRATION_CAPTURES:
                status.config(text=f"Move the board to a new position ({MIN_CALIBRATION_CAPTURES - len(captures)} more needed)", fg=FG_MUTED)
            else:
                status.config(text="Ready to calibrate - more positions give better results", fg=FG_TEXT)

        def calibration_worker(objects, points, size):
            try:
                rms, matrix, dist, _, _ = cv2.calibrateCamera(objects, points, size, None, None)
                dist = np.ravel(dist)
                dist = np.concatenate([dist, np.zeros(max(0, 5 - len(dist)))])
                values = {
                    "fx": float(matrix[0, 0]), "fy": float(matrix[1, 1]),
                    "cx": float(matrix[0, 2]), "cy": float(matrix[1, 2]),
                    "k1": float(dist[0]), "k2": float(dist[1]), "p1": float(dist[2]),
                    "p2": float(dist[3]), "k3": float(dist[4]),
                    "calib_width": int(size[0]), "calib_height": int(size[1]),
                }
                with lock:
                    state["result"] = (float(rms), values)
            except Exception as exc:
                with lock:
                    state["failed"] = str(exc)[:80] or type(exc).__name__
            with lock:
                state["busy"] = False

        def calibrate():
            if len(captures) < MIN_CALIBRATION_CAPTURES or state["busy"]:
                return
            with lock:
                state["busy"] = True
                state["result"] = None
            status.config(text="Calibrating...", fg=FG_TEXT)
            threading.Thread(
                target=calibration_worker,
                args=([o for o, _ in captures], [c for _, c in captures], image_size[0]),
                daemon=True,
            ).start()

        def save():
            with lock:
                result = state["result"]
            if result is None:
                return
            on_save(result[1])
            close()

        def close():
            state["running"] = False
            win.destroy()
            try:
                if parent.winfo_exists():
                    parent.grab_set()
            except tk.TclError:
                pass

        capture_btn = self._button(buttons, "Capture", capture)
        capture_btn.pack(side="left", padx=4)
        calibrate_btn = self._button(buttons, "Calibrate", calibrate)
        calibrate_btn.pack(side="left", padx=4)
        save_btn = self._button(buttons, "Save", save)
        save_btn.pack(side="left", padx=4)
        self._button(buttons, "Cancel", close).pack(side="left", padx=4)

        shown = {"result": None}

        def refresh():
            try:
                if not win.winfo_exists():
                    return
            except tk.TclError:
                return
            with lock:
                frame, corners, board = state["frame"], state["corners"], state["corners_board"]
                error, busy, result, failed = state["error"], state["busy"], state["result"], state["failed"]
                state["failed"] = None
            if frame is not None:
                view = frame.copy()
                if corners is not None:
                    cv2.drawChessboardCorners(view, board, corners, True)
                rgb = cv2.cvtColor(view, cv2.COLOR_BGR2RGB)
                h, w = rgb.shape[:2]
                scale = min(canvas_w / w, canvas_h / h)
                size = (max(int(w * scale), 1), max(int(h * scale), 1))
                photo[0] = ImageTk.PhotoImage(Image.fromarray(rgb).resize(size, Image.BILINEAR))
                canvas.delete("all")
                canvas.create_image(canvas_w // 2, canvas_h // 2, image=photo[0], anchor="center")
            if error:
                status.config(text=error, fg=DANGER)
            elif failed:
                status.config(text=f"Calibration failed: {failed}", fg=DANGER)
            elif result is not None and shown["result"] is not result:
                status.config(
                    text=f"Calibration error: {result[0]:.2f} px (below 1.0 is good) - press Save to use it",
                    fg=FG_TEXT,
                )
            shown["result"] = result
            capture_btn.config(state="normal" if corners is not None and board == board_size() and not busy else "disabled")
            calibrate_btn.config(state="normal" if len(captures) >= MIN_CALIBRATION_CAPTURES and not busy else "disabled")
            save_btn.config(state="normal" if result is not None and not busy else "disabled")
            win.after(30, refresh)

        win.protocol("WM_DELETE_WINDOW", close)
        threading.Thread(target=reader, daemon=True).start()
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self._dark_title_bar(win)
        win.grab_set()
        refresh()

    def _undistort_maps(self, shape):
        config = self.config
        if not config["intrinsics_enabled"] or config["fx"] <= 0 or config["fy"] <= 0:
            return None
        h, w = shape[:2]
        sx = w / (config["calib_width"] or w)
        sy = h / (config["calib_height"] or h)
        matrix = np.array([
            [config["fx"] * sx, 0.0, config["cx"] * sx],
            [0.0, config["fy"] * sy, config["cy"] * sy],
            [0.0, 0.0, 1.0],
        ])
        dist = np.array([config["k1"], config["k2"], config["p1"], config["p2"], config["k3"]])
        map1, map2 = cv2.initUndistortRectifyMap(matrix, dist, None, matrix, (w, h), cv2.CV_16SC2)
        return map1, map2, float(matrix[0, 0]), float(matrix[0, 2])

    def _crop_region(self, frame_shape, state, detection_count):
        config = self.config
        if not config["crop_enabled"] or self.locked_id is None:
            return None
        if state["id"] != self.locked_id or state["box"] is None or state["lost_since"] is not None:
            return None
        every = config["full_every"]
        if every > 0 and detection_count % every == 0:
            return None
        h, w = frame_shape[:2]
        x1, y1, x2, y2 = state["box"]
        size = max(config["crop_min"], config["crop_scale"] * max(x2 - x1, y2 - y1))
        cw, ch = int(min(size, w)), int(min(size, h))
        if cw >= w and ch >= h:
            return None
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        x0 = int(min(max(cx - cw / 2, 0), w - cw))
        y0 = int(min(max(cy - ch / 2, 0), h - ch))
        return x0, y0, x0 + cw, y0 + ch

    def _distance(self, box, frame_width):
        box_width = max(float(box[2] - box[0]), 1.0)
        return self.config["target_width"] * self._focal(frame_width) / box_width

    def _focal(self, frame_width):
        return self.focal or (frame_width / 2.0) / np.tan(np.radians(self.fov) / 2.0)

    def _azimuth(self, box, frame_width):
        center = self.center_x if self.center_x is not None else frame_width / 2.0
        x = (float(box[0]) + float(box[2])) / 2.0
        return float(np.degrees(np.arctan((x - center) / self._focal(frame_width))))

    def _distance_label(self, box, frame_width):
        return f"{self._distance(box, frame_width):.0f} m"

    def unlock(self):
        self.locked_id = None
        self._update_buttons()

    def open_video(self):
        path = filedialog.askopenfilename(
            title="Select video",
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.wmv *.m4v"), ("All files", "*.*")],
        )
        if not path:
            return
        self.source = path
        self.is_camera = False
        self.file_label.config(text=os.path.basename(path), fg=FG_TEXT)
        if not self.loading:
            self.count_label.config(text=f"Model ready ({self.model_device})" if self.model is not None else "")
        cap = cv2.VideoCapture(path)
        ok, frame = cap.read()
        cap.release()
        if ok:
            self._show_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        else:
            self.file_label.config(text="Could not read video", fg=DANGER)
            self.source = None
        self._update_buttons()

    @staticmethod
    def _open_device(source, width, height):
        cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if width and height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        return cap

    def _open_capture(self, source, camera):
        if not camera:
            return cv2.VideoCapture(source)
        return self._open_device(source, self.config["camera_width"], self.config["camera_height"])

    def open_camera(self):
        if self.running or self.camera_opening:
            return
        source = self.config["camera_source"]
        self.camera_opening = True
        self.file_label.config(text=f"Opening camera {source}..."[:80], fg=FG_MUTED)
        self._update_buttons()
        threading.Thread(target=self._open_camera_worker, args=(source,), daemon=True).start()

    def _open_camera_worker(self, source):
        frame = None
        try:
            cap = self._open_capture(source, True)
            if cap.isOpened():
                ok, image = cap.read()
                if ok:
                    frame = image
            cap.release()
        except Exception:
            frame = None
        self.camera_result = (source, frame)

    def _on_camera_opened(self, source, frame):
        self.camera_opening = False
        if frame is None:
            self.source = None
            self.is_camera = False
            self.file_label.config(text=f"Could not open camera {source}"[:80], fg=DANGER)
        else:
            self.source = source
            self.is_camera = True
            h, w = frame.shape[:2]
            self.file_label.config(text=f"Camera {source}"[:70] + f" ({w}x{h})", fg=FG_TEXT)
            if not self.loading:
                self.count_label.config(text=f"Model ready ({self.model_device})" if self.model is not None else "", fg=FG_TEXT)
            maps = self._undistort_maps(frame.shape)
            if maps is not None:
                frame = cv2.remap(frame, maps[0], maps[1], cv2.INTER_LINEAR)
            self._show_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        self._update_buttons()

    def start(self):
        if self.source is None or self.running or self.model is None or self.camera_opening:
            return
        if self.tag_var.get() not in self.tags:
            self.count_label.config(text="Please select a tag", fg=DANGER)
            return
        self.target_name = self.tag_var.get()
        self.target_index = self.tags.index(self.target_name) + 1
        self.running = True
        self.locked_id = None
        self.last_tracks = []
        self._update_buttons()
        self.worker = threading.Thread(target=self._process_video, args=(self.source, self.is_camera), daemon=True)
        self.worker.start()

    def stop(self):
        self.running = False
        self._update_buttons()

    def quit(self):
        self.running = False
        self.root.destroy()

    def _check_gpu(self):
        try:
            import torch
            self.gpu_available = bool(torch.cuda.is_available())
        except Exception:
            self.gpu_available = False

    def _apply_gpu_check(self):
        self.gpu_checked = True
        if self.gpu_available:
            self.device_menu["menu"].entryconfig("GPU", state="normal")
            if self.model is None and not self.loading:
                self.device_var.set("GPU")

    def load_model(self):
        if self.loading or self.running:
            return
        device = self.device_var.get()
        if self.model is not None and device == self.model_device:
            return
        try:
            files = sorted(f for f in os.listdir(APP_DIR) if f.lower().endswith(".pth"))
        except OSError:
            files = []
        if not files:
            self.count_label.config(text="No .pth model file in the program folder", fg=DANGER)
            return
        if len(files) == 1:
            self._start_load(os.path.join(APP_DIR, files[0]), device)
            return
        self._choose_model(files, device)

    def _choose_model(self, files, device):
        if getattr(self, "model_window", None) is not None and self.model_window.winfo_exists():
            self.model_window.lift()
            return
        win = tk.Toplevel(self.root)
        self.model_window = win
        win.title("Select Model")
        win.configure(bg=BG_BAR)
        win.resizable(False, False)
        win.transient(self.root)
        panel = tk.Frame(win, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR)
        panel.pack(fill="both", expand=True, padx=8, pady=8)
        tk.Label(panel, text="Select Model", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=12, pady=(10, 8),
        )

        def choose(name):
            win.destroy()
            if not self.loading and not self.running:
                self._start_load(os.path.join(APP_DIR, name), device)

        for name in files:
            self._button(panel, name, lambda n=name: choose(n)).pack(fill="x", padx=12, pady=3)
        buttons = tk.Frame(panel, bg=BG_PANEL)
        buttons.pack(anchor="e", padx=12, pady=(8, 12))
        self._button(buttons, "Cancel", win.destroy).pack(side="left", padx=4)
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self._dark_title_bar(win)
        win.grab_set()

    def _start_load(self, path, device):
        self.model = None
        self.model_device = None
        self.loading = True
        self.count_label.config(text=f"Loading model {os.path.basename(path)}...", fg=FG_TEXT)
        self.progress.pack(side="right", padx=(0, 12))
        self.progress.start(12)
        self._update_buttons()
        threading.Thread(target=self._load_model_worker, args=(path, device), daemon=True).start()

    def _load_model_worker(self, path, device):
        try:
            import torch
            from torchvision.models import segmentation
            if device == "GPU":
                torch.cuda.empty_cache()
            checkpoint = torch.load(path, map_location="cpu")
            tags = [str(t) for t in checkpoint.get("classes", [])]
            if not tags:
                raise ValueError("The model file has no tags")
            if checkpoint.get("arch", "DeepLabV3 ResNet-50") == "DeepLabV3 MobileNetV3":
                builder = segmentation.deeplabv3_mobilenet_v3_large
            else:
                builder = segmentation.deeplabv3_resnet50
            model = builder(weights=None, weights_backbone=None)
            model.aux_classifier = None
            model.classifier[4] = torch.nn.Conv2d(model.classifier[4].in_channels, len(tags) + 1, kernel_size=1)
            model.load_state_dict(checkpoint["model_state"])
            self.torch_device = "cuda" if device == "GPU" else "cpu"
            model.to(self.torch_device).eval()
            self.img_size = int(checkpoint.get("img_size", 512))
            self.tags = tags
            self.model_device = device
            self.model = model
            self.load_result = ""
        except Exception as exc:
            try:
                with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as log:
                    log.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] Load Model {os.path.basename(path)} ({device})\n")
                    log.write(traceback.format_exc())
                    log.write("\n")
            except OSError:
                pass
            self.load_result = (str(exc)[:100] or type(exc).__name__) + " (see error.log)"

    def _on_model_loaded(self, error):
        self.loading = False
        self.progress.stop()
        self.progress.pack_forget()
        if error:
            self.count_label.config(text=f"Model error: {error}", fg=DANGER)
        else:
            self.count_label.config(text=f"Model ready ({self.model_device})", fg=FG_TEXT)
            menu = self.tag_menu["menu"]
            menu.delete(0, "end")
            for tag in self.tags:
                menu.add_command(label=tag, command=lambda t=tag: self.tag_var.set(t))
            if self.tag_var.get() not in self.tags:
                self.tag_var.set(self.tags[0])
        self._update_buttons()

    def _process_video(self, source, camera):
        cap = self._open_capture(source, camera)
        if camera and not cap.isOpened():
            cap.release()
            self._event(f"Could not open camera {source}")
            self._post(None, f"Could not open camera {source}")
            self.running = False
            self.video_finished = True
            return
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 1 or fps > 240:
            fps = 30.0
        tracker = ByteTrackTracker(
            lost_track_buffer=int(fps * TRACK_MEMORY_SECONDS),
            frame_rate=fps,
            track_activation_threshold=self.config["confidence"],
            high_conf_det_threshold=self.config["confidence"],
        )
        shared = {"frame": None, "frame_index": 0, "result_index": -1, "items": [], "mask": None, "error": None, "fps": fps}
        mutex = threading.Lock()
        wake = threading.Event()
        done = threading.Event()
        inference = threading.Thread(
            target=self._inference_loop, args=(tracker, shared, mutex, wake, done), daemon=True,
        )
        inference.start()

        frame_time = 1.0 / fps
        start_time = time.perf_counter()
        index = 0
        current_lock = None
        last_box = None
        last_name = ""
        last_seen = -1
        status = None
        undistort = False

        while self.running:
            ok, frame = cap.read()
            if not ok:
                if camera:
                    self._event("Camera disconnected")
                    self._post(None, "Camera disconnected")
                break
            if camera:
                if undistort is False:
                    undistort = self._undistort_maps(frame.shape)
                    self.focal = undistort[2] if undistort is not None else None
                    self.center_x = undistort[3] if undistort is not None else None
                if undistort is not None:
                    frame = cv2.remap(frame, undistort[0], undistort[1], cv2.INTER_LINEAR)
            every = self.detect_every
            with mutex:
                if every <= 0 or index % every == 0:
                    shared["frame"] = frame
                    shared["frame_index"] = index
                items = shared["items"]
                result_index = shared["result_index"]
                cropped = shared.get("cropped", False)
                mask = shared["mask"]
                error = shared["error"]
            wake.set()
            if error:
                self._event(f"Detection error: {error}")
                self._post(None, f"Detection error: {error}")
                break

            show = not self.console_mode
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) if show else None
            if show and mask is not None:
                self._draw_mask(rgb, mask)
            width = frame.shape[1]
            locked = self.locked_id
            if locked != current_lock:
                current_lock = locked
                found = next((it for it in items if it[0] == locked), None)
                if found is not None:
                    last_box, last_name, last_seen = found[1], found[2], result_index
                else:
                    last_box, last_name, last_seen = None, "", -1

            if locked is None:
                for tid, box, name, conf in items:
                    if show:
                        self._draw_box(rgb, box, self._distance_label(box, width), TARGET_COLOR)
                text = f"{self.target_name}: {len(items)}" if items else f"Searching for {self.target_name}"
                new_status = None
            else:
                target = next((it for it in items if it[0] == locked), None)
                if target is not None:
                    _, last_box, last_name, _ = target
                    last_seen = result_index
                    if show:
                        self._draw_box(rgb, last_box, self._distance_label(last_box, width), TARGET_COLOR)
                    text = f"Locked: {self.target_name} #{locked}" + (" [crop]" if cropped else "")
                    new_status = ("locked", locked)
                elif last_box is not None and (result_index - last_seen) / fps <= LOST_GRACE_SECONDS:
                    if show:
                        self._draw_box(rgb, last_box, self._distance_label(last_box, width), TARGET_COLOR)
                    text = f"Locked: {self.target_name} #{locked}"
                    new_status = ("locked", locked)
                else:
                    if show:
                        self._draw_banner(rgb, "Target lost")
                    text = f"Target lost - searching for #{locked}"
                    new_status = ("lost", locked)
            if new_status != status:
                if new_status is not None and new_status[0] == "lost":
                    self._event(f"Target lost #{locked} - searching")
                elif new_status is not None and status is not None and status[0] == "lost" and status[1] == locked:
                    self._event(f"Target found again #{locked}")
                status = new_status
            self.status_text = text
            if show:
                self._post(rgb, text)

            index += 1
            if not camera:
                delay = start_time + index * frame_time - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)

        done.set()
        wake.set()
        inference.join()
        cap.release()
        self.focal = None
        self.center_x = None
        self._event(("Camera stopped" if camera else "End of video") + " - press Enter to return to the window")
        self.running = False
        self.video_finished = True

    def _inference_loop(self, tracker, shared, mutex, wake, done):
        state = {"id": None, "hist": None, "box": None, "name": "", "seen": set(), "lost_since": None, "fps": shared["fps"]}
        detection_count = 0
        while not done.is_set():
            if not wake.wait(0.1):
                continue
            with mutex:
                frame = shared["frame"]
                frame_index = shared["frame_index"]
                shared["frame"] = None
                wake.clear()
            if frame is None or done.is_set():
                continue
            try:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                region = self._crop_region(rgb.shape, state, detection_count)
                detection_count += 1
                x0, y0, x1, y1 = region if region is not None else (0, 0, rgb.shape[1], rgb.shape[0])
                detections, mask = self._segment(np.ascontiguousarray(rgb[y0:y1, x0:x1]))
                if len(detections):
                    detections.xyxy = detections.xyxy + np.array([x0, y0, x0, y0], dtype=detections.xyxy.dtype)
                tracked = tracker.update(detections)
                items = []
                for box, conf, tid in zip(tracked.xyxy, tracked.confidence, tracked.tracker_id):
                    items.append((int(tid), box.copy(), self.target_name, float(conf)))
            except Exception as exc:
                with mutex:
                    shared["error"] = str(exc)[:120] or type(exc).__name__
                return
            with mutex:
                shared["items"] = items
                shared["mask"] = (mask, (x0, y0, x1, y1))
                shared["result_index"] = frame_index
                shared["cropped"] = region is not None
            self._follow_target(rgb, items, frame_index, state)
            self.last_tracks = [(tid, box) for tid, box, _, _ in items if tid >= 0]
            self._report_target(items, rgb.shape[1])

    def _segment(self, rgb):
        import torch
        h, w = rgb.shape[:2]
        size = self.config["input_size"] or self.img_size
        threshold = self.config["confidence"]
        resized = np.asarray(Image.fromarray(rgb).resize((size, size), Image.BILINEAR), dtype=np.float32) / 255.0
        normalized = ((resized - IMAGENET_MEAN) / IMAGENET_STD).transpose(2, 0, 1)
        x = torch.from_numpy(np.ascontiguousarray(normalized)).unsqueeze(0).to(self.torch_device)
        with torch.no_grad():
            logits = self.model(x)["out"]
            score, pred = torch.softmax(logits, dim=1)[0].max(dim=0)
        score = score.cpu().numpy()
        mask = ((pred.cpu().numpy() == self.target_index) & (score >= threshold)).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        sx, sy = w / size, h / size
        boxes, confidences = [], []
        for i in range(1, count):
            bx, by, bw, bh, area = stats[i]
            blob = labels == i
            if area < MIN_BLOB_PIXELS:
                mask[blob] = 0
                continue
            boxes.append([bx * sx, by * sy, (bx + bw) * sx, (by + bh) * sy])
            confidences.append(float(score[blob].mean()))
        if not boxes:
            return sv.Detections.empty(), mask
        detections = sv.Detections(
            xyxy=np.array(boxes, dtype=np.float32),
            confidence=np.array(confidences, dtype=np.float32),
            class_id=np.full(len(boxes), self.target_index, dtype=int),
        )
        return detections, mask

    @staticmethod
    def _draw_mask(img, mask_data):
        small, (x0, y0, x1, y1) = mask_data
        if not small.any() or x1 > img.shape[1] or y1 > img.shape[0]:
            return
        big = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_NEAREST).astype(bool)
        region = img[y0:y1, x0:x1]
        region[big] = (region[big] * (1 - MASK_ALPHA) + np.array(TARGET_COLOR) * MASK_ALPHA).astype(np.uint8)

    @staticmethod
    def _largest(items):
        candidates = [it for it in items if it[0] >= 0]
        if not candidates:
            return None
        return max(candidates, key=lambda it: (it[1][2] - it[1][0]) * (it[1][3] - it[1][1]))

    @staticmethod
    def _color_signature(rgb, box):
        h, w = rgb.shape[:2]
        x1, y1, x2, y2 = box
        mx, my = (x2 - x1) * 0.15, (y2 - y1) * 0.15
        x1, y1 = int(max(0, x1 + mx)), int(max(0, y1 + my))
        x2, y2 = int(min(w, x2 - mx)), int(min(h, y2 - my))
        if x2 - x1 < 2 or y2 - y1 < 2:
            return None
        hsv = cv2.cvtColor(np.ascontiguousarray(rgb[y1:y2, x1:x2]), cv2.COLOR_RGB2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 1.0, 0.0, cv2.NORM_L1)
        return hist

    def _follow_target(self, rgb, items, frame_index, state):
        locked = self.locked_id
        if locked is None:
            state.update(id=None, hist=None, box=None, name="", lost_since=None)
            state["seen"] = set()
            largest = self._largest(items)
            if largest is not None and self.locked_id is None:
                self.locked_id = largest[0]
                self._event(f"Locked on {largest[2]} #{largest[0]}")
            return
        current_ids = {tid for tid, _, _, _ in items if tid >= 0}
        target = next((it for it in items if it[0] == locked), None)
        if locked != state["id"]:
            hist = self._color_signature(rgb, target[1]) if target is not None else None
            state.update(id=locked, hist=hist, box=None, lost_since=None)
            state["seen"] = set()
        if target is not None:
            _, box, name, _ = target
            hist = self._color_signature(rgb, box)
            if hist is not None:
                state["hist"] = hist if state["hist"] is None else cv2.addWeighted(state["hist"], 0.9, hist, 0.1, 0)
            state.update(box=box, name=name, lost_since=None)
            state["seen"] |= current_ids - {locked}
            return
        if state["lost_since"] is None:
            state["lost_since"] = frame_index
        lost_seconds = (frame_index - state["lost_since"]) / state["fps"]
        width = rgb.shape[1]
        radius = REID_BASE_RADIUS + REID_RADIUS_GROWTH * lost_seconds
        best = None
        reid = state["box"] is not None and state["hist"] is not None
        if reid:
            ox1, oy1, ox2, oy2 = state["box"]
            ocx, ocy, ow = (ox1 + ox2) / 2, (oy1 + oy2) / 2, max(ox2 - ox1, 1.0)
        for tid, box, name, _ in (items if reid else []):
            if tid < 0 or tid in state["seen"] or name != state["name"]:
                continue
            ratio = max(box[2] - box[0], 1.0) / ow
            if not (1 / REID_SIZE_RATIO <= ratio <= REID_SIZE_RATIO):
                continue
            distance = np.hypot((box[0] + box[2]) / 2 - ocx, (box[1] + box[3]) / 2 - ocy) / width
            if distance > radius:
                continue
            hist = self._color_signature(rgb, box)
            if hist is None:
                continue
            color = cv2.compareHist(state["hist"], hist, cv2.HISTCMP_BHATTACHARYYA)
            if color > REID_MAX_COLOR_DISTANCE:
                continue
            score = color + 0.5 * distance + 0.5 * abs(np.log(ratio))
            if best is None or score < best[0]:
                best = (score, tid, box)
        fallback = False
        if best is None and lost_seconds > LOST_GRACE_SECONDS:
            largest = self._largest(items)
            if largest is not None:
                best = (0.0, largest[0], largest[1])
                fallback = True
        if best is not None and self.locked_id == locked:
            self.locked_id = best[1]
            state.update(id=best[1], box=best[2], lost_since=None)
            if fallback:
                state.update(hist=self._color_signature(rgb, best[2]), name=self.target_name)
                state["seen"] = set()
            self._event(f"Target re-acquired #{locked} -> #{best[1]}")

    def _report_target(self, items, frame_width):
        locked = self.locked_id
        if locked is None:
            return
        target = next((it for it in items if it[0] == locked), None)
        if target is None:
            return
        _, box, name, _ = target
        x = int((box[0] + box[2]) / 2)
        y = int((box[1] + box[3]) / 2)
        distance = self._distance(box, frame_width)
        azimuth = self._azimuth(box, frame_width)
        if not self.console_mode:
            try:
                print(f"X={x} Y={y} D={distance:.1f}m AZ={azimuth:.1f}\u00b0", flush=True)
            except (UnicodeError, OSError, ValueError):
                pass
        try:
            self.udp.sendto(f"{x},{y},{distance:.1f},{azimuth:.1f}".encode("ascii"), (UDP_HOST, UDP_PORT))
        except OSError:
            pass

    @staticmethod
    def _draw_box(img, box, label, color):
        x1, y1, x2, y2 = map(int, box)
        thickness = max(1, img.shape[1] // 1920)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
        scale = max(0.5, img.shape[1] / 1600)
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        ty = max(y1, th + base + 4)
        cv2.rectangle(img, (x1, ty - th - base - 4), (x1 + tw + 6, ty), color, -1)
        cv2.putText(img, label, (x1 + 3, ty - base - 2), cv2.FONT_HERSHEY_SIMPLEX, scale, (18, 18, 18), 1, cv2.LINE_AA)

    @staticmethod
    def _draw_banner(img, text):
        scale = max(0.8, img.shape[1] / 900)
        thickness = max(2, int(scale * 2))
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
        pad = int(10 * scale)
        cv2.rectangle(img, (0, 0), (tw + pad * 2, th + base + pad * 2), (18, 18, 18), -1)
        cv2.putText(img, text, (pad, th + pad), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 102, 0), thickness, cv2.LINE_AA)

    def _post(self, frame, text):
        try:
            if self.frames.full():
                self.frames.get_nowait()
            self.frames.put_nowait((frame, text))
        except queue.Empty:
            pass

    def _poll_frames(self):
        if self.quit_requested:
            self.quit()
            return
        if self.restore_requested:
            self.restore_requested = False
            self._leave_console()
        if not self.gpu_checked and self.gpu_available is not None:
            self._apply_gpu_check()
        if self.video_finished:
            self.video_finished = False
            self._update_buttons()
        if self.locked_id != self.shown_lock:
            self._update_buttons()
        if self.camera_result is not None:
            (source, frame), self.camera_result = self.camera_result, None
            self._on_camera_opened(source, frame)
        if self.load_result is not None:
            error, self.load_result = self.load_result, None
            self._on_model_loaded(error)
        try:
            frame, text = self.frames.get_nowait()
            if frame is not None:
                self._show_frame(frame)
            self.count_label.config(text=text, fg=FG_TEXT)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.root.after(15, self._poll_frames)

    def _show_frame(self, rgb):
        cw = max(self.canvas.winfo_width(), 1)
        ch = max(self.canvas.winfo_height(), 1)
        h, w = rgb.shape[:2]
        scale = min(cw / w, ch / h)
        size = (max(int(w * scale), 1), max(int(h * scale), 1))
        img = Image.fromarray(np.ascontiguousarray(rgb)).resize(size, Image.BILINEAR)
        self.view = (scale, (cw - size[0]) / 2, (ch - size[1]) / 2)
        self.photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(cw // 2, ch // 2, image=self.photo, anchor="center")


def main():
    root = tk.Tk()
    VehicleSegmenterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
