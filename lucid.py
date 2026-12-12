import glob
import math
import os
import random
import sys

import numpy as np
import pygame

W, H = 1280, 720
IMG_W, IMG_H = 2000, 1125
SX, SY = W / IMG_W, H / IMG_H
NIGHTS = 5
FPS = 60
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lucid_assets")

VOID = (5, 6, 5)
BEZEL = (27, 28, 25)
PHOSPHOR = (217, 220, 207)
DIM = (125, 130, 118)
BLOOD = (200, 22, 29)
OKC = (143, 211, 168)


def S(x, y, w, h):
    return pygame.Rect(round(x * SX), round(y * SY), round(w * SX), round(h * SY))


def P(x, y):
    return round(x * SX), round(y * SY)


HOTSPOTS = [
    ("clock", S(925, 570, 95, 50)),
    ("switch", S(1185, 415, 60, 70)),
    ("lamp", S(880, 485, 85, 125)),
    ("window", S(985, 180, 120, 395)),
    ("mirror", S(1530, 305, 180, 420)),
    ("shadow", S(1610, 860, 350, 260)),
    ("desk", S(1595, 695, 390, 165)),
    ("door", S(1255, 225, 285, 550)),
    ("blocks", S(610, 905, 370, 190)),
    ("bed", S(450, 520, 425, 430)),
    ("closet", S(40, 95, 410, 980)),
]

NAMES = {
    "clown": "The clown", "clock": "Alarm clock", "switch": "Light switch", "lamp": "Lamp",
    "window": "Window", "mirror": "Mirror", "shadow": "Under the desk", "desk": "Notebook",
    "door": "Door", "blocks": "Toy blocks", "bed": "Bed", "closet": "Wardrobe",
    "clock2": "Clock", "door2": "Door",
}

CHANGEABLE = ("clown", "shadow", "closet")
CLOCK_DISPLAY = S(952, 589, 50, 19)
WINDOW_GLASS = S(990, 190, 105, 375)
MIRROR_GLASS = S(1555, 345, 130, 400)
NOTEBOOK_AT = P(1600, 680)
CLOSE_POS = P(1500, 420)
CLOSE_FACE = P(1520, 250)
LEAD_POS = P(1610, 580)

CLOWN_SPOTS = {
    "closet": (P(370, 560), 1.0, "K01_clown_closet", 140),
    "bed": (P(810, 830), 0.7, "K02_clown_under_bed", 80),
    "mirror": (P(1610, 580), 0.8, "K03_clown_mirror", 100),
    "desk": (P(1640, 940), 0.75, "K04_clown_corner", 100),
    "door": (P(1310, 520), 1.0, "K05_clown_door", 130),
}
FULL_FRAME = {"K06_clown_close"}

SPAWN_TEXT = {
    "closet": "The wardrobe door creaks open by itself.",
    "bed": "Something slides out from under the bed.",
    "mirror": "Your reflection is smiling. You are not.",
    "desk": "Something is crouching in the dark under the desk.",
    "door": "The door opens slowly. Someone leans in from the hallway.",
}

PROC_ANOM = ["no_notebook", "window_bright", "mirror_dark", "tilt", "wobble"]

BIG_ANOM = {"D08_long_room", "D10_wallpaper_eyes"}
ANOM_GROUPS = [
    {"D02_moon", "D07_window_wall", "C03_curtains", "window_bright"},
    {"D05_mirror_wrong", "mirror_dark"},
    {"D01_two_clocks", "D04_extra_door"},
]
REPLACES = {"window_bright": "D02_moon"}

EXTRA_SPOTS = {
    "D01_two_clocks": [("clock2", S(705, 395, 125, 55))],
    "D04_extra_door": [("door2", S(640, 230, 245, 300))],
}
MOVED_SPOTS = {
    "D08_long_room": {"window": S(1080, 315, 135, 205), "door": S(1240, 335, 135, 250), "switch": S(1205, 415, 40, 45)},
}

NOTEBOOK_TEXT = ["Monday", "Math homework: page 42, ex. 1-6", "Return the library book", "Ask mom about Saturday"]

BUTTONS = [
    ("hands", "LOOK AT HANDS"),
    ("dream", "I'M DREAMING"),
    ("awake", "I'M AWAKE"),
    ("fly", "FLY (HOLD)"),
]


