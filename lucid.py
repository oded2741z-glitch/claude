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
FPS = 60
CEILING_TIME = 1.4
VOICE_LOOK_TIME = 2.0
VOICE_AWAY_TIME = 2.0
VOICE_NEXT_TIME = 5.0
MIC_THRESHOLD = 0.06
VOICE_HOLD = 0.3
MUSIC_VOLUME = 0.35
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
    ("notebook", S(1595, 695, 390, 165)),
]
NAMES = {"clock": "Alarm clock", "switch": "Light switch", "notebook": "Notebook"}
CLOCK_DISPLAY = S(952, 589, 50, 19)
NOTEBOOK_AT = P(1600, 680)

NOTEBOOK_TEXT = [
    "Monday",
    "Math homework: page 42",
    "Return the library book",
    "Call grandma on Sunday",
]

ROOM_CHANGES = {
    "D02_moon": "The moon fills the whole window.",
    "D03_door_no_handle": "The door has no handle.",
    "D04_extra_door": "There is a second door.",
    "D05_mirror_wrong": "The mirror shows another room.",
    "D06_upside_lamp": "The lamp is upside down.",
    "D07_window_wall": "The window is gone.",
    "D08_long_room": "The far wall moved away.",
    "D09_floating_bed": "The bed is floating.",
    "D10_wallpaper_eyes": "There are eyes in the wallpaper.",
}
NO_CLOCK = {"D08_long_room"}
CLOWN_SPOTS = {
    "closet": "K01_clown_closet",
    "bed": "K02_clown_under_bed",
    "mirror": "K03_clown_mirror",
    "desk": "K04_clown_corner",
    "door": "K05_clown_door",
}
CLOWN_TEXT = {
    "closet": "The wardrobe door creaks open by itself.",
    "bed": "Something slides out from under the bed.",
    "mirror": "Your reflection is smiling. You are not.",
    "desk": "Something is crouching in the dark under the desk.",
    "door": "The door opens slowly. Someone leans in from the hallway.",
}
CLOWN_DELAY = 6.0
CLOWN_ATTACK = 3.0
CLOSE_FACE = P(1520, 250)
REVEAL_TIME = 1.5

