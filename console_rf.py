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
import socket
import threading
import time
import traceback
from datetime import datetime

import cv2
import numpy as np
from PIL import Image
from trackers import ByteTrackTracker

SETTINGS_FILE = os.path.join(APP_DIR, "settings.ini")
VEHICLE_WIDTHS = {"car": 1.8, "truck": 2.5}
LOST_GRACE_SECONDS = 1.0
TRACK_MEMORY_SECONDS = 10.0
REID_MAX_COLOR_DISTANCE = 0.5
REID_SIZE_RATIO = 2.0
REID_BASE_RADIUS = 0.15
REID_RADIUS_GROWTH = 0.1

DEFAULT_SETTINGS = """[source]
; Video file path, or camera number (0 = first camera)
video = 0

[model]
; GPU or CPU
device = GPU
; Minimum detection confidence (0.1 - 0.95)
threshold = 0.5

[detection]
; Auto, or a number N to detect every N frames
detect_every = Auto
; Camera horizontal field of view in degrees
fov = 70

[target]
; Which vehicle to lock: closest, center or largest
select = closest
; Seconds without the target before locking a new one (0 = never)
relock_after = 5

[udp]
host = 127.0.0.1
port = 5005
"""


def log(message):
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write(DEFAULT_SETTINGS)
        log(f"Created default settings file: {SETTINGS_FILE}")
    defaults = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    defaults.read_string(DEFAULT_SETTINGS)
    config = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    config.read(SETTINGS_FILE, encoding="utf-8")

    def get(section, key):
        if config.has_option(section, key) and config.get(section, key).strip():
            return config.get(section, key).strip()
        return defaults.get(section, key)

    def number(section, key, kind, low, high):
        raw = get(section, key)
        try:
            value = kind(raw)
            if low <= value <= high:
                return value
        except ValueError:
            pass
        fallback = kind(defaults.get(section, key))
        log(f"Invalid value for [{section}] {key} = {raw}, using {fallback}")
        return fallback

    settings = {}
    video = get("source", "video")
    settings["video"] = int(video) if video.isdigit() else video
    device = get("model", "device").upper()
    if device not in ("GPU", "CPU"):
        log(f"Invalid value for [model] device = {device}, using GPU")
        device = "GPU"
    settings["device"] = device
    settings["threshold"] = number("model", "threshold", float, 0.1, 0.95)
    every = get("detection", "detect_every")
    if every.lower() == "auto":
        settings["detect_every"] = 0
    else:
        settings["detect_every"] = number("detection", "detect_every", int, 1, 1000) if every.isdigit() else 0
    settings["fov"] = number("detection", "fov", float, 1.0, 179.0)
    select = get("target", "select").lower()
    if select not in ("closest", "center", "largest"):
        log(f"Invalid value for [target] select = {select}, using closest")
        select = "closest"
    settings["select"] = select
    settings["relock_after"] = number("target", "relock_after", float, 0.0, 86400.0)
    settings["host"] = get("udp", "host")
    settings["port"] = number("udp", "port", int, 1, 65535)
    return settings


def load_model(device):
    os.environ["RF_HOME"] = APP_DIR
    import torch
    if device == "GPU" and not torch.cuda.is_available():
        log("GPU is not available, using CPU")
        device = "CPU"
    log(f"Loading RF-DETR model ({device})...")
    from rfdetr import RFDETRMedium
    from rfdetr.assets.coco_classes import COCO_CLASSES
    model = RFDETRMedium(device="cuda" if device == "GPU" else "cpu")
    log("Model ready")
    return model, COCO_CLASSES


def distance_m(box, name, frame_width, fov):
    box_width = max(float(box[2] - box[0]), 1.0)
    focal = (frame_width / 2.0) / np.tan(np.radians(fov) / 2.0)
    return VEHICLE_WIDTHS[name] * focal / box_width


def color_signature(rgb, box):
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


