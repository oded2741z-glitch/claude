import os
import sys
import queue
import threading
import tkinter as tk
from tkinter import filedialog

import cv2
import numpy as np
from PIL import Image, ImageTk

BG_BAR = "#121212"
BG_PANEL = "#1e1e1e"
BG_BUTTON = "#333333"
FG_TEXT = "#ffffff"
FG_MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

TARGET_CLASSES = {"car": "Car", "truck": "Truck"}
BOX_COLORS = {"car": (255, 102, 0), "truck": (255, 255, 255)}
THRESHOLD = 0.5


class VehicleDetectorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Vehicle Detector")
        self.root.configure(bg=BG_BAR)
        self.root.geometry("1100x720")
        self.root.minsize(640, 420)
        self._set_blank_icon()

        self.model = None
        self.class_names = None
        self.video_path = None
        self.running = False
        self.worker = None
        self.frames = queue.Queue(maxsize=2)
        self.photo = None

        self._build_ui()
        self.root.update_idletasks()
        self._dark_title_bar()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(30, self._poll_frames)

    def _set_blank_icon(self):
        icon = tk.PhotoImage(width=16, height=16)
        icon.put(BG_BAR, to=(0, 0, 16, 16))
        self.root.iconphoto(True, icon)
        self._icon = icon

    def _dark_title_bar(self):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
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
            toolbar, text="Vehicle Detector", bg=BG_BAR, fg=ACCENT,
            font=("Segoe UI", 13, "bold"),
        ).pack(side="left", padx=(0, 16))

        self.open_btn = self._button(toolbar, "Open Video", self.open_video)
        self.open_btn.pack(side="left", padx=4)
        self.start_btn = self._button(toolbar, "Start", self.start)
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = self._button(toolbar, "Stop", self.stop)
        self.stop_btn.pack(side="left", padx=4)
        self._button(toolbar, "Quit", self.quit, fg=DANGER).pack(side="right", padx=4)

        self.canvas = tk.Canvas(
            self.root, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR,
        )
        self.canvas.pack(side="top", fill="both", expand=True, padx=8)
        self.canvas.bind("<Configure>", lambda e: self._draw_prompt() if self.photo is None else None)

        status = tk.Frame(self.root, bg=BG_BAR)
        status.pack(side="bottom", fill="x", padx=8, pady=6)
        self.file_label = tk.Label(status, text="No file selected", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 9))
        self.file_label.pack(side="left")
        self.count_label = tk.Label(status, text="", bg=BG_BAR, fg=FG_TEXT, font=("Segoe UI", 10))
        self.count_label.pack(side="right")

        self._update_buttons()

    def _draw_prompt(self):
        self.canvas.delete("all")
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.create_text(
            w // 2, h // 2, text="Open a video file to begin",
            fill=ACCENT, font=("Segoe UI", 14),
        )

    def _update_buttons(self):
        self.open_btn.config(state="disabled" if self.running else "normal")
        self.start_btn.config(state="normal" if self.video_path and not self.running else "disabled")
        self.stop_btn.config(state="normal" if self.running else "disabled")

    def open_video(self):
        path = filedialog.askopenfilename(
            title="Select video",
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.wmv *.m4v"), ("All files", "*.*")],
        )
        if not path:
            return
        self.video_path = path
        self.file_label.config(text=os.path.basename(path), fg=FG_TEXT)
        self.count_label.config(text="")
        cap = cv2.VideoCapture(path)
        ok, frame = cap.read()
        cap.release()
        if ok:
            self._show_frame(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        else:
            self.file_label.config(text="Could not read video", fg=DANGER)
            self.video_path = None
        self._update_buttons()

    def start(self):
        if not self.video_path or self.running:
            return
        self.running = True
        self._update_buttons()
        self.worker = threading.Thread(target=self._process_video, args=(self.video_path,), daemon=True)
        self.worker.start()

    def stop(self):
        self.running = False
        self._update_buttons()

    def quit(self):
        self.running = False
        self.root.destroy()

    def _load_model(self):
        if self.model is None:
            self._post(None, "Loading RF-DETR model...")
            os.environ["RF_HOME"] = os.path.dirname(os.path.abspath(__file__))
            from rfdetr import RFDETRMedium
            from rfdetr.assets.coco_classes import COCO_CLASSES
            self.model = RFDETRMedium()
            self.class_names = COCO_CLASSES

    def _process_video(self, path):
        try:
            self._load_model()
        except Exception as exc:
            self._post(None, f"Model error: {exc}")
            self.running = False
            return

        cap = cv2.VideoCapture(path)
        while self.running:
            ok, frame = cap.read()
            if not ok:
                break
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            detections = self.model.predict(Image.fromarray(rgb), threshold=THRESHOLD, include_source_image=False)
            counts = {key: 0 for key in TARGET_CLASSES}
            for box, class_id, conf in zip(detections.xyxy, detections.class_id, detections.confidence):
                name = self.class_names.get(int(class_id), "")
                if name not in TARGET_CLASSES:
                    continue
                counts[name] += 1
                self._draw_box(rgb, box, f"{TARGET_CLASSES[name]} {conf:.2f}", BOX_COLORS[name])
            text = "   ".join(f"{TARGET_CLASSES[k]}s: {v}" for k, v in counts.items())
            self._post(rgb, text)
        cap.release()
        self.running = False
        self.root.after(0, self._update_buttons)

    @staticmethod
    def _draw_box(img, box, label, color):
        x1, y1, x2, y2 = map(int, box)
        thickness = max(2, img.shape[1] // 500)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, thickness)
        scale = max(0.5, img.shape[1] / 1600)
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        ty = max(y1, th + base + 4)
        cv2.rectangle(img, (x1, ty - th - base - 4), (x1 + tw + 6, ty), color, -1)
        cv2.putText(img, label, (x1 + 3, ty - base - 2), cv2.FONT_HERSHEY_SIMPLEX, scale, (18, 18, 18), 1, cv2.LINE_AA)

    def _post(self, frame, text):
        try:
            if self.frames.full():
                self.frames.get_nowait()
            self.frames.put_nowait((frame, text))
        except queue.Empty:
            pass

    def _poll_frames(self):
        try:
            frame, text = self.frames.get_nowait()
            if frame is not None:
                self._show_frame(frame)
            self.count_label.config(text=text)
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
        self.photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(cw // 2, ch // 2, image=self.photo, anchor="center")


def main():
    root = tk.Tk()
    VehicleDetectorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
