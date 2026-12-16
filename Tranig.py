import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
import subprocess
import os
import sys
import threading
import random
import shutil
import webbrowser
import json
import base64
import urllib.request
import urllib.error
import tempfile
from io import BytesIO
from datetime import datetime

try:
    from PIL import Image, ImageTk, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    import cv2
except ImportError:
    cv2 = None

MASK_COLORS = [
    (224, 122, 95), (129, 178, 154), (242, 204, 143), (61, 133, 198), (224, 74, 63),
    (56, 147, 121), (171, 120, 214), (255, 107, 0), (100, 200, 230), (230, 230, 90),
]
MASK_PALETTE = [0, 0, 0] + [c for i in range(255) for c in MASK_COLORS[i % len(MASK_COLORS)]]
MASK_ALPHA_LUT = [0] + [110] * 255
IMG_EXTS = (".png", ".jpg", ".jpeg")
TOOLS = ["Brush", "Eraser", "Polygon", "SAM Box"]
ARCHS = ["DeepLabV3 ResNet-50", "DeepLabV3 MobileNetV3"]
CUDA_VERSIONS = ["cu128", "cu126", "cu124", "cu121", "cu118", "cpu"]
GEMINI_MODELS = [
    "gemini-3.0-flash",
    "gemini-3.1-pro-preview",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
]
GEMINI_SHAPES = ["Gemini + SAM", "Polygon", "Box"]
SHOW_KEY_PASSWORD = "1234"  # Password required to reveal the API key

# Split URLs so chat copy-paste never mangles them with markdown links
PYTORCH_WHL_BASE = "https://" + "download.pytorch.org/whl"
GEMINI_API_BASE = "https://" + "generativelanguage.googleapis.com/v1beta/models"


class MaskEditor:
    def __init__(self, app, tag_var, tool_var, brush_var, default_tags):
        self.app = app
        self.tag_var = tag_var
        self.tool_var = tool_var
        self.brush_var = brush_var
        self.default_tags = list(default_tags)
        self.tags = list(default_tags)
        self.tag_colors = {}
        self.color_buttons = []
        self.folder = None
        self.image_paths = []
        self.index = -1
        self.base = None
        self.mask = None
        self.views = []
        self.tag_combos = []
        self.tool_buttons = []
        self.stroke_view = None
        self.stroke_value = 0
        self.last_pt = None
        self.poly_view = None
        self.poly_pts = []
        self.sam_box_view = None
        self.sam_box_start = None
        self.sam_box_curr = None
        self.render_job = None
        self.tag_var.trace_add("write", lambda *args: self.update_color_buttons())

    def add_view(self, canvas, counter_lbl, default_size):
        view = {"canvas": canvas, "counter": counter_lbl, "default": default_size,
                "scale": (1.0, 1.0), "cache": None, "photo": None, "cfg_job": None,
                "cursor_pos": None}
        self.views.append(view)
        canvas.bind("<ButtonPress-1>", lambda e: self.on_press(view, e))
        canvas.bind("<B1-Motion>", lambda e: self.on_drag(view, e))
        canvas.bind("<ButtonRelease-1>", lambda e: self.on_release(view, e))
        canvas.bind("<Double-Button-1>", lambda e: self.on_double(view, e))
        canvas.bind("<ButtonPress-3>", lambda e: self.cancel_polygon())
        canvas.bind("<Motion>", lambda e: self.on_motion(view, e))
        canvas.bind("<Leave>", lambda e: self.on_leave(view, e))
        canvas.bind("<Configure>", lambda e: self.on_configure(view))

    def add_tag_combo(self, combo):
        self.tag_combos.append(combo)
        combo['values'] = self.tags
        combo.bind("<<ComboboxSelected>>", lambda e: self.update_color_buttons())

    def add_color_button(self, btn):
        self.color_buttons.append(btn)
        self.update_color_buttons()

    def refresh_tag_combos(self):
        for combo in self.tag_combos:
            combo['values'] = self.tags
        self.update_color_buttons()

    def get_tag_rgb(self, tag_name):
        tag = tag_name.strip()
        if tag in self.tag_colors:
            return tuple(self.tag_colors[tag])
        if tag in self.tags:
            idx = self.tags.index(tag)
        else:
            idx = len(self.tags)
        return MASK_COLORS[idx % len(MASK_COLORS)]

    def get_palette(self):
        palette = [0, 0, 0]
        for i in range(255):
            if i < len(self.tags):
                r, g, b = self.get_tag_rgb(self.tags[i])
            else:
                r, g, b = MASK_COLORS[i % len(MASK_COLORS)]
            palette.extend([int(r), int(g), int(b)])
        return palette

    def get_ordered_colors_list(self):
        res = []
        for i in range(max(len(self.tags), len(MASK_COLORS))):
            if i < len(self.tags):
                res.append(self.get_tag_rgb(self.tags[i]))
            else:
                res.append(MASK_COLORS[i % len(MASK_COLORS)])
        return res

    def update_color_buttons(self):
        if not self.color_buttons:
            return
        tag = self.tag_var.get().strip() or (self.tags[0] if self.tags else "object")
        r, g, b = self.get_tag_rgb(tag)
        hex_col = f"#{int(r):02x}{int(g):02x}{int(b):02x}"
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        fg_col = "#121212" if luminance > 140 else "#FFFFFF"
        for btn in self.color_buttons:
            try:
                btn.config(bg=hex_col, fg=fg_col, activebackground=hex_col, activeforeground=fg_col)
            except tk.TclError:
                pass

    def choose_tag_color(self):
        tag = self.tag_var.get().strip()
        if not tag:
            tag = self.tags[0] if self.tags else "object"
            self.tag_var.set(tag)
        if tag not in self.tags:
            self.tags.append(tag)
            self.refresh_tag_combos()
            self.save_tags()
        r, g, b = self.get_tag_rgb(tag)
        init_hex = f"#{int(r):02x}{int(g):02x}{int(b):02x}"
        rgb, hex_val = colorchooser.askcolor(color=init_hex, title=f"Select Color for Tag: {tag}", parent=self.app.root)
        if rgb is not None:
            self.tag_colors[tag] = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
            self.save_colors()
            self.update_color_buttons()
            self.render_all()
            self.app.update_status(f"Status: Set color {hex_val.upper()} for tag '{tag}'")

    def _colors_file_path(self):
        return os.path.join(self.folder, "colors.json") if self.folder else None

    def load_colors(self):
        path = self._colors_file_path()
        self.tag_colors = {}
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, (list, tuple)) and len(v) == 3:
                            self.tag_colors[str(k)] = (int(v[0]), int(v[1]), int(v[2]))
            except Exception:
                pass
        self.update_color_buttons()

    def save_colors(self):
        path = self._colors_file_path()
        if not path:
            return
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.tag_colors, f, indent=2)
        except OSError:
            pass

    def _read_tags(self):
        path = os.path.join(self.folder, "classes.txt") if self.folder else None
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    return [line.strip() for line in f if line.strip()]
            except (OSError, UnicodeError):
                pass
        return []

    def load_tags(self):
        loaded = self._read_tags()
        self.tags = loaded or list(self.default_tags)
        self.load_colors()
        self.refresh_tag_combos()
        if self.tag_var.get().strip() not in self.tags:
            self.tag_var.set(self.tags[0])
        self.update_color_buttons()
        return bool(loaded)

    def save_tags(self):
        if not self.folder:
            return
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(os.path.join(self.folder, "classes.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(self.tags) + "\n")
        except OSError as e:
            self.app.update_status(f"Status: Error saving classes.txt - {e}")

    def current_value(self):
        tag = self.tag_var.get().strip()
        if not tag:
            tag = "object"
            self.tag_var.set(tag)
        if tag not in self.tags:
            self.tags.append(tag)
            self.refresh_tag_combos()
            self.save_tags()
        self.update_color_buttons()
        return self.tags.index(tag) + 1

    def get_or_add_tag_value(self, tag_name):
        tag = tag_name.strip()
        if not tag:
            tag = "object"
        if tag not in self.tags:
            self.tags.append(tag)
            self.refresh_tag_combos()
            self.save_tags()
        return self.tags.index(tag) + 1

    def load_folder(self, folder):
        if not HAS_PIL:
            messagebox.showerror("Dependency Missing", "Pillow is required for mask annotation.\nInstall it with: pip install pillow")
            return False
        img_dir = os.path.join(folder, "images")
        if not os.path.isdir(img_dir):
            self.image_paths = []
            self.index = -1
            self.show()
            self.app.update_status(f"Status: Error - No 'images' folder found in {folder}")
            return False
        self.folder = folder
        if not self.load_tags():
            self.save_tags()
        self.image_paths = [
            os.path.join(img_dir, f) for f in sorted(os.listdir(img_dir))
            if f.lower().endswith(IMG_EXTS)
        ]
        self.index = 0 if self.image_paths else -1
        self.show()
        if self.image_paths:
            self.app.update_status(f"Status: Loaded {len(self.image_paths)} images from {os.path.basename(os.path.abspath(folder))}")
        else:
            self.app.update_status("Status: No images found")
        return True

    def mask_path(self, img_path):
        base_name = os.path.splitext(os.path.basename(img_path))[0]
        return os.path.join(os.path.dirname(os.path.dirname(img_path)), "masks", base_name + ".png")

    def _load_mask(self, img_path):
        path = self.mask_path(img_path)
        if not os.path.exists(path):
            return Image.new("L", self.base.size, 0)
        with Image.open(path) as m:
            if m.mode in ("L", "P"):
                mask = Image.frombytes("L", m.size, m.tobytes())
            else:
                mask = m.convert("L")
        if mask.size != self.base.size:
            mask = mask.resize(self.base.size, Image.NEAREST)
        return mask

    def show(self):
        self.cancel_polygon()
        self.cancel_sam_box()
        self._cancel_render()
        self.stroke_view = None
        self.last_pt = None
        self.base = None
        self.mask = None
        if not (0 <= self.index < len(self.image_paths)):
            for view in self.views:
                view["canvas"].delete("all")
                view["counter"].config(text="0 / 0")
            return
        counter = f"{self.index + 1} / {len(self.image_paths)}"
        for view in self.views:
            view["cache"] = None
            view["counter"].config(text=counter)
        img_path = self.image_paths[self.index]
        try:
            with Image.open(img_path) as im:
                self.base = im.convert("RGB")
            self.mask = self._load_mask(img_path)
        except Exception as e:
            self.base = None
            self.mask = None
            for view in self.views:
                view["canvas"].delete("all")
            self.app.update_status(f"Status: Error loading image {e}")
            return
        self.render_all()

    def prev_image(self):
        if self.image_paths and self.index > 0:
            self.index -= 1
            self.show()

    def next_image(self):
        if self.image_paths and self.index < len(self.image_paths) - 1:
            self.index += 1
            self.show()

    def render(self, view):
        canvas = view["canvas"]
        canvas.delete("all")
        if self.base is None:
            return
        w, h = self.base.size
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if cw < 50 or ch < 50:
            cw, ch = view["default"]
        scale = min(cw / w, ch / h, 1.0)
        dw, dh = max(1, int(w * scale)), max(1, int(h * scale))
        if view["cache"] is None or view["cache"].size != (dw, dh):
            view["cache"] = self.base.resize((dw, dh), Image.BILINEAR)
        view["scale"] = (dw / w, dh / h)
        disp = view["cache"].copy()
        small = self.mask.resize((dw, dh), Image.NEAREST)
        if small.getbbox():
            color = Image.frombytes("P", small.size, small.tobytes())
            color.putpalette(self.get_palette())
            disp.paste(color.convert("RGB"), (0, 0), small.point(MASK_ALPHA_LUT))
        view["photo"] = ImageTk.PhotoImage(disp)
        canvas.create_image(0, 0, anchor=tk.NW, image=view["photo"])
        if view is self.poly_view:
            self._draw_poly_preview()
        if view is self.sam_box_view:
            self._draw_sam_box_preview()
        self._draw_brush_cursor(view)

    def render_all(self):
        for view in self.views:
            self.render(view)

    def _schedule_render(self, view):
        if self.render_job is None:
            canvas = view["canvas"]
            self.render_job = (canvas, canvas.after(40, lambda: self._run_render(view)))

    def _run_render(self, view):
        self.render_job = None
        self.render(view)

    def _cancel_render(self):
        if self.render_job is not None:
            canvas, job = self.render_job
            canvas.after_cancel(job)
            self.render_job = None

    def on_configure(self, view):
        if view["cfg_job"] is not None:
            view["canvas"].after_cancel(view["cfg_job"])
        view["cfg_job"] = view["canvas"].after(100, lambda: self._resized(view))

    def _resized(self, view):
        view["cfg_job"] = None
        if self.base is not None and self.stroke_view is None:
            self.render(view)

    def _to_image(self, view, x, y, clamp=False):
        sx, sy = view["scale"]
        ix, iy = x / sx, y / sy
        if clamp and self.base is not None:
            w, h = self.base.size
            ix = max(0, min(ix, w - 1))
            iy = max(0, min(iy, h - 1))
        return (ix, iy)

    def _brush_display_radius(self):
        try:
            size = int(float(self.brush_var.get()))
        except ValueError:
            size = 15
        size = max(1, min(size, 500))
        return max(1.0, size / 2.0)

    def _brush_radius(self, view):
        return max(0.5, self._brush_display_radius() / view["scale"][0])

    def _draw_brush_cursor(self, view):
        canvas = view["canvas"]
        canvas.delete("brush_cursor")
        if self.base is None or view["cursor_pos"] is None:
            return
        tool = self.tool_var.get()
        if tool not in ("Brush", "Eraser"):
            return
        cx, cy = view["cursor_pos"]
        r = self._brush_display_radius()
        outline_color = "#E04A3F" if tool == "Eraser" else "#FFFFFF"
        canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            outline=outline_color, width=1, tags="brush_cursor"
        )

    def on_motion(self, view, event):
        view["cursor_pos"] = (event.x, event.y)
        self._draw_brush_cursor(view)

    def on_leave(self, view, event):
        view["cursor_pos"] = None
        view["canvas"].delete("brush_cursor")

    def _paint(self, view, p0, p1):
        r = self._brush_radius(view)
        draw = ImageDraw.Draw(self.mask)
        if p0 != p1:
            draw.line([p0, p1], fill=self.stroke_value, width=max(1, int(round(r * 2))))
        draw.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=self.stroke_value)

    def on_press(self, view, event):
        if self.base is None:
            return
        view["cursor_pos"] = (event.x, event.y)
        tool = self.tool_var.get()
        if tool == "Polygon":
            self._polygon_click(view, event)
            return
        if tool == "SAM Box":
            self.sam_box_view = view
            self.sam_box_start = (event.x, event.y)
            self.sam_box_curr = (event.x, event.y)
            self._draw_sam_box_preview()
            return
        self.stroke_view = view
        self.stroke_value = 0 if tool == "Eraser" else self.current_value()
        self.last_pt = self._to_image(view, event.x, event.y, clamp=True)
        self._paint(view, self.last_pt, self.last_pt)
        self._schedule_render(view)

    def on_drag(self, view, event):
        view["cursor_pos"] = (event.x, event.y)
        if self.tool_var.get() == "SAM Box":
            if view is self.sam_box_view and self.sam_box_start is not None:
                self.sam_box_curr = (event.x, event.y)
                self._draw_sam_box_preview()
            return
        if self.last_pt is None or view is not self.stroke_view:
            self._draw_brush_cursor(view)
            return
        pt = self._to_image(view, event.x, event.y, clamp=True)
        self._paint(view, self.last_pt, pt)
        self.last_pt = pt
        self._schedule_render(view)

    def on_release(self, view, event):
        if self.tool_var.get() == "SAM Box":
            if view is self.sam_box_view and self.sam_box_start is not None:
                x0, y0 = self.sam_box_start
                x1, y1 = event.x, event.y
                self.cancel_sam_box()
                ix0, iy0 = self._to_image(view, min(x0, x1), min(y0, y1), clamp=True)
                ix1, iy1 = self._to_image(view, max(x0, x1), max(y0, y1), clamp=True)
                if (ix1 - ix0) >= 4 and (iy1 - iy0) >= 4:
                    val = self.current_value()
                    img_path = self.image_paths[self.index]
                    self.app.run_sam_box_interactive(self, img_path, [ix0, iy0, ix1, iy1], val)
                else:
                    self.app.update_status("Status: SAM Box too small - drag a box around the object")
            return
        if self.last_pt is None or view is not self.stroke_view:
            return
        self.last_pt = None
        self.stroke_view = None
        self._cancel_render()
        self.save_mask()
        self.render_all()

    def _draw_sam_box_preview(self):
        if self.sam_box_view is None or self.sam_box_start is None or self.sam_box_curr is None:
            return
        canvas = self.sam_box_view["canvas"]
        canvas.delete("sam_box")
        x0, y0 = self.sam_box_start
        x1, y1 = self.sam_box_curr
        canvas.create_rectangle(
            x0, y0, x1, y1,
            outline="#81B29A", width=2, dash=(4, 2), tags="sam_box"
        )

    def cancel_sam_box(self):
        if self.sam_box_view is not None:
            self.sam_box_view["canvas"].delete("sam_box")
        self.sam_box_view = None
        self.sam_box_start = None
        self.sam_box_curr = None

    def on_double(self, view, event):
        if self.base is None:
            return
        if self.tool_var.get() == "Polygon":
            if view is self.poly_view and len(self.poly_pts) >= 3:
                self.close_polygon()
            return
        if self.tool_var.get() == "SAM Box":
            return
        self.on_press(view, event)

    def set_tool(self, tool_name):
        self.tool_var.set(tool_name)
        self.on_tool_change()

    def update_tool_buttons(self):
        current = self.tool_var.get()
        for t, btn in self.tool_buttons:
            if t == current:
                btn.config(bg="#E07A5F", fg="#121212", font=("Arial", 9, "bold"))
            else:
                btn.config(bg="#333333", fg="#FFFFFF", font=("Arial", 9))

    def on_tool_change(self, event=None):
        self.cancel_polygon()
        self.cancel_sam_box()
        self.update_tool_buttons()
        for view in self.views:
            self._draw_brush_cursor(view)
        tool = self.tool_var.get()
        if tool == "Polygon":
            self.app.update_status("Status: Polygon - click points, click the first point or double-click to close, right-click to cancel")
        elif tool == "SAM Box":
            self.app.update_status("Status: SAM Box - drag a rectangle around the object to segment it automatically with SAM")
        else:
            self.app.update_status(f"Status: Tool set to {tool}")

    def _polygon_click(self, view, event):
        if self.poly_view is not view:
            self.cancel_polygon()
            self.poly_view = view
        sx, sy = view["scale"]
        if len(self.poly_pts) >= 3:
            fx, fy = self.poly_pts[0]
            if abs(event.x - fx * sx) <= 8 and abs(event.y - fy * sy) <= 8:
                self.close_polygon()
                return
        self.poly_pts.append(self._to_image(view, event.x, event.y, clamp=True))
        self._draw_poly_preview()

    def _draw_poly_preview(self):
        canvas = self.poly_view["canvas"]
        canvas.delete("poly")
        sx, sy = self.poly_view["scale"]
        pts = [(x * sx, y * sy) for x, y in self.poly_pts]
        if len(pts) >= 2:
            canvas.create_line(*[c for p in pts for c in p], fill="#FFFFFF", width=2, tags="poly")
        for x, y in pts:
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, outline="#FFFFFF", fill="#E07A5F", tags="poly")

    def close_polygon(self):
        view = self.poly_view
        if view is None or len(self.poly_pts) < 3 or self.mask is None:
            self.cancel_polygon()
            return
        pts = list(self.poly_pts)
        value = self.current_value()
        self.cancel_polygon()
        ImageDraw.Draw(self.mask).polygon(pts, fill=value)
        self.save_mask()
        self.render_all()

    def cancel_polygon(self):
        if self.poly_view is not None:
            self.poly_view["canvas"].delete("poly")
        self.poly_view = None
        self.poly_pts = []

    def save_mask(self):
        if self.mask is None or not (0 <= self.index < len(self.image_paths)):
            return
        path = self.mask_path(self.image_paths[self.index])
        name = os.path.basename(path)
        try:
            if self.mask.getbbox() is None:
                if os.path.exists(path):
                    os.remove(path)
                    self.app.update_status(f"Status: Mask is empty - removed {name}")
                else:
                    self.app.update_status("Status: Mask is empty")
            else:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                self.mask.save(path)
                self.app.update_status(f"Status: Saved mask {name}")
        except OSError as e:
            self.app.update_status(f"Status: Error saving mask - {e}")

    def clear_mask(self):
        if self.base is None or not (0 <= self.index < len(self.image_paths)):
            return
        self.cancel_polygon()
        self.cancel_sam_box()
        path = self.mask_path(self.image_paths[self.index])
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError as e:
            self.app.update_status(f"Status: Error clearing mask - {e}")
            return
        self.mask = Image.new("L", self.base.size, 0)
        self.render_all()
        self.app.update_status(f"Status: Cleared mask for {os.path.splitext(os.path.basename(path))[0]}")

    def delete_image(self):
        if not self.image_paths or self.index < 0:
            return
        img_path = self.image_paths[self.index]
        if not messagebox.askyesno("Delete Image", f"Delete {os.path.basename(img_path)} and its mask file?"):
            return
        mask_path = self.mask_path(img_path)
        try:
            os.remove(img_path)
            if os.path.exists(mask_path):
                os.remove(mask_path)
        except OSError as e:
            self.app.update_status(f"Status: Error deleting file(s) - {e}")
            return
        del self.image_paths[self.index]
        self.index = min(self.index, len(self.image_paths) - 1)
        self.show()
        if self.image_paths:
            self.app.update_status("Status: Image and mask deleted successfully.")
        else:
            self.app.update_status("Status: Image deleted. No more images left.")


