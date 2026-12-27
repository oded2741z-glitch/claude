import base64
import configparser
import math
import os
import random
import re
import shutil
import signal
import socket
import struct
import sys
import threading
import time
import traceback
from fractions import Fraction
from urllib.parse import urlparse

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w"))

os.environ["RF_HOME"] = APP_DIR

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

SETTINGS_PATH = os.path.join(APP_DIR, "settings.ini")


def log_error(title):
    try:
        with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {title}\n")
            f.write(traceback.format_exc())
            f.write("\n")
    except OSError:
        pass
DEFAULT_SETTINGS = """[source]
# type: file, camera or rtsp
type = file
file = C:\\Videos\\cars.mp4
camera = 0
url = rtsp://192.168.1.50:554/stream1

[detection]
# horizontal field of view of the camera, in degrees (10-170)
fov = 60
# 0 = auto (as fast as possible), 1 = every frame, N = every N frames
detect_every = 0
# auto, cpu or gpu
device = auto
# what to detect: yes or no
vehicles = yes
people = yes

[rtsp]
# stream the annotated video: rtsp://<this computer>:<port>/live
enabled = yes
port = 8554
"""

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


class SettingsError(Exception):
    pass


def load_settings():
    if not os.path.isfile(SETTINGS_PATH):
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            f.write(DEFAULT_SETTINGS)
        print(f"Created {SETTINGS_PATH}")
        print("Edit it and run again.")
        sys.exit(0)
    cfg = configparser.ConfigParser()
    try:
        cfg.read(SETTINGS_PATH, encoding="utf-8")
    except configparser.Error as exc:
        raise SettingsError(f"Cannot read settings.ini: {exc}")
    kind = cfg.get("source", "type", fallback="").strip().lower()
    if kind == "file":
        path = cfg.get("source", "file", fallback="").strip().strip('"')
        if not os.path.isfile(path):
            raise SettingsError(f"[source] file not found: {path}")
        source, is_file = path, True
    elif kind == "camera":
        value = cfg.get("source", "camera", fallback="").strip()
        if not value.isdigit():
            raise SettingsError("[source] camera must be a number (0, 1, ...)")
        source, is_file = int(value), False
    elif kind == "rtsp":
        url = cfg.get("source", "url", fallback="").strip()
        if not url.lower().startswith("rtsp://") or len(url) <= 7:
            raise SettingsError("[source] url must start with rtsp://")
        source, is_file = url, False
    else:
        raise SettingsError("[source] type must be file, camera or rtsp")
    try:
        fov = cfg.getfloat("detection", "fov", fallback=60.0)
    except ValueError:
        raise SettingsError("[detection] fov must be a number")
    if not 10 <= fov <= 170:
        raise SettingsError("[detection] fov must be between 10 and 170")
    value = cfg.get("detection", "detect_every", fallback="0").strip()
    if not value.isdigit() or int(value) > 1000:
        raise SettingsError("[detection] detect_every must be a number between 0 and 1000")
    every = int(value)
    device = cfg.get("detection", "device", fallback="auto").strip().lower()
    if device not in ("auto", "cpu", "gpu"):
        raise SettingsError("[detection] device must be auto, cpu or gpu")
    allowed = set()
    for key, ids in (("vehicles", VEHICLE_IDS), ("people", PERSON_IDS)):
        try:
            if cfg.getboolean("detection", key, fallback=True):
                allowed |= ids
        except ValueError:
            raise SettingsError(f"[detection] {key} must be yes or no")
    try:
        enabled = cfg.getboolean("rtsp", "enabled", fallback=False)
    except ValueError:
        raise SettingsError("[rtsp] enabled must be yes or no")
    port = None
    if enabled:
        value = cfg.get("rtsp", "port", fallback="8554").strip()
        if not value.isdigit() or not 1 <= int(value) <= 65535:
            raise SettingsError("[rtsp] port must be a number between 1 and 65535")
        port = int(value)
    return source, is_file, fov, port, every, device, allowed


def load_model(choice):
    print("Loading RF-DETR model...")
    import torch
    from rfdetr import RFDETRMedium
    has_gpu = torch.cuda.is_available()
    if choice == "gpu" and not has_gpu:
        raise RuntimeError("device = gpu, but no NVIDIA CUDA GPU was found")
    device = "cuda" if (choice == "gpu" or (choice == "auto" and has_gpu)) else "cpu"
    base = RFDETRMedium(device=device)
    print("Optimizing model for inference...")
    for options in ({}, {"compile": False}):
        try:
            return base.inference(**options), device, True
        except Exception:
            continue
    return base, device, False


def describe(detections, frame_width, fov, allowed):
    items = []
    for (x1, y1, x2, y2), cid in zip(detections.xyxy, detections.class_id):
        cid = int(cid)
        if cid not in CLASSES or cid not in allowed:
            continue
        name, real_h = CLASSES[cid]
        dist = estimate_distance(real_h, y2 - y1, frame_width, fov)
        if dist is not None:
            items.append((dist, name))
    items.sort()
    return ", ".join(f"{name} {dist:.1f} m" for dist, name in items) or "-"