class FrameReader(threading.Thread):
    def __init__(self, source, detect_every):
        super().__init__(daemon=True)
        self.cap = cv2.VideoCapture(source)
        self.is_file = isinstance(source, str)
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = fps if fps and 1 < fps <= 240 else 30.0
        self.detect_every = detect_every
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.stopped = threading.Event()
        self.finished = False
        self.frame = None
        self.index = 0
        self.stamp = 0.0

    def opened(self):
        return self.cap.isOpened()

    def run(self):
        start = time.perf_counter()
        index = 0
        while not self.stopped.is_set():
            ok, frame = self.cap.read()
            if not ok:
                break
            stamp = index / self.fps if self.is_file else time.monotonic()
            if self.detect_every <= 0 or index % self.detect_every == 0:
                with self.lock:
                    self.frame, self.index, self.stamp = frame, index, stamp
                self.ready.set()
            index += 1
            if self.is_file:
                delay = start + index / self.fps - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
        self.cap.release()
        self.finished = True
        self.ready.set()

    def take(self):
        if not self.ready.wait(0.1):
            return None
        with self.lock:
            frame, index, stamp = self.frame, self.index, self.stamp
            self.frame = None
            self.ready.clear()
        return None if frame is None else (frame, index, stamp)


class TargetLock:
    def __init__(self, settings):
        self.settings = settings
        self.reset()

    def reset(self):
        self.id = None
        self.hist = None
        self.box = None
        self.name = ""
        self.seen = set()
        self.lost_since = None
        self.reported_lost = False

    def choose(self, rgb, items):
        candidates = [it for it in items if it[0] >= 0]
        if not candidates:
            return
        h, w = rgb.shape[:2]
        rule = self.settings["select"]
        if rule == "center":
            key = lambda it: np.hypot((it[1][0] + it[1][2]) / 2 - w / 2, (it[1][1] + it[1][3]) / 2 - h / 2)
        elif rule == "largest":
            key = lambda it: -(it[1][2] - it[1][0]) * (it[1][3] - it[1][1])
        else:
            key = lambda it: distance_m(it[1], it[2], w, self.settings["fov"])
        tid, box, name, _ = min(candidates, key=key)
        self.reset()
        self.id, self.box, self.name = tid, box, name
        self.hist = color_signature(rgb, box)
        d = distance_m(box, name, w, self.settings["fov"])
        log(f"Target acquired #{tid} ({name}, {d:.1f} m, rule: {rule})")

    def update(self, rgb, items, stamp):
        if self.id is None:
            self.choose(rgb, items)
            return self.current(items)
        current_ids = {tid for tid, _, _, _ in items if tid >= 0}
        target = next((it for it in items if it[0] == self.id), None)
        if target is not None:
            _, box, name, _ = target
            hist = color_signature(rgb, box)
            if hist is not None:
                self.hist = hist if self.hist is None else cv2.addWeighted(self.hist, 0.9, hist, 0.1, 0)
            self.box, self.name = box, name
            self.seen |= current_ids - {self.id}
            if self.reported_lost:
                log(f"Target found again #{self.id}")
            self.lost_since = None
            self.reported_lost = False
            return target
        if self.lost_since is None:
            self.lost_since = stamp
        lost_seconds = stamp - self.lost_since
        if not self.reported_lost and lost_seconds > LOST_GRACE_SECONDS:
            log(f"Target lost #{self.id} - searching")
            self.reported_lost = True
        found = self.reacquire(rgb, items, lost_seconds)
        if found is not None:
            old = self.id
            self.id, self.box, self.lost_since, self.reported_lost = found[0], found[1], None, False
            log(f"Target re-acquired: #{old} -> #{self.id}")
            return found
        relock = self.settings["relock_after"]
        if relock > 0 and lost_seconds > relock:
            log(f"Target #{self.id} lost for {relock:g} s - selecting a new target")
            self.reset()
            self.choose(rgb, items)
            return self.current(items)
        return None

    def current(self, items):
        return next((it for it in items if it[0] == self.id), None) if self.id is not None else None

    def reacquire(self, rgb, items, lost_seconds):
        if self.box is None or self.hist is None:
            return None
        width = rgb.shape[1]
        radius = REID_BASE_RADIUS + REID_RADIUS_GROWTH * lost_seconds
        ox1, oy1, ox2, oy2 = self.box
        ocx, ocy, ow = (ox1 + ox2) / 2, (oy1 + oy2) / 2, max(ox2 - ox1, 1.0)
        best = None
        for item in items:
            tid, box, name, _ = item
            if tid < 0 or tid == self.id or tid in self.seen or name != self.name:
                continue
            ratio = max(box[2] - box[0], 1.0) / ow
            if not (1 / REID_SIZE_RATIO <= ratio <= REID_SIZE_RATIO):
                continue
            distance = np.hypot((box[0] + box[2]) / 2 - ocx, (box[1] + box[3]) / 2 - ocy) / width
            if distance > radius:
                continue
            hist = color_signature(rgb, box)
            if hist is None:
                continue
            color = cv2.compareHist(self.hist, hist, cv2.HISTCMP_BHATTACHARYYA)
            if color > REID_MAX_COLOR_DISTANCE:
                continue
            score = color + 0.5 * distance + 0.5 * abs(np.log(ratio))
            if best is None or score < best[0]:
                best = (score, item)
        return None if best is None else best[1]


