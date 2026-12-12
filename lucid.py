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
WAKES = 3
MAX_MISTAKES = 3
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

CLOCK_DISPLAY = S(952, 589, 50, 19)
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

BIG_ANOM = {"D08_long_room", "D10_wallpaper_eyes"}
ANOM_GROUPS = [
    {"D02_moon", "D07_window_wall", "C03_curtains"},
    {"D01_two_clocks", "D04_extra_door"},
]

EXTRA_SPOTS = {
    "D01_two_clocks": [("clock2", S(705, 395, 125, 55))],
    "D04_extra_door": [("door2", S(640, 230, 245, 300))],
}
MOVED_SPOTS = {
    "D08_long_room": {"window": S(1080, 315, 135, 205), "door": S(1240, 335, 135, 250), "switch": S(1205, 415, 40, 45)},
}

BUTTONS = [
    ("check", "AM I DREAMING? [SPACE]"),
    ("hands", "LOOK AT HANDS [H]"),
    ("dream", "I'M DREAMING [ALT]"),
]
CEILING_TIME = 1.4


def blur(m, k):
    g = (np.clip(m, 0, 1) * 255).astype(np.uint8)
    s = pygame.surfarray.make_surface(np.dstack([g, g, g]))
    w, h = s.get_size()
    s = pygame.transform.smoothscale(s, (max(1, w // k), max(1, h // k)))
    s = pygame.transform.smoothscale(s, (w, h))
    return pygame.surfarray.array3d(s)[:, :, 0].astype(np.float32) / 255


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
        self.mistakes = 0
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
            for name in ("ambient.wav", "scream.mp3", "am_i_dreaming.wav", "im_dreaming.wav"):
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
                self.patches[key] = p
        nb = self.asset("room/notebook_patch.png")
        if nb:
            s = pygame.image.load(nb).convert_alpha()
            s = pygame.transform.smoothscale(s, (round(s.get_width() * SX), round(s.get_height() * SY)))
            rgb = pygame.surfarray.array3d(s).astype(np.float32)
            alpha = pygame.surfarray.array_alpha(s).astype(np.float32) / 255
            self.patches["notebook"] = self.patch_pair(rgb, alpha, NOTEBOOK_AT)
        self.close = {k: self.img(f"checks/{k}.jpg") for k in ("hand5", "hand6")}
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
        self.mistakes = 0
        self.play("ambient", 0.5, -1)
        self.start_night()

    def start_night(self):
        self.night_mistakes = self.mistakes
        if self.night == 1:
            self.wakes = ["dream", "real", "dream"]
        else:
            self.wakes = []
            while "dream" not in self.wakes or "real" not in self.wakes:
                self.wakes = ["dream" if random.random() < 0.55 else "real" for _ in range(WAKES)]
        self.wake_i = 0
        self.last_dream = max(i for i, k in enumerate(self.wakes) if k == "dream")
        self.real_minutes = 120 + random.randint(0, 50)
        self.fade(f"NIGHT {self.night}", "You fall asleep... and open your eyes in your room.", self.enter_wake)

    def fade(self, title, text, nxt, color=PHOSPHOR):
        self.state = "fade"
        self.fade_title = title
        self.fade_text = text
        self.fade_next = nxt
        self.fade_color = color
        self.fade_t = 0.0

    def tutorial(self):
        return self.night == 1 and self.wake_i == 0

    def enter_wake(self):
        n = self.night
        self.is_dream = self.wakes[self.wake_i] == "dream"
        self.anom = set()
        tells = set()
        if self.is_dream:
            if n == 1:
                count = 3
            elif n == 2:
                count = 2
            elif n == 3:
                count = random.choice([1, 2])
            else:
                count = 1
            kinds = ["clock", "hand", "switch"] + (["object"] if self.dream_imgs else [])
            if n == 1:
                count = len(kinds)
            tells = set(random.sample(kinds, min(count, len(kinds))))
            if "object" in tells:
                self.anom.add(random.choice(self.dream_imgs))
            if n >= 2 and self.cosmetic and random.random() < 0.3:
                c = random.choice(self.cosmetic)
                if not self.conflicts(c):
                    self.anom.add(c)
        elif n >= 2 and self.cosmetic and random.random() < 0.4:
            self.anom.add(random.choice(self.cosmetic))
        self.six = "hand" in tells
        self.switch_broken = "switch" in tells
        self.clock_jumps = "clock" in tells
        self.light_on = False
        self.closet_open = False
        self.lucid = False
        self.flying = False
        self.altitude = 0.0
        self.clown_on = False
        self.clown_spot = "closet"
        self.clown_stage = 1
        self.clown_t = 0.0
        self.clown_lead = False
        self.clown_arrived = False
        self.lead_t = 0.0
        if self.tutorial() or not self.is_dream:
            self.clown_timer = float("inf")
        elif n == 1:
            self.clown_timer = 20.0
        else:
            self.clown_timer = max(8.0, 17 - 2 * n) + random.uniform(-2, 2)
        self.dream_minutes = random.randint(60, 299)
        self.calm_t = 40.0 if n == 1 else 25.0
        self.check = None
        self.looks = {"clock": 0, "hand": 0, "switch": 0}
        self.msgs = []
        self.msg_t = 0.0
        self.check = None
        self.state = "play"

    def conflicts(self, a):
        for b in self.anom:
            if a in BIG_ANOM or b in BIG_ANOM:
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

    def spot_rect(self, name):
        for nm, r in self.hotspots():
            if nm == name:
                return r
        return None

    def minutes_now(self):
        return self.dream_minutes if self.is_dream else int(self.real_minutes)

    def clock_now(self):
        m = self.minutes_now()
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
        if nm is not None:
            getattr(self, "use_" + nm)()

    def use_clown(self):
        if self.clown_lead:
            self.msg("He isn't chasing you. He wants you to follow him into the mirror.")
        else:
            self.msg("You can't look away from the painted smile.")

    def use_clock(self):
        self.start_check("clock")

    def use_desk(self):
        self.msg("Your notebook. Homework for tomorrow.")

    def use_switch(self):
        self.start_check("switch")

    def use_clock2(self):
        self.msg("A second clock? You only own one.")

    def use_door2(self):
        self.msg("A second door. Your room has only one door.")

    def use_lamp(self):
        if "D06_upside_lamp" in self.anom:
            self.msg("The lamp is standing on its head.")
        else:
            self.msg("The lamp's bulb burned out weeks ago.")

    def use_window(self):
        if self.lucid:
            if not self.flying:
                self.flying = True
                self.check = None
                self.msg("You push off the floor and float up, toward the light...")
            return
        if "D07_window_wall" in self.anom:
            self.msg("There is no window. There was always a window here.")
        elif "D02_moon" in self.anom:
            self.msg("The moon is enormous. It fills the whole window.")
        elif "C03_curtains" in self.anom:
            self.msg("The curtains are closed. Did you close them?")
        elif "D08_long_room" in self.anom:
            self.msg("The window is so far away. The room keeps going.")
        else:
            self.msg("Bare trees. A streetlight. A quiet street.")

    def use_mirror(self):
        if self.clown_lead:
            if self.clown_arrived:
                self.state = "end_secret"
                self.stop("ambient")
            else:
                self.msg("Not yet. He's still stepping into it.")
            return
        if "D05_mirror_wrong" in self.anom:
            self.msg("The mirror shows a bright corridor. Not your room. Not you.")
        else:
            self.msg("Your tired reflection stares back.")

    def use_shadow(self):
        self.msg("Just darkness under the desk.")

    def use_door(self):
        if "D03_door_no_handle" in self.anom:
            self.msg("The door has no handle. No keyhole. No way out.")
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
        if self.clown_on and self.clown_spot == "closet" and self.clown_stage == 1:
            self.msg("You don't want to go near it.")
            return
        self.closet_open = not self.closet_open
        if self.closet_open:
            self.msg("You open the wardrobe. Clothes. Darkness at the back.")
        else:
            self.msg("You close the wardrobe.")

    def start_check(self, kind):
        if self.lucid or self.flying:
            return
        self.play("am_i_dreaming", 1.0)
        self.check = {"kind": kind, "phase": "look", "t": 0.0, "value": None}
        self.looks[kind] = 0
        self.look()

    def look(self):
        c = self.check
        kind = c["kind"]
        i = self.looks[kind]
        self.looks[kind] += 1
        if kind == "clock":
            if i > 0 and self.clock_jumps:
                old = self.dream_minutes
                while abs(self.dream_minutes - old) < 90:
                    self.dream_minutes = random.randint(0, 719)
            c["value"] = self.minutes_now()
            self.msg("You look at the clock." if i == 0 else "You look at the clock again.")
        elif kind == "hand":
            c["value"] = 6 if (self.six and i % 2 == 1) else 5
            self.msg("You hold your hand up and count your fingers." if i == 0 else "You look at your hand again.")
        else:
            if i > 0 and self.switch_broken:
                self.msg("Click. Click-click. The light doesn't respond.")
            else:
                self.light_on = not self.light_on
                self.msg("Click. The light turns on." if self.light_on else "Click. The light turns off.")

    def look_away(self):
        if self.check and self.check["phase"] == "look":
            self.check["phase"] = "ceiling"
            self.check["t"] = 0.0
            self.msg("You look up at the ceiling... and back down.")

    def space(self):
        if self.lucid or self.flying:
            return
        if self.check is None:
            self.start_check("clock")
        else:
            self.look_away()

    def hands(self):
        self.start_check("hand")

    def declare_dream(self):
        if self.lucid or self.flying:
            return
        self.check = None
        self.play("im_dreaming", 1.0)
        if self.is_dream:
            self.lucid = True
            self.clown_on = False
            self.msg("This is a dream. The room snaps into focus.")
            if self.night == NIGHTS and self.wake_i == self.last_dream and self.mistakes == 0:
                self.spawn_clown(lead=True)
            else:
                self.msg("You are LUCID. Click the glowing window to fly out and wake up.")
        else:
            self.mistake("It was real. You tried to fly and fell flat on the floor.", scare=False)

    def mistake(self, text, scare=True):
        self.mistakes += 1
        self.pending = text
        self.check = None
        if scare:
            self.state = "scare"
            self.scare_t = 1.0
            self.play("scream", 0.8)
        else:
            self.after_mistake()

    def after_mistake(self):
        if self.mistakes >= MAX_MISTAKES:
            self.state = "over"
        else:
            self.resolve(self.pending, "MISTAKE", BLOOD)

    def resolve(self, text, title="", color=PHOSPHOR):
        self.check = None
        self.wake_i += 1
        nxt = self.enter_wake if self.wake_i < WAKES else self.finish_night
        self.fade(title, text, nxt, color)

    def finish_night(self):
        if self.night >= NIGHTS:
            self.state = "end_normal"
            self.stop("ambient")
        else:
            self.state = "nightdone"

    def spawn_clown(self, lead=False):
        self.clown_on = True
        self.clown_stage = 1
        self.clown_lead = lead
        self.clown_arrived = False
        if lead:
            self.lead_t = 3.5
            self.msg("The clown appears in the mirror. He doesn't chase you. He looks back at you.")
            return
        spots = [s for s in CLOWN_SPOTS if not (s == "door" and "D08_long_room" in self.anom)]
        self.clown_spot = random.choice(spots)
        if self.clown_spot == "closet":
            self.closet_open = False
        self.clown_t = max(4.0, 9.0 - self.night)
        self.msg(SPAWN_TEXT[self.clown_spot])

    def update_clown(self, dt):
        if self.clown_lead:
            if not self.clown_arrived:
                self.lead_t -= dt
                if self.lead_t <= 0:
                    self.clown_arrived = True
                    self.msg("The mirror ripples. Click it to follow him, or the window to wake up.")
            return
        self.clown_t -= dt
        if self.clown_t > 0:
            return
        if self.clown_stage == 1:
            self.clown_stage = 2
            self.clown_t = 3.0
            self.msg("It's right next to you. Decide. Now.")
        else:
            self.clown_on = False
            self.mistake("The clown got you. It was a dream, and you didn't notice in time.")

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
                self.after_mistake()
            return
        if self.state != "play":
            return
        self.real_minutes += dt / 12
        if self.check and self.check["phase"] == "ceiling":
            self.check["t"] += dt
            if self.check["t"] >= CEILING_TIME:
                self.check["phase"] = "look"
                self.look()
        if self.flying:
            self.altitude += 70 * dt
            if self.altitude >= 100:
                self.flying = False
                self.resolve("You rise through the ceiling into white light... and wake up in your bed.")
            return
        if not self.is_dream:
            if not (self.check and self.check["phase"] == "ceiling"):
                self.calm_t -= dt
                if self.calm_t <= 0:
                    self.resolve("Nothing changes. You really are awake. Your eyes grow heavy... and close again.")
            return
        if self.is_dream:
            if not self.lucid and not self.clown_on:
                self.clown_timer -= dt
                if self.clown_timer <= 0:
                    self.spawn_clown()
            if self.clown_on:
                self.update_clown(dt)

    def key(self, k):
        if k == pygame.K_F11:
            pygame.display.toggle_fullscreen()
            return
        enter = k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        if self.state == "play" and k == pygame.K_SPACE:
            enter = False
        if self.state == "title":
            if enter:
                self.new_game()
            elif k == pygame.K_ESCAPE:
                self.quit()
        elif self.state == "fade":
            if enter and self.fade_t > 0.5:
                self.fade_next()
        elif self.state == "play":
            if self.flying:
                return
            if k == pygame.K_SPACE:
                self.space()
            elif k == pygame.K_h:
                self.hands()
            elif k in (pygame.K_LALT, pygame.K_RALT):
                self.declare_dream()
            elif k == pygame.K_ESCAPE:
                self.state = "title"
                self.stop("ambient")
        elif self.state == "nightdone":
            if enter:
                self.night += 1
                self.start_night()
        elif self.state == "over":
            if enter:
                self.mistakes = self.night_mistakes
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
            out.append((bid, label, pygame.Rect(x, H - 50, 230, 34)))
            x += 242
        return out

    def mouse_down(self, pos, button):
        if self.state != "play":
            if button == 1:
                self.key(pygame.K_RETURN)
            return
        if button != 1 or self.flying:
            return
        for bid, _, r in self.button_rects():
            if r.collidepoint(pos):
                if bid == "check":
                    self.space()
                elif bid == "hands":
                    self.hands()
                elif bid == "dream":
                    self.declare_dream()
                return
        if self.check and self.check["phase"] == "ceiling":
            return
        if self.check and self.check["kind"] != "switch":
            self.check = None
            return
        self.check = None
        self.interact(pos)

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

    def static_layers(self):
        names = sorted((a for a in self.anom if a in self.patches), key=lambda a: (a not in BIG_ANOM, a))
        if "notebook" in self.patches:
            names.append("notebook")
        clown_closet = self.clown_on and self.clown_spot == "closet" and self.clown_stage == 1 and not self.clown_lead
        if self.closet_open and not clown_closet and "03_closet_open" in self.patches:
            names.append("03_closet_open")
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
        digits = self.f_tiny.render(self.clock_now(), True, BLOOD)
        k = min((CLOCK_DISPLAY.w - 2) / digits.get_width(), (CLOCK_DISPLAY.h - 1) / digits.get_height())
        digits = pygame.transform.smoothscale(digits, (max(1, round(digits.get_width() * k)), max(1, round(digits.get_height() * k))))
        frame.blit(digits, digits.get_rect(center=CLOCK_DISPLAY.center))

        if self.lucid:
            r = self.spot_rect("window").inflate(-10, -10)
            v = int(70 + 70 * abs(math.sin(self.t * 2.5)))
            g = pygame.Surface(r.size, pygame.SRCALPHA)
            g.fill((255, 255, 245, v))
            frame.blit(g, r.topleft)

        if self.clown_on:
            if self.clown_lead:
                if "K03_clown_mirror" in self.patches:
                    a = 230 if self.clown_arrived else int(230 * max(0.0, 1 - self.lead_t / 3.5))
                    self.blit_patch(frame, "K03_clown_mirror", a)
                else:
                    self.blit_clown(frame, LEAD_POS, 0.9, 210)
                if self.clown_arrived:
                    v = int(15 + 30 * abs(math.sin(self.t * 3)))
                    g = pygame.Surface(MIRROR_GLASS.size, pygame.SRCALPHA)
                    g.fill((255, 255, 255, v))
                    frame.blit(g, MIRROR_GLASS.topleft)
            elif self.clown_stage == 2:
                if "K06_clown_close" in self.full:
                    frame.blit(self.full["K06_clown_close"], (0, 0))
                else:
                    frame.blit(self.big_face(520), (W - 470, 90))
            else:
                pos, sc, img, _ = CLOWN_SPOTS[self.clown_spot]
                if img in self.patches:
                    self.blit_patch(frame, img)
                elif self.clown_spot == "closet" and "04_closet_open_eyes" in self.patches:
                    self.blit_patch(frame, "04_closet_open_eyes")
                else:
                    self.blit_clown(frame, pos, sc, 255, self.clown_spot == "bed")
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
            z = 1 + min(100, self.altitude) / 100 * 0.8
            cw, ch = int(W / z), int(H / z)
            cy = int(H / 2 - (min(100, self.altitude) / 100) * (H / 2 - ch / 2))
            crop = pygame.Rect(W // 2 - cw // 2, max(0, cy - ch // 2), cw, ch)
            frame = pygame.transform.scale(frame.subsurface(crop), (W, H))
            if self.altitude > 40:
                white = pygame.Surface((W, H))
                white.fill((255, 255, 255))
                white.set_alpha(min(255, int((self.altitude - 40) * 4.5)))
                frame.blit(white, (0, 0))
        if self.lucid:
            src = frame.copy()
            for y in range(0, H, 4):
                frame.blit(src, (int(math.sin(self.t * 2 + y * 0.03) * 1.2), y), pygame.Rect(0, y, W, 4))
        self.vignette.set_alpha(int(min(255, 120 + self.mistakes * 45)))
        frame.blit(self.vignette, (0, 0))
        if self.clown_on and not self.clown_lead and self.clown_stage == 2:
            red = pygame.Surface((W, H))
            red.fill(BLOOD)
            red.set_alpha(int(30 + 25 * abs(math.sin(self.t * 6))))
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

    def hint(self):
        if self.night != 1:
            return None
        c = self.check
        if self.wake_i == 0:
            if self.lucid:
                return "You're lucid - the clown can't hurt you now. Click the glowing WINDOW to fly out."
            if c is None:
                return "Something feels off. Press SPACE: \"Am I dreaming?\" - and look at the clock."
            if c["phase"] == "ceiling":
                return None
            if self.looks[c["kind"]] == 1:
                return "Remember what you see. Press SPACE to look away at the ceiling, then look again."
            return "Did it change? Press ALT: \"I'm dreaming!\"  Not sure? SPACE to look again, or H for your hand."
        if self.wake_i == 1:
            return "Check again. If nothing changes, you're awake - just wait and you'll fall asleep again."
        if self.lucid:
            return "Click the glowing WINDOW to fly out."
        return "Now you're on your own. Decide before the clown reaches you."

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
        self.shadow_text(f"WAKE-UP {self.wake_i + 1}/{WAKES}", self.f_med, PHOSPHOR, (200, 12))
        self.shadow_text("MISTAKES", self.f_small, DIM, (400, 20))
        for i in range(MAX_MISTAKES):
            c = (490 + i * 24, 30)
            if i < self.mistakes:
                pygame.draw.circle(sc, BLOOD, c, 8)
            else:
                pygame.draw.circle(sc, DIM, c, 8, 1)
        if self.lucid:
            self.shadow_text("LUCID", self.f_med, OKC, (580, 12))
        rows = []
        for k, label in (("clock", "Clock"), ("hand", "Hand"), ("switch", "Light")):
            n = self.looks[k]
            rows.append((label, "-" if n == 0 else f"{n} look" + ("s" if n > 1 else "")))
        for i, (k, v) in enumerate(rows):
            self.shadow_text(f"{k}: {v}", self.f_small, DIM if v == "-" else PHOSPHOR, (W - 220, 8 + i * 17))

        h = self.hint()
        if h:
            img = self.f_ui.render(h, True, OKC)
            r = img.get_rect(center=(W // 2, 82))
            box = pygame.Surface(r.inflate(28, 14).size, pygame.SRCALPHA)
            box.fill((0, 0, 0, 200))
            sc.blit(box, r.inflate(28, 14).topleft)
            pygame.draw.rect(sc, OKC, r.inflate(28, 14), 1)
            sc.blit(img, r.topleft)

        if self.msgs:
            last = self.msgs[-1]
            shown = last[:int(self.msg_t * 60)]
            self.shadow_text(shown, self.f_ui, PHOSPHOR, (24, H - 112))
            if len(self.msgs) > 1:
                self.shadow_text(self.msgs[-2], self.f_small, DIM, (24, H - 84))

        mpos = pygame.mouse.get_pos()
        for bid, label, r in self.button_rects():
            off = self.lucid
            hot = r.collidepoint(mpos) and not off
            box = pygame.Surface(r.size, pygame.SRCALPHA)
            box.fill((*PHOSPHOR, 230) if hot else (*BEZEL, 200))
            sc.blit(box, r.topleft)
            pygame.draw.rect(sc, DIM if off else PHOSPHOR, r, 1)
            img = self.f_small.render(label, True, VOID if hot else (DIM if off else PHOSPHOR))
            sc.blit(img, img.get_rect(center=r.center))

        if not self.closeup() and not self.flying and mpos[1] < H - 60:
            hover = self.object_at(mpos)
            if hover:
                label = NAMES[hover]
                if hover == "window" and self.lucid:
                    label += "   [click: fly out]"
                if hover == "mirror" and self.clown_lead and self.clown_arrived:
                    label += "   [click: follow him]"
                img = self.f_small.render(label, True, PHOSPHOR)
                bx = min(mpos[0] + 18, W - img.get_width() - 12)
                box = pygame.Surface((img.get_width() + 14, 24), pygame.SRCALPHA)
                box.fill((0, 0, 0, 190))
                sc.blit(box, (bx - 7, mpos[1] + 16))
                sc.blit(img, (bx, mpos[1] + 19))

    def closeup(self):
        c = self.check
        return c is not None and c["phase"] == "look" and c["kind"] in ("clock", "hand")

    def draw_clock_face(self, minutes):
        sc = self.screen
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 215))
        sc.blit(dim, (0, 0))
        cx, cy, rad = W // 2, H // 2, 195
        pygame.draw.circle(sc, (40, 40, 38), (cx, cy), rad + 22)
        pygame.draw.circle(sc, (190, 190, 180), (cx, cy), rad)
        pygame.draw.circle(sc, (20, 20, 20), (cx, cy), rad, 3)
        for i in range(60):
            a = math.radians(i * 6)
            r0 = rad - (26 if i % 5 == 0 else 12)
            p0 = (cx + math.sin(a) * r0, cy - math.cos(a) * r0)
            p1 = (cx + math.sin(a) * (rad - 4), cy - math.cos(a) * (rad - 4))
            pygame.draw.line(sc, (20, 20, 20), p0, p1, 5 if i % 5 == 0 else 2)
        for h in range(1, 13):
            a = math.radians(h * 30)
            img = self.f_big.render(str(h), True, (20, 20, 20))
            sc.blit(img, img.get_rect(center=(cx + math.sin(a) * (rad - 52), cy - math.cos(a) * (rad - 52))))
        m = minutes % 720
        for ang, length, width in ((m / 720 * 360, rad * 0.5, 12), ((m % 60) / 60 * 360, rad * 0.78, 7)):
            a = math.radians(ang)
            pygame.draw.line(sc, (10, 10, 10), (cx, cy), (cx + math.sin(a) * length, cy - math.cos(a) * length), width)
        pygame.draw.circle(sc, (10, 10, 10), (cx, cy), 12)

    def draw_view(self):
        sc = self.screen
        c = self.check
        if c["kind"] == "clock":
            self.draw_clock_face(c["value"])
            self.center_text("SPACE: look away    ALT: I'm dreaming    click: close", self.f_small, DIM, H - 132)
            return
        n = c["value"]
        img = self.close["hand6" if n == 6 else "hand5"]
        if img:
            sc.blit(img, (0, 0))
        else:
            dim = pygame.Surface((W, H), pygame.SRCALPHA)
            dim.fill((0, 0, 0, 215))
            sc.blit(dim, (0, 0))
            cx, cy = W // 2, H // 2 + 70
            pygame.draw.ellipse(sc, (175, 175, 168), (cx - 110, cy - 90, 220, 230))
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
        self.center_text("SPACE: look away    ALT: I'm dreaming    click: close", self.f_small, DIM, H - 132)

    def draw_play(self):
        frame = self.post(self.draw_room())
        ox = oy = 0
        if self.shake_t > 0 or (self.clown_on and not self.clown_lead and self.clown_stage == 2):
            ox, oy = random.randint(-3, 3), random.randint(-3, 3)
        self.screen.fill(VOID)
        if self.check and self.check["phase"] == "ceiling":
            p = math.sin(math.pi * min(1.0, self.check["t"] / CEILING_TIME))
            oy += int(p * H * 0.85)
            self.screen.fill((24, 24, 22))
            for y in range(0, oy, 6):
                v = int(24 + 14 * y / max(1, oy))
                pygame.draw.rect(self.screen, (v, v, v - 2), (0, y, W, 6))
        self.screen.blit(frame, (ox, oy))
        if self.check and self.check["phase"] == "ceiling":
            self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))
        if self.closeup():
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
            "SPACE: \"Am I dreaming?\" Look at the clock, look away, look at it again.",
            "H: your hand. Click: the light switch. Same trick - look, look away, look again.",
            "Something changed? ALT: \"I'm dreaming!\"   Nothing changed? Wait, and sleep comes.",
            "Three mistakes and the clown wins.",
        ]
        for i, t in enumerate(lines):
            self.center_text(t, self.f_ui, PHOSPHOR if i == 0 else DIM, 330 + i * 30)
        if int(self.t * 2) % 2 == 0:
            self.center_text("CLICK TO BEGIN", self.f_med, PHOSPHOR, 500)
        self.center_text("F11 fullscreen    Esc quit", self.f_small, DIM, 580)

    def draw_fade(self):
        self.screen.fill((0, 0, 0))
        a = min(1.0, self.fade_t / 1.0, max(0.0, (3.6 - self.fade_t) / 0.8))
        if self.fade_title:
            col = tuple(int(v * a) for v in self.fade_color)
            self.center_text(self.fade_title, self.f_big, col, 260)
        col = tuple(int(v * a) for v in PHOSPHOR)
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
                ("Grey light through the window. Five fingers. The light obeys.", DIM),
                ("But tonight you'll have to sleep again.", DIM),
            ], "Click for the next night")
        elif self.state == "over":
            self.draw_screen(self.base_dark, "NIGHTMARE", BLOOD, [
                ("Three mistakes. The clown has you.", PHOSPHOR),
                ("You never found out what was real.", DIM),
            ], "Click: retry this night    Esc: menu")
        elif self.state == "end_normal":
            self.draw_screen(self.base_light, "YOU WOKE UP", PHOSPHOR, [
                ("Sunlight. Real sunlight.", PHOSPHOR),
                ("Five fingers. The switch clicks, and the light obeys.", DIM),
                ("You are awake. Really.", PHOSPHOR),
                ("...finish every night without a mistake to see what the clown wants.", DIM),
            ], "Ending 1 of 2")
        elif self.state == "end_secret":
            if self.end_secret:
                self.backdrop(self.end_secret, 60)
            else:
                self.backdrop(self.base_dark, 200)
                self.blit_clown(self.screen, (W // 2, 150), 0.7)
            lines = [
                ("You follow the clown through the mirror.", PHOSPHOR),
                ("His room is just like yours. Same bed. Same switch that won't work.", DIM),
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
            self.update(dt)
            self.draw()
            pygame.display.flip()


if __name__ == "__main__":
    Game().run()