class TranigStudioApp:
    def __init__(self, root):
        self.root = root
        self.root.overrideredirect(True)
        self.root.geometry("1200x850")
        self.root.configure(bg="#121212", highlightbackground="#E07A5F", highlightcolor="#E07A5F", highlightthickness=1)

        self.venv_python = None
        self.current_file = None

        self.tag_var = tk.StringVar()
        self.env_path = "venv"
        self.cuda_ver_var = tk.StringVar(value=CUDA_VERSIONS[0])
        self.gemini_api_key_var = tk.StringVar(value="")
        self.gemini_model_var = tk.StringVar(value=GEMINI_MODELS[0])
        self.gemini_prompt_var = tk.StringVar(value="")
        self.gemini_mode_var = tk.StringVar(value=GEMINI_SHAPES[0])
        self.is_hidden = False
        self.is_maximized = False
        self.normal_geometry = "1200x850+100+50"

        self.auto_model_path = None

        self.active_process = None
        self.sam_worker = None
        self.sam_lock = threading.Lock()
        self.is_running = False
        self.restore_win = None
        self.auto_status_lbl = None
        self.gem_model_cb = None

        self.ds_editor = MaskEditor(self, self.tag_var, tk.StringVar(value="Brush"), tk.StringVar(value="15"), ["drone"])
        self.ds_editor.folder = "my_dataset"

        # Video Studio state
        self.video_source_path = tk.StringVar()
        self.video_folder_name = tk.StringVar(value="video_dataset")
        self.video_interval_sec = tk.StringVar(value="1.0")
        self.video_active_tag = tk.StringVar(value="object")
        self.video_editor = MaskEditor(self, self.video_active_tag, tk.StringVar(value="Brush"), tk.StringVar(value="15"), ["object"])

        # Training Studio state
        self.train_dataset_dir = None
        self.train_classes = []
        self.train_arch_var = tk.StringVar(value=ARCHS[0])
        self.train_epochs_var = tk.StringVar(value="10")
        self.train_batch_var = tk.StringVar(value="2")
        self.train_lr_var = tk.StringVar(value="0.005")

        self.root.bind("<F4>", self.toggle_visibility)
        self._setup_clipboard_support()

        self.load_settings()
        self.setup_ui()
        self.ds_editor.load_tags()

    def _setup_clipboard_support(self):
        # Fix Ctrl+C / Ctrl+V / Ctrl+X / Ctrl+A when Windows keyboard layout is set to Hebrew
        def on_ctrl_key(event):
            widget = event.widget
            if not isinstance(widget, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox)):
                return
            code = event.keycode
            if code == 86 and event.keysym.lower() != 'v':  # Physical V key
                widget.event_generate("<<Paste>>")
                return "break"
            elif code == 67 and event.keysym.lower() != 'c':  # Physical C key
                widget.event_generate("<<Copy>>")
                return "break"
            elif code == 88 and event.keysym.lower() != 'x':  # Physical X key
                widget.event_generate("<<Cut>>")
                return "break"
            elif code == 65 and event.keysym.lower() != 'a':  # Physical A key
                if isinstance(widget, tk.Text):
                    widget.tag_add("sel", "1.0", "end")
                else:
                    widget.select_range(0, tk.END)
                return "break"

        self.root.bind_all("<Control-KeyPress>", on_ctrl_key)

        self.ctx_menu = tk.Menu(
            self.root, tearoff=0, bg="#222222", fg="#FFFFFF",
            activebackground="#E07A5F", activeforeground="#121212", font=("Arial", 9)
        )
        self._ctx_widget = None
        self.ctx_menu.add_command(label="Paste", command=lambda: self._ctx_action("<<Paste>>"))
        self.ctx_menu.add_command(label="Copy", command=lambda: self._ctx_action("<<Copy>>"))
        self.ctx_menu.add_command(label="Cut", command=lambda: self._ctx_action("<<Cut>>"))
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Clear", command=self._ctx_clear)

        for cls in ("Entry", "TEntry", "Text", "TCombobox"):
            self.root.bind_class(cls, "<Button-3>", self._show_ctx_menu)

    def _show_ctx_menu(self, event):
        self._ctx_widget = event.widget
        self._ctx_widget.focus_set()
        try:
            self.ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx_menu.grab_release()

    def _ctx_action(self, virtual_event):
        if self._ctx_widget is not None:
            if virtual_event == "<<Paste>>":
                try:
                    clip = self.root.clipboard_get()
                except tk.TclError:
                    return
                w = self._ctx_widget
                if isinstance(w, tk.Text):
                    try:
                        w.delete("sel.first", "sel.last")
                    except tk.TclError:
                        pass
                    w.insert(tk.INSERT, clip)
                elif isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox)):
                    if str(w.cget("state")) == "readonly":
                        return
                    try:
                        w.delete("sel.first", "sel.last")
                    except tk.TclError:
                        pass
                    w.insert(tk.INSERT, clip)
            else:
                self._ctx_widget.event_generate(virtual_event)

    def _ctx_clear(self):
        w = self._ctx_widget
        if w is None:
            return
        if isinstance(w, tk.Text):
            w.delete("1.0", tk.END)
        elif isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox)):
            if str(w.cget("state")) != "readonly":
                w.delete(0, tk.END)

    def paste_api_key(self):
        try:
            clip = self.root.clipboard_get().strip()
            if clip:
                self.gemini_api_key_var.set(clip)
                self.save_settings()
                self.update_status("Status: Pasted & saved Gemini API Key from clipboard")
            else:
                self.update_status("Status: Error - Clipboard is empty")
        except tk.TclError:
            self.update_status("Status: Error - Nothing in clipboard to paste")

    def fetch_gemini_models(self):
        api_key = self.gemini_api_key_var.get().strip()
        if not api_key:
            self.update_status("Status: Error - Enter Gemini API Key first")
            return
        self.update_status("Status: Fetching available Gemini models for your API Key...")

        def task():
            try:
                url = f"{GEMINI_API_BASE}?key={api_key}"
                req = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                models = []
                for m in data.get("models", []):
                    name = m.get("name", "")
                    methods = m.get("supportedGenerationMethods", [])
                    if "generateContent" in methods and name.startswith("models/gemini"):
                        short = name.replace("models/", "")
                        models.append(short)
                if models:
                    # Prioritize flash/pro 3.x models at the top
                    models.sort(key=lambda x: (0 if "3" in x else 1, x))
                    def update_cb():
                        if self.gem_model_cb is not None:
                            self.gem_model_cb["values"] = models
                        self.gemini_model_var.set(models[0])
                        self.update_status(f"Status: Found {len(models)} available Gemini models! Selected: {models[0]}")
                    self.root.after(0, update_cb)
                else:
                    self.root.after(0, lambda: self.update_status("Status: No generateContent Gemini models found for this key"))
            except Exception as e:
                self.root.after(0, lambda: self.update_status(f"Status: Failed to list models - {e}"))

        threading.Thread(target=task, daemon=True).start()

    def toggle_maximize(self, event=None):
        if self.is_maximized:
            self.root.geometry(self.normal_geometry)
            self.is_maximized = False
            self.max_btn.config(text="Max")
        else:
            self.normal_geometry = self.root.geometry()
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            self.root.geometry(f"{sw}x{sh}+0+0")
            self.is_maximized = True
            self.max_btn.config(text="Restore")

    def start_resize(self, event):
        self._resize_start_x = event.x_root
        self._resize_start_y = event.y_root
        self._resize_start_w = self.root.winfo_width()
        self._resize_start_h = self.root.winfo_height()

    def do_resize(self, event):
        if self.is_maximized:
            return
        dx = event.x_root - self._resize_start_x
        dy = event.y_root - self._resize_start_y
        new_w = max(900, self._resize_start_w + dx)
        new_h = max(600, self._resize_start_h + dy)
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        self.root.geometry(f"{new_w}x{new_h}+{x}+{y}")

    def toggle_visibility(self, event=None):
        if self.is_hidden:
            self.show_main_window()
        else:
            self.root.withdraw()
            self.is_hidden = True
            self.show_restore_window()

    def show_main_window(self, event=None):
        if self.restore_win is not None:
            self.restore_win.destroy()
            self.restore_win = None
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.attributes("-topmost", False)
        self.root.focus_force()
        self.is_hidden = False

    def show_restore_window(self):
        self.restore_win = tk.Toplevel(self.root)
        self.restore_win.overrideredirect(True)
        self.restore_win.attributes("-topmost", True)
        sw = self.restore_win.winfo_screenwidth()
        sh = self.restore_win.winfo_screenheight()
        self.restore_win.geometry(f"30x20+{sw - 40}+{sh - 50}")
        lbl = tk.Label(self.restore_win, text="oT", bg="#121212", fg="#555555", font=("Arial", 9, "bold"))
        lbl.pack(fill=tk.BOTH, expand=True)
        lbl.bind("<Button-1>", self.show_main_window)
        self.restore_win.bind("<F4>", self.show_main_window)
        self.restore_win.focus_force()

    def load_settings(self):
        if os.path.exists("settings.txt"):
            try:
                with open("settings.txt", "r", encoding="utf-8") as f:
                    lines = [line.rstrip("\r\n") for line in f.readlines()]
                    if len(lines) >= 1 and lines[0].strip():
                        self.env_path = lines[0].strip()
                    if len(lines) >= 2 and lines[1].strip() in CUDA_VERSIONS:
                        self.cuda_ver_var.set(lines[1].strip())
                    if len(lines) >= 3:
                        self.gemini_api_key_var.set(lines[2].strip())
            except Exception:
                pass

    def save_settings(self):
        try:
            with open("settings.txt", "w", encoding="utf-8") as f:
                f.write(f"{self.env_path}\n{self.cuda_ver_var.get()}\n{self.gemini_api_key_var.get().strip()}\n")
        except Exception:
            pass

    def save_api_key(self):
        self.save_settings()
        if self.gemini_api_key_var.get().strip():
            self.update_status("Status: Gemini API Key saved to settings.txt")
        else:
            self.update_status("Status: Gemini API Key cleared in settings.txt")

    def toggle_api_key_show(self):
        if self.api_key_entry.cget("show") == "*":
            pwd_win = tk.Toplevel(self.root)
            pwd_win.title("Password Required")
            pwd_win.geometry("260x130")
            pwd_win.configure(bg="#121212")
            pwd_win.attributes("-topmost", True)
            pwd_win.grab_set()

            tk.Label(pwd_win, text="Enter Password to Show Key:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(pady=(15, 5))
            pwd_entry = tk.Entry(pwd_win, show="*", width=20, bg="#333333", fg="#FFFFFF", font=("Arial", 10), relief="flat")
            pwd_entry.pack(pady=5)
            pwd_entry.focus_set()

            def verify_pwd(event=None):
                if pwd_entry.get() == SHOW_KEY_PASSWORD:
                    pwd_win.destroy()
                    self.api_key_entry.config(show="")
                    self.show_key_btn.config(text="Hide")
                else:
                    messagebox.showerror("Error", "Incorrect Password!", parent=pwd_win)
                    pwd_entry.delete(0, tk.END)

            tk.Button(pwd_win, text="Confirm", command=verify_pwd, bg="#E07A5F", fg="#121212", font=("Arial", 9, "bold"), relief="flat", padx=10, pady=3).pack(pady=5)
            pwd_entry.bind("<Return>", verify_pwd)
        else:
            self.api_key_entry.config(show="*")
            self.show_key_btn.config(text="Show")

    # --- Persistent SAM Worker Management ---
    _SAM_WORKER_CODE = '''
import sys, os, json
import numpy as np
from PIL import Image

try:
    import torch
    import torch.nn.functional as F
    from transformers import SamModel, SamProcessor
except ImportError as e:
    print(json.dumps({"status": "error", "error": f"Missing SAM packages ({e}). Click 'Install Requirements' first."}), flush=True)
    sys.exit(1)

MODEL_ID = "facebook/sam-vit-base"
LOCAL_DIR = os.path.abspath(os.path.join("models", "sam-vit-base"))

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
try:
    if os.path.isdir(LOCAL_DIR) and os.path.exists(os.path.join(LOCAL_DIR, "config.json")):
        processor = SamProcessor.from_pretrained(LOCAL_DIR)
        model = SamModel.from_pretrained(LOCAL_DIR).to(device).eval()
    else:
        processor = SamProcessor.from_pretrained(MODEL_ID)
        model = SamModel.from_pretrained(MODEL_ID).to(device).eval()
        os.makedirs(LOCAL_DIR, exist_ok=True)
        processor.save_pretrained(LOCAL_DIR)
        model.save_pretrained(LOCAL_DIR)
    print(json.dumps({"status": "ready", "device": str(device)}), flush=True)
except Exception as e:
    print(json.dumps({"status": "error", "error": str(e)}), flush=True)
    sys.exit(1)

cached_path = None
cached_embeds = None
cached_sizes = None

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        req = json.loads(line)
        if req.get("cmd") == "quit":
            break
        img_path = req["image_path"]
        boxes = req["boxes"]
        labels = req["labels"]
        out_path = req["out_path"]

        with Image.open(img_path) as im:
            raw_img = im.convert("RGB")
        w, h = raw_img.size

        if not boxes:
            Image.fromarray(np.zeros((h, w), dtype=np.uint8)).save(out_path)
            print(json.dumps({"status": "ok", "out_path": out_path, "count": 0}), flush=True)
            continue

        if cached_path != img_path:
            inputs_img = processor(raw_img, return_tensors="pt").to(device)
            with torch.no_grad():
                cached_embeds = model.get_image_embeddings(inputs_img["pixel_values"])
            cached_sizes = (inputs_img["original_sizes"], inputs_img["reshaped_input_sizes"])
            cached_path = img_path

        orig_sizes, reshaped_sizes = cached_sizes
        inputs = processor(raw_img, input_boxes=[boxes], return_tensors="pt").to(device)
        with torch.no_grad():
            outputs = model(
                image_embeddings=cached_embeds,
                input_boxes=inputs["input_boxes"],
                multimask_output=False
            )

        masks = processor.image_processor.post_process_masks(
            outputs.pred_masks.cpu(),
            orig_sizes.cpu(),
            reshaped_sizes.cpu()
        )[0]

        out_mask = np.zeros((h, w), dtype=np.uint8)
        drawn = 0
        for i, val in enumerate(labels):
            m = masks[i, 0].numpy() > 0
            if m.any():
                out_mask[m] = int(val)
                drawn += 1

        Image.fromarray(out_mask).save(out_path)
        print(json.dumps({"status": "ok", "out_path": out_path, "count": drawn}), flush=True)
    except Exception as e:
        print(json.dumps({"status": "error", "error": str(e)}), flush=True)
'''

    def _stop_sam_worker(self):
        if self.sam_worker is not None:
            try:
                if self.sam_worker.poll() is None:
                    self.sam_worker.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                    self.sam_worker.stdin.flush()
                    self.sam_worker.terminate()
            except Exception:
                pass
            self.sam_worker = None

    def _get_python_for_sam(self):
        if self.venv_python and os.path.exists(self.venv_python):
            return self.venv_python
        if os.name == "nt":
            cand = os.path.join(self.env_path, "Scripts", "python.exe")
        else:
            cand = os.path.join(self.env_path, "bin", "python")
        if os.path.exists(cand):
            self.venv_python = cand
            self.root.after(0, lambda: self.activate_btn.config(bg="#81B29A", fg="#FFFFFF"))
            return cand
        return None

    def _ensure_sam_worker(self):
        if self.sam_worker is not None and self.sam_worker.poll() is None:
            return True, None
        py_exe = self._get_python_for_sam()
        if not py_exe:
            return False, "Please activate environment first (Vision Studio -> Activate Environment)"

        self.root.after(0, lambda: self.update_status("Status: Loading SAM model into GPU (first run downloads ~350MB, please wait)..."))
        worker_script = os.path.join(tempfile.gettempdir(), "tranig_sam_worker.py")
        with open(worker_script, "w", encoding="utf-8") as f:
            f.write(self._SAM_WORKER_CODE)

        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        proc = subprocess.Popen(
            [py_exe, worker_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env
        )
        first_line = proc.stdout.readline().strip()
        if not first_line:
            err_out = proc.stderr.read()
            proc.terminate()
            return False, f"SAM Worker failed to start: {err_out}"
        try:
            msg = json.loads(first_line)
        except Exception:
            proc.terminate()
            return False, f"SAM Worker unexpected output: {first_line}"

        if msg.get("status") == "ready":
            self.sam_worker = proc
            return True, msg.get("device", "cpu")
        else:
            proc.terminate()
            return False, msg.get("error", "Unknown SAM error")

    def _run_sam_on_boxes(self, img_path, boxes, labels):
        with self.sam_lock:
            ok, info = self._ensure_sam_worker()
            if not ok:
                raise RuntimeError(info)
            self.root.after(0, lambda: self.update_status(f"Status: SAM segmenting {len(boxes)} object(s) on {os.path.basename(img_path)}..."))
            tmp_out = os.path.join(tempfile.gettempdir(), "tranig_sam_out.png")
            if os.path.exists(tmp_out):
                try:
                    os.remove(tmp_out)
                except OSError:
                    pass
            req = {
                "image_path": os.path.abspath(img_path),
                "boxes": boxes,
                "labels": labels,
                "out_path": tmp_out
            }
            self.sam_worker.stdin.write(json.dumps(req) + "\n")
            self.sam_worker.stdin.flush()
            resp_line = self.sam_worker.stdout.readline().strip()
            if not resp_line:
                self._stop_sam_worker()
                raise RuntimeError("SAM Worker terminated unexpectedly")
            resp = json.loads(resp_line)
            if resp.get("status") != "ok":
                raise RuntimeError(resp.get("error", "SAM segmentation failed"))
            with Image.open(tmp_out) as m:
                seg_mask = m.convert("L").copy()
            return seg_mask, int(resp.get("count", 0))

    def run_sam_box_interactive(self, editor, img_path, box_xyxy, tag_val):
        if not self._get_python_for_sam():
            self.update_status("Status: Error - Please activate environment first to use SAM Box")
            messagebox.showwarning("Environment Inactive", "Please click 'Activate Environment' in Vision Studio first.")
            return
        if self.is_running:
            self.update_status("Status: Busy - Another process is currently running, please wait...")
            return

        self.update_status("Status: SAM segmenting object (first run loads model into GPU)...")

        def task():
            try:
                seg_mask, count = self._run_sam_on_boxes(img_path, [box_xyxy], [tag_val])
            except Exception as e:
                self.root.after(0, lambda: self.update_status(f"Status: SAM Error - {e}"))
                self.root.after(0, self.append_console, f"SAM Error: {e}\n")
                self.root.after(0, lambda: messagebox.showerror("SAM Error", str(e)))
                return

            def apply_mask():
                if editor.base is None or not (0 <= editor.index < len(editor.image_paths)):
                    return
                if editor.image_paths[editor.index] != img_path:
                    return
                if editor.mask is None:
                    editor.mask = Image.new("L", editor.base.size, 0)
                if seg_mask.size != editor.mask.size:
                    seg_resized = seg_mask.resize(editor.mask.size, Image.NEAREST)
                else:
                    seg_resized = seg_mask
                alpha = seg_resized.point(lambda p: 255 if p > 0 else 0)
                editor.mask.paste(seg_resized, (0, 0), alpha)
                editor.save_mask()
                editor.render_all()
                self.update_status(f"Status: SAM segmented object in {os.path.basename(img_path)}")

            self.root.after(0, apply_mask)

        self.start_task(task)

    # --- Background process helpers ---
    def start_task(self, target):
        if self.is_running:
            self.update_status("Status: Busy - Another process is already running, please wait...")
            return False
        self.is_running = True

        def wrapper():
            try:
                target()
            finally:
                self.is_running = False

        threading.Thread(target=wrapper, daemon=True).start()
        return True

    def stream_subprocess(self, cmd):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=env)
        self.active_process = process
        try:
            for line in iter(process.stdout.readline, ''):
                if line:
                    try:
                        self.root.after(0, self.append_console, line)
                    except tk.TclError:
                        break
            process.stdout.close()
            process.wait()
        finally:
            self.active_process = None
        return process.returncode

    def quit_app(self):
        self._stop_sam_worker()
        if self.active_process is not None and self.active_process.poll() is None:
            try:
                self.active_process.terminate()
            except Exception:
                pass
        self.root.destroy()

    def _add_tool_controls(self, parent, editor):
        tk.Label(parent, text="Tool:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=(5, 3))
        for t in TOOLS:
            btn = tk.Button(
                parent, text=t, relief="flat", borderwidth=0, padx=8, pady=3,
                command=lambda tool=t: editor.set_tool(tool)
            )
            btn.pack(side=tk.LEFT, padx=2)
            editor.tool_buttons.append((t, btn))
        editor.update_tool_buttons()

        tk.Label(parent, text="Size:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=(10, 2))
        size_val_lbl = tk.Label(parent, textvariable=editor.brush_var, bg="#121212", fg="#E07A5F", font=("Arial", 10, "bold"), width=3)
        size_val_lbl.pack(side=tk.LEFT, padx=(0, 2))

        size = editor.brush_var.get()
        slider = tk.Scale(
            parent, from_=1, to=200, orient=tk.HORIZONTAL, variable=editor.brush_var,
            showvalue=False, bg="#121212", fg="#FFFFFF", troughcolor="#333333",
            activebackground="#E07A5F", highlightthickness=0, bd=0, relief="flat", length=110,
            command=lambda val: [editor._draw_brush_cursor(v) for v in editor.views]
        )
        slider.pack(side=tk.LEFT, padx=2)
        editor.brush_var.set(size)

    def setup_ui(self):
        style = ttk.Style()
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure('TCombobox', fieldbackground='#333333', background='#333333', foreground='#FFFFFF', bordercolor='#E07A5F', arrowcolor='#FFFFFF')
        style.map('TCombobox', fieldbackground=[('readonly', '#333333')], selectbackground=[('readonly', '#E07A5F')], selectforeground=[('readonly', '#FFFFFF')])

        style.configure('TLabelframe', background='#121212', bordercolor='#555555')
        style.configure('TLabelframe.Label', background='#121212', foreground='#FFFFFF', font=('Arial', 9))

        # Notebook (Tabs) Styling
        style.configure('TNotebook', background='#121212', borderwidth=0)
        style.configure('TNotebook.Tab', background='#333333', foreground='#FFFFFF', padding=[15, 5], font=('Arial', 10, 'bold'), borderwidth=0)
        style.map('TNotebook.Tab', background=[('selected', '#E07A5F')], foreground=[('selected', '#121212')])

        # --- Top Bar ---
        top_bar = tk.Frame(self.root, bg="#121212")
        top_bar.pack(fill=tk.X)
        top_bar.bind("<ButtonPress-1>", self.start_move)
        top_bar.bind("<B1-Motion>", self.do_move)
        top_bar.bind("<Double-Button-1>", self.toggle_maximize)

        title = tk.Label(top_bar, text="Tranig Studio", bg="#121212", fg="#E07A5F", font=("Arial", 12, "bold"))
        title.pack(side=tk.LEFT, padx=10, pady=5)
        title.bind("<ButtonPress-1>", self.start_move)
        title.bind("<B1-Motion>", self.do_move)
        title.bind("<Double-Button-1>", self.toggle_maximize)

        quit_btn = tk.Button(top_bar, text="Quit", bg="#FF6B00", fg="#FFFFFF", relief="flat", borderwidth=0, padx=15, pady=5, command=self.quit_app)
        quit_btn.pack(side=tk.RIGHT, padx=5, pady=5)

        self.max_btn = tk.Button(top_bar, text="Max", bg="#333333", fg="#FFFFFF", relief="flat", borderwidth=0, padx=12, pady=5, command=self.toggle_maximize)
        self.max_btn.pack(side=tk.RIGHT, padx=5, pady=5)

        help_btn = tk.Button(top_bar, text="Help", bg="#333333", fg="#FFFFFF", relief="flat", borderwidth=0, padx=15, pady=5, command=self.show_help)
        help_btn.pack(side=tk.RIGHT, padx=5, pady=5)

        # --- Tabs Container ---
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(5, 22))

        # TAB 1: Vision Studio
        self.tab_main = tk.Frame(self.notebook, bg="#121212")
        self.notebook.add(self.tab_main, text=" Vision Studio ")

        # TAB 2: Auto-Labeling Studio
        self.tab_auto = tk.Frame(self.notebook, bg="#121212")
        self.notebook.add(self.tab_auto, text=" Auto-Labeling Studio ")
        self.setup_auto_tab()

        # TAB 3: Video Studio
        self.tab_video = tk.Frame(self.notebook, bg="#121212")
        self.notebook.add(self.tab_video, text=" Video Studio ")
        self.setup_video_tab()

        # TAB 4: Training Studio
        self.tab_train = tk.Frame(self.notebook, bg="#121212")
        self.notebook.add(self.tab_train, text=" Training Studio ")
        self.setup_training_tab()

        btn_args = {"bg": "#333333", "fg": "#FFFFFF", "relief": "flat", "borderwidth": 0, "padx": 10, "pady": 5}

        # --- MAIN TAB CONTENT ---
        controls_container = tk.Frame(self.tab_main, bg="#121212")
        controls_container.pack(fill=tk.X, padx=0, pady=5)

        files_lf = ttk.LabelFrame(controls_container, text=" File Execution ")
        files_lf.pack(side=tk.LEFT, padx=(0, 5), pady=5, fill=tk.Y)

        files_top = tk.Frame(files_lf, bg="#121212")
        files_top.pack(fill=tk.X, pady=2, padx=5)
        tk.Button(files_top, text="Load train_deeplab.py", command=lambda: self.load_file("train_deeplab.py"), **btn_args).pack(side=tk.LEFT, padx=2)
        tk.Button(files_top, text="Load run_deeplab.py", command=lambda: self.load_file("run_deeplab.py"), **btn_args).pack(side=tk.LEFT, padx=2)

        files_bot = tk.Frame(files_lf, bg="#121212")
        files_bot.pack(fill=tk.X, pady=2, padx=5)
        tk.Button(files_bot, text="Run train_deeplab.py", command=lambda: self.run_file("train_deeplab.py"), **btn_args).pack(side=tk.LEFT, padx=2)
        tk.Button(files_bot, text="Run run_deeplab.py", command=lambda: self.run_file("run_deeplab.py"), **btn_args).pack(side=tk.LEFT, padx=2)

        env_lf = ttk.LabelFrame(controls_container, text=" Environment Setup ")
        env_lf.pack(side=tk.LEFT, padx=5, pady=5, fill=tk.Y)

        env_top = tk.Frame(env_lf, bg="#121212")
        env_top.pack(fill=tk.X, pady=2, padx=5)
        tk.Button(env_top, text="Create Environment & Folders", command=self.create_env, **btn_args).pack(side=tk.LEFT, padx=2)
        tk.Button(env_top, text="Set Env Path", command=self.set_env_path, **btn_args).pack(side=tk.LEFT, padx=2)
        tk.Button(env_top, text="Open Env Folder", command=self.open_venv_folder, **btn_args).pack(side=tk.LEFT, padx=2)

        env_mid = tk.Frame(env_lf, bg="#121212")
        env_mid.pack(fill=tk.X, pady=2, padx=5)
        tk.Label(env_mid, text="CUDA:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=(2, 2))
        cuda_cb = ttk.Combobox(env_mid, textvariable=self.cuda_ver_var, values=CUDA_VERSIONS, width=6, state="readonly", font=("Arial", 9))
        cuda_cb.pack(side=tk.LEFT, padx=2)
        cuda_cb.bind("<<ComboboxSelected>>", lambda e: self.save_settings())
        tk.Button(env_mid, text="Install Requirements", command=self.install_requirements, **btn_args).pack(side=tk.LEFT, padx=2)
        tk.Button(env_mid, text="Check GPU / CUDA", command=self.check_gpu, **btn_args).pack(side=tk.LEFT, padx=2)

        env_bot = tk.Frame(env_lf, bg="#121212")
        env_bot.pack(fill=tk.X, pady=2, padx=5)

        self.activate_btn = tk.Button(env_bot, text="Activate Environment", command=self.activate_env, **btn_args)
        self.activate_btn.pack(side=tk.LEFT, padx=2)

        self.status_lbl = tk.Label(env_bot, text="Status: Inactive", bg="#121212", fg="#FFFFFF", font=("Arial", 10))
        self.status_lbl.pack(side=tk.LEFT, padx=10)

        main_paned = tk.PanedWindow(self.tab_main, orient=tk.HORIZONTAL, bg="#E07A5F", sashwidth=2, borderwidth=0)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=0, pady=5)

        left_paned = tk.PanedWindow(main_paned, orient=tk.VERTICAL, bg="#E07A5F", sashwidth=2, borderwidth=0)
        main_paned.add(left_paned, minsize=400)

        editor_frame = tk.Frame(left_paned, bg="#121212")

        editor_top_bar = tk.Frame(editor_frame, bg="#121212")
        editor_top_bar.pack(fill=tk.X, pady=2)
        tk.Button(editor_top_bar, text="Save Code", command=self.save_file, **btn_args).pack(side=tk.RIGHT, padx=2)

        self.editor = tk.Text(editor_frame, bg="#000000", fg="#FFFFFF", insertbackground="#FFFFFF", relief="flat", borderwidth=0, font=("Consolas", 11))
        self.editor.pack(fill=tk.BOTH, expand=True, padx=0, pady=0)
        left_paned.add(editor_frame, minsize=200)

        console_frame = tk.Frame(left_paned, bg="#121212")
        self.console = tk.Text(console_frame, bg="#000000", fg="#E07A5F", insertbackground="#FFFFFF", relief="flat", borderwidth=0, font=("Consolas", 10))
        self.console.pack(fill=tk.BOTH, expand=True, padx=0, pady=0)
        left_paned.add(console_frame, minsize=100)

        right_frame = tk.Frame(main_paned, bg="#121212")
        main_paned.add(right_frame, minsize=300)

        dataset_lf = ttk.LabelFrame(right_frame, text=" Dataset Images ")
        dataset_lf.pack(fill=tk.X, pady=5)

        viewer_controls_top = tk.Frame(dataset_lf, bg="#121212")
        viewer_controls_top.pack(fill=tk.X, pady=5, padx=5)
        tk.Button(viewer_controls_top, text="Load Dataset Images", command=self.load_dataset_images, **btn_args).pack(side=tk.LEFT, padx=3)
        tk.Button(viewer_controls_top, text="Select Folder", command=self.select_dataset_folder, **btn_args).pack(side=tk.LEFT, padx=3)
        tk.Button(viewer_controls_top, text="Open Images Folder", command=self.open_images_folder, **btn_args).pack(side=tk.LEFT, padx=3)

        viewer_controls_split = tk.Frame(dataset_lf, bg="#121212")
        viewer_controls_split.pack(fill=tk.X, pady=5, padx=5)
        tk.Label(viewer_controls_split, text="Train %:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=5)
        self.train_pct_var = tk.StringVar(value="80")
        tk.Entry(viewer_controls_split, textvariable=self.train_pct_var, width=5, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF", font=("Arial", 10)).pack(side=tk.LEFT, padx=5)
        tk.Button(viewer_controls_split, text="Split Dataset", command=self.split_dataset, **btn_args).pack(side=tk.LEFT, padx=5)

        viewer_controls_mid = tk.Frame(dataset_lf, bg="#121212")
        viewer_controls_mid.pack(fill=tk.X, pady=5, padx=5)
        tk.Label(viewer_controls_mid, text="Tag:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=5)

        self.tag_cb = ttk.Combobox(viewer_controls_mid, textvariable=self.tag_var, font=("Arial", 10))
        self.ds_editor.add_tag_combo(self.tag_cb)
        self.tag_cb.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)

        ds_color_btn = tk.Button(viewer_controls_mid, text="Color", command=self.ds_editor.choose_tag_color, relief="flat", borderwidth=0, padx=10, pady=3, font=("Arial", 9, "bold"))
        ds_color_btn.pack(side=tk.LEFT, padx=3)
        self.ds_editor.add_color_button(ds_color_btn)

        viewer_controls_tool = tk.Frame(dataset_lf, bg="#121212")
        viewer_controls_tool.pack(fill=tk.X, pady=5, padx=5)
        self._add_tool_controls(viewer_controls_tool, self.ds_editor)

        viewer_controls_bot = tk.Frame(dataset_lf, bg="#121212")
        viewer_controls_bot.pack(fill=tk.X, pady=5, padx=5)
        tk.Button(viewer_controls_bot, text="Prev", command=self.ds_editor.prev_image, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(viewer_controls_bot, text="Next", command=self.ds_editor.next_image, **btn_args).pack(side=tk.LEFT, padx=5)

        tk.Button(viewer_controls_bot, text="Delete Image", command=self.ds_editor.delete_image, bg="#E04A3F", fg="#FFFFFF", relief="flat", borderwidth=0, padx=10, pady=5, font=("Arial", 9, "bold")).pack(side=tk.RIGHT, padx=5)
        tk.Button(viewer_controls_bot, text="Clear Mask", command=self.ds_editor.clear_mask, **btn_args).pack(side=tk.RIGHT, padx=5)

        self.img_counter_lbl = tk.Label(viewer_controls_bot, text="0 / 0", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold"))
        self.img_counter_lbl.pack(expand=True)

        self.img_canvas = tk.Canvas(right_frame, bg="#000000", highlightthickness=1, highlightbackground="#333333", cursor="crosshair")
        self.img_canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.ds_editor.add_view(self.img_canvas, self.img_counter_lbl, (400, 400))

        # Bottom-right watermark + resize grip
        resize_grip = tk.Label(self.root, text="◢", bg="#121212", fg="#E07A5F", font=("Arial", 10), cursor="size_nw_se")
        resize_grip.place(relx=1.0, rely=1.0, anchor=tk.SE, x=-2, y=-1)
        resize_grip.bind("<ButtonPress-1>", self.start_resize)
        resize_grip.bind("<B1-Motion>", self.do_resize)

        watermark = tk.Label(self.root, text="oT", bg="#121212", fg="#555555", font=("Arial", 9, "bold"))
        watermark.place(relx=1.0, rely=1.0, anchor=tk.SE, x=-20, y=-2)

    def setup_auto_tab(self):
        lbl = tk.Label(self.tab_auto, text="Auto-Labeling Studio", bg="#121212", fg="#E07A5F", font=("Arial", 16, "bold"))
        lbl.pack(pady=(8, 4))

        controls_frame = tk.Frame(self.tab_auto, bg="#121212")
        controls_frame.pack(fill=tk.X, padx=20, pady=2)

        btn_args = {"bg": "#333333", "fg": "#FFFFFF", "relief": "flat", "borderwidth": 0, "padx": 10, "pady": 5}

        # Section 1: Local PyTorch Model Auto-Labeling
        auto_settings_lf = ttk.LabelFrame(controls_frame, text=" 1. Local Model Auto-Labeling (.pth) ")
        auto_settings_lf.pack(side=tk.TOP, fill=tk.X, pady=2)

        self.auto_model_btn = tk.Button(auto_settings_lf, text="Select Trained Model", command=self.select_auto_model, **btn_args)
        self.auto_model_btn.pack(side=tk.LEFT, padx=10, pady=5)

        tk.Label(auto_settings_lf, text="Min Conf %:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=5)
        self.conf_pct_var = tk.StringVar(value="50")
        tk.Entry(auto_settings_lf, textvariable=self.conf_pct_var, width=5, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF", font=("Arial", 10)).pack(side=tk.LEFT, padx=5)

        self.auto_label_btn = tk.Button(auto_settings_lf, text="Start Local Auto-Labeling", command=self.auto_label_images, bg="#81B29A", fg="#121212", font=("Arial", 10, "bold"), relief="flat", borderwidth=0, padx=15, pady=5)
        self.auto_label_btn.pack(side=tk.LEFT, padx=15, pady=5)

        # Section 2: Gemini Vision API + SAM Auto-Labeling
        gemini_lf = ttk.LabelFrame(controls_frame, text=" 2. Gemini AI + SAM Object Detection & Auto-Labeling ")
        gemini_lf.pack(side=tk.TOP, fill=tk.X, pady=2)

        gem_row1 = tk.Frame(gemini_lf, bg="#121212")
        gem_row1.pack(fill=tk.X, pady=3, padx=5)

        tk.Label(gem_row1, text="Gemini API Key:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        self.api_key_entry = tk.Entry(gem_row1, textvariable=self.gemini_api_key_var, show="*", width=25, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF", font=("Consolas", 10))
        self.api_key_entry.pack(side=tk.LEFT, padx=3)

        tk.Button(gem_row1, text="Paste", command=self.paste_api_key, bg="#333333", fg="#FFFFFF", relief="flat", borderwidth=0, padx=7, pady=3).pack(side=tk.LEFT, padx=2)

        self.show_key_btn = tk.Button(gem_row1, text="Show", command=self.toggle_api_key_show, bg="#333333", fg="#FFFFFF", relief="flat", borderwidth=0, padx=7, pady=3)
        self.show_key_btn.pack(side=tk.LEFT, padx=2)

        tk.Button(gem_row1, text="Save Key", command=self.save_api_key, bg="#E07A5F", fg="#121212", font=("Arial", 9, "bold"), relief="flat", borderwidth=0, padx=9, pady=3).pack(side=tk.LEFT, padx=3)

        tk.Label(gem_row1, text="Model:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=(10, 3))
        self.gem_model_cb = ttk.Combobox(gem_row1, textvariable=self.gemini_model_var, values=GEMINI_MODELS, width=18, font=("Arial", 9))
        self.gem_model_cb.pack(side=tk.LEFT, padx=2)

        tk.Button(gem_row1, text="List Models", command=self.fetch_gemini_models, bg="#333333", fg="#81B29A", font=("Arial", 8, "bold"), relief="flat", borderwidth=0, padx=6, pady=3).pack(side=tk.LEFT, padx=2)

        tk.Label(gem_row1, text="Shape:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=(10, 3))
        gem_mode_cb = ttk.Combobox(gem_row1, textvariable=self.gemini_mode_var, values=GEMINI_SHAPES, width=12, state="readonly", font=("Arial", 9))
        gem_mode_cb.pack(side=tk.LEFT, padx=2)

        gem_row2 = tk.Frame(gemini_lf, bg="#121212")
        gem_row2.pack(fill=tk.X, pady=3, padx=5)

        tk.Label(gem_row2, text="Targets (blank = Active Tag):", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        tk.Entry(gem_row2, textvariable=self.gemini_prompt_var, width=28, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF", font=("Arial", 10)).pack(side=tk.LEFT, padx=5)

        tk.Button(gem_row2, text="Gemini Detect Current Image", command=self.gemini_label_current_image, bg="#E07A5F", fg="#121212", font=("Arial", 9, "bold"), relief="flat", borderwidth=0, padx=12, pady=5).pack(side=tk.LEFT, padx=6)
        tk.Button(gem_row2, text="Gemini Batch Auto-Label Unlabeled", command=self.gemini_batch_auto_label, bg="#81B29A", fg="#121212", font=("Arial", 9, "bold"), relief="flat", borderwidth=0, padx=12, pady=5).pack(side=tk.LEFT, padx=4)

        # Live status bar directly inside Auto-Labeling Studio
        self.auto_status_lbl = tk.Label(gemini_lf, text="Status: Ready", bg="#121212", fg="#81B29A", font=("Arial", 9, "bold"), anchor="w")
        self.auto_status_lbl.pack(fill=tk.X, padx=10, pady=(2, 4))

        # Section 3: Review & Edit Masks
        review_lf = ttk.LabelFrame(controls_frame, text=" 3. Review & Edit Masks ")
        review_lf.pack(side=tk.TOP, fill=tk.X, pady=2)

        review_top = tk.Frame(review_lf, bg="#121212")
        review_top.pack(fill=tk.X, pady=4, padx=5)
        tk.Button(review_top, text="Load Dataset Images", command=self.load_dataset_images, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(review_top, text="Select Folder", command=self.select_dataset_folder, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(review_top, text="Open Images Folder", command=self.open_images_folder, **btn_args).pack(side=tk.LEFT, padx=5)

        tk.Label(review_top, text="Tag:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=15)
        self.auto_tag_cb = ttk.Combobox(review_top, textvariable=self.tag_var, font=("Arial", 10))
        self.ds_editor.add_tag_combo(self.auto_tag_cb)
        self.auto_tag_cb.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)

        auto_color_btn = tk.Button(review_top, text="Color", command=self.ds_editor.choose_tag_color, relief="flat", borderwidth=0, padx=10, pady=3, font=("Arial", 9, "bold"))
        auto_color_btn.pack(side=tk.LEFT, padx=3)
        self.ds_editor.add_color_button(auto_color_btn)

        review_tool = tk.Frame(review_lf, bg="#121212")
        review_tool.pack(fill=tk.X, pady=4, padx=5)
        self._add_tool_controls(review_tool, self.ds_editor)

        review_bot = tk.Frame(review_lf, bg="#121212")
        review_bot.pack(fill=tk.X, pady=4, padx=5)
        tk.Button(review_bot, text="Prev", command=self.ds_editor.prev_image, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(review_bot, text="Next", command=self.ds_editor.next_image, **btn_args).pack(side=tk.LEFT, padx=5)

        tk.Button(review_bot, text="Delete Image", command=self.ds_editor.delete_image, bg="#E04A3F", fg="#FFFFFF", relief="flat", borderwidth=0, padx=10, pady=5, font=("Arial", 9, "bold")).pack(side=tk.RIGHT, padx=5)
        tk.Button(review_bot, text="Clear Current Image Mask", command=self.ds_editor.clear_mask, **btn_args).pack(side=tk.RIGHT, padx=5)

        self.auto_img_counter_lbl = tk.Label(review_bot, text="0 / 0", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold"))
        self.auto_img_counter_lbl.pack(expand=True)

        self.auto_img_canvas = tk.Canvas(self.tab_auto, bg="#000000", highlightthickness=1, highlightbackground="#333333", cursor="crosshair")
        self.auto_img_canvas.pack(fill=tk.BOTH, expand=True, padx=20, pady=(4, 15))
        self.ds_editor.add_view(self.auto_img_canvas, self.auto_img_counter_lbl, (800, 450))

    def setup_video_tab(self):
        btn_args = {"bg": "#333333", "fg": "#FFFFFF", "relief": "flat", "borderwidth": 0, "padx": 10, "pady": 5}
        tk.Label(self.tab_video, text="Video Extraction & Annotation Studio", bg="#121212", fg="#E07A5F", font=("Arial", 16, "bold")).pack(pady=(15, 5))

        top_f = tk.Frame(self.tab_video, bg="#121212")
        top_f.pack(fill=tk.X, padx=20, pady=5)

        ext_lf = ttk.LabelFrame(top_f, text=" 1. Extract Frames from Video ")
        ext_lf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))

        row1 = tk.Frame(ext_lf, bg="#121212")
        row1.pack(fill=tk.X, pady=5, padx=5)
        tk.Button(row1, text="Select Video", command=self.video_browse, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Entry(row1, textvariable=self.video_source_path, width=40, bg="#333333", fg="#FFFFFF", relief="flat", state="readonly").pack(side=tk.LEFT, padx=5)

        row2 = tk.Frame(ext_lf, bg="#121212")
        row2.pack(fill=tk.X, pady=5, padx=5)
        tk.Label(row2, text="New Folder:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        tk.Entry(row2, textvariable=self.video_folder_name, width=15, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF").pack(side=tk.LEFT, padx=5)
        tk.Label(row2, text="Interval (sec):", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        tk.Entry(row2, textvariable=self.video_interval_sec, width=5, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF").pack(side=tk.LEFT, padx=5)
        tk.Button(row2, text="Extract Frames", command=self.video_extract, bg="#81B29A", fg="#121212", font=("Arial", 9, "bold"), relief="flat", padx=10, pady=5).pack(side=tk.LEFT, padx=15)

        edit_lf = ttk.LabelFrame(top_f, text=" 2. Workspace & Annotation ")
        edit_lf.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0))

        erow1 = tk.Frame(edit_lf, bg="#121212")
        erow1.pack(fill=tk.X, pady=5, padx=5)
        tk.Button(erow1, text="Load Dataset Folder", command=self.video_load_folder, **btn_args).pack(side=tk.LEFT, padx=5)
        self._add_tool_controls(erow1, self.video_editor)

        erow2 = tk.Frame(edit_lf, bg="#121212")
        erow2.pack(fill=tk.X, pady=5, padx=5)
        tk.Label(erow2, text="Active Tag:", bg="#121212", fg="#FFFFFF", font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        self.video_tag_cb = ttk.Combobox(erow2, textvariable=self.video_active_tag, font=("Arial", 10), width=15)
        self.video_editor.add_tag_combo(self.video_tag_cb)
        self.video_tag_cb.pack(side=tk.LEFT, padx=5)

        vid_color_btn = tk.Button(erow2, text="Color", command=self.video_editor.choose_tag_color, relief="flat", borderwidth=0, padx=10, pady=3, font=("Arial", 9, "bold"))
        vid_color_btn.pack(side=tk.LEFT, padx=3)
        self.video_editor.add_color_button(vid_color_btn)

        tk.Button(erow2, text="Clear Mask", command=self.video_editor.clear_mask, **btn_args).pack(side=tk.RIGHT, padx=5)

        bot_f = tk.Frame(self.tab_video, bg="#121212")
        bot_f.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 20))

        self.video_canvas = tk.Canvas(bot_f, bg="#000000", highlightthickness=1, highlightbackground="#333333", cursor="crosshair")
        self.video_canvas.pack(fill=tk.BOTH, expand=True, pady=5)

        c_bot = tk.Frame(bot_f, bg="#121212")
        c_bot.pack(fill=tk.X, pady=5)
        tk.Button(c_bot, text="Prev", command=self.video_editor.prev_image, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(c_bot, text="Next", command=self.video_editor.next_image, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(c_bot, text="Delete Image", command=self.video_editor.delete_image, bg="#E04A3F", fg="#FFFFFF", relief="flat", padx=10, pady=5).pack(side=tk.RIGHT, padx=5)
        self.video_counter_lbl = tk.Label(c_bot, text="0 / 0", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold"))
        self.video_counter_lbl.pack(expand=True)
        self.video_editor.add_view(self.video_canvas, self.video_counter_lbl, (800, 500))

    # --- Gemini Vision Detection & Auto-Labeling Logic ---
    def _get_gemini_targets(self):
        raw = self.gemini_prompt_var.get().strip()
        if raw:
            targets = [t.strip() for t in raw.split(",") if t.strip()]
            if targets:
                return targets
        active = self.tag_var.get().strip()
        if active:
            return [active]
        if self.ds_editor.tags:
            return list(self.ds_editor.tags)
        return ["object"]

    def _call_gemini_vision(self, img_path, targets, api_key, model_name, shape_mode):
        with Image.open(img_path) as im:
            rgb_im = im.convert("RGB")
            buf = BytesIO()
            rgb_im.save(buf, format="JPEG", quality=90)
            img_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        targets_str = ", ".join(targets)
        if shape_mode == "Polygon":
            prompt = (
                f"Detect all instances of the following objects in the image: [{targets_str}]. "
                "Return ONLY a valid JSON array where each element represents a detected object with: "
                "\"label\": the exact object class name from the requested list, "
                "\"box_2d\": [ymin, xmin, ymax, xmax] normalized to 0-1000, "
                "and \"polygon\": [[y1, x1], [y2, x2], ...] containing at least 6 boundary points outlining the object normalized to 0-1000. "
                "If nothing is found, return []."
            )
        else:
            prompt = (
                f"Detect all instances of the following objects in the image: [{targets_str}]. "
                "Return ONLY a valid JSON array where each element represents a detected object with: "
                "\"label\": the exact object class name from the requested list, "
                "and \"box_2d\": [ymin, xmin, ymax, xmax] normalized to 0-1000. "
                "If nothing is found, return []."
            )

        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}}
                ]
            }],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json"
            }
        }
        body_bytes = json.dumps(payload).encode("utf-8")

        # Try requested model first; if 404 (deprecated/renamed), automatically try Gemini 3 fallbacks
        candidates_to_try = [model_name]
        for fb in ("gemini-3.0-flash", "gemini-3-flash-preview", "gemini-3.1-pro-preview", "gemini-2.5-flash"):
            if fb not in candidates_to_try:
                candidates_to_try.append(fb)

        resp_data = None
        last_err = None
        for cand_model in candidates_to_try:
            url = f"{GEMINI_API_BASE}/{cand_model}:generateContent?key={api_key}"
            req = urllib.request.Request(
                url,
                data=body_bytes,
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    resp_data = json.loads(resp.read().decode("utf-8"))
                if cand_model != model_name:
                    self.root.after(0, lambda m=cand_model: self.gemini_model_var.set(m))
                break
            except urllib.error.HTTPError as e:
                last_err = e
                if e.code == 404:
                    continue
                raise

        if resp_data is None and last_err is not None:
            raise last_err

        candidates = resp_data.get("candidates", [])
        if not candidates:
            return []
        parts = candidates[0].get("content", {}).get("parts", [])
        text_resp = "".join(p.get("text", "") for p in parts).strip()
        if not text_resp:
            return []

        if text_resp.startswith("```"):
            lines = text_resp.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            text_resp = "\n".join(lines).strip()

        parsed = json.loads(text_resp)
        if isinstance(parsed, dict):
            for k in ("objects", "detections", "items", "results"):
                if k in parsed and isinstance(parsed[k], list):
                    return parsed[k]
            return [parsed]
        if isinstance(parsed, list):
            return parsed
        return []

    def _extract_gemini_boxes_and_labels(self, img_size, detections, targets):
        w, h = img_size
        default_label = targets[0] if targets else "object"
        boxes = []
        labels = []
        for det in detections:
            if not isinstance(det, dict):
                continue
            label = str(det.get("label") or default_label).strip()
            for existing in self.ds_editor.tags + targets:
                if existing.lower() == label.lower():
                    label = existing
                    break
            val = self.ds_editor.get_or_add_tag_value(label)
            box = det.get("box_2d")
            if isinstance(box, (list, tuple)) and len(box) == 4:
                ymin, xmin, ymax, xmax = [float(v) for v in box]
                x0 = max(0, min(w - 1, int(round(xmin * w / 1000.0))))
                y0 = max(0, min(h - 1, int(round(ymin * h / 1000.0))))
                x1 = max(0, min(w - 1, int(round(xmax * w / 1000.0))))
                y1 = max(0, min(h - 1, int(round(ymax * h / 1000.0))))
                if x1 > x0 and y1 > y0:
                    boxes.append([x0, y0, x1, y1])
                    labels.append(val)
        return boxes, labels

    def _draw_gemini_detections_on_mask(self, mask_img, detections, targets, shape_mode, img_path=None):
        if shape_mode == "Gemini + SAM" and img_path is not None:
            boxes, labels = self._extract_gemini_boxes_and_labels(mask_img.size, detections, targets)
            if not boxes:
                return 0
            seg_mask, count = self._run_sam_on_boxes(img_path, boxes, labels)
            if seg_mask.size != mask_img.size:
                seg_mask = seg_mask.resize(mask_img.size, Image.NEAREST)
            alpha = seg_mask.point(lambda p: 255 if p > 0 else 0)
            mask_img.paste(seg_mask, (0, 0), alpha)
            return count

        w, h = mask_img.size
        draw = ImageDraw.Draw(mask_img)
        drawn_count = 0
        default_label = targets[0] if targets else "object"

        for det in detections:
            if not isinstance(det, dict):
                continue
            label = str(det.get("label") or default_label).strip()
            for existing in self.ds_editor.tags + targets:
                if existing.lower() == label.lower():
                    label = existing
                    break
            val = self.ds_editor.get_or_add_tag_value(label)

            poly = det.get("polygon")
            box = det.get("box_2d")

            if shape_mode == "Polygon" and isinstance(poly, list) and len(poly) >= 3:
                pts = []
                for pt in poly:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        py, px = float(pt[0]), float(pt[1])
                        ix = max(0, min(w - 1, int(round(px * w / 1000.0))))
                        iy = max(0, min(h - 1, int(round(py * h / 1000.0))))
                        pts.append((ix, iy))
                    elif isinstance(pt, dict) and "x" in pt and "y" in pt:
                        px, py = float(pt["x"]), float(pt["y"])
                        ix = max(0, min(w - 1, int(round(px * w / 1000.0))))
                        iy = max(0, min(h - 1, int(round(py * h / 1000.0))))
                        pts.append((ix, iy))
                if len(pts) >= 3:
                    draw.polygon(pts, fill=val)
                    drawn_count += 1
                    continue

            if isinstance(box, (list, tuple)) and len(box) == 4:
                ymin, xmin, ymax, xmax = [float(v) for v in box]
                x0 = max(0, min(w - 1, int(round(xmin * w / 1000.0))))
                y0 = max(0, min(h - 1, int(round(ymin * h / 1000.0))))
                x1 = max(0, min(w - 1, int(round(xmax * w / 1000.0))))
                y1 = max(0, min(h - 1, int(round(ymax * h / 1000.0))))
                if x1 > x0 and y1 > y0:
                    draw.rectangle([x0, y0, x1, y1], fill=val)
                    drawn_count += 1

        return drawn_count

    def gemini_label_current_image(self):
        api_key = self.gemini_api_key_var.get().strip()
        if not api_key:
            self.update_status("Status: Error - Please enter and save your Gemini API Key first")
            messagebox.showwarning("Missing API Key", "Please enter your Gemini API Key in the Auto-Labeling Studio tab.")
            return
        self.save_settings()

        shape_mode = self.gemini_mode_var.get()
        if shape_mode == "Gemini + SAM" and not self._get_python_for_sam():
            self.update_status("Status: Error - Activate environment first to use Gemini + SAM")
            messagebox.showwarning("Environment Inactive", "Please click 'Activate Environment' in Vision Studio first to use SAM.")
            return

        if not self.ds_editor.image_paths or self.ds_editor.index < 0:
            self.update_status("Status: Error - Load dataset images first")
            messagebox.showwarning("No Image Loaded", "Please click 'Load Dataset Images' first.")
            return
        if self.is_running:
            self.update_status("Status: Busy - Another process is currently running, please wait...")
            messagebox.showinfo("Process Running", "Another background task is still running.\nPlease wait a few seconds and try again.")
            return

        img_path = self.ds_editor.image_paths[self.ds_editor.index]
        targets = self._get_gemini_targets()
        model_name = self.gemini_model_var.get().strip() or GEMINI_MODELS[0]

        self.update_status(f"Status: Sending {os.path.basename(img_path)} to Gemini ({model_name}) searching for [{', '.join(targets)}]...")
        self.start_task(lambda: self._gemini_single_thread(img_path, targets, api_key, model_name, shape_mode))

    def _gemini_single_thread(self, img_path, targets, api_key, model_name, shape_mode):
        try:
            detections = self._call_gemini_vision(img_path, targets, api_key, model_name, shape_mode)
            with Image.open(img_path) as im:
                w, h = im.size
            temp_mask = Image.new("L", (w, h), 0)
            count = self._draw_gemini_detections_on_mask(temp_mask, detections, targets, shape_mode, img_path=img_path)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            self.root.after(0, lambda: self.update_status(f"Status: Error - Gemini HTTP {e.code} (click 'List Models' to refresh model list)"))
            self.root.after(0, self.append_console, f"Gemini API HTTP Error {e.code}:\n{err_body}\n")
            self.root.after(0, lambda: messagebox.showerror(
                f"Gemini API Error (HTTP {e.code})",
                f"Gemini returned HTTP {e.code}.\n\n"
                "Tip: Click the 'List Models' button next to the Model dropdown to automatically load the exact models supported by your key.\n\n"
                f"Details:\n{err_body[:350]}"
            ))
            return
        except Exception as e:
            self.root.after(0, lambda: self.update_status(f"Status: Error - {e}"))
            self.root.after(0, self.append_console, f"Detection Error: {e}\n")
            self.root.after(0, lambda: messagebox.showerror("Detection Error", str(e)))
            return

        def apply_to_ui():
            if self.ds_editor.base is None or not (0 <= self.ds_editor.index < len(self.ds_editor.image_paths)):
                return
            if self.ds_editor.image_paths[self.ds_editor.index] != img_path:
                return
            if self.ds_editor.mask is None:
                self.ds_editor.mask = Image.new("L", self.ds_editor.base.size, 0)
            if count > 0:
                alpha = temp_mask.point(lambda p: 255 if p > 0 else 0)
                self.ds_editor.mask.paste(temp_mask, (0, 0), alpha)
                self.ds_editor.save_mask()
                self.ds_editor.render_all()
                self.update_status(f"Status: {shape_mode} segmented {count} [{', '.join(targets)}] object(s) in {os.path.basename(img_path)}")
            else:
                self.update_status(f"Status: Gemini found 0 [{', '.join(targets)}] in {os.path.basename(img_path)} (try changing Tag/Targets, e.g. 'truck')")
                messagebox.showinfo(
                    "No Matching Objects Found",
                    f"Gemini analyzed the image but did not find any: {', '.join(targets)}\n\n"
                    "Tip: In this image, try typing 'truck, car' in the Targets field or changing the Tag to 'truck'."
                )

        self.root.after(0, apply_to_ui)

    def gemini_batch_auto_label(self):
        api_key = self.gemini_api_key_var.get().strip()
        if not api_key:
            self.update_status("Status: Error - Please enter and save your Gemini API Key first")
            messagebox.showwarning("Missing API Key", "Please enter your Gemini API Key in the Auto-Labeling Studio tab.")
            return
        self.save_settings()

        shape_mode = self.gemini_mode_var.get()
        if shape_mode == "Gemini + SAM" and not self._get_python_for_sam():
            self.update_status("Status: Error - Activate environment first to use Gemini + SAM")
            messagebox.showwarning("Environment Inactive", "Please click 'Activate Environment' in Vision Studio first to use SAM.")
            return

        target_folder = self.ds_editor.folder or "my_dataset"
        img_dir = os.path.join(target_folder, "images")
        if not os.path.isdir(img_dir):
            self.update_status(f"Status: Error - No 'images' folder found in {target_folder}")
            return
        if self.is_running:
            self.update_status("Status: Busy - Another process is already running")
            return

        targets = self._get_gemini_targets()
        model_name = self.gemini_model_var.get().strip() or GEMINI_MODELS[0]

        self.notebook.select(self.tab_main)
        self.update_status(f"Status: Running {shape_mode} Batch Auto-Labeling...")
        self.console.delete("1.0", tk.END)
        self.append_console(
            f"--- Starting {shape_mode} Batch Auto-Labeling ---\n"
            f"Model: {model_name} | Mode: {shape_mode} | Targets: {', '.join(targets)}\n"
            f"Dataset: {target_folder}\n\n"
        )
        self.start_task(lambda: self._gemini_batch_thread(target_folder, targets, api_key, model_name, shape_mode))

    def _gemini_batch_thread(self, target_folder, targets, api_key, model_name, shape_mode):
        img_dir = os.path.join(target_folder, "images")
        mask_dir = os.path.join(target_folder, "masks")
        os.makedirs(mask_dir, exist_ok=True)

        self.ds_editor.folder = target_folder
        self.ds_editor.load_tags()

        images = [f for f in sorted(os.listdir(img_dir)) if f.lower().endswith(IMG_EXTS)]
        labeled_count = 0
        skipped_count = 0

        for img_name in images:
            mask_path = os.path.join(mask_dir, os.path.splitext(img_name)[0] + ".png")
            if os.path.exists(mask_path):
                skipped_count += 1
                continue

            img_path = os.path.join(img_dir, img_name)
            try:
                detections = self._call_gemini_vision(img_path, targets, api_key, model_name, shape_mode)
                with Image.open(img_path) as im:
                    w, h = im.size
                mask_img = Image.new("L", (w, h), 0)
                count = self._draw_gemini_detections_on_mask(mask_img, detections, targets, shape_mode, img_path=img_path)
                if count > 0 and mask_img.getbbox() is not None:
                    mask_img.save(mask_path)
                    labeled_count += 1
                    self.root.after(0, self.append_console, f"[OK] {img_name}: {count} object(s) labeled ({shape_mode})\n")
                else:
                    self.root.after(0, self.append_console, f"[--] {img_name}: no matching objects found\n")
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                self.root.after(0, self.append_console, f"[ERROR] {img_name}: HTTP {e.code} - {err_body}\n")
                break
            except Exception as e:
                self.root.after(0, self.append_console, f"[ERROR] {img_name}: {e}\n")

        self.root.after(
            0, self.append_console,
            f"\n--- {shape_mode} Auto-Labeling Complete ---\nAdded {labeled_count} new masks.\nSkipped {skipped_count} existing masks.\n"
        )
        self.root.after(0, self.ds_editor.refresh_tag_combos)
        self.root.after(0, self.load_dataset_images)
        self.root.after(0, lambda: self.update_status(f"Status: {shape_mode} Auto-Labeling Complete! ({labeled_count} new masks)"))

    # --- Video Studio Logic ---
    def video_browse(self):
        filepath = filedialog.askopenfilename(title="Select Video", filetypes=[("Video Files", "*.mp4 *.avi *.mov *.mkv")])
        if filepath:
            self.video_source_path.set(filepath)

    def video_extract(self):
        if cv2 is None:
            self.update_status("Status: Error - OpenCV not found. Click 'Install Requirements' first.")
            messagebox.showerror("Dependency Missing", "OpenCV is required for video extraction.\nGo to Vision Studio and click 'Install Requirements'.")
            return
        if self.is_running:
            self.update_status("Status: Error - Another process is already running")
            return

        vid_path = self.video_source_path.get()
        folder = self.video_folder_name.get().strip()
        try:
            interval = float(self.video_interval_sec.get())
            if interval <= 0:
                raise ValueError
        except ValueError:
            self.update_status("Status: Error - Invalid interval")
            return
        if not vid_path or not os.path.exists(vid_path):
            self.update_status("Status: Error - Video file not found")
            return
        if not folder:
            self.update_status("Status: Error - Invalid folder name")
            return

        self.update_status("Status: Extracting frames...")
        self.console.delete("1.0", tk.END)
        self.append_console(f"--- Starting Video Extraction ---\nTarget Folder: {folder}\nInterval: {interval} seconds\n")
        self.start_task(lambda: self._video_extract_thread(vid_path, folder, interval))

    def _video_extract_thread(self, vid_path, folder, interval):
        target_dir = os.path.join(os.getcwd(), folder)
        img_dir = os.path.join(target_dir, "images")
        mask_dir = os.path.join(target_dir, "masks")
        os.makedirs(img_dir, exist_ok=True)
        os.makedirs(mask_dir, exist_ok=True)

        temp_vid_path = os.path.join(tempfile.gettempdir(), "tranig_temp_video.mp4")
        try:
            shutil.copy2(vid_path, temp_vid_path)
            safe_vid_path = temp_vid_path
        except Exception:
            safe_vid_path = vid_path
            temp_vid_path = None

        cap = cv2.VideoCapture(safe_vid_path)
        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0:
            cap.release()
            if temp_vid_path and os.path.exists(temp_vid_path):
                try:
                    os.remove(temp_vid_path)
                except OSError:
                    pass
            self.root.after(0, lambda: self.update_status("Status: Error - Failed to read video FPS"))
            self.root.after(0, self.append_console, "Error: Unsupported format or corrupted file.\n")
            return

        frame_skip = max(1, int(fps * interval))
        count, saved = 0, 0
        while cap.isOpened():
            ret = cap.grab()
            if not ret:
                break
            if count % frame_skip == 0:
                ret, frame = cap.retrieve()
                if ret:
                    out_path = os.path.join(img_dir, f"frame_{saved:05d}.jpg")
                    is_success, buf = cv2.imencode(".jpg", frame)
                    if is_success:
                        buf.tofile(out_path)
                    saved += 1
                    if saved % 10 == 0:
                        self.root.after(0, self.append_console, f"Extracted {saved} frames so far...\n")
            count += 1

        cap.release()
        if temp_vid_path and os.path.exists(temp_vid_path):
            try:
                os.remove(temp_vid_path)
            except OSError:
                pass

        self.root.after(0, self.append_console, f"--- Video Extraction Complete! Total frames: {saved} ---\n")
        self.root.after(0, lambda: self.video_finish_extract(target_dir, saved))

    def video_finish_extract(self, target_dir, saved_count):
        self.video_editor.load_folder(target_dir)
        self.ds_editor.load_folder(target_dir)
        self.update_status(f"Status: Extracted {saved_count} frames to {target_dir}")

    def video_load_folder(self):
        folder = filedialog.askdirectory(title="Select Dataset Folder (must contain 'images')")
        if folder:
            self.video_editor.load_folder(folder)

    # --- Training Studio (DeepLabV3 semantic segmentation) ---
    def setup_training_tab(self):
        btn_args = {"bg": "#333333", "fg": "#FFFFFF", "relief": "flat", "borderwidth": 0, "padx": 10, "pady": 5}
        tk.Label(self.tab_train, text="Training Studio (PyTorch / torchvision - DeepLabV3)", bg="#121212", fg="#E07A5F", font=("Arial", 16, "bold")).pack(pady=(15, 5))
        tk.Label(self.tab_train, text="Semantic segmentation. Reads pixel masks (images/ + masks/ + classes.txt) and trains a standalone DeepLabV3 model.", bg="#121212", fg="#AAAAAA", font=("Arial", 10)).pack(pady=(0, 10))

        data_lf = ttk.LabelFrame(self.tab_train, text=" 1. Dataset ")
        data_lf.pack(fill=tk.X, padx=20, pady=5)
        d_row = tk.Frame(data_lf, bg="#121212")
        d_row.pack(fill=tk.X, pady=8, padx=5)
        tk.Button(d_row, text="Select Dataset Folder", command=self.train_browse_dataset, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(d_row, text="Use my_dataset", command=lambda: self.train_set_dataset(os.path.abspath("my_dataset")), **btn_args).pack(side=tk.LEFT, padx=5)
        self.train_dataset_lbl = tk.Label(d_row, text="No dataset selected", bg="#121212", fg="#FFFFFF", font=("Arial", 10))
        self.train_dataset_lbl.pack(side=tk.LEFT, padx=10)

        cfg_lf = ttk.LabelFrame(self.tab_train, text=" 2. Training Configuration ")
        cfg_lf.pack(fill=tk.X, padx=20, pady=5)
        c_row = tk.Frame(cfg_lf, bg="#121212")
        c_row.pack(fill=tk.X, pady=8, padx=5)

        tk.Label(c_row, text="Architecture:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=5)
        arch_cb = ttk.Combobox(c_row, textvariable=self.train_arch_var, font=("Arial", 10), width=22, state="readonly")
        arch_cb['values'] = ARCHS
        arch_cb.pack(side=tk.LEFT, padx=5)

        tk.Label(c_row, text="Epochs:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=(15, 2))
        tk.Entry(c_row, textvariable=self.train_epochs_var, width=5, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF").pack(side=tk.LEFT, padx=2)
        tk.Label(c_row, text="Batch:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=(15, 2))
        tk.Entry(c_row, textvariable=self.train_batch_var, width=5, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF").pack(side=tk.LEFT, padx=2)
        tk.Label(c_row, text="LR:", bg="#121212", fg="#FFFFFF", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=(15, 2))
        tk.Entry(c_row, textvariable=self.train_lr_var, width=7, bg="#333333", fg="#FFFFFF", relief="flat", insertbackground="#FFFFFF").pack(side=tk.LEFT, padx=2)

        act_lf = ttk.LabelFrame(self.tab_train, text=" 3. Train & Test ")
        act_lf.pack(fill=tk.X, padx=20, pady=5)
        a_row = tk.Frame(act_lf, bg="#121212")
        a_row.pack(fill=tk.X, pady=8, padx=5)
        tk.Button(a_row, text="Start Training", command=self.train_model, bg="#81B29A", fg="#121212", font=("Arial", 10, "bold"), relief="flat", padx=15, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(a_row, text="Test Model on Image", command=self.train_test_model, **btn_args).pack(side=tk.LEFT, padx=5)
        tk.Button(a_row, text="Open Models Folder", command=self.open_models_folder, **btn_args).pack(side=tk.LEFT, padx=5)
        self.train_status_lbl = tk.Label(a_row, text="Output folder: models/ (new model per run)", bg="#121212", fg="#AAAAAA", font=("Arial", 10))
        self.train_status_lbl.pack(side=tk.LEFT, padx=10)

        tk.Label(self.tab_train, text="Training progress is streamed to the Vision Studio console.", bg="#121212", fg="#555555", font=("Arial", 9)).pack(pady=10)

    def open_models_folder(self):
        models_dir = os.path.abspath("models")
        os.makedirs(models_dir, exist_ok=True)
        self._open_file(models_dir)

    def train_browse_dataset(self):
        folder = filedialog.askdirectory(title="Select Dataset Folder (must contain 'images' and 'masks')")
        if folder:
            self.train_set_dataset(folder)

    def train_set_dataset(self, folder):
        if not os.path.exists(os.path.join(folder, "images")):
            self.update_status("Status: Error - Folder has no 'images' subfolder")
            self.train_dataset_lbl.config(text="Invalid folder (no images/)")
            return
        self.train_dataset_dir = folder
        self.train_classes = self._read_dataset_classes(folder)
        name = os.path.basename(folder.rstrip(os.sep)) or folder
        if self.train_classes:
            self.train_dataset_lbl.config(text=f"{name}  |  {len(self.train_classes)} classes: {', '.join(self.train_classes)}")
        else:
            self.train_dataset_lbl.config(text=f"{name}  |  no classes/masks found")
        self.update_status(f"Status: Dataset set to {name}")

    def _read_dataset_classes(self, folder):
        classes_path = os.path.join(folder, "classes.txt")
        if os.path.exists(classes_path):
            try:
                with open(classes_path, "r", encoding="utf-8-sig") as f:
                    names = [line.strip() for line in f if line.strip()]
            except (OSError, UnicodeError):
                names = []
            if names:
                return names
        mask_dir = os.path.join(folder, "masks")
        max_id = 0
        if HAS_PIL and os.path.exists(mask_dir):
            for fn in os.listdir(mask_dir):
                if fn.lower().endswith(".png"):
                    try:
                        with Image.open(os.path.join(mask_dir, fn)) as m:
                            if m.mode in ("L", "P"):
                                max_id = max(max_id, Image.frombytes("L", m.size, m.tobytes()).getextrema()[1])
                    except Exception:
                        pass
        if max_id > 0:
            return [f"class_{i}" for i in range(1, max_id + 1)]
        return []

    def train_model(self):
        if not self.venv_python:
            self.update_status("Status: Error - Please activate environment first")
            return
        if not self.train_dataset_dir:
            self.update_status("Status: Error - Please select a dataset folder first")
            return
        self.train_set_dataset(self.train_dataset_dir)
        if not self.train_classes:
            self.update_status("Status: Error - No classes found in dataset")
            return
        try:
            epochs = int(self.train_epochs_var.get())
            batch = int(self.train_batch_var.get())
            lr = float(self.train_lr_var.get())
            if epochs <= 0 or batch <= 0 or lr <= 0:
                raise ValueError
        except ValueError:
            self.update_status("Status: Error - Invalid epochs / batch / lr")
            return
        if self.is_running:
            self.update_status("Status: Error - Another process is already running")
            return

        models_dir = os.path.abspath("models")
        os.makedirs(models_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(models_dir, f"model_{timestamp}.pth")
        self.train_status_lbl.config(text=f"Training -> models/model_{timestamp}.pth")

        script = self._build_train_script(self.train_dataset_dir, self.train_arch_var.get(), epochs, batch, lr, out_path, self.train_classes)
        with open("train_torch_script.py", "w", encoding="utf-8") as f:
            f.write(script)

        self.notebook.select(self.tab_main)
        self.update_status("Status: Training started...")
        self.console.delete("1.0", tk.END)
        self.append_console(f"--- Training {self.train_arch_var.get()} on {len(self.train_classes)} classes ---\n")
        self.append_console(f"Target Model File: {out_path}\n")
        self.start_task(self._train_thread)

    def _train_thread(self):
        self.stream_subprocess([self.venv_python, "train_torch_script.py"])
        if os.path.exists("train_torch_script.py"):
            try:
                os.remove("train_torch_script.py")
            except OSError:
                pass
        self.root.after(0, lambda: self.update_status("Status: Training finished (see console)"))

    def train_test_model(self):
        if not self.venv_python:
            self.update_status("Status: Error - Please activate environment first")
            return
        init_dir = os.path.abspath("models") if os.path.exists("models") else os.getcwd()
        model_path = filedialog.askopenfilename(title="Select Trained Model (.pth)", initialdir=init_dir, filetypes=[("PyTorch Model", "*.pth")])
        if not model_path:
            return
        image_path = filedialog.askopenfilename(title="Select Image to Test", filetypes=[("Images", "*.png *.jpg *.jpeg")])
        if not image_path:
            return
        if self.is_running:
            self.update_status("Status: Error - Another process is already running")
            return

        out_path = os.path.splitext(image_path)[0] + "_pred.jpg"
        script = self._build_infer_script(model_path, image_path, out_path, 0.5)
        with open("infer_torch_script.py", "w", encoding="utf-8") as f:
            f.write(script)

        self.notebook.select(self.tab_main)
        self.update_status("Status: Running inference...")
        self.console.delete("1.0", tk.END)
        self.append_console("--- Running inference ---\n")
        self.start_task(lambda: self._infer_thread(out_path))

    def _infer_thread(self, out_path):
        self.stream_subprocess([self.venv_python, "infer_torch_script.py"])
        if os.path.exists("infer_torch_script.py"):
            try:
                os.remove("infer_torch_script.py")
            except OSError:
                pass
        if os.path.exists(out_path):
            self.root.after(0, lambda: self._open_file(out_path))
            self.root.after(0, lambda: self.update_status(f"Status: Saved prediction to {os.path.basename(out_path)}"))
        else:
            self.root.after(0, lambda: self.update_status("Status: Inference finished (see console)"))

    def _open_file(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    _TORCH_MODEL_BODY = '''
import os, sys, shutil
try:
    import torch
    import torch.nn.functional as F
    import torchvision
    import torchvision.transforms.functional as TF
    import numpy as np
    from PIL import Image
except ImportError:
    print("Error: torch/torchvision not found. Click 'Install Requirements' first.")
    sys.exit(1)

MEAN = [0.485, 0.456, 0.406]
STD = [0.229, 0.224, 0.225]


def build_model(arch, num_classes, pretrained):
    from torchvision.models import segmentation
    if arch == "DeepLabV3 MobileNetV3":
        builder = segmentation.deeplabv3_mobilenet_v3_large
    else:
        builder = segmentation.deeplabv3_resnet50
    if pretrained:
        model = builder(weights="DEFAULT")
    else:
        model = builder(weights=None, weights_backbone=None)
    model.aux_classifier = None
    model.classifier[4] = torch.nn.Conv2d(model.classifier[4].in_channels, num_classes, kernel_size=1)
    return model


def to_input(img, size):
    x = TF.to_tensor(img.resize((size, size), Image.BILINEAR))
    return TF.normalize(x, MEAN, STD)


def load_trained(path, device):
    try:
        ckpt = torch.load(path, map_location="cpu", weights_only=False)
    except TypeError:
        ckpt = torch.load(path, map_location="cpu")
    classes = list(ckpt.get("classes", []))
    model = build_model(ckpt.get("arch", "DeepLabV3 ResNet-50"), len(classes) + 1, False)
    model.load_state_dict(ckpt["model_state"])
    model.to(device).eval()
    return model, classes, int(ckpt.get("img_size", 512))


def predict(model, img, size, device, conf):
    w, h = img.size
    with torch.no_grad():
        logits = model(to_input(img, size).unsqueeze(0).to(device))["out"]
        logits = F.interpolate(logits, size=(h, w), mode="bilinear", align_corners=False)
        score, pred = torch.softmax(logits, dim=1)[0].max(dim=0)
        pred[score < conf] = 0
    return pred.cpu().numpy().astype(np.uint8)
'''

    def _build_train_script(self, dataset_dir, arch, epochs, batch, lr, out_path, classes):
        header = (
            "DATASET_DIR = %r\n"
            "ARCH = %r\n"
            "EPOCHS = %d\n"
            "BATCH = %d\n"
            "LR = %r\n"
            "OUT_PATH = %r\n"
            "CLASSES = %r\n"
            "IMG_SIZE = %d\n"
        ) % (dataset_dir, arch, epochs, batch, lr, out_path, list(classes), 512)
        body = '''
from datetime import datetime
from torch.utils.data import Dataset, DataLoader

IMG_DIR = os.path.join(DATASET_DIR, "images")
MASK_DIR = os.path.join(DATASET_DIR, "masks")
IMG_EXTS = (".png", ".jpg", ".jpeg")


def load_classes():
    if CLASSES:
        return list(CLASSES)
    path = os.path.join(DATASET_DIR, "classes.txt")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            return [line.strip() for line in f if line.strip()]
    return []


def list_samples_from(img_dir, mask_dir):
    samples = []
    if not os.path.isdir(img_dir):
        return samples
    for name in sorted(os.listdir(img_dir)):
        if not name.lower().endswith(IMG_EXTS):
            continue
        mask = os.path.join(mask_dir, os.path.splitext(name)[0] + ".png")
        if os.path.exists(mask):
            samples.append((os.path.join(img_dir, name), mask))
    return samples


class SegmentationDataset(Dataset):
    def __init__(self, samples, num_classes):
        self.samples = samples
        self.num_classes = num_classes

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img_path, mask_path = self.samples[idx]
        with Image.open(img_path) as im:
            img = im.convert("RGB")
        with Image.open(mask_path) as m:
            m = m if m.mode in ("L", "P") else m.convert("L")
            mask = np.array(m.resize((IMG_SIZE, IMG_SIZE), Image.NEAREST), dtype=np.int64)
        mask[mask >= self.num_classes] = 255
        mask[mask == 0] = 255
        return to_input(img, IMG_SIZE), torch.from_numpy(mask)


def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("Device:", device, flush=True)
    classes = load_classes()
    if not classes:
        print("Error: no classes found (classes.txt) in", DATASET_DIR)
        sys.exit(1)

    split_train_img = os.path.join(DATASET_DIR, "split", "train", "images")
    split_train_mask = os.path.join(DATASET_DIR, "split", "train", "masks")
    split_val_img = os.path.join(DATASET_DIR, "split", "val", "images")
    split_val_mask = os.path.join(DATASET_DIR, "split", "val", "masks")

    val_samples = []
    if os.path.isdir(split_train_img) and os.path.isdir(split_val_img):
        train_samples = list_samples_from(split_train_img, split_train_mask)
        val_samples = list_samples_from(split_val_img, split_val_mask)
        if len(train_samples) >= 2:
            print(f"Using split dataset: {len(train_samples)} train, {len(val_samples)} val", flush=True)
        else:
            train_samples = list_samples_from(IMG_DIR, MASK_DIR)
            val_samples = []
    else:
        train_samples = list_samples_from(IMG_DIR, MASK_DIR)

    print("Found", len(train_samples), "training images with masks", flush=True)
    if len(train_samples) < 2:
        print("Error: need at least 2 images with masks in", MASK_DIR)
        sys.exit(1)

    num_classes = len(classes) + 1
    print("Classes:", classes, flush=True)
    print("Unpainted pixels are ignored - only painted areas are used for training", flush=True)

    batch = max(2, min(BATCH, len(train_samples)))
    if batch != BATCH:
        print("Batch size set to", batch, "(DeepLabV3 needs at least 2 images per batch)", flush=True)

    ds = SegmentationDataset(train_samples, num_classes)
    loader = DataLoader(ds, batch_size=batch, shuffle=True, drop_last=True)

    val_loader = None
    if val_samples:
        val_ds = SegmentationDataset(val_samples, num_classes)
        val_loader = DataLoader(val_ds, batch_size=max(1, min(batch, len(val_samples))), shuffle=False)

    model = build_model(ARCH, num_classes, True).to(device)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.SGD(params, lr=LR, momentum=0.9, weight_decay=0.0001)
    criterion = torch.nn.CrossEntropyLoss(ignore_index=255)

    models_dir = os.path.abspath("models")
    os.makedirs(models_dir, exist_ok=True)
    out_path = OUT_PATH
    if os.path.basename(out_path) == "model.pth" and os.path.dirname(out_path) == "":
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(models_dir, f"model_{ts}.pth")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    best_out_path = os.path.join(os.path.dirname(os.path.abspath(out_path)), "best_" + os.path.basename(out_path))
    best_loss = float("inf")

    for epoch in range(EPOCHS):
        model.train()
        running = 0.0
        for images, masks in loader:
            images = images.to(device)
            masks = masks.to(device)
            if not (masks != 255).any():
                continue
            loss = criterion(model(images)["out"], masks)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            running += float(loss.item())
        train_loss = running / max(1, len(loader))

        if val_loader is not None:
            model.eval()
            val_running = 0.0
            with torch.no_grad():
                for v_images, v_masks in val_loader:
                    v_images = v_images.to(device)
                    v_masks = v_masks.to(device)
                    if not (v_masks != 255).any():
                        continue
                    v_loss = criterion(model(v_images)["out"], v_masks)
                    val_running += float(v_loss.item())
            val_loss = val_running / max(1, len(val_loader))
            print("Epoch %d/%d - loss: %.4f - val_loss: %.4f" % (epoch + 1, EPOCHS, train_loss, val_loss), flush=True)
            metric_loss = val_loss
        else:
            print("Epoch %d/%d - loss: %.4f" % (epoch + 1, EPOCHS, train_loss), flush=True)
            metric_loss = train_loss

        if metric_loss < best_loss:
            best_loss = metric_loss
            torch.save({"model_state": model.state_dict(), "classes": classes, "arch": ARCH, "img_size": IMG_SIZE}, best_out_path)

    ckpt_data = {"model_state": model.state_dict(), "classes": classes, "arch": ARCH, "img_size": IMG_SIZE}
    torch.save(ckpt_data, out_path)
    print("Saved model to", out_path, flush=True)
    print("Saved best checkpoint to", best_out_path, flush=True)

    try:
        shutil.copy2(out_path, "model.pth")
    except Exception:
        pass


if __name__ == "__main__":
    main()
'''
        return header + self._TORCH_MODEL_BODY + body

    def _build_infer_script(self, model_path, image_path, out_path, conf):
        colors_list = self.ds_editor.get_ordered_colors_list()
        header = (
            "MODEL_PATH = %r\n"
            "IMAGE_PATH = %r\n"
            "OUT_PATH = %r\n"
            "CONF = %r\n"
            "COLORS = %r\n"
        ) % (model_path, image_path, out_path, conf, colors_list)
        body = '''

def overlay(img, pred):
    palette = np.zeros((256, 3), dtype=np.float32)
    for i in range(1, 256):
        palette[i] = COLORS[(i - 1) % len(COLORS)]
    out = np.array(img, dtype=np.float32)
    sel = pred > 0
    out[sel] = out[sel] * 0.5 + palette[pred[sel]] * 0.5
    return Image.fromarray(out.astype(np.uint8))


device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model, classes, size = load_trained(MODEL_PATH, device)
with Image.open(IMAGE_PATH) as im:
    img = im.convert("RGB")
pred = predict(model, img, size, device, CONF)

found = 0
for i, name in enumerate(classes, start=1):
    count = int((pred == i).sum())
    if count:
        found += 1
        r, g, b = COLORS[(i - 1) % len(COLORS)]
        print("%s (#%02X%02X%02X): %.2f%% of pixels" % (name, r, g, b, 100.0 * count / pred.size), flush=True)
if not found:
    print("No objects found above confidence %.2f" % CONF, flush=True)

overlay(img, pred).save(OUT_PATH)
print("Saved:", OUT_PATH, flush=True)
'''
        return header + self._TORCH_MODEL_BODY + body

    def _build_autolabel_script(self, model_path, dataset_dir, conf):
        header = (
            "MODEL_PATH = %r\n"
            "DATASET_DIR = %r\n"
            "CONF = %r\n"
        ) % (model_path, dataset_dir, conf)
        body = '''
IMG_DIR = os.path.join(DATASET_DIR, "images")
MASK_DIR = os.path.join(DATASET_DIR, "masks")
CLASSES_PATH = os.path.join(DATASET_DIR, "classes.txt")

try:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, model_classes, size = load_trained(MODEL_PATH, device)

    tags = []
    if os.path.exists(CLASSES_PATH):
        with open(CLASSES_PATH, "r", encoding="utf-8-sig") as f:
            tags = [line.strip() for line in f if line.strip()]
    lut = np.zeros(256, dtype=np.uint8)
    for i, name in enumerate(model_classes, start=1):
        if name not in tags:
            tags.append(name)
        lut[i] = tags.index(name) + 1
    with open(CLASSES_PATH, "w", encoding="utf-8") as f:
        f.write("\\n".join(tags) + "\\n")

    os.makedirs(MASK_DIR, exist_ok=True)
    labeled_count = 0
    skipped_count = 0

    for img_name in sorted(os.listdir(IMG_DIR)):
        if not img_name.lower().endswith((".png", ".jpg", ".jpeg")):
            continue
        mask_path = os.path.join(MASK_DIR, os.path.splitext(img_name)[0] + ".png")
        if os.path.exists(mask_path):
            skipped_count += 1
            continue
        with Image.open(os.path.join(IMG_DIR, img_name)) as im:
            img = im.convert("RGB")
        mask = lut[predict(model, img, size, device, CONF)]
        if mask.any():
            Image.fromarray(mask).save(mask_path)
            labeled_count += 1
            print("Auto-labeled:", img_name, flush=True)

    print("\\n--- Auto-Labeling Complete ---")
    print("Added %d new masks." % labeled_count)
    print("Skipped %d existing masks." % skipped_count)
except Exception as e:
    print("Error during auto-labeling:", e)
'''
        return header + self._TORCH_MODEL_BODY + body

    def load_file(self, filename):
        if os.path.exists(filename):
            with open(filename, "r", encoding="utf-8") as f:
                content = f.read()
            self.editor.delete("1.0", tk.END)
            self.editor.insert(tk.END, content)
            self.current_file = filename
            self.update_status(f"Status: Loaded {filename}")
        else:
            self.update_status(f"Status: {filename} not found")

    def save_file(self):
        if self.current_file:
            content = self.editor.get("1.0", "end-1c")
            with open(self.current_file, "w", encoding="utf-8") as f:
                f.write(content)
            self.update_status(f"Status: Saved {self.current_file}")
        else:
            self.update_status("Status: No file loaded to save")

    def run_file(self, filename):
        if not self.venv_python:
            self.update_status("Status: Error - Please activate environment first")
            return
        if os.path.exists(filename):
            if self.is_running:
                self.update_status("Status: Error - Another process is already running")
                return
            self.update_status(f"Status: Running {filename}...")
            self.console.delete("1.0", tk.END)
            self.append_console(f"--- Starting {filename} ---\n")
            self.start_task(lambda: self._run_file_thread(filename))
        else:
            self.update_status(f"Status: {filename} not found")

    def _run_file_thread(self, filename):
        returncode = self.stream_subprocess([self.venv_python, filename])
        self.root.after(0, self.append_console, f"\n--- Process finished with code {returncode} ---\n")

    def split_dataset(self):
        try:
            train_pct = float(self.train_pct_var.get()) / 100.0
            if train_pct <= 0 or train_pct >= 1:
                raise ValueError
        except ValueError:
            self.update_status("Status: Error - Invalid split percentage")
            return

        target_folder = self.ds_editor.folder or "my_dataset"
        img_dir = os.path.join(target_folder, "images")
        mask_dir = os.path.join(target_folder, "masks")

        if not os.path.exists(img_dir):
            self.update_status("Status: Error - No images found to split")
            return

        images = [f for f in os.listdir(img_dir) if f.lower().endswith(IMG_EXTS)]
        if not images:
            self.update_status("Status: Error - No images found to split")
            return

        random.shuffle(images)
        train_count = int(len(images) * train_pct)
        train_imgs = images[:train_count]
        val_imgs = images[train_count:]

        split_base = os.path.join(target_folder, "split")
        if os.path.exists(split_base):
            shutil.rmtree(split_base)

        for part, part_imgs in (("train", train_imgs), ("val", val_imgs)):
            part_img_dir = os.path.join(split_base, part, "images")
            part_mask_dir = os.path.join(split_base, part, "masks")
            os.makedirs(part_img_dir, exist_ok=True)
            os.makedirs(part_mask_dir, exist_ok=True)
            for img in part_imgs:
                shutil.copy(os.path.join(img_dir, img), os.path.join(part_img_dir, img))
                mask = os.path.splitext(img)[0] + ".png"
                mask_path = os.path.join(mask_dir, mask)
                if os.path.exists(mask_path):
                    shutil.copy(mask_path, os.path.join(part_mask_dir, mask))
            classes_src = os.path.join(target_folder, "classes.txt")
            if os.path.exists(classes_src):
                shutil.copy(classes_src, os.path.join(split_base, part, "classes.txt"))
            else:
                with open(os.path.join(split_base, part, "classes.txt"), "w", encoding="utf-8") as f:
                    f.write("\n".join(self.ds_editor.tags) + "\n")

        self.update_status(f"Status: Split {len(train_imgs)} Train / {len(val_imgs)} Val into {target_folder}/split")

    def select_auto_model(self):
        init_dir = os.path.abspath("models") if os.path.exists("models") else os.getcwd()
        filepath = filedialog.askopenfilename(title="Select Trained Model (.pth)", initialdir=init_dir, filetypes=[("PyTorch Model", "*.pth")])
        if filepath:
            self.auto_model_path = filepath
            model_name = os.path.basename(filepath)
            self.update_status(f"Status: Selected auto-label model: {model_name}")
            short_name = model_name if len(model_name) <= 12 else model_name[:10] + "..."
            self.auto_model_btn.config(text=f"Model: {short_name}", bg="#E07A5F", fg="#121212", font=("Arial", 9, "bold"))

    def auto_label_images(self):
        if not self.venv_python:
            self.update_status("Status: Error - Activate environment first")
            return
        if not self.auto_model_path or not os.path.exists(self.auto_model_path):
            self.update_status("Status: Error - Please select a trained model (.pth) first")
            return

        try:
            float(self.conf_pct_var.get())
        except ValueError:
            self.update_status("Status: Error - Invalid confidence percentage")
            return

        if self.is_running:
            self.update_status("Status: Error - Another process is already running")
            return

        self.notebook.select(self.tab_main)
        self.update_status("Status: Starting Auto-Labeling...")
        self.console.delete("1.0", tk.END)
        self.append_console("--- Starting Auto-Labeling on Remaining Images ---\n")
        self.start_task(self._auto_label_thread)

    def _auto_label_thread(self):
        target_folder = self.ds_editor.folder or "my_dataset"
        script = self._build_autolabel_script(self.auto_model_path, target_folder, float(self.conf_pct_var.get()) / 100.0)
        with open("auto_label_script.py", "w", encoding="utf-8") as f:
            f.write(script)

        self.stream_subprocess([self.venv_python, "auto_label_script.py"])

        if os.path.exists("auto_label_script.py"):
            os.remove("auto_label_script.py")

        self.root.after(0, self.load_dataset_images)
        self.root.after(0, lambda: self.update_status("Status: Auto-Labeling Complete!"))

    def start_move(self, event):
        self.x = event.x
        self.y = event.y

    def do_move(self, event):
        if self.is_maximized:
            return
        x = self.root.winfo_pointerx() - self.x
        y = self.root.winfo_pointery() - self.y
        self.root.geometry(f"+{x}+{y}")

    def show_help(self):
        if os.path.exists("guide.html"):
            webbrowser.open("file://" + os.path.abspath("guide.html"))
            self.update_status("Status: Opened guide.html in browser")
        else:
            self.update_status("Status: Error - guide.html not found in folder")

    def update_status(self, text):
        self.status_lbl.config(text=text)
        if self.auto_status_lbl is not None:
            color = "#E04A3F" if "Error" in text else "#81B29A"
            self.auto_status_lbl.config(text=text, fg=color)

    def append_console(self, text):
        self.console.insert(tk.END, text)
        self.console.see(tk.END)

    def set_env_path(self):
        selected_path = filedialog.askdirectory(title="Select Environment Folder")
        if selected_path:
            self._stop_sam_worker()
            self.env_path = selected_path
            self.save_settings()
            env_name = os.path.basename(self.env_path)
            self.update_status(f"Status: Env path set to {env_name}")
            self.activate_btn.config(bg="#333333", fg="#FFFFFF")
            self.venv_python = None

    def create_env(self):
        self.update_status("Status: Creating Environment & Dataset Folders...")
        self.start_task(self._create_env_thread)

    def _create_env_thread(self):
        subprocess.run([sys.executable, "-m", "venv", self.env_path], check=False)
        os.makedirs(os.path.join("my_dataset", "images"), exist_ok=True)
        os.makedirs(os.path.join("my_dataset", "masks"), exist_ok=True)
        os.makedirs("models", exist_ok=True)

        classes_path = os.path.join("my_dataset", "classes.txt")
        if not os.path.exists(classes_path):
            with open(classes_path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.ds_editor.tags) + "\n")

        if not os.path.exists("train_deeplab.py"):
            with open("train_deeplab.py", "w", encoding="utf-8") as f:
                f.write(self._build_train_script("my_dataset", ARCHS[0], 50, 2, 0.005, "model.pth", []))

        if not os.path.exists("run_deeplab.py"):
            with open("run_deeplab.py", "w", encoding="utf-8") as f:
                f.write(self._build_infer_script("model.pth", "test.jpg", "test_pred.jpg", 0.5))

        self.root.after(0, lambda: self.update_status("Status: Environment and Folders Created"))

    def activate_env(self):
        self._stop_sam_worker()
        if os.name == "nt":
            python_path = os.path.join(self.env_path, "Scripts", "python.exe")
        else:
            python_path = os.path.join(self.env_path, "bin", "python")
        if os.path.exists(python_path):
            self.venv_python = python_path
            env_name = os.path.basename(os.path.abspath(self.env_path))
            self.update_status(f"Status: Activated ({env_name})")
            self.activate_btn.config(bg="#81B29A", fg="#FFFFFF")
        else:
            self.update_status("Status: Error - Environment not found")
            self.activate_btn.config(bg="#333333", fg="#FFFFFF")

    def install_requirements(self):
        if not self.venv_python:
            self.update_status("Status: Error - Please activate environment first")
            return
        self._stop_sam_worker()
        cuda_choice = self.cuda_ver_var.get()
        self.update_status(f"Status: Installing Requirements ({cuda_choice} + SAM)...")
        self.console.delete("1.0", tk.END)
        self.append_console(f"--- Starting Installation (PyTorch target: {cuda_choice} + SAM support) ---\n")
        self.start_task(lambda: self._install_requirements_thread(cuda_choice))

    def _install_requirements_thread(self, cuda_choice):
        index_url = f"{PYTORCH_WHL_BASE}/{cuda_choice}"
        torch_cmd = [self.venv_python, "-m", "pip", "install", "torch", "torchvision", "--index-url", index_url]

        self.stream_subprocess(torch_cmd)
        self.stream_subprocess([self.venv_python, "-m", "pip", "install", "numpy", "pillow", "opencv-python", "transformers"])

        self.root.after(0, self.append_console, "\n--- Installation Finished ---\n")
        self.root.after(0, lambda: self.update_status(f"Status: Requirements Installed ({cuda_choice} + SAM)"))

    def check_gpu(self):
        if not self.venv_python:
            self.update_status("Status: Error - Please activate environment first")
            return
        self.update_status("Status: Checking GPU...")
        self.console.delete("1.0", tk.END)
        self.append_console("--- Checking GPU / CUDA Status ---\n")
        self.start_task(self._check_gpu_thread)

    def _check_gpu_thread(self):
        code = (
            "import torch\n"
            "print(f'PyTorch Version: {torch.__version__}')\n"
            "print(f'CUDA Available: {torch.cuda.is_available()}')\n"
            "if torch.cuda.is_available():\n"
            "    print(f'CUDA Runtime: {torch.version.cuda}')\n"
            "    print(f'GPU Name: {torch.cuda.get_device_name(0)}')\n"
        )
        self.stream_subprocess([self.venv_python, "-c", code])
        self.root.after(0, self.append_console, "\n--- Check Finished ---\n")
        self.root.after(0, lambda: self.update_status("Status: GPU Check Complete"))

    def open_venv_folder(self):
        venv_path = os.path.abspath(self.env_path)
        if os.path.exists(venv_path):
            if os.name == 'nt':
                os.startfile(venv_path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', venv_path])
            else:
                subprocess.Popen(['xdg-open', venv_path])
            self.update_status("Status: Opened env folder")
        else:
            self.update_status("Status: Error - env folder does not exist yet")

    def open_images_folder(self):
        target_folder = self.ds_editor.folder or "my_dataset"
        img_path = os.path.abspath(os.path.join(target_folder, "images"))
        if os.path.exists(img_path):
            if os.name == 'nt':
                os.startfile(img_path)
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', img_path])
            else:
                subprocess.Popen(['xdg-open', img_path])
            self.update_status("Status: Opened images folder")
        else:
            self.update_status("Status: Error - images folder does not exist yet")

    def select_dataset_folder(self):
        folder = filedialog.askdirectory(title="Select Dataset Folder (must contain 'images')")
        if folder:
            self.ds_editor.load_folder(folder)

    def load_dataset_images(self):
        target_folder = self.ds_editor.folder or "my_dataset"
        self.ds_editor.load_folder(target_folder)


if __name__ == "__main__":
    root = tk.Tk()
    app = TranigStudioApp(root)
    root.mainloop()