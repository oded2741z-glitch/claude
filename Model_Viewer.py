import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import numpy as np
from PIL import Image, ImageTk

try:
    import torch
    import torch.nn.functional as F
    import torchvision.transforms.functional as TF
    from torchvision.models import segmentation
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

BG_BAR = "#121212"
BG_PANEL = "#1e1e1e"
BG_BUTTON = "#333333"
FG_TEXT = "#ffffff"
FG_MUTED = "#888888"
ACCENT = "#ff6600"
DANGER = "#ff0000"

CONF = 0.5
ALPHA = 0.5
MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]
IMG_EXTS = (".png", ".jpg", ".jpeg", ".bmp")
MASK_COLORS = [
    (224, 122, 95), (129, 178, 154), (242, 204, 143), (61, 133, 198), (224, 74, 63),
    (56, 147, 121), (171, 120, 214), (255, 107, 0), (100, 200, 230), (230, 230, 90),
]
PALETTE = np.zeros((256, 3), dtype=np.float32)
for _i in range(1, 256):
    PALETTE[_i] = MASK_COLORS[(_i - 1) % len(MASK_COLORS)]


def build_model(arch, num_classes):
    if arch == "DeepLabV3 MobileNetV3":
        builder = segmentation.deeplabv3_mobilenet_v3_large
    else:
        builder = segmentation.deeplabv3_resnet50
    model = builder(weights=None, weights_backbone=None)
    model.aux_classifier = None
    model.classifier[4] = torch.nn.Conv2d(model.classifier[4].in_channels, num_classes, kernel_size=1)
    return model


def predict(model, img, size, device):
    w, h = img.size
    x = TF.normalize(TF.to_tensor(img.resize((size, size), Image.BILINEAR)), MEAN, STD)
    with torch.no_grad():
        logits = model(x.unsqueeze(0).to(device))["out"]
        logits = F.interpolate(logits, size=(h, w), mode="bilinear", align_corners=False)
        score, pred = torch.softmax(logits, dim=1)[0].max(dim=0)
        pred[score < CONF] = 0
    return pred.cpu().numpy().astype(np.uint8)


class ModelViewerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Model Viewer")
        self.root.geometry("1200x800")
        self.root.minsize(800, 550)
        self.root.configure(bg=BG_BAR)
        self.icon = tk.PhotoImage(width=16, height=16)
        self.root.iconphoto(True, self.icon)

        self.device = None
        if HAS_TORCH:
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model = None
        self.classes = []
        self.img_size = 512
        self.image_paths = []
        self.index = -1
        self.current_img = None
        self.current_pred = None
        self.photo = None
        self.job = 0
        self.resize_job = None
        self.lock = threading.Lock()
        self.results = queue.Queue()

        self.build_ui()
        self.set_dark_title_bar()
        self.update_legend(None)
        self.poll_results()

        if not HAS_TORCH:
            self.set_status("PyTorch not found")
            messagebox.showerror(
                "PyTorch Missing",
                "PyTorch was not found.\nRun this program with the environment's Python:\nvenv\\Scripts\\python.exe Model_Viewer.py",
            )
        else:
            self.set_status(f"Device: {self.device.type}")

    def set_dark_title_bar(self):
        if os.name != "nt":
            return
        try:
            import ctypes
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(1)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                    break
        except Exception:
            pass

    def make_button(self, parent, text, command, bg=BG_BUTTON):
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=FG_TEXT,
            activebackground=bg, activeforeground=FG_TEXT, relief="flat",
            borderwidth=0, highlightthickness=0, padx=14, pady=5,
            font=("Segoe UI", 10), cursor="hand2",
        )

    def build_ui(self):
        top = tk.Frame(self.root, bg=BG_BAR)
        top.pack(side=tk.TOP, fill=tk.X)
        tk.Label(top, text="Model Viewer", bg=BG_BAR, fg=ACCENT, font=("Segoe UI", 13, "bold")).pack(side=tk.LEFT, padx=12, pady=8)
        self.make_button(top, "Quit", self.root.destroy, bg=DANGER).pack(side=tk.RIGHT, padx=10, pady=8)

        tools = tk.Frame(self.root, bg=BG_BAR)
        tools.pack(side=tk.TOP, fill=tk.X)
        self.make_button(tools, "Select Model", self.select_model).pack(side=tk.LEFT, padx=(10, 4), pady=(0, 8))
        self.model_lbl = tk.Label(tools, text="No model", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10))
        self.model_lbl.pack(side=tk.LEFT, padx=(4, 20), pady=(0, 8))
        self.make_button(tools, "Select Folder", self.select_folder).pack(side=tk.LEFT, padx=4, pady=(0, 8))
        self.folder_lbl = tk.Label(tools, text="No folder", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10))
        self.folder_lbl.pack(side=tk.LEFT, padx=4, pady=(0, 8))

        bottom = tk.Frame(self.root, bg=BG_BAR)
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        self.make_button(bottom, "Prev", self.prev_image).pack(side=tk.LEFT, padx=(10, 4), pady=8)
        self.make_button(bottom, "Next", self.next_image).pack(side=tk.LEFT, padx=4, pady=8)
        self.counter_lbl = tk.Label(bottom, text="0 / 0", bg=BG_BAR, fg=FG_TEXT, font=("Segoe UI", 10, "bold"))
        self.counter_lbl.pack(side=tk.LEFT, padx=12)
        self.file_lbl = tk.Label(bottom, text="", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10))
        self.file_lbl.pack(side=tk.LEFT, padx=4)
        self.status_lbl = tk.Label(bottom, text="", bg=BG_BAR, fg=FG_MUTED, font=("Segoe UI", 10))
        self.status_lbl.pack(side=tk.RIGHT, padx=12)

        body = tk.Frame(self.root, bg=BG_BAR)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10)

        side = tk.Frame(body, bg=BG_PANEL, width=230, highlightthickness=1, highlightbackground=BG_BAR)
        side.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        side.pack_propagate(False)
        tk.Label(side, text="Classes", bg=BG_PANEL, fg=FG_TEXT, font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, padx=12, pady=(12, 8))
        self.legend = tk.Frame(side, bg=BG_PANEL)
        self.legend.pack(fill=tk.X, padx=12)

        self.canvas = tk.Canvas(body, bg=BG_PANEL, highlightthickness=1, highlightbackground=BG_BAR, borderwidth=0)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", self.on_resize)

    def poll_results(self):
        while True:
            try:
                callback = self.results.get_nowait()
            except queue.Empty:
                break
            callback()
        self.root.after(50, self.poll_results)

    def set_status(self, text):
        self.status_lbl.config(text=text)

    def update_legend(self, pred):
        for widget in self.legend.winfo_children():
            widget.destroy()
        if not self.classes:
            tk.Label(self.legend, text="No model loaded", bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(anchor=tk.W)
            return
        for i, name in enumerate(self.classes, start=1):
            row = tk.Frame(self.legend, bg=BG_PANEL)
            row.pack(fill=tk.X, pady=3)
            r, g, b = MASK_COLORS[(i - 1) % len(MASK_COLORS)]
            tk.Frame(row, bg="#%02x%02x%02x" % (r, g, b), width=14, height=14).pack(side=tk.LEFT)
            tk.Label(row, text=name, bg=BG_PANEL, fg=FG_TEXT, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=8)
            if pred is not None:
                pct = 100.0 * np.count_nonzero(pred == i) / pred.size
                tk.Label(row, text="%.1f%%" % pct, bg=BG_PANEL, fg=FG_MUTED, font=("Segoe UI", 10)).pack(side=tk.RIGHT)

    def select_model(self):
        if not HAS_TORCH:
            messagebox.showerror("PyTorch Missing", "PyTorch was not found.\nRun this program with the environment's Python.")
            return
        path = filedialog.askopenfilename(title="Select Trained Model", filetypes=[("PyTorch Model", "*.pth")])
        if not path:
            return
        self.set_status("Loading model...")
        threading.Thread(target=self.load_model_thread, args=(path,), daemon=True).start()

    def load_model_thread(self, path):
        try:
            ckpt = torch.load(path, map_location="cpu")
            classes = list(ckpt.get("classes", []))
            model = build_model(ckpt.get("arch", "DeepLabV3 ResNet-50"), len(classes) + 1)
            model.load_state_dict(ckpt["model_state"])
            model.to(self.device).eval()
            size = int(ckpt.get("img_size", 512))
        except Exception as e:
            msg = f"Could not load model:\n{e}"
            self.results.put(lambda: self.on_model_error(msg))
            return
        self.results.put(lambda: self.on_model_loaded(path, model, classes, size))

    def on_model_error(self, msg):
        self.set_status("Model load failed")
        messagebox.showerror("Model Error", msg)

    def on_model_loaded(self, path, model, classes, size):
        self.model = model
        self.classes = classes
        self.img_size = size
        self.model_lbl.config(text=os.path.basename(path))
        self.set_status(f"Model loaded ({self.device.type})")
        self.update_legend(None)
        if self.image_paths:
            self.show_current()

    def select_folder(self):
        folder = filedialog.askdirectory(title="Select Image Folder")
        if not folder:
            return
        paths = [
            os.path.join(folder, f) for f in sorted(os.listdir(folder))
            if f.lower().endswith(IMG_EXTS)
        ]
        self.folder_lbl.config(text=folder)
        self.image_paths = paths
        self.index = 0 if paths else -1
        if not paths:
            self.set_status("No images in folder")
        self.show_current()

    def show_current(self):
        self.job += 1
        if not (0 <= self.index < len(self.image_paths)):
            self.current_img = None
            self.current_pred = None
            self.counter_lbl.config(text="0 / 0")
            self.file_lbl.config(text="")
            self.render()
            self.update_legend(None)
            return
        path = self.image_paths[self.index]
        self.counter_lbl.config(text=f"{self.index + 1} / {len(self.image_paths)}")
        self.file_lbl.config(text=os.path.basename(path))
        try:
            with Image.open(path) as im:
                img = im.convert("RGB")
        except Exception as e:
            self.current_img = None
            self.current_pred = None
            self.render()
            self.update_legend(None)
            self.set_status(f"Cannot open image: {e}")
            return
        self.current_img = img
        self.current_pred = None
        self.render()
        self.update_legend(None)
        if self.model is None:
            self.set_status("Select a model to see predictions")
            return
        self.set_status("Processing...")
        threading.Thread(target=self.predict_thread, args=(self.job, self.model, img), daemon=True).start()

    def predict_thread(self, job, model, img):
        try:
            with self.lock:
                pred = predict(model, img, self.img_size, self.device)
        except Exception as e:
            msg = f"Prediction failed: {e}"
            self.results.put(lambda: self.set_status(msg))
            return
        self.results.put(lambda: self.on_prediction(job, pred))

    def on_prediction(self, job, pred):
        if job != self.job:
            return
        self.current_pred = pred
        self.render()
        self.update_legend(pred)
        self.set_status(f"Done ({self.device.type})")

    def render(self):
        self.canvas.delete("all")
        if self.current_img is None:
            return
        cw = max(self.canvas.winfo_width(), 50)
        ch = max(self.canvas.winfo_height(), 50)
        w, h = self.current_img.size
        scale = min(cw / w, ch / h)
        dw, dh = max(1, int(w * scale)), max(1, int(h * scale))
        disp = self.current_img.resize((dw, dh), Image.BILINEAR)
        if self.current_pred is not None and self.current_pred.any():
            small = np.array(Image.fromarray(self.current_pred).resize((dw, dh), Image.NEAREST))
            arr = np.array(disp, dtype=np.float32)
            sel = small > 0
            arr[sel] = arr[sel] * (1 - ALPHA) + PALETTE[small[sel]] * ALPHA
            disp = Image.fromarray(arr.astype(np.uint8))
        self.photo = ImageTk.PhotoImage(disp)
        self.canvas.create_image(cw // 2, ch // 2, image=self.photo, anchor=tk.CENTER)

    def on_resize(self, event=None):
        if self.resize_job is not None:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(80, self.on_resize_done)

    def on_resize_done(self):
        self.resize_job = None
        self.render()

    def prev_image(self):
        if self.image_paths and self.index > 0:
            self.index -= 1
            self.show_current()

    def next_image(self):
        if self.image_paths and self.index < len(self.image_paths) - 1:
            self.index += 1
            self.show_current()


def main():
    root = tk.Tk()
    ModelViewerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