def detect_loop(model, state, stop):
    try:
        while not stop.is_set():
            if not state["new"].wait(0.2):
                continue
            with state["lock"]:
                item = state["frame"]
                state["frame"] = None
                state["new"].clear()
            if item is None:
                continue
            seq, frame = item
            detections = model.predict(frame[:, :, ::-1].copy(), threshold=THRESHOLD,
                                       include_source_image=False)
            now = time.perf_counter()
            with state["lock"]:
                state["detections"] = detections
                state["seq"] = seq
                last = state.get("time")
                state["time"] = now
                if last is not None:
                    inst = 1.0 / max(now - last, 1e-6)
                    prev = state.get("fps", 0.0)
                    state["fps"] = inst if prev == 0 else prev * 0.8 + inst * 0.2
            state["detected"].set()
    except Exception as exc:
        log_error("Detection")
        with state["lock"]:
            state["error"] = f"Detection error: {exc} (see error.log)"
        stop.set()


def print_status(text):
    width = shutil.get_terminal_size((100, 20)).columns - 1
    if len(text) > width:
        text = text[:width - 3] + "..."
    sys.stdout.write("\r" + text.ljust(width))
    sys.stdout.flush()


def main():
    try:
        source, is_file, fov, port, every, choice, allowed = load_settings()
    except SettingsError as exc:
        print(f"Settings error: {exc}")
        sys.exit(1)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    server = None
    cap = None
    detector = None
    state = {"lock": threading.Lock(), "new": threading.Event(), "detected": threading.Event(),
             "frame": None}
    message = "Stopped"
    try:
        if port is not None:
            try:
                server = RtspServer(port)
            except OSError as exc:
                raise RuntimeError(f"Cannot open RTSP port {port}: {exc}")
        if allowed:
            model, device, optimized = load_model(choice)
        print("Opening source...")
        cap = cv2.VideoCapture(source, cv2.CAP_FFMPEG) if isinstance(source, str) \
            else cv2.VideoCapture(source)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open source: {source}")
        src_fps = cap.get(cv2.CAP_PROP_FPS)
        frame_time = 1.0 / src_fps if is_file and 1 <= src_fps <= 120 else 0.0
        targets = ", ".join(n for n, ids in (("Vehicles", VEHICLE_IDS), ("People", PERSON_IDS))
                            if ids <= allowed)
        if allowed:
            device_name = "GPU (CUDA)" if device == "cuda" else "CPU"
            print(f"Running on {device_name}" + (" (optimized)" if optimized else ""))
            print(f"Detecting: {targets}")
            short = f"{'GPU' if device == 'cuda' else 'CPU'} | {targets}"
        else:
            print("Detection off (vehicles = no, people = no)")
            short = "Detection off"
        if server is not None:
            print(f"RTSP: {server.url()}")
        print("Press Ctrl+C to stop")
        if allowed:
            detector = threading.Thread(target=detect_loop, args=(model, state, stop), daemon=True)
            detector.start()
        start = time.perf_counter()
        frames = 0
        last = start
        last_print = 0.0
        video_fps = 0.0
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                message = "End of video" if is_file else "Source disconnected"
                break
            sync = bool(allowed) and every > 0 and frames % every == 0
            if allowed and (every == 0 or sync):
                with state["lock"]:
                    state["frame"] = (frames, frame.copy())
                    state["new"].set()
            if sync:
                wait_start = time.perf_counter()
                while not stop.is_set() and detector.is_alive():
                    with state["lock"]:
                        if state.get("seq", -1) >= frames:
                            break
                    state["detected"].wait(0.1)
                    state["detected"].clear()
                start += time.perf_counter() - wait_start
            with state["lock"]:
                detections = state.get("detections")
                detect_fps = state.get("fps", 0.0)
            if server is not None:
                if detections is not None:
                    draw_detections(frame, detections, fov, allowed)
                try:
                    server.send_frame(frame)
                except Exception as exc:
                    print(f"\nRTSP output error: {exc}")
                    server.close()
                    server = None
            now = time.perf_counter()
            inst = 1.0 / max(now - last, 1e-6)
            video_fps = inst if video_fps == 0 else video_fps * 0.9 + inst * 0.1
            last = now
            if now - last_print >= 0.5:
                last_print = now
                detect_text = f"{detect_fps:.1f} FPS" if allowed else "off"
                line = f"{short} | Video {video_fps:.1f} FPS | Detect {detect_text}"
                if server is not None:
                    line += f" | Viewers: {server.viewers()}"
                found = describe(detections, frame.shape[1], fov, allowed) \
                    if detections is not None else "-"
                print_status(f"{line} | {found}")
            frames += 1
            if frame_time > 0:
                wait = start + frames * frame_time - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                elif wait < -1.0:
                    start = time.perf_counter() - frames * frame_time
        message = state.get("error", message)
    except Exception as exc:
        log_error("Run")
        message = f"Error: {exc} (see error.log)"
    finally:
        stop.set()
        if detector is not None:
            detector.join(timeout=5)
        if cap is not None:
            cap.release()
        if server is not None:
            server.close()
    print("\n" + message)


if __name__ == "__main__":
    main()