def run(settings, model, class_names):
    reader = FrameReader(settings["video"], settings["detect_every"])
    if not reader.opened():
        log(f"Could not open video source: {settings['video']}")
        return
    kind = "video file" if reader.is_file else "camera"
    log(f"Source: {kind} {settings['video']} ({reader.fps:g} fps)")
    every = settings["detect_every"]
    log(f"Detect every: {'Auto' if every <= 0 else f'{every} frames'}")
    log(f"Sending X,Y,D to {settings['host']}:{settings['port']} (Ctrl+C to stop)")

    tracker = ByteTrackTracker(
        lost_track_buffer=int(reader.fps * TRACK_MEMORY_SECONDS),
        frame_rate=reader.fps,
        track_activation_threshold=settings["threshold"],
        high_conf_det_threshold=settings["threshold"],
    )
    target_lock = TargetLock(settings)
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    address = (settings["host"], settings["port"])
    wanted = set(VEHICLE_WIDTHS)
    reader.start()
    try:
        while True:
            taken = reader.take()
            if taken is None:
                if reader.finished and reader.frame is None:
                    break
                continue
            frame, index, stamp = taken
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            detections = model.predict(Image.fromarray(rgb), threshold=settings["threshold"], include_source_image=False)
            names = np.array([class_names.get(int(c), "") for c in detections.class_id])
            mask = np.isin(names, list(wanted)) if len(names) else np.zeros(0, dtype=bool)
            tracked = tracker.update(detections[mask])
            items = [
                (int(tid), box.copy(), class_names.get(int(cid), ""), float(conf))
                for box, cid, conf, tid in zip(tracked.xyxy, tracked.class_id, tracked.confidence, tracked.tracker_id)
            ]
            target = target_lock.update(rgb, items, stamp)
            if target is None:
                continue
            _, box, name, _ = target
            x = int((box[0] + box[2]) / 2)
            y = int((box[1] + box[3]) / 2)
            d = distance_m(box, name, rgb.shape[1], settings["fov"])
            try:
                udp.sendto(f"{x},{y},{d:.1f}".encode("ascii"), address)
            except OSError:
                pass
        log("End of video")
    finally:
        reader.stopped.set()
        reader.join(timeout=2)
        udp.close()


def main():
    print("ConsoleRF - RF-DETR vehicle tracker", flush=True)
    try:
        settings = load_settings()
        try:
            model, class_names = load_model(settings["device"])
        except Exception as exc:
            with open(os.path.join(APP_DIR, "error.log"), "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] Load Model\n{traceback.format_exc()}\n")
            log(f"Model error: {exc} (see error.log)")
            return
        run(settings, model, class_names)
    except KeyboardInterrupt:
        log("Stopped")
    finally:
        try:
            input("Press Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    main()
