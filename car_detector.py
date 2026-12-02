import json
import math
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog
import cv2
import numpy as np
import supervision as sv
import torch
import torch.nn.functional as F
from PIL import Image, ImageTk
from torchvision.models.segmentation import (DeepLabV3_MobileNet_V3_Large_Weights,
                                             deeplabv3_mobilenet_v3_large)
from trackers import ByteTrackTracker

BAR = "#121212"
PANEL = "#1e1e1e"
BUTTON = "#333333"
TEXT = "#ffffff"
MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

ACCENT_BGR = (0, 102, 255)
APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(APP_DIR, "camera_config.json")
TARGET_CLASS = 7
LABEL = "Car"
VEHICLE_WIDTH = 1.8
DEFAULT_INPUT_SIZE = 768
DEFAULT_THRESHOLD = 0.3
DEFAULT_SMOOTHING = 0.5
BASE_INPUT_SIZE = 520
BASE_THRESHOLD = 0.5
BASE_SMOOTHING = 0.0
MIN_AREA = 0.0005
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
DEFAULT_FOV = 100
LOST_DELAY = 1.0
REACQUIRE_RADIUS = 1.5
REACQUIRE_GROWTH = 1.0
SIZE_RATIO = 2.0
COLOR_THRESHOLD = 0.5
HISTOGRAM_BINS = [16, 8]
HISTOGRAM_UPDATE = 0.1
MAX_ANGLE = 30
MAX_SPEED = 60
DISTANCE_SMOOTHING = 0.2
SPEED_SMOOTHING = 0.15

INTRINSIC_FIELDS = [
    ("fx", "fx (px)", True),
    ("fy", "fy (px)", True),
    ("cx", "cx (px)", True),
    ("cy", "cy (px)", True),
    ("k1", "k1", False),
    ("k2", "k2", False),
    ("p1", "p1", False),
    ("p2", "p2", False),
    ("k3", "k3", False),
    ("width", "Width (px)", True),
    ("height", "Height (px)", True),
]

DETECTION_FIELDS = [
    ("input_size", "Input Size (px)", DEFAULT_INPUT_SIZE, 128, 2048),
    ("threshold", "Threshold", DEFAULT_THRESHOLD, 0.05, 0.95),
    ("smoothing", "Smoothing", DEFAULT_SMOOTHING, 0.0, 0.95),
]