ICONS = [("ask", "SPACE"), ("hands", "H")]
PROFILE_TIME = 2.0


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
            if random.random() < 0.35:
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
        self.f_note = self.font("VT323-Regular.ttf", 44)
        self.f_digits = self.font("VT323-Regular.ttf", 210)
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
        self.t = 0.0
        self.state = "title"
        self.mode = "keys"
        self.mic = None
        self.mic_level = 0.0
        self.voice_t = 0.0
        self.profile_t = 0.0
        self.mic_error = ""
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
            for name in ("am_i_dreaming.wav", "im_dreaming.wav", "scream.mp3"):
                path = self.asset(os.path.join("audio", name))
                if path:
                    self.snd[name.split(".")[0]] = pygame.mixer.Sound(path)
            music = self.asset(os.path.join("audio", "where_sleep_begins.mp3"))
            if music:
                pygame.mixer.music.load(music)
                pygame.mixer.music.set_volume(MUSIC_VOLUME)
                pygame.mixer.music.play(-1)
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
        for f in sorted(glob.glob(os.path.join(ASSETS, "changes", "D*.jpg"))):
            key = os.path.splitext(os.path.basename(f))[0]
            if key not in ROOM_CHANGES:
                continue
            p = self.make_patch(pygame.transform.smoothscale(pygame.image.load(f).convert(), (W, H)))
            if p:
                self.patches[key] = p
        for key in CLOWN_SPOTS.values():
            path = self.asset(f"changes/{key}.jpg")
            if path:
                p = self.make_patch(pygame.transform.smoothscale(pygame.image.load(path).convert(), (W, H)))
                if p:
                    self.patches[key] = p
        self.clown_close = self.img("changes/K06_clown_close.jpg")
        nb = self.asset("room/notebook_patch.png")
        if nb:
            s = pygame.image.load(nb).convert_alpha()
            s = pygame.transform.smoothscale(s, (round(s.get_width() * SX), round(s.get_height() * SY)))
            rgb = pygame.surfarray.array3d(s).astype(np.float32)
            alpha = pygame.surfarray.array_alpha(s).astype(np.float32) / 255
            self.patches["notebook"] = self.patch_pair(rgb, alpha, NOTEBOOK_AT)
        self.cache_key = None
        self.cache = None
        self.hand = {5: self.img("checks/hand5.jpg"), 6: self.img("checks/hand6.jpg")}
        self.cover = self.img("cover.jpg")
        self.icon_src = {}
        for name in ("face_front", "face_profile", "hand"):
            path = self.asset(f"icons/{name}.png")
            if path:
                img = pygame.transform.smoothscale(pygame.image.load(path).convert(), (56, 56))
                arr = pygame.surfarray.array3d(img).astype(np.float32).mean(axis=2)
                self.icon_src[name] = np.clip((arr - 15) * 3.0, 0, 255).astype(np.uint8)
        self.icon_cache = {}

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
        s.set_alpha(150)
        return s

    def open_mic(self):
        if self.mic:
            return True
        try:
            from pygame._sdl2 import audio as sdl_audio
            names = sdl_audio.get_audio_device_names(True)
            if not names:
                return False

            def callback(device, data):
                a = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768
                if a.size:
                    self.mic_level = float(np.sqrt(np.mean(a * a)))

            self.mic = sdl_audio.AudioDevice(devicename=names[0], iscapture=True, frequency=16000,
                                             audioformat=sdl_audio.AUDIO_S16, numchannels=1, chunksize=512,
                                             allowed_changes=0, callback=callback)
            self.mic.pause(0)
            return True
        except Exception:
            self.mic = None
            return False

    def choose_mode(self, mode):
        self.mic_error = ""
        if mode == "voice" and not self.open_mic():
            self.mic_error = "No microphone found - using the keyboard."
            mode = "keys"
        self.mode = mode
        self.start()

    def start(self):
        self.new_round()
        if self.mic_error:
            self.msg(self.mic_error)

    def new_round(self):
        self.is_dream = random.random() < 0.5
        self.asked = False
        self.check = None
        self.result = None
        self.result2 = ""
        self.result_t = 0.0
        self.wake_t = 0.0
        self.clown_spot = None
        self.clown_t = 0.0
        self.light_on = False
        self.change = None
        self.minutes = random.randint(60, 299)
        self.notebook = list(NOTEBOOK_TEXT)
        self.msgs = []
        self.msg_t = 0.0
        self.voice_t = 0.0
        self.state = "fade"
        self.fade_t = 0.0

    def time_text(self):
        m = self.minutes
        return f"{(m // 60) % 12 or 12:02d}:{m % 60:02d}"

    def msg(self, text):
        self.msgs.append(text)
        self.msgs = self.msgs[-2:]
        self.msg_t = 0.0

    def object_at(self, pos):
        for nm, r in HOTSPOTS:
            if r.collidepoint(pos):
                return nm
        return None

    def ask(self):
        if self.asked:
            return
        self.asked = True
        self.profile_t = PROFILE_TIME
        if self.mode == "keys":
            self.play("am_i_dreaming", 1.0)
        self.msg("\"Am I dreaming?\"")

    def start_check(self, kind):
        if self.check:
            return
        if not self.asked:
            self.msg("First ask yourself: \"Am I dreaming?\"" + (" (SPACE)" if self.mode == "keys" else " - out loud."))
            return
        self.check = {"kind": kind, "phase": "look", "look": 1, "t": 0.0, "look_t": 0.0}
        if kind == "clock":
            self.check["first"] = self.time_text()
            self.msg("You look at the clock.")
        elif kind == "hand":
            self.check["fingers"] = 5
            self.msg("You hold up your hand and count your fingers.")
        elif kind == "notebook":
            self.msg("You read the notebook.")
        else:
            self.light_on = True
            self.msg("Click. The light turns on.")

    def look_away(self):
        c = self.check
        if c and c["phase"] == "look" and c["look"] == 1:
            c["phase"] = "ceiling"
            c["t"] = 0.0
            if self.mode == "voice":
                self.msg("Look to the right, away from the screen... and back.")
            else:
                self.msg("You look to the right... and back.")

    def second_look(self):
        self.clown_spot = None
        c = self.check
        c["phase"] = "look"
        c["look"] = 2
        self.result_t = 0.0
        kind = c["kind"]
        if self.is_dream:
            options = [k for k in ROOM_CHANGES if k in self.patches]
            if options:
                self.change = random.choice(options)
        if kind == "clock":
            if self.is_dream:
                old = self.minutes
                while abs(self.minutes - old) < 90:
                    self.minutes = random.randint(0, 719)
                c["second"] = self.time_text()
                if random.random() < 0.35:
                    c["second"] = f"{random.randint(13, 39)}:{random.randint(60, 99)}"
            else:
                self.minutes += random.choice([0, 0, 1])
                c["second"] = self.time_text()
            self.msg("You look at the clock again.")
            detail = f"{c['first']}  ->  {c['second']}"
        elif kind == "hand":
            c["fingers"] = 6 if self.is_dream else 5
            self.msg("You look at your hand again.")
            detail = "5 fingers  ->  6 fingers" if self.is_dream else "5 fingers  ->  5 fingers"
        elif kind == "notebook":
            if self.is_dream:
                self.notebook = [garble(t) for t in NOTEBOOK_TEXT]
            self.msg("You read the notebook again.")
            detail = "The words changed." if self.is_dream else "The same words."
        else:
            if self.is_dream:
                self.msg("Click. Click-click. The light doesn't respond.")
                detail = "The switch stopped working."
            else:
                self.light_on = False
                self.msg("Click. The light turns off.")
                detail = "The switch works."
        self.result = detail
        self.result2 = ROOM_CHANGES[self.change] if self.change else ("The room is exactly the same." if not self.is_dream else "")
        if self.is_dream:
            self.play("im_dreaming", 1.0)

    def update(self, dt):
        self.t += dt
        self.msg_t += dt
        self.profile_t = max(0.0, self.profile_t - dt)
        if self.state == "fade":
            self.fade_t += dt
            if self.fade_t >= 1.6:
                self.state = "play"
            return
        if self.state == "scare":
            self.scare_t -= dt
            if self.scare_t <= 0:
                self.state = "play"
            return
        if self.state != "play":
            return
        c = self.check
        voice = self.mode == "voice"
        if self.result:
            self.result_t += dt
            if voice and self.result_t >= VOICE_NEXT_TIME:
                self.new_round()
            return
        if self.is_dream and not self.asked:
            self.wake_t += dt
            if self.clown_spot is None and self.wake_t >= CLOWN_DELAY:
                spots = [k for k, v in CLOWN_SPOTS.items() if v in self.patches]
                if spots:
                    self.clown_spot = random.choice(spots)
                    self.clown_t = 0.0
                    self.msg(CLOWN_TEXT[self.clown_spot])
            elif self.clown_spot is not None:
                self.clown_t += dt
                if self.clown_t >= CLOWN_ATTACK:
                    self.clown_attack()
                    return
        if voice and not self.asked:
            if self.mic_level > MIC_THRESHOLD:
                self.voice_t += dt
                if self.voice_t >= VOICE_HOLD:
                    self.ask()
            else:
                self.voice_t = max(0.0, self.voice_t - dt)
        if c and c["phase"] == "look" and c["look"] == 1:
            c["look_t"] += dt
            if voice and c["look_t"] >= VOICE_LOOK_TIME:
                self.look_away()
        if c and c["phase"] == "ceiling":
            c["t"] += dt
            if c["t"] >= self.away_time():
                self.second_look()

    def clown_attack(self):
        self.clown_spot = None
        self.check = None
        self.state = "scare"
        self.scare_t = 1.0
        self.play("scream", 0.8)
        self.result = "The clown got you."
        self.result2 = "Next time, ask \"Am I dreaming?\" right away."
        self.result_t = 0.0

    def away_time(self):
        return VOICE_AWAY_TIME if self.mode == "voice" else CEILING_TIME

    def space(self):
        if self.result:
            self.new_round()
        elif not self.asked:
            self.ask()
        elif self.check:
            self.look_away()
        else:
            self.msg("Now choose a reality check.")

    def key(self, k):
        if k == pygame.K_F11:
            pygame.display.toggle_fullscreen()
            return
        enter = k in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE)
        if self.state == "title":
            if enter:
                self.state = "mode"
            elif k == pygame.K_ESCAPE:
                self.quit()
        elif self.state == "mode":
            if k in (pygame.K_1, pygame.K_KP1):
                self.choose_mode("keys")
            elif k in (pygame.K_2, pygame.K_KP2):
                self.choose_mode("voice")
            elif k == pygame.K_ESCAPE:
                self.state = "title"
        elif self.state == "play":
            if k == pygame.K_SPACE:
                self.space()
            elif k == pygame.K_h:
                self.start_check("hand")
            elif k == pygame.K_ESCAPE:
                self.state = "title"

    def button_rects(self):
        out = []
        x = 24
        for bid, label in ICONS:
            out.append((bid, label, pygame.Rect(x, H - 96, 72, 72)))
            x += 84
        return out

    def mouse_down(self, pos, button):
        if button != 1:
            return
        if self.state == "title":
            self.state = "mode"
            return
        if self.state == "mode":
            for mode, r in self.mode_rects():
                if r.collidepoint(pos):
                    self.choose_mode(mode)
            return
        if self.state != "play":
            return
        if self.result:
            self.new_round()
            return
        for bid, _, r in self.button_rects():
            if r.collidepoint(pos):
                if bid == "ask":
                    self.space()
                else:
                    self.start_check("hand")
                return
        if self.check:
            return
        nm = self.object_at(pos)
        if nm:
            self.start_check(nm)

    def mode_rects(self):
        a = pygame.Rect(0, 0, 440, 220)
        b = a.copy()
        a.center = (W // 2 - 240, H // 2 + 20)
        b.center = (W // 2 + 240, H // 2 + 20)
        return [("keys", a), ("voice", b)]

    def quit(self):
        if self.mic:
            try:
                self.mic.pause(1)
            except Exception:
                pass
        pygame.quit()
        sys.exit()

    def compose(self):
        names = ([self.change] if self.change else []) + (["notebook"] if "notebook" in self.patches else [])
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

    def draw_room(self):
        frame = self.compose()
        if self.clown_spot:
            rect, surfs = self.patches[CLOWN_SPOTS[self.clown_spot]]
            frame.blit(surfs["light" if self.light_on else "dark"], rect.topleft)
        if self.change in NO_CLOCK:
            frame.blit(self.vignette, (0, 0))
            frame.blit(self.grain[int(self.t * 30) % 4], (0, 0))
            return frame
        digits = self.f_tiny.render(self.time_text(), True, BLOOD)
        k = min((CLOCK_DISPLAY.w - 2) / digits.get_width(), (CLOCK_DISPLAY.h - 1) / digits.get_height())
        digits = pygame.transform.smoothscale(digits, (max(1, round(digits.get_width() * k)), max(1, round(digits.get_height() * k))))
        frame.blit(digits, digits.get_rect(center=CLOCK_DISPLAY.center))
        frame.blit(self.vignette, (0, 0))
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

    def boxed(self, text, font, color, y, border):
        img = font.render(text, True, color)
        r = img.get_rect(center=(W // 2, y))
        box = r.inflate(32, 16)
        s = pygame.Surface(box.size, pygame.SRCALPHA)
        s.fill((0, 0, 0, 210))
        self.screen.blit(s, box.topleft)
        pygame.draw.rect(self.screen, border, box, 1)
        self.screen.blit(img, r.topleft)

    def hint(self):
        if self.result:
            return None
        if self.clown_spot and not self.asked:
            return "Quick! Ask yourself: \"Am I dreaming?\""
        voice = self.mode == "voice"
        if not self.asked:
            if voice:
                return "Ask out loud: \"Am I dreaming?\""
            return "Press SPACE and ask yourself: \"Am I dreaming?\""
        c = self.check
        if c is None:
            return "Choose a reality check: click the CLOCK, the NOTEBOOK, the LIGHT SWITCH - or press H for your hand."
        if c["phase"] == "ceiling":
            return "Look to the right, away from the screen... and back." if voice else None
        if c["look"] == 2:
            return None
        if voice:
            return "Remember what you see. In 2 seconds, look to the right, away from the screen - then look back."
        return "Remember what you see. Press SPACE to look away to the right."

    def dim(self):
        d = pygame.Surface((W, H), pygame.SRCALPHA)
        d.fill((0, 0, 0, 215))
        self.screen.blit(d, (0, 0))

    def draw_clock(self, text):
        self.dim()
        body = pygame.Rect(0, 0, 680, 320)
        body.center = (W // 2, H // 2)
        pygame.draw.rect(self.screen, (44, 44, 42), body, border_radius=26)
        pygame.draw.rect(self.screen, (8, 8, 8), body.inflate(-60, -70), border_radius=12)
        txt = self.f_digits.render(text, True, BLOOD)
        src = self.f_digits.render(text, True, BLOOD, (0, 0, 0)).convert()
        glow = pygame.transform.smoothscale(pygame.transform.smoothscale(src, (src.get_width() // 8, src.get_height() // 8)), src.get_size())
        r = txt.get_rect(center=body.center)
        self.screen.blit(glow, r.topleft, special_flags=pygame.BLEND_RGB_ADD)
        self.screen.blit(txt, r.topleft)

    def draw_hand(self, n):
        img = self.hand.get(n)
        if img:
            self.screen.blit(img, (0, 0))
            return
        self.dim()
        cx, cy = W // 2, H // 2 + 70
        pygame.draw.ellipse(self.screen, (175, 175, 168), (cx - 110, cy - 90, 220, 230))
        for i in range(n):
            ang = math.radians(-48 + i * (96 / max(1, n - 1)))
            length = 150 if i not in (0, n - 1) else 120
            f = pygame.Surface((44, length), pygame.SRCALPHA)
            pygame.draw.rect(f, (175, 175, 168), f.get_rect(), border_radius=22)
            f = pygame.transform.rotate(f, -math.degrees(ang))
            d = 85 + length / 2
            self.screen.blit(f, f.get_rect(center=(cx + math.sin(ang) * d, cy + 25 - math.cos(ang) * d)))

    def draw_notebook(self):
        self.dim()
        page = pygame.Rect(0, 0, 660, 420)
        page.center = (W // 2, H // 2)
        pygame.draw.rect(self.screen, (200, 200, 190), page)
        for y in range(page.y + 70, page.bottom - 10, 60):
            pygame.draw.line(self.screen, (150, 155, 165), (page.x + 20, y), (page.right - 20, y), 1)
        pygame.draw.line(self.screen, (185, 120, 120), (page.x + 70, page.y), (page.x + 70, page.bottom), 1)
        for i, line in enumerate(self.notebook):
            img = self.f_note.render(line, True, (30, 30, 55))
            self.screen.blit(img, (page.x + 90, page.y + 32 + i * 60))

    def draw_hud(self):
        sc = self.screen
        grad = pygame.Surface((W, 150), pygame.SRCALPHA)
        for i in range(150):
            pygame.draw.line(grad, (0, 0, 0, int(220 * i / 150)), (0, i), (W, i))
        sc.blit(grad, (0, H - 150))

        h = self.hint()
        if h:
            self.boxed(h, self.f_ui, OKC, 40, OKC)

        if self.mode == "voice":
            x, y, w = W - 180, H - 42, 150
            self.shadow_text("MIC", self.f_small, DIM, (x - 40, y - 6))
            pygame.draw.rect(sc, BEZEL, (x, y, w, 8))
            lv = min(1.0, self.mic_level / (MIC_THRESHOLD * 3))
            pygame.draw.rect(sc, OKC if self.mic_level > MIC_THRESHOLD else DIM, (x, y, int(w * lv), 8))
            tx = x + w // 3
            pygame.draw.line(sc, PHOSPHOR, (tx, y - 3), (tx, y + 10), 1)

        if self.msgs:
            shown = self.msgs[-1][:int(self.msg_t * 60)]
            self.shadow_text(shown, self.f_ui, PHOSPHOR, (200, H - 80))
            if len(self.msgs) > 1:
                self.shadow_text(self.msgs[-2], self.f_small, DIM, (200, H - 52))

        mpos = pygame.mouse.get_pos()
        for bid, label, r in self.button_rects():
            off = self.result is not None or (bid == "ask" and self.asked) or (bid == "hands" and (not self.asked or self.check))
            hot = r.collidepoint(mpos) and not off
            box = pygame.Surface(r.size, pygame.SRCALPHA)
            box.fill((*PHOSPHOR, 60) if hot else (*BEZEL, 200))
            sc.blit(box, r.topleft)
            color = DIM if off else PHOSPHOR
            pygame.draw.rect(sc, color, r, 2 if hot else 1)
            inner = r.inflate(-14, -18).move(0, -5)
            if bid == "ask":
                name, col = ("face_profile", OKC) if self.profile_t > 0 else ("face_front", color)
            else:
                name, col = "hand", color
            icon = self.icon(name, col)
            if icon:
                sc.blit(icon, icon.get_rect(center=inner.center))
            elif name == "face_profile":
                self.draw_face_profile(inner, col)
            elif name == "face_front":
                self.draw_face_front(inner, col)
            else:
                self.draw_hand_icon(inner, col)
            img = self.f_tiny.render(label, True, color)
            sc.blit(img, img.get_rect(midbottom=(r.centerx, r.bottom - 2)))

        if not self.check and not self.result and mpos[1] < H - 60:
            hover = self.object_at(mpos)
            if hover:
                img = self.f_small.render(NAMES[hover], True, PHOSPHOR if self.asked else DIM)
                bx = min(mpos[0] + 18, W - img.get_width() - 12)
                box = pygame.Surface((img.get_width() + 14, 24), pygame.SRCALPHA)
                box.fill((0, 0, 0, 190))
                sc.blit(box, (bx - 7, mpos[1] + 16))
                sc.blit(img, (bx, mpos[1] + 19))

        if self.result:
            if self.is_dream:
                self.boxed("IT WAS A DREAM", self.f_big, BLOOD, 70, BLOOD)
            else:
                self.boxed("IT WAS REAL", self.f_big, OKC, 70, OKC)
            self.boxed(self.result, self.f_ui, PHOSPHOR, 135, DIM)
            if self.result2 and (self.check is None or self.result_t >= REVEAL_TIME):
                self.boxed(self.result2, self.f_ui, PHOSPHOR, 175, BLOOD if self.is_dream else OKC)
            if int(self.t * 2) % 2 == 0:
                if self.mode == "voice":
                    self.center_text("Next round in a moment...  (or click)", self.f_small, DIM, H - 132)
                else:
                    self.center_text("SPACE or click: next round", self.f_small, DIM, H - 132)

    def icon(self, name, color):
        if name not in self.icon_src:
            return None
        key = (name, color)
        if key not in self.icon_cache:
            a = self.icon_src[name]
            s = pygame.Surface(a.shape, pygame.SRCALPHA)
            s.fill((*color, 0))
            pygame.surfarray.pixels_alpha(s)[:] = a
            self.icon_cache[key] = s
        return self.icon_cache[key]

    def draw_face_front(self, r, color):
        sc = self.screen
        cx, cy = r.center
        rx, ry = r.w * 0.32, r.h * 0.44
        pygame.draw.ellipse(sc, color, (cx - rx, cy - ry, rx * 2, ry * 2), 2)
        pygame.draw.ellipse(sc, color, (cx - rx - 5, cy - 5, 6, 12), 2)
        pygame.draw.ellipse(sc, color, (cx + rx - 1, cy - 5, 6, 12), 2)
        pygame.draw.circle(sc, color, (int(cx - rx * 0.4), int(cy - ry * 0.15)), 2)
        pygame.draw.circle(sc, color, (int(cx + rx * 0.4), int(cy - ry * 0.15)), 2)
        pygame.draw.line(sc, color, (cx, cy - ry * 0.05), (cx - 2, cy + ry * 0.25), 2)
        pygame.draw.line(sc, color, (cx - rx * 0.35, cy + ry * 0.5), (cx + rx * 0.35, cy + ry * 0.5), 2)

    def draw_face_profile(self, r, color):
        sc = self.screen
        cx, cy = r.center
        rx, ry = r.w * 0.30, r.h * 0.44
        top = cy - ry
        pts = [
            (cx - rx * 0.2, top), (cx + rx * 0.6, top + ry * 0.2), (cx + rx * 0.9, top + ry * 0.7),
            (cx + rx * 1.35, top + ry * 1.05), (cx + rx * 0.95, top + ry * 1.2), (cx + rx * 1.0, top + ry * 1.45),
            (cx + rx * 0.85, top + ry * 1.6), (cx + rx * 0.7, top + ry * 1.95), (cx - rx * 0.3, top + ry * 2.0),
            (cx - rx * 0.9, top + ry * 1.5), (cx - rx * 1.05, top + ry * 0.8), (cx - rx * 0.8, top + ry * 0.25),
        ]
        pygame.draw.polygon(sc, color, pts, 2)
        pygame.draw.ellipse(sc, color, (cx - rx * 0.45, cy - 6, 8, 13), 2)
        pygame.draw.circle(sc, color, (int(cx + rx * 0.55), int(top + ry * 0.8)), 2)

    def draw_hand_icon(self, r, color):
        sc = self.screen
        cx, cy = r.center
        palm = pygame.Rect(0, 0, r.w * 0.5, r.h * 0.42)
        palm.midbottom = (cx, r.bottom)
        pygame.draw.rect(sc, color, palm, 2, border_radius=7)
        fw = palm.w // 4
        for i, length in enumerate((0.38, 0.48, 0.45, 0.34)):
            f = pygame.Rect(palm.x + i * fw + 1, 0, fw - 2, r.h * length)
            f.bottom = palm.y + 6
            pygame.draw.rect(sc, color, f, 2, border_radius=4)
        t = pygame.Surface((fw + 2, int(r.h * 0.3)), pygame.SRCALPHA)
        pygame.draw.rect(t, color, t.get_rect(), 2, border_radius=4)
        t = pygame.transform.rotate(t, 40)
        sc.blit(t, t.get_rect(center=(palm.x - 2, palm.y + palm.h * 0.45)))

    def draw_play(self):
        frame = self.draw_room()
        c = self.check
        self.screen.fill(VOID)
        ox = 0
        if c and c["phase"] == "ceiling":
            p = math.sin(math.pi * min(1.0, c["t"] / self.away_time()))
            ox = int(p * W * 0.85)
            for x in range(W - ox, W, 6):
                v = int(36 - 16 * (x - (W - ox)) / max(1, ox))
                pygame.draw.rect(self.screen, (v, v, max(0, v - 2)), (x, 0, 6, H))
        self.screen.blit(frame, (-ox, 0))
        if c and c["phase"] == "ceiling":
            self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))
        if c and c["phase"] == "look" and c["kind"] != "switch":
            after = self.result_t if self.result else 0.0
            if after < REVEAL_TIME + 0.4:
                room = self.screen.copy()
                if c["kind"] == "clock":
                    self.draw_clock(c["first"] if c["look"] == 1 else c["second"])
                elif c["kind"] == "hand":
                    self.draw_hand(c["fingers"])
                else:
                    self.draw_notebook()
                if after > REVEAL_TIME:
                    close = self.screen.copy()
                    close.set_alpha(int(255 * (1 - (after - REVEAL_TIME) / 0.4)))
                    self.screen.blit(room, (0, 0))
                    self.screen.blit(close, (0, 0))
        self.draw_hud()

    def draw_fade(self):
        self.draw_play()
        a = max(0, 255 - int(self.fade_t / 1.6 * 255))
        black = pygame.Surface((W, H))
        black.fill((0, 0, 0))
        black.set_alpha(a)
        self.screen.blit(black, (0, 0))
        if self.fade_t < 1.0:
            self.center_text("You open your eyes in your room...", self.f_med, PHOSPHOR, H // 2 - 20)

    def draw_title(self):
        bg = self.cover or self.base_dark
        self.screen.blit(bg, (0, 0))
        d = pygame.Surface((W, H))
        d.fill(VOID)
        d.set_alpha(40 if self.cover else 120)
        self.screen.blit(d, (0, 0))
        self.screen.blit(self.vignette, (0, 0))
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))
        if not self.cover:
            self.center_text("LUCID", self.f_title, PHOSPHOR, 90)
        lines = [
            "Reality check training.",
            "You wake up in your room. Are you dreaming? You can't tell by looking.",
            "Ask yourself \"Am I dreaming?\" - then do a reality check:",
            "look, look away, look again. In a dream, things never stay the same.",
            "Do it here. Then do it in real life, many times a day.",
        ]
        for i, t in enumerate(lines):
            self.center_text(t, self.f_ui, PHOSPHOR if i == 0 else DIM, 320 + i * 30)
        if int(self.t * 2) % 2 == 0:
            self.center_text("CLICK TO BEGIN", self.f_med, PHOSPHOR, 500)
        self.center_text("F11 fullscreen    Esc quit", self.f_small, DIM, 580)

    def draw_mode(self):
        self.screen.blit(self.base_dark, (0, 0))
        d = pygame.Surface((W, H))
        d.fill(VOID)
        d.set_alpha(170)
        self.screen.blit(d, (0, 0))
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))
        self.center_text("HOW DO YOU WANT TO PRACTICE?", self.f_big, PHOSPHOR, 120)
        info = {
            "keys": ("1   KEYBOARD", ["SPACE: ask \"Am I dreaming?\"", "SPACE again: look away", "to the right, and back."]),
            "voice": ("2   VOICE", ["Ask \"Am I dreaming?\" out loud.", "Then look to the right, away", "from the screen, and back."]),
        }
        mpos = pygame.mouse.get_pos()
        for mode, r in self.mode_rects():
            hot = r.collidepoint(mpos)
            box = pygame.Surface(r.size, pygame.SRCALPHA)
            box.fill((*BEZEL, 235))
            self.screen.blit(box, r.topleft)
            pygame.draw.rect(self.screen, PHOSPHOR if hot else DIM, r, 2 if hot else 1)
            title, lines = info[mode]
            img = self.f_med.render(title, True, PHOSPHOR)
            self.screen.blit(img, img.get_rect(center=(r.centerx, r.y + 45)))
            for i, t in enumerate(lines):
                img = self.f_ui.render(t, True, DIM)
                self.screen.blit(img, img.get_rect(center=(r.centerx, r.y + 105 + i * 28)))
        self.center_text("Press 1 or 2, or click.    Esc: back", self.f_small, DIM, H - 110)

    def draw_scare(self):
        self.screen.fill(VOID)
        k = min(1.0, (1 - self.scare_t) * 1.6)
        ox, oy = random.randint(-14, 14), random.randint(-14, 14)
        if self.clown_close:
            z = 1.0 + 0.9 * k
            fx, fy = CLOSE_FACE
            img = pygame.transform.scale(self.clown_close, (int(W * z), int(H * z)))
            x = W // 2 - fx * z + (fx - W // 2) * (1 - k)
            y = H // 2 - fy * z + (fy - H // 2) * (1 - k)
            x = max(W - img.get_width(), min(0, x))
            y = max(H - img.get_height(), min(0, y))
            self.screen.blit(img, (int(x) + ox, int(y) + oy))
        if int(self.t * 20) % 2 == 0:
            self.screen.fill((60, 0, 0), special_flags=pygame.BLEND_RGB_ADD)
        self.screen.blit(self.grain[int(self.t * 30) % 4], (0, 0))

    def draw(self):
        if self.state == "title":
            self.draw_title()
        elif self.state == "mode":
            self.draw_mode()
        elif self.state == "fade":
            self.draw_fade()
        elif self.state == "scare":
            self.draw_scare()
        else:
            self.draw_play()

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
