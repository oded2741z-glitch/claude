import base64
import math
import os
import queue
import random
import re
import socket
import struct
import sys
import threading
import time
import traceback
import tkinter as tk
from fractions import Fraction
from tkinter import filedialog
from urllib.parse import urlparse

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
os.environ["RF_HOME"] = APP_DIR
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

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
PERSON_IDS = {1}
VEHICLE_IDS = {3, 4, 6, 8}
BOX_PERSON = (255, 255, 255)
BOX_VEHICLE = (0, 102, 255)
LABEL_BG = (18, 18, 18)
RTP_PT = 96
RTP_MAX_PAYLOAD = 1400
RTSP_MAX_WIDTH = 1280


def log_error(title):
    try:
        with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {title}\n")
            f.write(traceback.format_exc())
            f.write("\n")
    except OSError:
        pass


def estimate_distance(real_height, box_height, frame_width, fov_deg):
    if box_height <= 0:
        return None
    focal = (frame_width / 2.0) / math.tan(math.radians(fov_deg) / 2.0)
    return real_height * focal / box_height


def draw_detections(frame, detections, fov_deg, allowed=None):
    h, w = frame.shape[:2]
    scale = max(0.5, w / 1280.0)
    thick = max(1, int(round(2 * scale)))
    for (x1, y1, x2, y2), cid in zip(detections.xyxy, detections.class_id):
        cid = int(cid)
        if cid not in CLASSES or (allowed is not None and cid not in allowed):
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


def split_nals(data):
    nals = []
    i = 0
    n = len(data)
    starts = []
    while i < n - 2:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 1:
            starts.append(i + 3)
            i += 3
        else:
            i += 1
    for k, s in enumerate(starts):
        e = starts[k + 1] - 3 if k + 1 < len(starts) else n
        nal = data[s:e].rstrip(b"\x00") if k + 1 < len(starts) else data[s:e]
        if nal:
            nals.append(nal)
    return nals


def packetize(nals):
    payloads = []
    for idx, nal in enumerate(nals):
        last_nal = idx == len(nals) - 1
        if len(nal) <= RTP_MAX_PAYLOAD:
            payloads.append((nal, last_nal))
            continue
        header = nal[0]
        indicator = (header & 0xE0) | 28
        nal_type = header & 0x1F
        data = nal[1:]
        step = RTP_MAX_PAYLOAD - 2
        for pos in range(0, len(data), step):
            chunk = data[pos:pos + step]
            fu = nal_type
            if pos == 0:
                fu |= 0x80
            end = pos + step >= len(data)
            if end:
                fu |= 0x40
            payloads.append((bytes([indicator, fu]) + chunk, last_nal and end))
    return payloads


class H264Encoder:
    def __init__(self, width, height):
        import av
        from av.video.frame import PictureType
        self.av = av
        self.key_type = PictureType.I
        self.width = width
        self.height = height
        self.ctx = av.CodecContext.create("libx264", "w")
        self.ctx.width = width
        self.ctx.height = height
        self.ctx.pix_fmt = "yuv420p"
        self.ctx.time_base = Fraction(1, 90000)
        self.ctx.framerate = Fraction(30, 1)
        self.ctx.options = {
            "preset": "ultrafast",
            "tune": "zerolatency",
            "x264-params": "repeat-headers=1:keyint=60:scenecut=0",
        }
        self.force_key = True

    def encode(self, frame, pts):
        vf = self.av.VideoFrame.from_ndarray(frame, format="bgr24")
        vf = vf.reformat(width=self.width, height=self.height, format="yuv420p")
        vf.pts = pts
        if self.force_key:
            vf.pict_type = self.key_type
            self.force_key = False
        return b"".join(bytes(p) for p in self.ctx.encode(vf))