TRACK_ACTIVATION = 0.6
TRACK_BUFFER = 300


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Car Detector")
        self.root.geometry("1200x820")
        self.root.minsize(1100, 600)
        self.root.configure(bg=BAR)
        self.icon = tk.PhotoImage(width=16, height=16)
        self.root.iconphoto(True, self.icon)

        self.model = None
        self.device = None
        self.model_lock = threading.Lock()
        self.frame_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.worker = None
        self.latest = None
        self.photo = None
        self.display = None
        self.detections = []
        self.target_id = None
        self.last_seen = None
        self.motion = None
        self.track_distances = {}
        self.track_first_seen = {}
        self.profile = None
        self.gauges = (None, None)
        self.shown_gauges = None
        self.fov = DEFAULT_FOV
        self.camera = self.load_config()
        self.config_window = None
        self.status = "Loading model..."
        self.fov_var = tk.StringVar(value=str(DEFAULT_FOV))
        self.fov_var.trace_add("write", self.change_fov)

        self.build_ui()
        self.root.update_idletasks()
        self.dark_title_bar()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        threading.Thread(target=self.load_model, daemon=True).start()
        self.refresh()

    def build_ui(self):
        toolbar = tk.Frame(self.root, bg=BAR)
        toolbar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(8, 4))

        tk.Label(toolbar, text="Car Detector", bg=BAR, fg=ACCENT,
                 font=("Segoe UI", 13, "bold")).pack(side=tk.LEFT, padx=(0, 16))

        self.make_button(toolbar, "Open Video", self.open_video).pack(side=tk.LEFT, padx=2)
        self.make_button(toolbar, "Camera", self.open_camera).pack(side=tk.LEFT, padx=2)
        self.make_button(toolbar, "Stop", self.stop).pack(side=tk.LEFT, padx=2)

        tk.Button(toolbar, text="Quit", command=self.quit, bg=DANGER, fg=TEXT,
                  activebackground=DANGER, activeforeground=TEXT,
                  relief=tk.FLAT, bd=0, highlightthickness=1, highlightbackground=BAR,
                  font=("Segoe UI", 10), padx=12, pady=4,
                  cursor="hand2").pack(side=tk.RIGHT, padx=2)

        trackbar = tk.Frame(self.root, bg=BAR)
        trackbar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(0, 8))
        trackbar.columnconfigure(0, weight=1, uniform="side")
        trackbar.columnconfigure(2, weight=1, uniform="side")

        left = tk.Frame(trackbar, bg=BAR)
        left.grid(row=0, column=0, sticky="w")
        tk.Label(left, text="Target:", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 6))
        self.make_button(left, "Nearest", self.select_nearest).pack(side=tk.LEFT, padx=2)
        self.make_button(left, "Release", self.release_target).pack(side=tk.LEFT, padx=2)
        tk.Label(left, text="Click a car to track it", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(10, 0))

        center = tk.Frame(trackbar, bg=BAR)
        center.grid(row=0, column=1)
        self.direction_gauge = self.make_gauge(center, "Direction")
        self.direction_gauge.pack(side=tk.LEFT, padx=4)
        self.speed_gauge = self.make_gauge(center, "Rel. Speed")
        self.speed_gauge.pack(side=tk.LEFT, padx=4)

        right = tk.Frame(trackbar, bg=BAR)
        right.grid(row=0, column=2, sticky="e")
        self.make_button(right, "Config", self.open_config).pack(side=tk.LEFT, padx=(0, 12))
        tk.Label(right, text="Camera FOV (deg):", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 6))
        self.fov_spinbox = tk.Spinbox(right, from_=30, to=170, increment=5, width=5,
                                      textvariable=self.fov_var, bg=BUTTON, fg=TEXT,
                                      buttonbackground=BUTTON, insertbackground=TEXT,
                                      disabledbackground=BUTTON, disabledforeground=MUTED,
                                      relief=tk.FLAT, bd=0, highlightthickness=1,
                                      highlightbackground=BAR, highlightcolor=ACCENT,
                                      font=("Segoe UI", 10))
        self.fov_spinbox.pack(side=tk.LEFT, padx=2, ipady=3)
        self.update_fov_state()

        content = tk.Frame(self.root, bg=PANEL, highlightthickness=1, highlightbackground=BAR)
        content.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8)
        content.pack_propagate(False)

        self.view = tk.Label(content, bg=PANEL, fg=ACCENT, bd=0, highlightthickness=0,
                             text="Open a video or start the camera",
                             font=("Segoe UI", 14))
        self.view.pack(fill=tk.BOTH, expand=True)
        self.view.bind("<Button-1>", self.click)

        self.status_label = tk.Label(self.root, text=self.status, bg=BAR, fg=MUTED,
                                     anchor="w", font=("Segoe UI", 10))
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=6)

    def make_gauge(self, parent, caption):
        canvas = tk.Canvas(parent, width=140, height=78, bg=BAR, bd=0,
                           highlightthickness=1, highlightbackground=BAR)
        canvas.create_text(70, 8, text=caption, fill=MUTED, font=("Segoe UI", 9))
        canvas.create_arc(32, 20, 108, 96, start=0, extent=180, style=tk.ARC,
                          outline=BUTTON, width=6)
        canvas.create_line(70, 17, 70, 25, fill=MUTED, width=1)
        canvas.create_line(70, 58, 70, 28, fill=MUTED, width=3, capstyle=tk.ROUND, tags="needle")
        canvas.create_oval(66, 54, 74, 62, fill=MUTED, outline="", tags="hub")
        canvas.create_text(70, 71, text="--", fill=MUTED, font=("Segoe UI", 9, "bold"), tags="value")
        return canvas

    def set_gauge(self, canvas, reading):
        if reading is None:
            fraction, text, color = 0.0, "--", MUTED
        else:
            fraction, text = reading
            color = ACCENT
        fraction = max(-1.0, min(1.0, fraction))
        angle = math.radians(fraction * 90)
        x = 70 + 30 * math.sin(angle)
        y = 58 - 30 * math.cos(angle)
        canvas.coords("needle", 70, 58, x, y)
        canvas.itemconfigure("needle", fill=color)
        canvas.itemconfigure("hub", fill=color)
        canvas.itemconfigure("value", text=text, fill=TEXT if reading is not None else MUTED)

    def make_button(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, bg=BUTTON, fg=TEXT,
                         activebackground=BUTTON, activeforeground=ACCENT,
                         relief=tk.FLAT, bd=0, highlightthickness=1, highlightbackground=BAR,
                         font=("Segoe UI", 10), padx=12, pady=4, cursor="hand2")

    def dark_title_bar(self, window=None):
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent((window or self.root).winfo_id())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
                if result == 0:
                    break
        except Exception:
            pass

    def load_config(self):
        camera = {"use_intrinsics": False, "use_detection": True}
        for key, _, _ in INTRINSIC_FIELDS:
            camera[key] = None
        for key, _, default, _, _ in DETECTION_FIELDS:
            camera[key] = default
        try:
            with open(CONFIG_FILE) as file:
                saved = json.load(file)
            for key in camera:
                if key in saved:
                    camera[key] = saved[key]
        except Exception:
            pass
        if camera["use_intrinsics"] and any(
                not isinstance(camera[key], (int, float)) or (key in ("fx", "fy", "width", "height") and camera[key] <= 0)
                for key, _, required in INTRINSIC_FIELDS if required):
            camera["use_intrinsics"] = False
        if not isinstance(camera["use_detection"], bool):
            camera["use_detection"] = True
        for key, _, default, low, high in DETECTION_FIELDS:
            value = camera[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                camera[key] = default
        camera["input_size"] = int(camera["input_size"])
        return camera

    def update_fov_state(self):
        self.fov_spinbox.configure(state="disabled" if self.camera["use_intrinsics"] else "normal")

    def open_config(self):
        if self.config_window is not None and self.config_window.winfo_exists():
            self.config_window.lift()
            return
        window = tk.Toplevel(self.root, bg=BAR)
        window.title("Config")
        window.resizable(False, False)
        window.transient(self.root)
        self.config_window = window

        body = tk.Frame(window, bg=PANEL, highlightthickness=1, highlightbackground=BAR)
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        use_var = tk.BooleanVar(value=self.camera["use_intrinsics"])
        tk.Checkbutton(body, text="Use Intrinsics", variable=use_var,
                       bg=PANEL, fg=TEXT, selectcolor=BUTTON,
                       activebackground=PANEL, activeforeground=ACCENT,
                       highlightthickness=0, bd=0, font=("Segoe UI", 10),
                       cursor="hand2").grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(12, 8))

        sections = [("Camera Matrix", INTRINSIC_FIELDS[0:4]),
                    ("Distortion", INTRINSIC_FIELDS[4:9]),
                    ("Calibration Resolution", INTRINSIC_FIELDS[9:11]),
                    ("Detection", [(key, label, True) for key, label, _, _, _ in DETECTION_FIELDS])]
        variables = {}
        row = 1
        detection_var = tk.BooleanVar(value=self.camera["use_detection"])
        for title, fields in sections:
            tk.Label(body, text=title, bg=PANEL, fg=ACCENT,
                     font=("Segoe UI", 10, "bold")).grid(row=row, column=0, columnspan=4,
                                                         sticky="w", padx=12, pady=(8, 4))
            row += 1
            if title == "Detection":
                tk.Checkbutton(body, text="Use Detection Settings", variable=detection_var,
                               bg=PANEL, fg=TEXT, selectcolor=BUTTON,
                               activebackground=PANEL, activeforeground=ACCENT,
                               highlightthickness=0, bd=0, font=("Segoe UI", 10),
                               cursor="hand2").grid(row=row, column=0, columnspan=4, sticky="w",
                                                    padx=12, pady=(0, 4))
                row += 1
            for index, (key, label, _) in enumerate(fields):
                column = (index % 2) * 2
                if index and index % 2 == 0:
                    row += 1
                value = self.camera[key]
                variables[key] = tk.StringVar(value="" if value is None else f"{value:g}")
                tk.Label(body, text=label, bg=PANEL, fg=MUTED,
                         font=("Segoe UI", 10)).grid(row=row, column=column, sticky="w", padx=(12, 6), pady=3)
                tk.Entry(body, textvariable=variables[key], width=12, bg=BUTTON, fg=TEXT,
                         insertbackground=TEXT, relief=tk.FLAT, bd=0, highlightthickness=1,
                         highlightbackground=BAR, highlightcolor=ACCENT,
                         font=("Segoe UI", 10)).grid(row=row, column=column + 1, sticky="w",
                                                     padx=(0, 12), pady=3, ipady=3)
            row += 1

        message = tk.Label(body, text="", bg=PANEL, fg=ACCENT, font=("Segoe UI", 10))
        message.grid(row=row, column=0, columnspan=4, sticky="w", padx=12, pady=(8, 0))
        row += 1

        buttons = tk.Frame(body, bg=PANEL)
        buttons.grid(row=row, column=0, columnspan=4, sticky="e", padx=12, pady=12)
        self.make_button(buttons, "Cancel", window.destroy).pack(side=tk.RIGHT, padx=(4, 0))
        self.make_button(buttons, "Save",
                         lambda: self.save_config(window, use_var, detection_var, variables,
                                                  message)).pack(side=tk.RIGHT)

        window.update_idletasks()
        self.dark_title_bar(window)
        window.grab_set()

    def save_config(self, window, use_var, detection_var, variables, message):
        camera = {"use_intrinsics": use_var.get(), "use_detection": detection_var.get()}
        for key, label, required in INTRINSIC_FIELDS:
            text = variables[key].get().strip()
            if not text:
                if camera["use_intrinsics"] and required:
                    message.configure(text=f"Missing value: {label}")
                    return
                camera[key] = None
                continue
            try:
                camera[key] = float(text)
            except ValueError:
                message.configure(text=f"Invalid number: {label}")
                return
        if camera["use_intrinsics"]:
            for key in ("fx", "fy", "width", "height"):
                if camera[key] <= 0:
                    message.configure(text=f"Must be positive: {key}")
                    return
        for key, label, _, low, high in DETECTION_FIELDS:
            text = variables[key].get().strip()
            try:
                value = float(text)
            except ValueError:
                value = None
            if value is None or not low <= value <= high:
                if not camera["use_detection"]:
                    camera[key] = self.camera[key]
                    continue
                if not text:
                    message.configure(text=f"Missing value: {label}")
                elif value is None:
                    message.configure(text=f"Invalid number: {label}")
                else:
                    message.configure(text=f"{label} must be {low:g} to {high:g}")
                return
            camera[key] = value
        camera["input_size"] = int(round(camera["input_size"]))
        try:
            with open(CONFIG_FILE, "w") as file:
                json.dump(camera, file, indent=2)
        except OSError as error:
            message.configure(text=f"Cannot save: {error}")
            return
        self.camera = camera
        self.motion = None
        self.update_fov_state()
        window.destroy()

    def load_model(self):
        self.get_model()
        if self.worker is None:
            self.status = "Ready"

    def get_model(self):
        with self.model_lock:
            if self.model is None:
                self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                weights = DeepLabV3_MobileNet_V3_Large_Weights.DEFAULT
                model = deeplabv3_mobilenet_v3_large(weights=None, weights_backbone=None,
                                                     num_classes=len(weights.meta["categories"]), aux_loss=True)
                model.load_state_dict(weights.get_state_dict(progress=True, check_hash=True, model_dir=APP_DIR))
                model.aux_classifier = None
                self.model = model.to(self.device).eval()
            return self.model

    def change_fov(self, *args):
        try:
            value = float(self.fov_var.get())
        except ValueError:
            return
        if 10 <= value <= 175:
            self.fov = value

    def open_video(self):
        path = filedialog.askopenfilename(
            title="Open Video",
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.wmv"), ("All files", "*.*")])
        if path:
            self.start(path, path.replace("\\", "/").split("/")[-1])

    def open_camera(self):
        self.start(0, "Camera")

    def start(self, source, name):
        self.stop()
        self.stop_event.clear()
        self.target_id = None
        self.motion = None
        self.track_distances = {}
        self.track_first_seen = {}
        self.profile = None
        self.gauges = (None, None)
        with self.frame_lock:
            self.detections = []
        self.status = f"Opening {name}..."
        self.worker = threading.Thread(target=self.run, args=(source, name), daemon=True)
        self.worker.start()

    def stop(self):
        if self.worker is not None and self.worker.is_alive():
            self.stop_event.set()
            self.worker.join(timeout=3)
        self.worker = None

    def select_nearest(self):
        with self.frame_lock:
            candidates = [d for d in self.detections if d["id"] is not None]
        if not candidates:
            self.status = "No vehicle to select"
            return
        self.target_id = min(candidates, key=lambda d: d["distance"])["id"]

    def release_target(self):
        self.target_id = None
        self.gauges = (None, None)

    def click(self, event):
        if self.display is None:
            return
        offset_x, offset_y, scale = self.display
        x = (event.x - offset_x) / scale
        y = (event.y - offset_y) / scale
        with self.frame_lock:
            hits = [d for d in self.detections if d["id"] is not None
                    and cv2.pointPolygonTest(d["contour"], (x, y), False) >= 0]
        if hits:
            hit = min(hits, key=lambda d: d["area"])
            self.target_id = hit["id"]

    def normalize(self, points, frame_width, frame_height):
        camera = self.camera
        if camera["use_intrinsics"]:
            scale_x = frame_width / camera["width"]
            scale_y = frame_height / camera["height"]
            matrix = np.array([[camera["fx"] * scale_x, 0, camera["cx"] * scale_x],
                               [0, camera["fy"] * scale_y, camera["cy"] * scale_y],
                               [0, 0, 1]], dtype=np.float64)
            distortion = np.array([camera[key] or 0.0 for key in ("k1", "k2", "p1", "p2", "k3")],
                                  dtype=np.float64)
            array = np.array(points, dtype=np.float64).reshape(-1, 1, 2)
            return [float(p[0][0]) for p in cv2.undistortPoints(array, matrix, distortion)]
        focal = (frame_width / 2) / math.tan(math.radians(self.fov) / 2)
        return [(x - frame_width / 2) / focal for x, _ in points]

    def estimate_distance(self, box, frame_width, frame_height):
        x1, y1, x2, y2 = box
        middle = (y1 + y2) / 2
        left, right = self.normalize([(x1, middle), (x2, middle)], frame_width, frame_height)
        return VEHICLE_WIDTH / max(right - left, 1e-6)

    def run(self, source, name):
        capture = cv2.VideoCapture(source)
        if not capture.isOpened():
            self.status = f"Cannot open {name}"
            return
        model = self.get_model()
        is_file = source != 0
        fps = capture.get(cv2.CAP_PROP_FPS)
        tracker = ByteTrackTracker(lost_track_buffer=TRACK_BUFFER,
                                   frame_rate=fps if 1 <= fps <= 240 else 30,
                                   track_activation_threshold=TRACK_ACTIVATION,
                                   minimum_consecutive_frames=1)
        previous = None
        while not self.stop_event.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            stamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000 if is_file else time.monotonic()
            input_size, threshold, smoothing = self.detection_settings()
            probability = self.segment(model, frame, input_size)
            if smoothing > 0 and previous is not None:
                probability = cv2.addWeighted(previous, smoothing, probability, 1 - smoothing, 0)
            previous = probability
            detections = self.collect(probability, tracker, stamp, frame.shape[1], frame.shape[0],
                                      threshold, smoothing)
            info = self.draw(frame, detections, stamp)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            with self.frame_lock:
                self.latest = rgb
                self.detections = detections
            self.status = f"{name}  |  Found: {len(detections)}  |  {info}"
        capture.release()
        self.status = f"{name}  |  Stopped" if self.stop_event.is_set() else f"{name}  |  Finished"

    def detection_settings(self):
        camera = self.camera
        if camera["use_detection"]:
            return camera["input_size"], camera["threshold"], camera["smoothing"]
        return BASE_INPUT_SIZE, BASE_THRESHOLD, BASE_SMOOTHING

    @torch.inference_mode()
    def segment(self, model, frame, input_size):
        height, width = frame.shape[:2]
        scale = input_size / min(height, width)
        size = (max(int(round(width * scale)), 1), max(int(round(height * scale)), 1))
        rgb = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)
        tensor = torch.from_numpy(rgb).to(self.device).permute(2, 0, 1).float().div(255)
        mean = torch.tensor(MEAN, device=self.device).view(3, 1, 1)
        std = torch.tensor(STD, device=self.device).view(3, 1, 1)
        tensor = ((tensor - mean) / std).unsqueeze(0)
        logits = model(tensor)["out"]
        probability = torch.softmax(logits, dim=1)[:, TARGET_CLASS:TARGET_CLASS + 1]
        probability = F.interpolate(probability, size=(height, width), mode="bilinear", align_corners=False)
        return probability[0, 0].cpu().numpy()

    def collect(self, probability, tracker, stamp, frame_width, frame_height, threshold, smoothing):
        mask = (probability > threshold).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = MIN_AREA * frame_width * frame_height
        shapes = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            region = probability[y:y + h, x:x + w][mask[y:y + h, x:x + w] > 0]
            shapes.append((contour, area, (x, y, x + w - 1, y + h - 1), float(region.mean())))
        if shapes:
            found = sv.Detections(xyxy=np.array([s[2] for s in shapes], dtype=np.float32),
                                  confidence=np.array([s[3] for s in shapes], dtype=np.float32),
                                  class_id=np.zeros(len(shapes), dtype=int),
                                  data={"index": np.arange(len(shapes))})
        else:
            found = sv.Detections.empty()
        tracked = tracker.update(found, timestamp=stamp)
        detections = []
        if tracked.tracker_id is None or "index" not in tracked.data:
            return detections
        for index, track_id in zip(tracked.data["index"], tracked.tracker_id):
            contour, area, box, _ = shapes[int(index)]
            track_id = int(track_id) if track_id >= 0 else None
            distance = self.estimate_distance(box, frame_width, frame_height)
            if track_id is not None:
                self.track_first_seen.setdefault(track_id, stamp)
                last = self.track_distances.get(track_id)
                if last is not None and 0 < stamp - last[1] <= LOST_DELAY:
                    distance = last[0] + (1 - smoothing) * (distance - last[0])
                self.track_distances[track_id] = (distance, stamp)
            detections.append({
                "id": track_id,
                "box": box,
                "contour": contour,
                "area": area,
                "distance": distance,
            })
        return detections

    def draw(self, frame, detections, stamp):
        target = self.target_id
        if target is None:
            self.last_seen = None
            self.motion = None
            self.gauges = (None, None)
            for d in detections:
                self.draw_outline(frame, d, 2)
            return "Target: none"
        match = next((d for d in detections if d["id"] == target), None)
        if match is None:
            match = self.reacquire(frame, detections, target, stamp)
            if match is not None:
                target = match["id"]
        now = time.monotonic()
        if match is not None:
            self.update_profile(frame, target, match, stamp)
            self.last_seen = (target, match, now)
            self.gauges = self.measure(target, match, frame.shape[1], frame.shape[0], stamp)
        elif self.last_seen is not None and self.last_seen[0] == target and now - self.last_seen[2] <= LOST_DELAY:
            match = self.last_seen[1]
        if match is None:
            self.motion = None
            self.gauges = (None, None)
            self.draw_lost(frame)
            return f"Target: ID {target}  |  Lost"
        self.draw_outline(frame, match, 3)
        self.draw_arrow(frame, match)
        return f"Target: ID {target}  |  {LABEL}  |  {match['distance']:.1f} m"

    def histogram(self, frame, d):
        x1, y1, x2, y2 = d["box"]
        crop = frame[y1:y2 + 1, x1:x2 + 1]
        mask = np.zeros(crop.shape[:2], dtype=np.uint8)
        cv2.drawContours(mask, [d["contour"]], -1, 255, -1, offset=(-x1, -y1))
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], mask, HISTOGRAM_BINS, [0, 180, 0, 256])
        return cv2.normalize(hist, None, 1, 0, cv2.NORM_L1)

    def update_profile(self, frame, target, d, stamp):
        hist = self.histogram(frame, d)
        profile = self.profile
        if profile is not None and profile["id"] == target:
            hist = cv2.addWeighted(profile["hist"], 1 - HISTOGRAM_UPDATE, hist, HISTOGRAM_UPDATE, 0)
        self.profile = {"id": target, "hist": hist, "box": d["box"], "stamp": stamp}

    def reacquire(self, frame, detections, target, stamp):
        profile = self.profile
        if profile is None or profile["id"] != target:
            return None
        x1, y1, x2, y2 = profile["box"]
        width = max(x2 - x1, 1)
        center = ((x1 + x2) / 2, (y1 + y2) / 2)
        radius = width * (REACQUIRE_RADIUS + REACQUIRE_GROWTH * max(stamp - profile["stamp"], 0))
        best = None
        for d in detections:
            if d["id"] is None or d["id"] == target:
                continue
            if self.track_first_seen.get(d["id"], stamp) <= profile["stamp"]:
                continue
            bx1, by1, bx2, by2 = d["box"]
            ratio = max(bx2 - bx1, 1) / width
            if not 1 / SIZE_RATIO <= ratio <= SIZE_RATIO:
                continue
            offset = math.hypot((bx1 + bx2) / 2 - center[0], (by1 + by2) / 2 - center[1])
            if offset > radius:
                continue
            color = cv2.compareHist(profile["hist"], self.histogram(frame, d), cv2.HISTCMP_BHATTACHARYYA)
            if color > COLOR_THRESHOLD:
                continue
            score = color + offset / radius
            if best is None or score < best[0]:
                best = (score, d)
        if best is None or self.target_id != target:
            return None
        self.target_id = best[1]["id"]
        return best[1]

    def measure(self, target, d, frame_width, frame_height, stamp):
        x1, y1, x2, y2 = d["box"]
        center = self.normalize([((x1 + x2) / 2, (y1 + y2) / 2)], frame_width, frame_height)[0]
        angle = math.degrees(math.atan(center))
        if abs(angle) < 0.5:
            direction_text = "0°"
        else:
            direction_text = f"{abs(angle):.0f}° {'R' if angle > 0 else 'L'}"
        direction = (angle / MAX_ANGLE, direction_text)

        motion = self.motion
        if motion is None or motion["id"] != target or stamp <= motion["stamp"]:
            self.motion = {"id": target, "distance": d["distance"], "stamp": stamp, "speed": None}
            return direction, None
        distance = motion["distance"] + DISTANCE_SMOOTHING * (d["distance"] - motion["distance"])
        raw = (distance - motion["distance"]) / (stamp - motion["stamp"]) * 3.6
        speed = raw if motion["speed"] is None else motion["speed"] + SPEED_SMOOTHING * (raw - motion["speed"])
        self.motion = {"id": target, "distance": distance, "stamp": stamp, "speed": speed}
        return direction, (speed / MAX_SPEED, f"{speed:+.0f} km/h")

    def draw_arrow(self, frame, d):
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = d["box"]
        start = (width // 2, height - 1)
        end = ((x1 + x2) // 2, y2)
        length = max(math.hypot(end[0] - start[0], end[1] - start[1]), 1)
        thickness = max(2, width // 200)
        tip = min(0.5, max(12, width // 40) / length)
        cv2.arrowedLine(frame, start, end, ACCENT_BGR, thickness, cv2.LINE_AA, tipLength=tip)

    def draw_outline(self, frame, d, thickness):
        font = cv2.FONT_HERSHEY_SIMPLEX
        x1, y1, x2, y2 = d["box"]
        prefix = f"ID {d['id']} " if d["id"] is not None else ""
        label = f"{prefix}{LABEL} {d['distance']:.1f} m"
        cv2.drawContours(frame, [d["contour"]], -1, ACCENT_BGR, thickness, cv2.LINE_AA)
        (tw, th), _ = cv2.getTextSize(label, font, 0.6, 2)
        top = max(y1 - th - 10, 0)
        cv2.rectangle(frame, (x1, top), (x1 + tw + 8, top + th + 10), ACCENT_BGR, -1)
        cv2.putText(frame, label, (x1 + 4, top + th + 4), font, 0.6, (255, 255, 255), 2)

    def draw_lost(self, frame):
        font = cv2.FONT_HERSHEY_SIMPLEX
        label = "Lost"
        (tw, th), _ = cv2.getTextSize(label, font, 1.2, 3)
        cv2.rectangle(frame, (10, 10), (tw + 30, th + 34), ACCENT_BGR, -1)
        cv2.putText(frame, label, (20, th + 22), font, 1.2, (255, 255, 255), 3)

    def refresh(self):
        with self.frame_lock:
            frame = self.latest
            self.latest = None
        if frame is not None:
            width = max(self.view.winfo_width(), 1)
            height = max(self.view.winfo_height(), 1)
            image = Image.fromarray(frame)
            scale = min(width / image.width, height / image.height)
            size = (max(int(image.width * scale), 1), max(int(image.height * scale), 1))
            image = image.resize(size, Image.BILINEAR)
            self.photo = ImageTk.PhotoImage(image)
            self.view.configure(image=self.photo, text="")
            self.display = ((width - size[0]) / 2, (height - size[1]) / 2, scale)
        gauges = self.gauges
        if gauges != self.shown_gauges:
            self.set_gauge(self.direction_gauge, gauges[0])
            self.set_gauge(self.speed_gauge, gauges[1])
            self.shown_gauges = gauges
        if self.status_label.cget("text") != self.status:
            self.status_label.configure(text=self.status)
        self.root.after(15, self.refresh)

    def quit(self):
        self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