def blur(m, k):
    g = (np.clip(m, 0, 1) * 255).astype(np.uint8)
    s = pygame.surfarray.make_surface(np.dstack([g, g, g]))
    w, h = s.get_size()
    s = pygame.transform.smoothscale(s, (max(1, w // k), max(1, h // k)))
    s = pygame.transform.smoothscale(s, (w, h))
    return pygame.surfarray.array3d(s)[:, :, 0].astype(np.float32) / 255


def garble(text):
    out = []
    for word in text.split(" "):
        letters = list(word)
        random.shuffle(letters)
        for i in range(len(letters)):
            if random.random() < 0.3:
                letters[i] = random.choice("abcdefghijklmnopqrstuvwxyzQXZ")
        out.append("".join(letters))
    return " ".join(out)


class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((W, H), pygame.SCALED | pygame.RESIZABLE)
        pygame.display.set_caption("Lucid")
        icon = pygame.Surface((32, 32))
        icon.fill(VOID)
        pygame.display.set_icon(icon)
        self.clock = pygame.time.Clock()
        self.f_title = self.font("VT323-Regular.ttf", 150)
        self.f_big = self.font("VT323-Regular.ttf", 64)
        self.f_med = self.font("VT323-Regular.ttf", 34)
        self.f_ui = self.font("IBMPlexMono-Regular.ttf", 17)
        self.f_small = self.font("IBMPlexMono-Regular.ttf", 14)
        self.f_tiny = self.font("IBMPlexMono-Regular.ttf", 11)
        self.f_digits = self.font("VT323-Regular.ttf", 210)
        self.screen.fill(VOID)
        self.center_text("LOADING...", self.f_med, PHOSPHOR, H // 2)
        pygame.display.flip()
        self.init_audio()
        self.load_assets()
        self.grain = self.make_grain()
        self.vignette = self.make_vignette()
        self.cache_key = None
        self.cache = None
        self.t = 0.0
        self.night = 1
        self.fear = 0.0
        self.state = "title"
        self.scare_t = 0.0
        self.shake_t = 0.0
        self.msg_t = 0.0
        self.msgs = []

    def font(self, name, size):
        path = os.path.join(ASSETS, "fonts", name)
        return pygame.font.Font(path if os.path.exists(path) else None, size)

    def asset(self, rel):
        path = os.path.join(ASSETS, rel)
        return path if os.path.exists(path) else None

    def img(self, rel):
        path = self.asset(rel)
        if not path:
            return None
        return pygame.transform.smoothscale(pygame.image.load(path).convert(), (W, H))

    def init_audio(self):
        self.snd = {}
        try:
            pygame.mixer.init()
            for name in ("ambient.wav", "scream.mp3"):
                path = self.asset(os.path.join("audio", name))
                if path:
                    self.snd[name.split(".")[0]] = pygame.mixer.Sound(path)
        except pygame.error:
            self.snd = {}

    def play(self, name, vol=1.0, loops=0):
        s = self.snd.get(name)
        if s:
            s.set_volume(vol)
            s.play(loops=loops)

    def stop(self, name):
        s = self.snd.get(name)
        if s:
            s.stop()

    def load_assets(self):
        self.base_dark = self.img("room/01_room_dark.jpg")
        if self.base_dark is None:
            raise SystemExit("Missing lucid_assets/room/01_room_dark.jpg")
        self.base_light = self.img("room/02_room_light.jpg")
        if self.base_light is None:
            self.base_light = self.base_dark.copy()
            self.base_light.fill((70, 70, 70), special_flags=pygame.BLEND_RGB_ADD)
        self.dark_arr = pygame.surfarray.array3d(self.base_dark).astype(np.int16)
        self.light_arr = pygame.surfarray.array3d(self.base_light).astype(np.int16)
        self.patches = {}
        self.full = {}
        files = sorted(glob.glob(os.path.join(ASSETS, "room", "0[3-9]_*.jpg")))
        files += sorted(glob.glob(os.path.join(ASSETS, "changes", "*.jpg")))
        for f in files:
            surf = pygame.transform.smoothscale(pygame.image.load(f).convert(), (W, H))
            key = os.path.splitext(os.path.basename(f))[0]
            if key in FULL_FRAME:
                self.full[key] = surf
                continue
            p = self.make_patch(surf)
            if p:
                self.patches[os.path.splitext(os.path.basename(f))[0]] = p
        nb = self.asset("room/notebook_patch.png")
        if nb:
            s = pygame.image.load(nb).convert_alpha()
            s = pygame.transform.smoothscale(s, (round(s.get_width() * SX), round(s.get_height() * SY)))
            rgb = pygame.surfarray.array3d(s).astype(np.float32)
            alpha = pygame.surfarray.array_alpha(s).astype(np.float32) / 255
            self.patches["notebook"] = self.patch_pair(rgb, alpha, NOTEBOOK_AT)
        self.close = {k: self.img(f"checks/{k}.jpg") for k in ("hand5", "hand6", "clock_close", "notebook_close")}
        self.cover = self.img("cover.jpg")
        self.end_secret = self.img("img/ending_secret.jpg")
        self.cosmetic = [k for k in self.patches if k.startswith("C")]
        self.dream_imgs = [k for k in self.patches if k.startswith("D")]

    def make_patch(self, surf):
        a = pygame.surfarray.array3d(surf).astype(np.int16)
        d = np.abs(a - self.dark_arr).mean(axis=2)
        m = (d > 22).astype(np.float32)
        m = np.clip(blur(m, 8) * 2.5, 0, 1)
        m = blur(m, 4)
        mask = m > 0.03
        if not mask.any():
            return None
        xs = np.where(mask.any(axis=1))[0]
        ys = np.where(mask.any(axis=0))[0]
        x0, x1, y0, y1 = xs[0], xs[-1] + 1, ys[0], ys[-1] + 1
        return self.patch_pair(a[x0:x1, y0:y1].astype(np.float32), m[x0:x1, y0:y1], (x0, y0))

    def patch_pair(self, rgb, alpha, pos):
        x0, y0 = pos
        w, h = rgb.shape[:2]
        dark = self.dark_arr[x0:x0 + w, y0:y0 + h].mean(axis=2)
        light = self.light_arr[x0:x0 + w, y0:y0 + h].mean(axis=2)
        ring = alpha < 0.02
        sel = ring if ring.sum() > 50 else np.ones_like(ring, dtype=bool)
        k = (light[sel].mean() + 1) / (dark[sel].mean() + 1)
        out = {}
        for key, kk in (("dark", 1.0), ("light", k)):
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.surfarray.pixels3d(s)[:] = np.clip(rgb * kk, 0, 255).astype(np.uint8)
            pygame.surfarray.pixels_alpha(s)[:] = (np.clip(alpha, 0, 1) * 255).astype(np.uint8)
            out[key] = s
        return pygame.Rect(x0, y0, w, h), out

    def make_grain(self):
        frames = []
        for _ in range(4):
            n = np.random.randint(0, 255, (W // 2, H // 2), dtype=np.uint8)
            s = pygame.surfarray.make_surface(np.dstack([n, n, n]))
            s = pygame.transform.scale(s, (W, H))
            s.set_alpha(22)
            frames.append(s)
        return frames

    def make_vignette(self):
        s = pygame.Surface((W, H), pygame.SRCALPHA)
        for i in range(0, 200, 2):
            a = int(255 * (1 - i / 200) ** 2.2)
            pygame.draw.rect(s, (0, 0, 0, a), (i, i, W - 2 * i, H - 2 * i), 2)
        return s

    def new_game(self):
        self.night = 1
        self.fear = 0.0
        self.play("ambient", 0.5, -1)
        self.start_night()

    def start_night(self):
        n = self.night
        self.layers = []
        for i in range(n):
            self.layers.append("real" if (i > 0 and random.random() < 0.3) else "dream")
        self.layers.append("real")
        self.layer_i = 0
        self.clean = True
        self.last_dream = max(i for i, k in enumerate(self.layers) if k == "dream")
        self.real_minutes = 120 + random.randint(0, 50)
        self.fade(f"NIGHT {n}", "You fall asleep... and open your eyes in your room.", self.enter_layer)

    def fade(self, title, text, nxt):
        self.state = "fade"
        self.fade_title = title
        self.fade_text = text
        self.fade_next = nxt
        self.fade_t = 0.0

    def enter_layer(self):
        self.is_dream = self.layers[self.layer_i] == "dream"
        n = self.night
        self.p = max(0.45, 0.92 - 0.1 * (n - 1))
        if self.is_dream:
            pool = self.dream_imgs + [a for a in PROC_ANOM if REPLACES.get(a) not in self.patches]
            k = random.randint(max(1, 2 - n // 2), max(1, 3 - n // 3))
            self.anom = set()
            random.shuffle(pool)
            for a in pool:
                if len(self.anom) >= k:
                    break
                if not self.conflicts(a):
                    self.anom.add(a)
            if self.cosmetic and random.random() < 0.5:
                c = random.choice(self.cosmetic)
                if not self.conflicts(c):
                    self.anom.add(c)
        else:
            self.anom = set(random.sample(self.cosmetic, random.randint(0, 1))) if self.cosmetic else set()
        self.light_on = False
        self.closet_open = False
        self.closet_sealed = False
        self.shadow_ball = False
        self.lucid = False
        self.lucid_count = 0
        self.lucidity = 0.0
        self.altitude = 0.0
        self.flying = False
        self.fly_held = False
        self.clown_on = False
        self.clown_spot = "closet"
        self.clown_stage = 1
        self.clown_t = 0.0
        self.clown_funny = 0.0
        self.clown_lead = False
        self.clown_arrived = False
        self.lead_t = 0.0
        self.clown_bonus = 0.0
        self.clown_timer = random.uniform(11, 16) - n
        self.secret_timer = 4.0
        self.switch_broken = self.is_dream and random.random() < self.p
        self.six = self.is_dream and random.random() < self.p * 0.85
        self.clock_tell = self.is_dream and random.random() < self.p
        self.text_tell = self.is_dream and random.random() < self.p
        self.dream_time = self.random_time()
        self.clock_reads = []
        self.away = {"clock": True, "desk": True}
        self.notes = {"Clock": "-", "Fingers": "-", "Light": "-", "Notebook": "-"}
        self.msgs = []
        self.msg_t = 0.0
        self.decl_cd = 0.0
        self.scared = False
        self.view = None
        self.state = "play"

    def conflicts(self, a):
        for b in self.anom:
            if a in self.patches and b in self.patches and (a in BIG_ANOM or b in BIG_ANOM):
                return True
            if any(a in g and b in g for g in ANOM_GROUPS):
                return True
        return False

    def hotspots(self):
        spots = []
        for a in self.anom:
            spots += EXTRA_SPOTS.get(a, [])
        moved = {}
        for a in self.anom:
            moved.update(MOVED_SPOTS.get(a, {}))
        return spots + [(nm, moved.get(nm, r)) for nm, r in HOTSPOTS]

    def random_time(self, garbled=False):
        if garbled:
            return f"{random.randint(13, 39)}:{random.randint(60, 99)}"
        return f"{random.randint(1, 4):02d}:{random.randint(0, 59):02d}"

    def clock_now(self):
        if self.is_dream:
            return self.dream_time
        m = int(self.real_minutes)
        return f"{(m // 60) % 12 or 12:02d}:{m % 60:02d}"

    def msg(self, text):
        self.msgs.append(text)
        self.msgs = self.msgs[-3:]
        self.msg_t = 0.0

    def clown_anchor(self):
        if self.clown_lead:
            return LEAD_POS, 0.9, 100
        if self.clown_stage == 2:
            return CLOSE_POS, 1.0, 190
        pos, scale, _, hit = CLOWN_SPOTS[self.clown_spot]
        return pos, scale, hit

    def object_at(self, pos):
        x, y = pos
        if self.clown_on:
            (cx, cy), sc, hit = self.clown_anchor()
            if math.hypot(x - cx, y - cy) < hit:
                return "clown"
        for nm, r in self.hotspots():
            if r.collidepoint(x, y):
                return nm
        return None

    def interact(self, pos):
        nm = self.object_at(pos)
        if nm is None:
            return
        for k in self.away:
            if k != nm:
                self.away[k] = True
        getattr(self, "use_" + nm)()

    def use_clown(self):
        if self.clown_lead:
            self.msg("He isn't chasing you. He wants you to follow him to the mirror.")
        elif self.lucid:
            self.msg("A small, unsure clown. Right-click to change him with a thought.")
        else:
            self.msg("You can't look away from the painted smile.")

    def use_clock(self):
        if not self.away["clock"]:
            self.msg("You're still staring at the clock. Look at something else, then check again.")
            return
        self.away["clock"] = False
        if self.is_dream and self.clock_reads and self.clock_tell:
            self.dream_time = self.random_time(random.random() < 0.35)
        s = self.clock_now()
        self.clock_reads = (self.clock_reads + [s])[-3:]
        self.notes["Clock"] = " > ".join(self.clock_reads)
        self.view = ("clock", s)
        self.msg(f"The clock reads {s}.")

    def use_desk(self):
        if not self.away["desk"]:
            self.msg("You just read it. Look at something else, then read it again.")
            return
        self.away["desk"] = False
        if "no_notebook" in self.anom:
            self.msg("Your notebook should be here. The desk is empty.")
            self.notes["Notebook"] = "missing"
            return
        lines = [garble(t) for t in NOTEBOOK_TEXT] if self.text_tell else list(NOTEBOOK_TEXT)
        self.notes["Notebook"] = "unreadable" if self.text_tell else "readable"
        self.view = ("notebook", lines)
        self.msg("You can't read a word of it." if self.text_tell else "Your own handwriting. Homework.")

    def use_switch(self):
        if self.is_dream and self.switch_broken:
            self.notes["Light"] = "no response"
            self.msg("Click. Click-click. The light doesn't respond.")
        else:
            self.light_on = not self.light_on
            self.notes["Light"] = "works"
            self.msg("Click. The light turns on." if self.light_on else "Click. The light turns off.")

    def use_clock2(self):
        s = self.random_time()
        self.view = ("clock", s)
        self.msg(f"A second clock? You only own one. This one reads {s}.")

    def use_door2(self):
        self.msg("A second door. Your room has only one door.")

    def use_lamp(self):
        if "D06_upside_lamp" in self.anom:
            self.msg("The lamp is standing on its head.")
        else:
            self.msg("The lamp's bulb burned out weeks ago.")

    def use_window(self):
        if "D07_window_wall" in self.anom:
            self.msg("There is no window. There was always a window here.")
        elif "window_bright" in self.anom or "D02_moon" in self.anom:
            self.msg("The moon is enormous. It fills the whole window.")
        elif "C03_curtains" in self.anom:
            self.msg("The curtains are closed. Did you close them?")
        elif "D08_long_room" in self.anom:
            self.msg("The window is so far away. The room keeps going.")
        else:
            self.msg("Bare trees. A streetlight. A quiet street.")

    def use_mirror(self):
        if self.clown_lead:
            if self.clown_arrived and self.lucid:
                self.state = "end_secret"
                self.stop("ambient")
            else:
                self.msg("Not yet. He's still walking toward it.")
            return
        if "mirror_dark" in self.anom:
            self.msg("The mirror shows nothing. Not even you.")
        elif "D05_mirror_wrong" in self.anom:
            self.msg("The mirror shows a bright corridor. Not your room. Not you.")
        elif self.is_dream and random.random() < self.p:
            self.msg(random.choice([
                "Your reflection blinks a moment too late.",
                "Your reflection's hair is parted on the wrong side.",
                "In the mirror, the room is a little bigger.",
            ]))
        else:
            self.msg("Your tired reflection stares back.")

    def use_shadow(self):
        if self.shadow_ball:
            self.msg("A balloon, floating all by itself.")
        elif self.fear > 40:
            self.msg("The shadow under the desk is deeper than the desk.")
        else:
            self.msg("Just darkness under the desk.")

    def use_door(self):
        if "D03_door_no_handle" in self.anom:
            self.msg("The door has no handle. No keyhole. No way out.")
        elif self.is_dream and random.random() < self.p:
            self.msg("You open the door... onto this same room. You close it again.")
        else:
            self.msg("The hallway is dark. Better to stay in.")

    def use_blocks(self):
        if "C02_blocks" in self.anom:
            self.msg("Your toy blocks are gone. Did someone tidy up?")
        else:
            self.msg("Your old toy blocks. You stopped playing with them years ago.")

    def use_bed(self):
        if "D09_floating_bed" in self.anom:
            self.msg("Your bed is floating a hand's width above the floor.")
        elif "C01_blanket" in self.anom:
            self.msg("The blanket is folded. You don't remember folding it.")
        elif "C04_book" in self.anom:
            self.msg("A book on your bed. You must have been reading.")
        else:
            self.msg("Your bed. Still warm.")

    def use_closet(self):
        if self.closet_sealed:
            self.msg("The wardrobe won't budge. You sealed it with a thought.")
            return
        if self.clown_on and self.clown_spot == "closet" and self.clown_stage == 1:
            self.msg("You don't want to go near it.")
            return
        self.closet_open = not self.closet_open
        if self.closet_open:
            self.msg("You open the wardrobe. Clothes. Darkness at the back.")
        else:
            self.msg("You close the wardrobe.")

    def hands(self):
        for k in self.away:
            self.away[k] = True
        n = 6 if self.six else 5
        self.notes["Fingers"] = str(n)
        self.view = ("hands", n)
        counting = ", ".join(str(i) for i in range(1, n + 1))
        self.msg(f"You count your fingers: {counting}." + (" Six?!" if n == 6 else ""))

    def declare_dream(self):
        if self.decl_cd > 0:
            return
        self.decl_cd = 1.2
        if self.lucid:
            self.msg("You already know. You're dreaming.")
            return
        if self.is_dream:
            self.lucid = True
            self.lucid_count += 1
            self.lucidity = 100.0 if self.lucid_count == 1 else 60.0
            self.msg("This is a dream. The room snaps into focus. You are LUCID.")
            if self.clown_on and self.clown_funny <= 0 and not self.clown_lead:
                self.clown_stage = 1
                self.msg("The clown shrinks back, unsure of itself.")
        else:
            self.fear += 22
            self.scared = True
            self.clean = False
            self.msg("You try to bend the room... nothing. This is real, and the dark presses closer.")

    def declare_awake(self):
        if self.decl_cd > 0:
            return
        self.decl_cd = 1.2
        if self.is_dream:
            if self.lucid:
                self.msg("You know better. This is a dream.")
                return
            self.fear += 22
            self.clean = False
            self.clown_bonus += 25
            if not self.clown_on:
                self.clown_timer = min(self.clown_timer, 1.5)
            self.msg("You tell yourself it's real. Somewhere in the room, something giggles.")
        else:
            self.awake_correct()

    def awake_correct(self):
        if self.layer_i == len(self.layers) - 1:
            self.state = "end_normal" if self.night >= NIGHTS else "nightdone"
            if self.state == "end_normal":
                self.stop("ambient")
            return
        self.layer_i += 1
        self.fade("", f"You really are awake. {self.clock_now()}. Your eyes grow heavy... and open again.", self.enter_layer)

    def transform(self, pos):
        nm = self.object_at(pos)
        if nm is None:
            return
        if not self.lucid:
            self.msg("You concentrate... nothing happens. You don't believe this is a dream.")
            return
        if self.lucidity < 15:
            self.msg("Not enough lucidity left.")
            return
        if nm == "clown" and self.clown_funny <= 0 and not self.clown_lead:
            self.clown_funny = 15.0
            self.msg("With a thought, the clown becomes a rubber duck. Squeak.")
        elif nm == "shadow" and not self.shadow_ball:
            self.shadow_ball = True
            self.fear = max(0.0, self.fear - 10)
            self.msg("The darkness under the desk curls up into a floating balloon.")
        elif nm == "closet" and not self.closet_sealed and not (self.clown_on and self.clown_spot == "closet"):
            self.closet_open = False
            self.closet_sealed = True
            self.msg("You will the wardrobe shut. It slams and seals. Nothing comes out of there now.")
        else:
            self.msg("That doesn't need changing.")
            return
        self.lucidity -= 15

    def lose_lucid(self, text):
        self.lucid = False
        self.clean = False
        self.flying = False
        self.fly_held = False
        self.lucidity = 0.0
        if self.clown_lead:
            self.clown_lead = False
            self.clown_on = False
            self.clown_timer = 6.0
        self.msg(text)

    def dream_break(self):
        self.altitude = 0.0
        self.lose_lucid("Too high. The dream tears open and you fall... into a nightmare.")
        self.fear += 30
        self.clown_bonus += 30
        self.shake_t = 1.0
        if not self.clown_on:
            self.spawn_clown()

    def escape(self):
        self.layer_i += 1
        self.fade("", "You rise through the ceiling, into white light... and wake up in your bed.", self.enter_layer)

    def stage1_time(self):
        return max(3.0, 10 - self.fear * 0.06 - self.clown_bonus * 0.05)

    def spawn_clown(self, lead=False):
        self.clown_on = True
        self.clown_funny = 0.0
        self.clown_stage = 1
        self.clown_lead = lead
        self.clown_arrived = False
        if lead:
            self.lead_t = 3.5
            self.msg("The clown appears, but he doesn't chase you. He walks to the mirror and looks back at you.")
            return
        spots = [s for s in CLOWN_SPOTS if not (s == "closet" and self.closet_sealed)
                 and not (s == "door" and "D08_long_room" in self.anom)]
        self.clown_spot = random.choice(spots)
        if self.clown_spot == "closet":
            self.closet_open = False
        self.clown_t = self.stage1_time()
        self.msg(SPAWN_TEXT[self.clown_spot])

    def update_clown(self, dt):
        if self.clown_funny > 0:
            self.clown_funny -= dt
            if self.clown_funny <= 0:
                self.clown_stage = 1
                self.clown_t = self.stage1_time()
                self.msg("The duck pops. The clown is back, looking annoyed.")
            return
        if self.clown_lead:
            if not self.clown_arrived:
                self.lead_t -= dt
                if self.lead_t <= 0:
                    self.clown_arrived = True
                    self.msg("The mirror ripples like water. The clown waits for you.")
            return
        if self.lucid:
            return
        self.fear += 1.5 * dt
        self.clown_t -= dt
        if self.clown_t > 0:
            return
        if self.clown_stage == 1:
            self.clown_stage = 2
            self.clown_t = max(1.5, 4.5 - self.fear * 0.025 - self.clown_bonus * 0.02)
            self.msg("It's right next to you.")
        else:
            self.fear += 28
            self.clean = False
            self.clown_on = False
            self.clown_timer = 6.0
            if self.clown_spot == "closet":
                self.closet_open = True
            self.msg("HONK. Cold gloves on your shoulders.")
            self.state = "scare"
            self.scare_t = 1.0
            self.view = None
            self.play("scream", 0.8)

    def update(self, dt):
        self.t += dt
        self.msg_t += dt
        self.shake_t = max(0.0, self.shake_t - dt)
        if self.state == "fade":
            self.fade_t += dt
            if self.fade_t >= 3.6:
                self.fade_next()
            return
        if self.state == "scare":
            self.scare_t -= dt
            if self.scare_t <= 0:
                self.state = "over" if self.fear >= 100 else "play"
            return
        if self.state != "play":
            return
        self.real_minutes += dt / 12
        self.decl_cd -= dt
        keys = pygame.key.get_pressed()

        if self.lucid and (keys[pygame.K_f] or self.fly_held):
            self.flying = True
            self.altitude += 38 * dt
            self.lucidity -= 9 * dt
            if self.altitude >= 100:
                self.dream_break()
        else:
            if self.flying:
                self.flying = False
                if self.altitude >= 60:
                    self.escape()
                    return
            self.altitude = max(0.0, self.altitude - 45 * dt)

        if self.lucid:
            self.lucidity -= 1.6 * dt
            self.fear = max(0.0, self.fear - 2 * dt)
            if self.lucidity <= 0:
                self.lose_lucid("You forget that you're dreaming. The room feels ordinary again... too ordinary.")

        if self.is_dream:
            if not self.lucid:
                self.fear += 0.4 * dt
                if not self.clown_on:
                    self.clown_timer -= dt
                    if self.clown_timer <= 0:
                        self.spawn_clown()
            if self.clown_on:
                self.update_clown(dt)
            if (self.night == NIGHTS and self.layer_i == self.last_dream and self.clean
                    and self.lucid and not self.clown_lead and not self.clown_on):
                self.secret_timer -= dt
                if self.secret_timer <= 0:
                    self.spawn_clown(lead=True)
        elif not self.scared:
            self.fear = max(0.0, self.fear - 0.6 * dt)

        self.fear = max(0.0, min(100.0, self.fear))
        if self.fear >= 100 and self.state == "play":
            self.state = "over"

    def key(self, k):
        if k == pygame.K_F11:
            pygame.display.toggle_fullscreen()
            return
        enter = k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        if self.state == "title":
            if enter:
                self.new_game()
            elif k == pygame.K_ESCAPE:
                self.quit()
        elif self.state == "fade":
            if enter and self.fade_t > 0.5:
                self.fade_next()
        elif self.state == "play":
            if self.view and k != pygame.K_f:
                self.view = None
                if k not in (pygame.K_h, pygame.K_1, pygame.K_2, pygame.K_KP1, pygame.K_KP2):
                    return
            if k == pygame.K_h:
                self.hands()
            elif k in (pygame.K_1, pygame.K_KP1):
                self.declare_dream()
            elif k in (pygame.K_2, pygame.K_KP2):
                self.declare_awake()
            elif k == pygame.K_f and not self.lucid:
                self.msg("You jump. Gravity wins.")
            elif k == pygame.K_ESCAPE:
                self.state = "title"
                self.stop("ambient")
        elif self.state == "nightdone":
            if enter:
                self.night += 1
                self.fear = max(0.0, self.fear - 40)
                self.start_night()
        elif self.state == "over":
            if enter:
                self.fear = 40.0
                self.start_night()
            elif k == pygame.K_ESCAPE:
                self.state = "title"
                self.stop("ambient")
        elif self.state in ("end_normal", "end_secret"):
            if enter or k == pygame.K_ESCAPE:
                self.state = "title"

    def button_rects(self):
        out = []
        x = 24
        for bid, label in BUTTONS:
            out.append((bid, label, pygame.Rect(x, H - 50, 180, 34)))
            x += 192
        return out

    def mouse_down(self, pos, button):
        if self.state != "play":
            if button == 1:
                self.key(pygame.K_RETURN)
            return
        for bid, _, r in self.button_rects():
            if r.collidepoint(pos):
                if button != 1:
                    return
                self.view = None
                if bid == "hands":
                    self.hands()
                elif bid == "dream":
                    self.declare_dream()
                elif bid == "awake":
                    self.declare_awake()
                elif bid == "fly":
                    if self.lucid:
                        self.fly_held = True
                    else:
                        self.msg("You jump. Gravity wins.")
                return
        if self.view:
            self.view = None
            return
        if button == 1:
            self.interact(pos)
        elif button == 3:
            self.transform(pos)

    def quit(self):
        pygame.quit()
        sys.exit()

    def clown_figure(self, scale, alpha=255, peek=False):
        s = pygame.Surface((180, 380), pygame.SRCALPHA)
        if not peek:
            pygame.draw.polygon(s, (30, 30, 30), [(62, 160), (118, 160), (140, 380), (40, 380)])
            for i in range(5):
                pygame.draw.line(s, (200, 200, 200), (60 + i * 16, 165), (48 + i * 22, 380), 5)
            pygame.draw.line(s, (30, 30, 30), (64, 175), (20, 300), 12)
            pygame.draw.line(s, (30, 30, 30), (116, 175), (160, 300), 12)
            pygame.draw.circle(s, (225, 225, 225), (20, 304), 12)
            pygame.draw.circle(s, (225, 225, 225), (160, 304), 12)
        else:
            pygame.draw.circle(s, (225, 225, 225), (30, 165), 13)
            pygame.draw.circle(s, (225, 225, 225), (150, 165), 13)
        pygame.draw.polygon(s, (15, 15, 15), [(90, 72), (22, 26), (6, 58), (58, 88)])
        pygame.draw.polygon(s, (235, 235, 235), [(90, 72), (158, 26), (174, 58), (122, 88)])
        pygame.draw.circle(s, (160, 160, 160), (8, 58), 9)
        pygame.draw.circle(s, (160, 160, 160), (172, 58), 9)
        pygame.draw.ellipse(s, (232, 232, 228), (50, 62, 80, 100))
        pygame.draw.ellipse(s, (0, 0, 0), (62, 92, 20, 14))
        pygame.draw.ellipse(s, (0, 0, 0), (98, 92, 20, 14))
        pygame.draw.circle(s, (255, 255, 255), (72, 98), 2)
        pygame.draw.circle(s, (255, 255, 255), (108, 98), 2)
        pygame.draw.ellipse(s, (0, 0, 0), (56, 118, 68, 32))
        pygame.draw.ellipse(s, (232, 232, 228), (56, 110, 68, 24))
        for i in range(8):
            x = 62 + i * 7.5
            pygame.draw.polygon(s, (250, 250, 250), [(x, 132), (x + 6, 132), (x + 3, 140)])
        if scale != 1.0:
            s = pygame.transform.smoothscale(s, (int(180 * scale), int(380 * scale)))
        s.set_alpha(alpha)
        return s

    def blit_clown(self, frame, pos, scale, alpha=255, peek=False):
        s = self.clown_figure(scale, alpha, peek)
        frame.blit(s, (pos[0] - int(90 * scale), pos[1] - int(110 * scale)))

    def big_face(self, size):
        s = pygame.Surface((size, size), pygame.SRCALPHA)
        u = size / 100
        pygame.draw.polygon(s, (15, 15, 15), [(50 * u, 22 * u), (4 * u, 2 * u), (0, 20 * u), (30 * u, 30 * u)])
        pygame.draw.polygon(s, (235, 235, 235), [(50 * u, 22 * u), (96 * u, 2 * u), (100 * u, 20 * u), (70 * u, 30 * u)])
        pygame.draw.ellipse(s, (232, 232, 228), (18 * u, 18 * u, 64 * u, 80 * u))
        pygame.draw.ellipse(s, (0, 0, 0), (30 * u, 40 * u, 15 * u, 11 * u))
        pygame.draw.ellipse(s, (0, 0, 0), (55 * u, 40 * u, 15 * u, 11 * u))
        pygame.draw.ellipse(s, (0, 0, 0), (24 * u, 58 * u, 52 * u, 28 * u))
        pygame.draw.ellipse(s, (232, 232, 228), (24 * u, 52 * u, 52 * u, 20 * u))
        for i in range(12):
            x = (28 + i * 3.8) * u
            pygame.draw.polygon(s, (250, 250, 250), [(x, 70 * u), (x + 3 * u, 70 * u), (x + 1.5 * u, 76 * u)])
        return s

    def draw_duck(self, frame, pos, scale):
        x, y = pos
        bob = math.sin(self.t * 5) * 4
        u = scale * 1.4
        pygame.draw.ellipse(frame, (40, 40, 40), (x - 40 * u, y + 30 * u, 80 * u, 14 * u))
        pygame.draw.ellipse(frame, (225, 225, 210), (x - 34 * u, y - 4 * u + bob, 68 * u, 44 * u))
        pygame.draw.circle(frame, (225, 225, 210), (x + 18 * u, y - 14 * u + bob), 18 * u)
        pygame.draw.polygon(frame, (150, 150, 140), [(x + 32 * u, y - 16 * u + bob), (x + 50 * u, y - 10 * u + bob), (x + 32 * u, y - 6 * u + bob)])
        pygame.draw.circle(frame, (10, 10, 10), (x + 22 * u, y - 20 * u + bob), 3 * u)

    def draw_balloon(self, frame):
        r = HOTSPOTS[5][1]
        x = r.centerx
        y = r.centery - 20 + math.sin(self.t * 1.5) * 8
        pygame.draw.line(frame, (150, 150, 150), (x, y + 30), (x + 6, r.bottom - 10), 1)
        pygame.draw.ellipse(frame, (210, 210, 210), (x - 24, y - 30, 48, 60))
        pygame.draw.ellipse(frame, (250, 250, 250), (x - 12, y - 22, 12, 18))

    def static_layers(self):
        names = sorted((a for a in self.anom if a in self.patches), key=lambda a: (a not in BIG_ANOM, a))
        if "notebook" in self.patches and "no_notebook" not in self.anom:
            names.append("notebook")
        clown_closet = self.clown_on and self.clown_spot == "closet" and self.clown_stage == 1 and not self.clown_lead
        if self.closet_sealed and "L02_closet_sealed" in self.patches:
            names.append("L02_closet_sealed")
        elif self.closet_open and not clown_closet and "03_closet_open" in self.patches:
            names.append("03_closet_open")
        if self.shadow_ball and "L01_shadow_balloon" in self.patches:
            names.append("L01_shadow_balloon")
        return names

    def compose(self):
        names = self.static_layers()
        key = (self.light_on, tuple(names))
        if key != self.cache_key:
            base = (self.base_light if self.light_on else self.base_dark).copy()
            mode = "light" if self.light_on else "dark"
            for nm in names:
                rect, surfs = self.patches[nm]
                base.blit(surfs[mode], rect.topleft)
            self.cache = base
            self.cache_key = key
        return self.cache.copy()

    def blit_patch(self, frame, name, alpha=255):
        rect, surfs = self.patches[name]
        s = surfs["light" if self.light_on else "dark"]
        if alpha < 255:
            s = s.copy()
            s.set_alpha(alpha)
        frame.blit(s, rect.topleft)

    def draw_room(self):
        frame = self.compose()
        if self.is_dream or self.scared:
            r = HOTSPOTS[5][1]
            if not self.shadow_ball:
                a = int(min(220, self.fear * 2.2))
                if a > 10:
                    blob = pygame.Surface(r.size, pygame.SRCALPHA)
                    pygame.draw.ellipse(blob, (0, 0, 0, a), blob.get_rect())
                    frame.blit(blob, r.topleft)
        if self.shadow_ball and "L01_shadow_balloon" not in self.patches:
            self.draw_balloon(frame)
        if self.closet_sealed and "L02_closet_sealed" not in self.patches:
            r = HOTSPOTS[10][1].inflate(-60, -40)
            v = int(170 + 60 * math.sin(self.t * 4))
            for i in range(3):
                y = r.y + r.h * (i + 1) // 4
                pygame.draw.line(frame, (v, v, v), (r.x, y), (r.right, y + 20), 3)
        if "window_bright" in self.anom:
            g = pygame.Surface(WINDOW_GLASS.size, pygame.SRCALPHA)
            pygame.draw.circle(g, (255, 255, 245, 230), (g.get_width() // 2, g.get_height() // 3), g.get_width() // 2 - 4)
            frame.blit(g, WINDOW_GLASS.topleft)
        if "mirror_dark" in self.anom:
            g = pygame.Surface(MIRROR_GLASS.size, pygame.SRCALPHA)
            g.fill((0, 0, 0, 215))
            frame.blit(g, MIRROR_GLASS.topleft)
        digits = self.f_tiny.render(self.clock_now(), True, BLOOD)
        k = min((CLOCK_DISPLAY.w - 2) / digits.get_width(), (CLOCK_DISPLAY.h - 1) / digits.get_height())
        digits = pygame.transform.smoothscale(digits, (max(1, round(digits.get_width() * k)), max(1, round(digits.get_height() * k))))
        frame.blit(digits, digits.get_rect(center=CLOCK_DISPLAY.center))

        if self.clown_on:
            ghost = self.lucid and not self.clown_lead
            alpha = 110 if ghost else 255
            if self.clown_funny > 0:
                pos, sc, _ = self.clown_anchor()
                self.draw_duck(frame, (pos[0], pos[1] + 40), sc)
            elif self.clown_lead:
                if "K03_clown_mirror" in self.patches:
                    a = 230 if self.clown_arrived else int(230 * max(0.0, 1 - self.lead_t / 3.5))
                    self.blit_patch(frame, "K03_clown_mirror", a)
                else:
                    self.blit_clown(frame, LEAD_POS, 0.9, 210)
                if self.clown_arrived:
                    v = int(80 + 80 * abs(math.sin(self.t * 3)))
                    g = pygame.Surface(MIRROR_GLASS.size, pygame.SRCALPHA)
                    g.fill((255, 255, 255, v))
                    frame.blit(g, MIRROR_GLASS.topleft)
            elif self.clown_stage == 2:
                if "K06_clown_close" in self.full:
                    img = self.full["K06_clown_close"]
                    img.set_alpha(alpha)
                    frame.blit(img, (0, 0))
                    img.set_alpha(None)
                else:
                    face = self.big_face(520)
                    face.set_alpha(alpha)
                    frame.blit(face, (W - 470, 90))
            else:
                pos, sc, img, _ = CLOWN_SPOTS[self.clown_spot]
                if img in self.patches:
                    self.blit_patch(frame, img, alpha)
                elif self.clown_spot == "closet" and "04_closet_open_eyes" in self.patches:
                    self.blit_patch(frame, "04_closet_open_eyes", alpha)
                else:
                    self.blit_clown(frame, pos, sc * (0.75 if ghost else 1.0), alpha, self.clown_spot == "bed")
        return frame

    def post(self, frame):
        if self.lucid:
            frame.fill((22, 22, 22), special_flags=pygame.BLEND_RGB_ADD)
            rnd = random.Random(int(self.t * 3))
            for _ in range(40):
                x = rnd.randint(0, W)
                y = (rnd.randint(0, H) - int(self.t * 25)) % H
                frame.fill((235, 235, 235), (x, y, 2, 2))
        if self.altitude > 0:
            z = 1 + self.altitude / 100 * 0.8
            cw, ch = int(W / z), int(H / z)
            cy = int(H / 2 - (self.altitude / 100) * (H / 2 - ch / 2))
            crop = pygame.Rect(W // 2 - cw // 2, max(0, cy - ch // 2), cw, ch)
            frame = pygame.transform.scale(frame.subsurface(crop), (W, H))
            if self.altitude > 50:
                white = pygame.Surface((W, H))
                white.fill((255, 255, 255))
                white.set_alpha(min(235, int((self.altitude - 50) * 5)))
                frame.blit(white, (0, 0))
        amp = 0.0
        if "wobble" in self.anom:
            amp += 2.5
        if self.lucid:
            amp += 1.2
        if self.fear > 65:
            amp += (self.fear - 65) * 0.12
        if amp > 0:
            src = frame.copy()
            for y in range(0, H, 4):
                frame.blit(src, (int(math.sin(self.t * 2 + y * 0.03) * amp), y), pygame.Rect(0, y, W, 4))
        if "tilt" in self.anom:
            frame = pygame.transform.rotozoom(frame, 1.4, 1.05)
            frame = frame.subsurface(pygame.Rect((frame.get_width() - W) // 2, (frame.get_height() - H) // 2, W, H)).copy()
        self.vignette.set_alpha(int(min(255, 120 + self.fear * 1.35)))
        frame.blit(self.vignette, (0, 0))
        if self.fear > 60:
            red = pygame.Surface((W, H))
            red.fill(BLOOD)
            red.set_alpha(int((self.fear - 60) * 1.2))
            frame.blit(red, (0, 0))
        frame.blit(self.grain[int(self.t * 30) % 4], (0, 0))
        return frame

    def shadow_text(self, text, font, color, pos, center=False):
        img = font.render(text, True, color)
        sh = font.render(text, True, (0, 0, 0))
        x, y = pos
        if center:
            x -= img.get_width() // 2
        self.screen.blit(sh, (x + 2, y + 2))
        self.screen.blit(img, (x, y))

    def center_text(self, text, font, color, y):
        self.shadow_text(text, font, color, (W // 2, y), True)

    def bar(self, x, y, label, value, color, w=170, active=True):
        self.shadow_text(label, self.f_small, DIM, (x, y))
        pygame.draw.rect(self.screen, BEZEL, (x, y + 20, w, 8))
        if active:
            pygame.draw.rect(self.screen, color, (x, y + 20, int(w * max(0, min(100, value)) / 100), 8))

    def draw_hud(self):
        sc = self.screen
        grad = pygame.Surface((W, 150), pygame.SRCALPHA)
        for i in range(150):
            pygame.draw.line(grad, (0, 0, 0, int(220 * i / 150)), (0, i), (W, i))
        sc.blit(grad, (0, H - 150))
        top = pygame.Surface((W, 90), pygame.SRCALPHA)
        for i in range(90):
            pygame.draw.line(top, (0, 0, 0, int(170 * (1 - i / 90))), (0, i), (W, i))
        sc.blit(top, (0, 0))

        self.shadow_text(f"NIGHT {self.night}/{NIGHTS}", self.f_med, PHOSPHOR, (24, 12))
        self.bar(200, 14, "FEAR", self.fear, BLOOD)
        if self.lucid:
            self.bar(390, 14, "LUCIDITY", self.lucidity, OKC)
            self.bar(580, 14, "ALTITUDE", self.altitude, PHOSPHOR, 130)
            mx = 580 + int(130 * 0.6)
            pygame.draw.line(sc, BLOOD, (mx, 30), (mx, 46), 2)
        else:
            self.bar(390, 14, "LUCIDITY (unaware)", 0, OKC, active=False)
        for i, (k, v) in enumerate(self.notes.items()):
            self.shadow_text(f"{k}: {v}", self.f_small, DIM if v == "-" else PHOSPHOR, (W - 300, 10 + i * 17))

        if self.msgs:
            last = self.msgs[-1]
            shown = last[:int(self.msg_t * 60)]
            self.shadow_text(shown, self.f_ui, PHOSPHOR, (24, H - 112))
            if len(self.msgs) > 1:
                self.shadow_text(self.msgs[-2], self.f_small, DIM, (24, H - 84))

        mpos = pygame.mouse.get_pos()
        for bid, label, r in self.button_rects():
            off = bid == "fly" and not self.lucid
            hot = (r.collidepoint(mpos) and not off) or (bid == "fly" and self.flying)
            box = pygame.Surface(r.size, pygame.SRCALPHA)
            box.fill((*PHOSPHOR, 230) if hot else (*BEZEL, 200))
            sc.blit(box, r.topleft)
            pygame.draw.rect(sc, DIM if off else PHOSPHOR, r, 1)
            img = self.f_small.render(label, True, VOID if hot else (DIM if off else PHOSPHOR))
            sc.blit(img, img.get_rect(center=r.center))

        if not self.view and mpos[1] < H - 60:
            hover = self.object_at(mpos)
            if hover:
                label = NAMES[hover] + ("   [right-click: change]" if self.lucid and hover in CHANGEABLE else "")
                img = self.f_small.render(label, True, PHOSPHOR)
                bx = min(mpos[0] + 18, W - img.get_width() - 12)
                box = pygame.Surface((img.get_width() + 14, 24), pygame.SRCALPHA)
                box.fill((0, 0, 0, 190))
                sc.blit(box, (bx - 7, mpos[1] + 16))
                sc.blit(img, (bx, mpos[1] + 19))

    def draw_view(self):
        sc = self.screen
        kind, data = self.view
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 215))
        sc.blit(dim, (0, 0))
        if kind == "clock":
            img = self.close["clock_close"]
            if img:
                sc.blit(img, (0, 0))
            else:
                body = pygame.Rect(0, 0, 640, 300)
                body.center = (W // 2, H // 2 - 30)
                pygame.draw.rect(sc, (48, 48, 46), body, border_radius=24)
                pygame.draw.rect(sc, (8, 8, 8), body.inflate(-60, -70), border_radius=10)
            txt = self.f_digits.render(data, True, BLOOD)
            src = self.f_digits.render(data, True, BLOOD, (0, 0, 0)).convert()
            glow = pygame.transform.smoothscale(pygame.transform.smoothscale(src, (src.get_width() // 8, src.get_height() // 8)), src.get_size())
            r = txt.get_rect(center=(W // 2, H // 2 - 30))
            sc.blit(glow, r.topleft, special_flags=pygame.BLEND_RGB_ADD)
            sc.blit(txt, r.topleft)
        elif kind == "hands":
            img = self.close["hand6" if data == 6 else "hand5"]
            if img:
                sc.blit(img, (0, 0))
            else:
                cx, cy = W // 2, H // 2 + 70
                pygame.draw.ellipse(sc, (175, 175, 168), (cx - 110, cy - 90, 220, 230))
                n = data
                for i in range(n):
                    ang = math.radians(-48 + i * (96 / max(1, n - 1)))
                    length = 150 if i not in (0, n - 1) else 120
                    f = pygame.Surface((44, length), pygame.SRCALPHA)
                    pygame.draw.rect(f, (175, 175, 168), f.get_rect(), border_radius=22)
                    f = pygame.transform.rotate(f, -math.degrees(ang))
                    d = 85 + length / 2
                    fx = cx + math.sin(ang) * d
                    fy = cy + 25 - math.cos(ang) * d
                    sc.blit(f, f.get_rect(center=(fx, fy)))
            counting = "  ".join(str(i) for i in range(1, data + 1))
            self.center_text(counting, self.f_big, PHOSPHOR, 40)
        elif kind == "notebook":
            img = self.close["notebook_close"]
            page = pygame.Rect(0, 0, 640, 440)
            page.center = (W // 2, H // 2 - 20)
            if img:
                sc.blit(img, (0, 0))
            else:
                pygame.draw.rect(sc, (205, 205, 196), page)
                for y in range(page.y + 60, page.bottom - 20, 36):
                    pygame.draw.line(sc, (160, 165, 175), (page.x + 20, y), (page.right - 20, y), 1)
                pygame.draw.line(sc, (190, 120, 120), (page.x + 70, page.y), (page.x + 70, page.bottom), 1)
            for i, line in enumerate(data):
                img_t = self.f_med.render(line, True, (30, 30, 50))
                sc.blit(img_t, (page.x + 85, page.y + 26 + i * 72))
        self.center_text("click to look away", self.f_small, DIM, H - 140)

    def draw_play(self):
        frame = self.post(self.draw_room())
        ox = oy = 0
        if self.fear > 85 or self.shake_t > 0:
            ox, oy = random.randint(-3, 3), random.randint(-3, 3)
        self.screen.fill(VOID)
        self.screen.blit(frame, (ox, oy))
        if self.view:
            self.draw_view()
        self.draw_hud()

    def draw_scare(self):
        self.screen.fill(VOID)
        k = 1 - self.scare_t
        ox, oy = random.randint(-14, 14), random.randint(-14, 14)
        if "K06_clown_close" in self.full:
            z = 1.0 + 0.9 * min(1.0, k * 1.6)
            fx, fy = CLOSE_FACE
            img = pygame.transform.scale(self.full["K06_clown_close"], (int(W * z), int(H * z)))
            x = W // 2 - fx * z + (fx - W // 2) * (1 - min(1.0, k * 1.6))
            y = H // 2 - fy * z + (fy - H // 2) * (1 - min(1.0, k * 1.6))
            x = max(W - img.get_width(), min(0, x))
            y = max(H - img.get_height(), min(0, y))
            self.screen.blit(img, (int(x) + ox, int(y) + oy))
        else:
            size = int(700 + 500 * k)
            face = self.big_face(size)
            self.screen.blit(face, (W // 2 - size // 2 + ox, H // 2 - size // 2 + oy))
        if int(self.t * 20) % 2 == 0:
            self.screen.fill((60, 0, 0), special_flags=pygame.BLEND_RGB_ADD)
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))

    def backdrop(self, img, darken=150):
        self.screen.blit(img, (0, 0))
        d = pygame.Surface((W, H))
        d.fill(VOID)
        d.set_alpha(darken)
        self.screen.blit(d, (0, 0))
        self.screen.blit(self.vignette, (0, 0))
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))

    def draw_title(self):
        if self.cover:
            self.backdrop(self.cover, 40)
        else:
            self.backdrop(self.base_dark, 120)
            self.center_text("LUCID", self.f_title, PHOSPHOR, 90)
        lines = [
            "You fall asleep in your room, and wake up... in your room.",
            "Click things to inspect them. Read the clock, look away, read it again.",
            "Count your fingers. Try the light. Read your notebook.",
            "Then decide: dreaming or awake. Wrong guesses feed the fear.",
            "Lucid: right-click to change things. Hold FLY, let go past the ceiling.",
        ]
        for i, t in enumerate(lines):
            self.center_text(t, self.f_ui, PHOSPHOR if i == 0 else DIM, 330 + i * 30)
        if int(self.t * 2) % 2 == 0:
            self.center_text("CLICK TO BEGIN", self.f_med, PHOSPHOR, 520)
        self.center_text("F11 fullscreen    Esc quit", self.f_small, DIM, 580)

    def draw_fade(self):
        self.screen.fill((0, 0, 0))
        a = min(1.0, self.fade_t / 1.0, max(0.0, (3.6 - self.fade_t) / 0.8))
        col = tuple(int(v * a) for v in PHOSPHOR)
        if self.fade_title:
            self.center_text(self.fade_title, self.f_big, col, 260)
        shown = self.fade_text[:int(self.fade_t * 45)]
        self.center_text(shown, self.f_med, col, 350)
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))

    def draw_screen(self, img, title, color, lines, footer):
        self.backdrop(img, 150)
        self.center_text(title, self.f_big, color, 150)
        for i, (t, c) in enumerate(lines):
            self.center_text(t, self.f_med if c == PHOSPHOR else self.f_ui, c, 270 + i * 42)
        self.center_text(footer, self.f_small, DIM, 620)

    def draw(self):
        if self.state == "title":
            self.draw_title()
        elif self.state == "fade":
            self.draw_fade()
        elif self.state == "play":
            self.draw_play()
        elif self.state == "scare":
            self.draw_scare()
        elif self.state == "nightdone":
            self.draw_screen(self.base_light, "MORNING", PHOSPHOR, [
                (f"Night {self.night} survived.", PHOSPHOR),
                ("Grey light through the window. Five fingers. The clock holds still.", DIM),
                ("But tonight you'll have to sleep again.", DIM),
            ], "Click for the next night")
        elif self.state == "over":
            self.draw_screen(self.base_dark, "NIGHTMARE", BLOOD, [
                ("The dream took over. The clown has you.", PHOSPHOR),
                ("You never found out you were dreaming.", DIM),
            ], "Click: retry this night    Esc: menu")
        elif self.state == "end_normal":
            self.draw_screen(self.base_light, "YOU WOKE UP", PHOSPHOR, [
                ("Sunlight. Real sunlight.", PHOSPHOR),
                ("Five fingers. The clock reads 07:02, and then 07:02 again.", DIM),
                ("The switch clicks, and the light obeys.", DIM),
                ("You are awake. Really.", PHOSPHOR),
                ("...some dreams belong to someone else.", DIM),
            ], "Ending 1 of 2")
        elif self.state == "end_secret":
            if self.end_secret:
                self.backdrop(self.end_secret, 60)
            else:
                self.backdrop(self.base_dark, 200)
                self.blit_clown(self.screen, (W // 2, 150), 0.7)
            lines = [
                ("You follow the clown through the mirror.", PHOSPHOR),
                ("His room is just like yours. Same bed. Same clock that won't hold still.", DIM),
                ("He counts his fingers. Six. He counts again. Six.", DIM),
                ("He has been trying to wake up for years.", PHOSPHOR),
                ("You hold out your hand. He takes it.", PHOSPHOR),
            ]
            for i, (t, c) in enumerate(lines):
                self.center_text(t, self.f_med if c == PHOSPHOR else self.f_ui, c, 330 + i * 40)
            self.center_text("SECRET ENDING - The Sandman's Dream", self.f_med, BLOOD, 560)
            self.center_text("Ending 2 of 2", self.f_small, DIM, 620)

    def run(self):
        while True:
            dt = min(self.clock.tick(FPS) / 1000, 0.05)
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.quit()
                if e.type == pygame.KEYDOWN:
                    self.key(e.key)
                if e.type == pygame.MOUSEBUTTONDOWN:
                    self.mouse_down(e.pos, e.button)
                if e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                    self.fly_held = False
            self.update(dt)
            self.draw()
            pygame.display.flip()


if __name__ == "__main__":
    Game().run()