class RtspClient:
    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr
        self.lock = threading.Lock()
        self.session = "%08X" % random.getrandbits(32)
        self.ssrc = random.getrandbits(32)
        self.seq = random.getrandbits(16)
        self.tcp = True
        self.channel = 0
        self.udp = None
        self.udp_target = None
        self.playing = False

    def send_rtp(self, payload, marker, ts):
        header = struct.pack("!BBHII", 0x80, (0x80 if marker else 0) | RTP_PT,
                             self.seq, ts, self.ssrc)
        self.seq = (self.seq + 1) & 0xFFFF
        packet = header + payload
        if self.tcp:
            with self.lock:
                self.sock.sendall(b"$" + bytes([self.channel]) +
                                  struct.pack("!H", len(packet)) + packet)
        else:
            self.udp.sendto(packet, self.udp_target)

    def close(self):
        self.playing = False
        for s in (self.sock, self.udp):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass


class RtspServer:
    def __init__(self, port):
        self.port = port
        self.listener = socket.create_server(("", port))
        self.listener.settimeout(0.5)
        self.clients = []
        self.clients_lock = threading.Lock()
        self.running = True
        self.encoder = None
        self.sps = None
        self.pps = None
        self.ready = threading.Event()
        self.start_time = None
        self.ts_base = random.getrandbits(32)
        threading.Thread(target=self.accept_loop, daemon=True).start()

    @staticmethod
    def local_ip():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"
        finally:
            s.close()

    def url(self):
        return f"rtsp://{self.local_ip()}:{self.port}/live"

    def viewers(self):
        with self.clients_lock:
            return sum(1 for c in self.clients if c.playing)

    def accept_loop(self):
        while self.running:
            try:
                sock, addr = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(5)
            client = RtspClient(sock, addr)
            with self.clients_lock:
                self.clients.append(client)
            threading.Thread(target=self.client_loop, args=(client,), daemon=True).start()

    def remove(self, client):
        client.close()
        with self.clients_lock:
            if client in self.clients:
                self.clients.remove(client)

    def client_loop(self, client):
        buf = b""
        try:
            while self.running:
                try:
                    data = client.sock.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    break
                buf += data
                while buf:
                    if buf[0] == 0x24:
                        if len(buf) < 4:
                            break
                        size = struct.unpack("!H", buf[2:4])[0]
                        if len(buf) < 4 + size:
                            break
                        buf = buf[4 + size:]
                        continue
                    end = buf.find(b"\r\n\r\n")
                    if end < 0:
                        break
                    head = buf[:end].decode(errors="ignore")
                    headers = {}
                    lines = head.split("\r\n")
                    for line in lines[1:]:
                        if ":" in line:
                            k, v = line.split(":", 1)
                            headers[k.strip().lower()] = v.strip()
                    length = int(headers.get("content-length", "0") or 0)
                    if len(buf) < end + 4 + length:
                        break
                    buf = buf[end + 4 + length:]
                    if not self.handle(client, lines[0], headers):
                        return
        except OSError:
            pass
        finally:
            self.remove(client)

    def reply(self, client, cseq, code="200 OK", extra=(), body=b""):
        lines = [f"RTSP/1.0 {code}", f"CSeq: {cseq}", "Server: RF-DETR Detector"]
        lines.extend(extra)
        if body:
            lines.append("Content-Type: application/sdp")
            lines.append(f"Content-Length: {len(body)}")
        msg = ("\r\n".join(lines) + "\r\n\r\n").encode() + body
        with client.lock:
            client.sock.sendall(msg)

    def sdp(self, client):
        ip = client.sock.getsockname()[0]
        profile = self.sps[1:4].hex().upper()
        sets = base64.b64encode(self.sps).decode() + "," + base64.b64encode(self.pps).decode()
        return (
            "v=0\r\n"
            f"o=- {client.session} 1 IN IP4 {ip}\r\n"
            "s=RF-DETR Detector\r\n"
            f"c=IN IP4 {ip}\r\n"
            "t=0 0\r\n"
            "a=control:*\r\n"
            f"m=video 0 RTP/AVP {RTP_PT}\r\n"
            f"a=rtpmap:{RTP_PT} H264/90000\r\n"
            f"a=fmtp:{RTP_PT} packetization-mode=1;profile-level-id={profile};"
            f"sprop-parameter-sets={sets}\r\n"
            "a=control:trackID=0\r\n"
        ).encode()

    def handle(self, client, request_line, headers):
        parts = request_line.split()
        if len(parts) < 2:
            return False
        method, url = parts[0].upper(), parts[1]
        cseq = headers.get("cseq", "0")
        session = f"Session: {client.session};timeout=60"
        path = urlparse(url).path
        if method == "OPTIONS":
            self.reply(client, cseq, extra=[
                "Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN, GET_PARAMETER"])
        elif method == "DESCRIBE":
            if not path.rstrip("/").startswith("/live"):
                self.reply(client, cseq, "404 Not Found")
            elif not self.ready.wait(20):
                self.reply(client, cseq, "503 Service Unavailable")
            else:
                base = url if url.endswith("/") else url + "/"
                self.reply(client, cseq, extra=[f"Content-Base: {base}"], body=self.sdp(client))
        elif method == "SETUP":
            transport = headers.get("transport", "")
            ssrc = "%08X" % client.ssrc
            if "RTP/AVP/TCP" in transport.upper():
                m = re.search(r"interleaved=(\d+)(?:-(\d+))?", transport)
                ch = int(m.group(1)) if m else 0
                client.tcp = True
                client.channel = ch
                reply_t = f"RTP/AVP/TCP;unicast;interleaved={ch}-{ch + 1};ssrc={ssrc}"
            else:
                m = re.search(r"client_port=(\d+)(?:-(\d+))?", transport)
                if m is None or "multicast" in transport.lower():
                    self.reply(client, cseq, "461 Unsupported Transport")
                    return True
                rtp_port = int(m.group(1))
                client.tcp = False
                client.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                client.udp.bind(("", 0))
                client.udp_target = (client.addr[0], rtp_port)
                sp = client.udp.getsockname()[1]
                reply_t = (f"RTP/AVP;unicast;client_port={rtp_port}-{rtp_port + 1};"
                           f"server_port={sp}-{sp + 1};ssrc={ssrc}")
            self.reply(client, cseq, extra=[f"Transport: {reply_t}", session])
        elif method == "PLAY":
            self.reply(client, cseq, extra=[session, "Range: npt=0.000-"])
            client.playing = True
            if self.encoder is not None:
                self.encoder.force_key = True
        elif method == "TEARDOWN":
            self.reply(client, cseq, extra=[session])
            return False
        elif method in ("GET_PARAMETER", "SET_PARAMETER"):
            self.reply(client, cseq, extra=[session])
        else:
            self.reply(client, cseq, "501 Not Implemented")
        return True

    def send_frame(self, frame):
        h, w = frame.shape[:2]
        if self.encoder is None:
            scale = min(1.0, RTSP_MAX_WIDTH / w)
            ew = max(2, int(w * scale) // 2 * 2)
            eh = max(2, int(h * scale) // 2 * 2)
            self.encoder = H264Encoder(ew, eh)
            self.start_time = time.perf_counter()
        if self.ready.is_set() and self.viewers() == 0:
            self.encoder.force_key = True
            return
        pts = int((time.perf_counter() - self.start_time) * 90000)
        data = self.encoder.encode(frame, pts)
        if not data:
            return
        nals = split_nals(data)
        for nal in nals:
            nal_type = nal[0] & 0x1F
            if nal_type == 7:
                self.sps = nal
            elif nal_type == 8:
                self.pps = nal
        if self.sps is not None and self.pps is not None:
            self.ready.set()
        with self.clients_lock:
            targets = [c for c in self.clients if c.playing]
        if not targets:
            return
        ts = (self.ts_base + pts) & 0xFFFFFFFF
        payloads = packetize(nals)
        for client in targets:
            try:
                for payload, marker in payloads:
                    client.send_rtp(payload, marker, ts)
            except OSError:
                self.remove(client)

    def close(self):
        self.running = False
        try:
            self.listener.close()
        except OSError:
            pass
        with self.clients_lock:
            clients = list(self.clients)
            self.clients.clear()
        for c in clients:
            c.close()


class DetectorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("RF-DETR Detector")
        self.configure(bg=BAR)
        self.geometry("1100x760")
        self.minsize(1080, 560)
        self.blank_icon = tk.PhotoImage(width=16, height=16)
        self.iconphoto(True, self.blank_icon)

        self.model = None
        self.device = None
        self.optimized = False
        self.worker = None
        self.stop_event = threading.Event()
        self.frame_lock = threading.Lock()
        self.latest_frame = None
        self.messages = queue.Queue()
        self.fov = 60.0
        self.detect_every = 0
        self.photo = None

        self.source_kind = tk.StringVar(value="file")
        self.source_value = tk.StringVar(value="")
        self.fov_var = tk.StringVar(value="60")
        self.every_var = tk.StringVar(value="0")
        self.device_choice = tk.StringVar(value="Auto")
        self.out_enabled = tk.BooleanVar(value=False)
        self.vehicles_var = tk.BooleanVar(value=True)
        self.people_var = tk.BooleanVar(value=True)
        self.allowed = PERSON_IDS | VEHICLE_IDS
        self.out_port = tk.StringVar(value="8554")
        self.status = tk.StringVar(value="Ready")
        self.fps_text = tk.StringVar(value="")

        self.build_ui()
        self.fov_var.trace_add("write", self.on_fov_change)
        self.every_var.trace_add("write", self.on_every_change)
        self.vehicles_var.trace_add("write", self.on_classes_change)
        self.people_var.trace_add("write", self.on_classes_change)
        self.source_kind.trace_add("write", self.on_source_kind)
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.dark_title_bar()
        self.after(30, self.refresh)
        threading.Thread(target=self.check_gpu, daemon=True).start()

    def check_gpu(self):
        try:
            import torch
            available = bool(torch.cuda.is_available())
        except Exception:
            available = False
        self.messages.put(("gpu", available))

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
        self.source_entry = self.entry(src, self.source_value, 30)
        self.source_entry.pack(side="left", padx=8, fill="x", expand=True, ipady=3)
        self.browse_btn = self.button(src, "Browse", self.browse)
        self.browse_btn.pack(side="left")
        self.label(src, "Detect").pack(side="left", padx=(20, 4))
        for text, var in (("Vehicles", self.vehicles_var), ("People", self.people_var)):
            tk.Checkbutton(src, text=text, variable=var,
                           bg=BAR, fg=TEXT, selectcolor=CONTROL, activebackground=BAR,
                           activeforeground=ACCENT, highlightthickness=0, bd=0,
                           cursor="hand2").pack(side="left", padx=4)

        opts = tk.Frame(self, bg=BAR)
        opts.pack(fill="x", padx=10, pady=4)
        self.label(opts, "Camera FOV (°)").pack(side="left")
        self.fov_entry = self.entry(opts, self.fov_var, 6)
        self.fov_entry.pack(side="left", padx=(6, 20), ipady=3)
        self.label(opts, "Detect every N frames (0 = Auto)").pack(side="left")
        self.every_entry = self.entry(opts, self.every_var, 4)
        self.every_entry.pack(side="left", padx=(6, 20), ipady=3)
        self.label(opts, "Device").pack(side="left")
        self.device_menu = tk.OptionMenu(opts, self.device_choice, "Auto", "CPU", "GPU")
        self.device_menu.config(bg=CONTROL, fg=TEXT, activebackground=CONTROL,
                                activeforeground=ACCENT, disabledforeground=MUTED,
                                relief="flat", bd=0, highlightthickness=1,
                                highlightbackground=BAR, width=5, cursor="hand2")
        self.device_menu["menu"].config(bg=CONTROL, fg=TEXT, activebackground=BAR,
                                        activeforeground=ACCENT, disabledforeground=MUTED, bd=0)
        self.device_menu["menu"].entryconfig("GPU", state="disabled")
        self.device_menu.pack(side="left", padx=(6, 20))
        tk.Checkbutton(opts, text="RTSP output", variable=self.out_enabled,
                       bg=BAR, fg=TEXT, selectcolor=CONTROL, activebackground=BAR,
                       activeforeground=ACCENT, highlightthickness=0, bd=0,
                       cursor="hand2").pack(side="left")
        self.label(opts, "Port").pack(side="left", padx=(10, 0))
        self.out_entry = self.entry(opts, self.out_port, 6)
        self.out_entry.pack(side="left", padx=6, ipady=3)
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

    def on_classes_change(self, *_):
        allowed = set()
        if self.vehicles_var.get():
            allowed |= VEHICLE_IDS
        if self.people_var.get():
            allowed |= PERSON_IDS
        self.allowed = allowed

    def on_every_change(self, *_):
        text = self.every_var.get().strip()
        if text.isdigit() and int(text) <= 1000:
            self.detect_every = int(text)
            self.every_entry.config(fg=TEXT)
        else:
            self.every_entry.config(fg=DANGER)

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
        self.device_menu.config(state=state)
        self.browse_btn.config(state="normal" if not running and self.source_kind.get() == "file"
                               else "disabled")

    def start(self):
        try:
            source, is_file = self.resolve_source()
        except ValueError as exc:
            self.status.set(str(exc))
            return
        out_port = None
        if self.out_enabled.get():
            port_text = self.out_port.get().strip()
            if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
                self.status.set("RTSP port must be a number between 1 and 65535")
                return
            out_port = int(port_text)
        device = {"CPU": "cpu", "GPU": "cuda"}.get(self.device_choice.get())
        self.stop_event.clear()
        self.set_running(True)
        self.worker = threading.Thread(target=self.run, args=(source, is_file, out_port, device),
                                       daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.status.set("Stopping...")

    def load_model(self, device=None):
        import torch
        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if self.model is not None and self.device != device:
            self.model = None
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        if self.model is None:
            self.messages.put(("status", "Loading RF-DETR model..."))
            from rfdetr import RFDETRMedium
            self.device = device
            base = RFDETRMedium(device=self.device)
            self.messages.put(("status", "Optimizing model for inference..."))
            self.model = base
            self.optimized = False
            for options in ({}, {"compile": False}):
                try:
                    self.model = base.inference(**options)
                    self.optimized = True
                    break
                except Exception:
                    continue
        return self.model

    def detect_loop(self, model, slot, slot_lock, new_frame, detected, finished, result):
        try:
            while not finished.is_set():
                if not new_frame.wait(0.2):
                    continue
                with slot_lock:
                    item = slot[0]
                    slot[0] = None
                    new_frame.clear()
                if item is None:
                    continue
                seq, frame = item
                detections = model.predict(frame[:, :, ::-1].copy(), threshold=THRESHOLD,
                                           include_source_image=False)
                now = time.perf_counter()
                with slot_lock:
                    result["detections"] = detections
                    result["seq"] = seq
                    last = result.get("time")
                    result["time"] = now
                    if last is not None:
                        inst = 1.0 / max(now - last, 1e-6)
                        prev = result.get("fps", 0.0)
                        result["fps"] = inst if prev == 0 else prev * 0.8 + inst * 0.2
                detected.set()
        except Exception as exc:
            log_error("Detection")
            with slot_lock:
                result["error"] = f"Detection error: {exc} (see error.log)"
            self.stop_event.set()

    def run(self, source, is_file, out_port, device):
        cap = None
        server = None
        finished = threading.Event()
        detector = None
        try:
            if out_port is not None:
                try:
                    server = RtspServer(out_port)
                except OSError as exc:
                    raise RuntimeError(f"Cannot open RTSP port {out_port}: {exc}")
            model = self.load_model(device)
            self.messages.put(("status", "Opening source..."))
            cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG) if isinstance(source, str) \
                else cv2.VideoCapture(source)
            if not cap.isOpened():
                raise RuntimeError("Cannot open source")
            src_fps = cap.get(cv2.CAP_PROP_FPS)
            frame_time = 1.0 / src_fps if is_file and 1 <= src_fps <= 120 else 0.0
            device_name = "GPU (CUDA)" if self.device == "cuda" else "CPU"
            status = f"Running on {device_name}" + (" (optimized)" if self.optimized else "")
            if server is not None:
                status += f" | RTSP: {server.url()}"
            self.messages.put(("status", status))
            slot = [None]
            slot_lock = threading.Lock()
            new_frame = threading.Event()
            detected = threading.Event()
            result = {}
            detector = threading.Thread(target=self.detect_loop,
                                        args=(model, slot, slot_lock, new_frame, detected,
                                              finished, result),
                                        daemon=True)
            detector.start()
            start = time.perf_counter()
            frames = 0
            last = start
            video_fps = 0.0
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    self.messages.put(("status", "End of video" if is_file else "Source disconnected"))
                    break
                allowed = self.allowed
                if not allowed:
                    with slot_lock:
                        slot[0] = None
                        new_frame.clear()
                        result.pop("detections", None)
                        result.pop("time", None)
                        result["fps"] = 0.0
                every = self.detect_every
                sync = bool(allowed) and every > 0 and frames % every == 0
                if allowed and (every == 0 or sync):
                    with slot_lock:
                        slot[0] = (frames, frame.copy())
                        new_frame.set()
                if sync:
                    wait_start = time.perf_counter()
                    while not self.stop_event.is_set() and detector.is_alive():
                        with slot_lock:
                            if result.get("seq", -1) >= frames:
                                break
                        detected.wait(0.1)
                        detected.clear()
                    start += time.perf_counter() - wait_start
                with slot_lock:
                    detections = result.get("detections")
                    detect_fps = result.get("fps", 0.0)
                if detections is not None and allowed:
                    draw_detections(frame, detections, self.fov, allowed)
                if server is not None:
                    try:
                        server.send_frame(frame)
                    except Exception as exc:
                        self.messages.put(("status", f"RTSP output error: {exc}"))
                        server.close()
                        server = None
                with self.frame_lock:
                    self.latest_frame = frame
                now = time.perf_counter()
                inst = 1.0 / max(now - last, 1e-6)
                video_fps = inst if video_fps == 0 else video_fps * 0.9 + inst * 0.1
                last = now
                detect_text = f"{detect_fps:.1f} FPS" if allowed else "off"
                fps_line = f"Video {video_fps:.1f} FPS | Detect {detect_text}"
                if server is not None:
                    fps_line = f"Viewers: {server.viewers()} | " + fps_line
                self.messages.put(("fps", fps_line))
                frames += 1
                if frame_time > 0:
                    wait = start + frames * frame_time - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
                    elif wait < -1.0:
                        start = time.perf_counter() - frames * frame_time
            else:
                self.messages.put(("status", result.get("error", "Stopped")))
        except Exception as exc:
            log_error("Run")
            self.messages.put(("status", f"Error: {exc} (see error.log)"))
        finally:
            finished.set()
            if detector is not None:
                detector.join(timeout=5)
            if cap is not None:
                cap.release()
            if server is not None:
                server.close()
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
            elif kind == "gpu":
                self.device_menu["menu"].entryconfig("GPU", state="normal" if value else "disabled")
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
