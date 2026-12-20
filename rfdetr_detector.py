import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2
from PIL import Image, ImageTk

BAR = "#121212"
PANEL = "#1e1e1e"
CONTROL = "#333333"
TEXT = "#ffffff"
MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

CLASSES = {
    1: ("Person", 1.7),
    3: ("Car", 1.5),
    4: ("Motorcycle", 1.2),
    6: ("Bus", 3.0),
    8: ("Truck", 3.0),
}
THRESHOLD = 0.5
BOX_PERSON = (255, 255, 255)
BOX_VEHICLE = (0, 102, 255)
LABEL_BG = (18, 18, 18)


def estimate_distance(real_height, box_height, frame_width, fov_deg):
    if box_height <= 0:
        return None
    focal = (frame_width / 2.0) / math.tan(math.radians(fov_deg) / 2.0)
    return real_height * focal / box_height


def draw_detections(frame, detections, fov_deg):
    h, w = frame.shape[:2]
    scale = max(0.5, w / 1280.0)
    thick = max(1, int(round(2 * scale)))
    for (x1, y1, x2, y2), cid in zip(detections.xyxy, detections.class_id):
        cid = int(cid)
        if cid not in CLASSES:
            continue
        name, real_h = CLASSES[cid]
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        dist = estimate_distance(real_h, y2 - y1, w, fov_deg)
        label = f"{name} {dist:.1f} m" if dist is not None else name
        color = BOX_PERSON if cid == 1 else BOX_VEHICLE
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, thick)
        font_scale = 0.6 * scale
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thick)
        ty = y1 - 4 if y1 - th - base - 4 > 0 else y1 + th + base + 4
        cv2.rectangle(frame, (x1, ty - th - base), (x1 + tw + 6, ty + base // 2), LABEL_BG, -1)
        cv2.putText(frame, label, (x1 + 3, ty - base // 2), cv2.FONT_HERSHEY_SIMPLEX,
                    font_scale, color, thick, cv2.LINE_AA)
    return frame


class RtspOutput:
    def __init__(self, url, width, height):
        self.url = url
        self.width = width
        self.height = height
        self.proc = None

    def start(self):
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise RuntimeError("ffmpeg not found in PATH")
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{self.width}x{self.height}",
            "-use_wallclock_as_timestamps", "1",
            "-i", "-",
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
            "-pix_fmt", "yuv420p", "-g", "30",
            "-f", "rtsp", "-rtsp_transport", "tcp", self.url,
        ]
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=flags)

    def write(self, frame):
        if self.proc is None or self.proc.poll() is not None:
            err = b""
            if self.proc is not None and self.proc.stderr is not None:
                err = self.proc.stderr.read() or b""
            raise RuntimeError("RTSP output stopped: " + err.decode(errors="ignore").strip()[-200:])
        self.proc.stdin.write(frame.tobytes())

    def close(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=3)
        except Exception:
            self.proc.kill()
        self.proc = None


class DetectorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("RF-DETR Detector")
        self.configure(bg=BAR)
        self.geometry("1100x760")
        self.minsize(800, 560)
        self.blank_icon = tk.PhotoImage(width=16, height=16)
        self.iconphoto(True, self.blank_icon)

        self.model = None
        self.device = None
        self.worker = None
        self.stop_event = threading.Event()
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.messages = queue.Queue()
        self.fov = 60.0
        self.photo = None

        self.source_kind = tk.StringVar(value="file")
        self.source_value = tk.StringVar(value="")
        self.fov_var = tk.StringVar(value="60")
        self.out_enabled = tk.BooleanVar(value=False)
        self.out_url = tk.StringVar(value="rtsp://localhost:8554/live")
        self.status = tk.StringVar(value="Ready")
        self.fps_text = tk.StringVar(value="")

        self.build_ui()
        self.fov_var.trace_add("write", self.on_fov_change)
        self.source_kind.trace_add("write", self.on_source_kind)
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.dark_title_bar()
        self.after(30, self.refresh)

    def dark_title_bar(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            pass

    def button(self, parent, text, command, fg=TEXT):
        return tk.Button(parent, text=text, command=command, bg=CONTROL, fg=fg,
                         activebackground=CONTROL, activeforeground=ACCENT,
                         disabledforeground=MUTED, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=BAR,
                         highlightcolor=ACCENT, padx=12, pady=4, cursor="hand2")

    def entry(self, parent, var, width):
        return tk.Entry(parent, textvariable=var, width=width, bg=CONTROL, fg=TEXT,
                        insertbackground=TEXT, disabledbackground=CONTROL,
                        disabledforeground=MUTED, relief="flat", bd=0,
                        highlightthickness=1, highlightbackground=BAR, highlightcolor=ACCENT)

    def label(self, parent, text=None, var=None, fg=TEXT):
        return tk.Label(parent, text=text, textvariable=var, bg=BAR, fg=fg)

    def build_ui(self):
        header = tk.Frame(self, bg=BAR)
        header.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(header, text="RF-DETR Detector", bg=BAR, fg=ACCENT,
                 font=("Segoe UI", 14, "bold")).pack(side="left")

        src = tk.Frame(self, bg=BAR)
        src.pack(fill="x", padx=10, pady=4)
        self.label(src, "Source").pack(side="left", padx=(0, 8))
        for text, value in (("File", "file"), ("Camera", "camera"), ("RTSP", "rtsp")):
            tk.Radiobutton(src, text=text, value=value, variable=self.source_kind,
                           bg=BAR, fg=TEXT, selectcolor=CONTROL, activebackground=BAR,
                           activeforeground=ACCENT, highlightthickness=0, bd=0,
                           cursor="hand2").pack(side="left", padx=4)
        self.source_entry = self.entry(src, self.source_value, 60)
        self.source_entry.pack(side="left", padx=8, fill="x", expand=True, ipady=3)
        self.browse_btn = self.button(src, "Browse", self.browse)
        self.browse_btn.pack(side="left")

        opts = tk.Frame(self, bg=BAR)
        opts.pack(fill="x", padx=10, pady=4)
        self.label(opts, "Camera FOV (°)").pack(side="left")
        self.fov_entry = self.entry(opts, self.fov_var, 6)
        self.fov_entry.pack(side="left", padx=(6, 20), ipady=3)
        tk.Checkbutton(opts, text="RTSP output", variable=self.out_enabled,
                       bg=BAR, fg=TEXT, selectcolor=CONTROL, activebackground=BAR,
                       activeforeground=ACCENT, highlightthickness=0, bd=0,
                       cursor="hand2").pack(side="left")
        self.out_entry = self.entry(opts, self.out_url, 34)
        self.out_entry.pack(side="left", padx=8, ipady=3)
        self.quit_btn = self.button(opts, "Quit", self.quit_app, fg=DANGER)
        self.quit_btn.pack(side="right")
        self.stop_btn = self.button(opts, "Stop", self.stop)
        self.stop_btn.pack(side="right", padx=6)
        self.start_btn = self.button(opts, "Start", self.start)
        self.start_btn.pack(side="right")
        self.stop_btn.config(state="disabled")

        body = tk.Frame(self, bg=BAR)
        body.pack(fill="both", expand=True, padx=10, pady=6)
        self.video = tk.Label(body, bg=PANEL, fg=ACCENT, text="Select a source and press Start",
                              font=("Segoe UI", 12), highlightthickness=1,
                              highlightbackground=BAR, bd=0)
        self.video.pack(fill="both", expand=True)

        bar = tk.Frame(self, bg=BAR)
        bar.pack(fill="x", padx=10, pady=(0, 8))
        tk.Label(bar, textvariable=self.status, bg=BAR, fg=MUTED, anchor="w").pack(
            side="left", fill="x", expand=True)
        tk.Label(bar, textvariable=self.fps_text, bg=BAR, fg=MUTED).pack(side="right")

    def on_source_kind(self, *_):
        kind = self.source_kind.get()
        self.browse_btn.config(state="normal" if kind == "file" else "disabled")
        if kind == "camera" and not self.source_value.get().strip().isdigit():
            self.source_value.set("0")
        elif kind == "rtsp" and not self.source_value.get().startswith("rtsp://"):
            self.source_value.set("rtsp://")
        elif kind == "file" and (self.source_value.get().isdigit()
                                 or self.source_value.get().startswith("rtsp://")):
            self.source_value.set("")

    def on_fov_change(self, *_):
        try:
            value = float(self.fov_var.get())
        except ValueError:
            self.fov_entry.config(fg=DANGER)
            return
        if 10 <= value <= 170:
            self.fov = value
            self.fov_entry.config(fg=TEXT)
        else:
            self.fov_entry.config(fg=DANGER)

    def browse(self):
        path = filedialog.askopenfilename(
            title="Open video",
            filetypes=[("Video", "*.mp4 *.avi *.mov *.mkv *.wmv *.gif"), ("All files", "*.*")])
        if path:
            self.source_value.set(path)

    def resolve_source(self):
        kind = self.source_kind.get()
        value = self.source_value.get().strip()
        if kind == "camera":
            if not value.isdigit():
                raise ValueError("Camera index must be a number (0, 1, ...)")
            return int(value), False
        if kind == "rtsp":
            if not value.lower().startswith("rtsp://") or len(value) <= 7:
                raise ValueError("Enter an RTSP URL (rtsp://...)")
            return value, False
        if not value or not os.path.isfile(value):
            raise ValueError("Video file not found")
        return value, True

    def set_running(self, running):
        state = "disabled" if running else "normal"
        self.start_btn.config(state=state)
        self.stop_btn.config(state="normal" if running else "disabled")
        self.source_entry.config(state=state)
        self.out_entry.config(state=state)
        self.browse_btn.config(state="normal" if not running and self.source_kind.get() == "file"
                               else "disabled")

    def start(self):
        try:
            source, is_file = self.resolve_source()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        out_url = self.out_url.get().strip() if self.out_enabled.get() else None
        if out_url is not None and not out_url.lower().startswith("rtsp://"):
            self.status.set("RTSP output URL must start with rtsp://")
            return
        self.stop_event.clear()
        self.set_running(True)
        self.worker = threading.Thread(target=self.run, args=(source, is_file, out_url),
                                       daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.status.set("Stopping...")

    def load_model(self):
        if self.model is None:
            self.messages.put(("status", "Loading RF-DETR model..."))
            import torch
            from rfdetr import RFDETRMedium
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            self.model = RFDETRMedium(device=self.device)
        return self.model

    def run(self, source, is_file, out_url):
        cap = None
        output = None
        try:
            model = self.load_model()
            self.messages.put(("status", "Opening source..."))
            cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG) if isinstance(source, str) \
                else cv2.VideoCapture(source)
            if not cap.isOpened():
                raise RuntimeError("Cannot open source")
            src_fps = cap.get(cv2.CAP_PROP_FPS)
            frame_time = 1.0 / src_fps if is_file and 1 <= src_fps <= 120 else 0.0
            device_name = "GPU (CUDA)" if self.device == "cuda" else "CPU"
            status = f"Running on {device_name}"
            if out_url:
                status += f" | RTSP output: {out_url}"
            self.messages.put(("status", status))
            last = time.perf_counter()
            smooth_fps = 0.0
            while not self.stop_event.is_set():
                t0 = time.perf_counter()
                ok, frame = cap.read()
                if not ok:
                    self.messages.put(("status", "End of video" if is_file else "Source disconnected"))
                    break
                detections = model.predict(frame[:, :, ::-1].copy(), threshold=THRESHOLD,
                                           include_source_image=False)
                draw_detections(frame, detections, self.fov)
                if out_url:
                    if output is None:
                        output = RtspOutput(out_url, frame.shape[1], frame.shape[0])
                        output.start()
                    try:
                        output.write(frame)
                    except (RuntimeError, OSError) as exc:
                        self.messages.put(("status", f"RTSP output error: {exc}"))
                        output.close()
                        output = None
                        out_url = None
                with self.frame_lock:
                    self.latest_frame = frame
                now = time.perf_counter()
                inst = 1.0 / max(now - last, 1e-6)
                smooth_fps = inst if smooth_fps == 0 else smooth_fps * 0.9 + inst * 0.1
                last = now
                self.messages.put(("fps", f"{smooth_fps:.1f} FPS"))
                wait = frame_time - (time.perf_counter() - t0)
                if wait > 0:
                    time.sleep(wait)
            else:
                self.messages.put(("status", "Stopped"))
        except Exception as exc:
            self.messages.put(("status", f"Error: {exc}"))
        finally:
            if cap is not None:
                cap.release()
            if output is not None:
                output.close()
            self.messages.put(("done", None))

    def refresh(self):
        while True:
            try:
                kind, value = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                self.status.set(value)
            elif kind == "fps":
                self.fps_text.set(value)
            elif kind == "done":
                self.set_running(False)
                self.fps_text.set("")
        with self.frame_lock:
            frame = self.latest_frame
            self.latest_frame = None
        if frame is not None:
            self.show(frame)
        self.after(30, self.refresh)

    def show(self, frame):
        pw = max(self.video.winfo_width() - 2, 1)
        ph = max(self.video.winfo_height() - 2, 1)
        h, w = frame.shape[:2]
        scale = min(pw / w, ph / h)
        nw, nh = max(int(w * scale), 1), max(int(h * scale), 1)
        resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        image = Image.fromarray(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB))
        self.photo = ImageTk.PhotoImage(image)
        self.video.config(image=self.photo, text="")

    def quit_app(self):
        self.stop_event.set()
        if self.worker is not None and self.worker.is_alive():
            self.worker.join(timeout=3)
        self.destroy()


if __name__ == "__main__":
    DetectorApp().mainloop()
