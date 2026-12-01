import math
import os
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog
import cv2
from PIL import Image, ImageTk
from ultralytics import YOLO

BAR = "#121212"
PANEL = "#1e1e1e"
BUTTON = "#333333"
TEXT = "#ffffff"
MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

ACCENT_BGR = (0, 102, 255)
MODEL_FILE = "yolo26n.pt"
CLASSES = {"Car": [2], "Truck": [7], "Both": [2, 7]}
NAMES = {2: "Car", 7: "Truck"}
WIDTHS = {2: 1.8, 7: 2.5}
CONFIDENCE = 0.35
DEFAULT_FOV = 100
LOST_DELAY = 1.0

TRACKER_CONFIG = """tracker_type: botsort
track_high_thresh: 0.25
track_low_thresh: 0.1
new_track_thresh: 0.25
track_buffer: 300
match_thresh: 0.8
fuse_score: True
gmc_method: none
proximity_thresh: 0.5
appearance_thresh: 0.8
with_reid: True
model: auto
"""


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Car Detector")
        self.root.geometry("1100x760")
        self.root.minsize(760, 520)
        self.root.configure(bg=BAR)
        self.icon = tk.PhotoImage(width=16, height=16)
        self.root.iconphoto(True, self.icon)

        self.tracker_file = os.path.join(tempfile.gettempdir(), "car_detector_botsort.yaml")
        with open(self.tracker_file, "w") as file:
            file.write(TRACKER_CONFIG)

        self.model = None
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
        self.selected = "Both"
        self.fov = DEFAULT_FOV
        self.status = "Loading model..."
        self.mode = tk.StringVar(value=self.selected)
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

        tk.Label(toolbar, text="Detect:", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(20, 6))
        for name in CLASSES:
            tk.Radiobutton(toolbar, text=name, value=name, variable=self.mode,
                           command=self.change_mode, indicatoron=0,
                           bg=BUTTON, fg=TEXT, selectcolor=ACCENT,
                           activebackground=BUTTON, activeforeground=ACCENT,
                           relief=tk.FLAT, offrelief=tk.FLAT, bd=0,
                           highlightthickness=1, highlightbackground=BAR,
                           font=("Segoe UI", 10), padx=12, pady=4,
                           cursor="hand2").pack(side=tk.LEFT, padx=2)

        tk.Button(toolbar, text="Quit", command=self.quit, bg=DANGER, fg=TEXT,
                  activebackground=DANGER, activeforeground=TEXT,
                  relief=tk.FLAT, bd=0, highlightthickness=1, highlightbackground=BAR,
                  font=("Segoe UI", 10), padx=12, pady=4,
                  cursor="hand2").pack(side=tk.RIGHT, padx=2)

        trackbar = tk.Frame(self.root, bg=BAR)
        trackbar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(0, 8))

        tk.Label(trackbar, text="Target:", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 6))
        self.make_button(trackbar, "Nearest", self.select_nearest).pack(side=tk.LEFT, padx=2)
        self.make_button(trackbar, "Release", self.release_target).pack(side=tk.LEFT, padx=2)
        tk.Label(trackbar, text="Click a vehicle to track it", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(10, 0))

        tk.Spinbox(trackbar, from_=30, to=170, increment=5, width=5,
                   textvariable=self.fov_var, bg=BUTTON, fg=TEXT,
                   buttonbackground=BUTTON, insertbackground=TEXT,
                   relief=tk.FLAT, bd=0, highlightthickness=1,
                   highlightbackground=BAR, highlightcolor=ACCENT,
                   font=("Segoe UI", 10)).pack(side=tk.RIGHT, padx=2, ipady=3)
        tk.Label(trackbar, text="Camera FOV (deg):", bg=BAR, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side=tk.RIGHT, padx=(0, 6))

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

    def make_button(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, bg=BUTTON, fg=TEXT,
                         activebackground=BUTTON, activeforeground=ACCENT,
                         relief=tk.FLAT, bd=0, highlightthickness=1, highlightbackground=BAR,
                         font=("Segoe UI", 10), padx=12, pady=4, cursor="hand2")

    def dark_title_bar(self):
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
                if result == 0:
                    break
        except Exception:
            pass

    def load_model(self):
        self.get_model()
        if self.worker is None:
            self.status = "Ready"

    def get_model(self):
        with self.model_lock:
            if self.model is None:
                self.model = YOLO(MODEL_FILE)
            return self.model

    def change_mode(self):
        self.selected = self.mode.get()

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

    def click(self, event):
        if self.display is None:
            return
        offset_x, offset_y, scale = self.display
        x = (event.x - offset_x) / scale
        y = (event.y - offset_y) / scale
        with self.frame_lock:
            hits = [d for d in self.detections if d["id"] is not None
                    and d["box"][0] <= x <= d["box"][2] and d["box"][1] <= y <= d["box"][3]]
        if hits:
            hit = min(hits, key=lambda d: (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]))
            self.target_id = hit["id"]

    def estimate_distance(self, cls, box_width, frame_width):
        focal = (frame_width / 2) / math.tan(math.radians(self.fov) / 2)
        return WIDTHS.get(cls, 1.8) * focal / max(box_width, 1)

    def run(self, source, name):
        capture = cv2.VideoCapture(source)
        if not capture.isOpened():
            self.status = f"Cannot open {name}"
            return
        self.get_model()
        model = YOLO(MODEL_FILE)
        while not self.stop_event.is_set():
            ok, frame = capture.read()
            if not ok:
                break
            selected = self.selected
            result = model.track(frame, classes=CLASSES[selected], conf=CONFIDENCE,
                                 agnostic_nms=True, tracker=self.tracker_file,
                                 persist=True, verbose=False)[0]
            detections = self.collect(result, frame.shape[1])
            info = self.draw(frame, detections)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            with self.frame_lock:
                self.latest = rgb
                self.detections = detections
            self.status = f"{name}  |  Detect: {selected}  |  Found: {len(detections)}  |  {info}"
        capture.release()
        self.status = f"{name}  |  Stopped" if self.stop_event.is_set() else f"{name}  |  Finished"

    def collect(self, result, frame_width):
        detections = []
        boxes = result.boxes
        ids = boxes.id.int().tolist() if boxes.id is not None else [None] * len(boxes)
        for box, track_id in zip(boxes, ids):
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            cls = int(box.cls[0])
            detections.append({
                "id": track_id,
                "cls": cls,
                "box": (x1, y1, x2, y2),
                "distance": self.estimate_distance(cls, x2 - x1, frame_width),
            })
        return detections

    def draw(self, frame, detections):
        target = self.target_id
        if target is None:
            self.last_seen = None
            for d in detections:
                self.draw_box(frame, d, 2)
            return "Target: none"
        match = next((d for d in detections if d["id"] == target), None)
        now = time.monotonic()
        if match is not None:
            self.last_seen = (target, match, now)
        elif self.last_seen is not None and self.last_seen[0] == target and now - self.last_seen[2] <= LOST_DELAY:
            match = self.last_seen[1]
        if match is None:
            self.draw_lost(frame)
            return f"Target: ID {target}  |  Lost"
        self.draw_box(frame, match, 3)
        self.draw_arrow(frame, match)
        return f"Target: ID {target}  |  {NAMES.get(match['cls'], 'Object')}  |  {match['distance']:.1f} m"

    def draw_arrow(self, frame, d):
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = d["box"]
        start = (width // 2, height - 1)
        end = ((x1 + x2) // 2, y2)
        length = max(math.hypot(end[0] - start[0], end[1] - start[1]), 1)
        thickness = max(2, width // 200)
        tip = min(0.5, max(12, width // 40) / length)
        cv2.arrowedLine(frame, start, end, ACCENT_BGR, thickness, cv2.LINE_AA, tipLength=tip)

    def draw_box(self, frame, d, thickness):
        font = cv2.FONT_HERSHEY_SIMPLEX
        x1, y1, x2, y2 = d["box"]
        name = NAMES.get(d["cls"], "Object")
        prefix = f"ID {d['id']} " if d["id"] is not None else ""
        label = f"{prefix}{name} {d['distance']:.1f} m"
        cv2.rectangle(frame, (x1, y1), (x2, y2), ACCENT_BGR, thickness)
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
