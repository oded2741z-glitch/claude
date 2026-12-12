import math
import random
import sys

import pygame

W, H = 1000, 700
HUD_Y = 570
ROOM = pygame.Rect(70, 50, 860, 500)
NIGHTS = 5
FPS = 60

BAR = (18, 18, 18)
PANEL = (30, 30, 30)
CTRL = (51, 51, 51)
TEXT = (255, 255, 255)
MUTED = (136, 136, 136)
ACCENT = (255, 102, 0)
DANGER = (255, 0, 0)
LUCID_C = (90, 200, 255)
DARK = (6, 6, 18)
VX, VY = ROOM.centerx, ROOM.bottom - 30

BUTTONS = [
    ("hands", "Look at hands", pygame.Rect(18, HUD_Y + 100, 150, 26)),
    ("dream", "I'm dreaming", pygame.Rect(178, HUD_Y + 100, 150, 26)),
    ("awake", "I'm awake", pygame.Rect(338, HUD_Y + 100, 150, 26)),
    ("fly", "Fly (hold)", pygame.Rect(498, HUD_Y + 100, 150, 26)),
]

NAMES = {
    "clown": "The clown", "clock": "Clock", "clock2": "Clock?", "switch": "Light switch",
    "mirror": "Mirror", "window": "Window", "door": "Door", "closet": "Closet",
    "desk": "Desk", "bed": "Bed", "shadow": "Dark corner",
}

COSMETIC = ["rug_color", "pillows"]
STRANGE = ["bed_shift", "two_clocks", "window_moved", "desk_moved", "wobble", "wall_hue", "door_far"]


def base_layout():
    return {
        "bed": pygame.Rect(ROOM.x + 30, ROOM.y + 30, 140, 210),
        "closet": pygame.Rect(ROOM.right - 200, ROOM.y + 8, 170, 70),
        "desk": pygame.Rect(ROOM.right - 210, ROOM.y + 230, 180, 80),
        "rug": pygame.Rect(ROOM.x + 300, ROOM.y + 180, 260, 170),
        "clock": pygame.Rect(ROOM.centerx - 28, ROOM.y - 14, 56, 26),
        "window": pygame.Rect(ROOM.x + 230, ROOM.y - 8, 150, 14),
        "mirror": pygame.Rect(ROOM.x - 8, ROOM.y + 290, 16, 110),
        "switch": pygame.Rect(ROOM.right - 175, ROOM.bottom - 10, 22, 18),
        "door": pygame.Rect(ROOM.right - 140, ROOM.bottom - 8, 100, 16),
        "shadow": pygame.Rect(ROOM.x + 10, ROOM.bottom - 110, 100, 100),
    }


class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((W, H))
        pygame.display.set_caption("Lucid")
        icon = pygame.Surface((32, 32))
        icon.fill(BAR)
        pygame.display.set_icon(icon)
        self.clock = pygame.time.Clock()
        mono = "consolas,dejavusansmono,couriernew,monospace"
        self.f_small = pygame.font.SysFont(mono, 15)
        self.f_med = pygame.font.SysFont(mono, 20)
        self.f_big = pygame.font.SysFont(mono, 54, bold=True)
        self.world = pygame.Surface((W, HUD_Y))
        self.vignette = self.make_vignette()
        self.glow_cache = {}
        self.t = 0.0
        self.night = 1
        self.fear = 0.0
        self.state = "title"

    def make_vignette(self):
        s = pygame.Surface((W, HUD_Y), pygame.SRCALPHA)
        for i in range(0, 140, 2):
            a = int(230 * (1 - i / 140) ** 2)
            pygame.draw.rect(s, (150, 0, 0, a), (i, i, W - 2 * i, HUD_Y - 2 * i), 2)
        return s

    def glow(self, radius, alpha):
        key = (radius, alpha)
        if key not in self.glow_cache:
            s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
            s.fill((*DARK, alpha))
            for r in range(radius, 0, -3):
                a = int(alpha * (r / radius) ** 1.5)
                pygame.draw.circle(s, (*DARK, a), (radius, radius), r)
            self.glow_cache[key] = s
        return self.glow_cache[key]

    def new_game(self):
        self.night = 1
        self.fear = 0.0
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

    def build_layout(self):
        L = base_layout()
        a = self.anom
        if "bed_shift" in a:
            L["bed"].move_ip(40, 150)
        if "desk_moved" in a:
            L["desk"].topleft = (ROOM.centerx - 90, ROOM.bottom - 100)
        if "window_moved" in a:
            L["window"] = pygame.Rect(ROOM.x - 7, ROOM.y + 60, 14, 150)
        if "door_far" in a:
            L["door"].x = ROOM.x + 180
        if "two_clocks" in a:
            L["clock2"] = pygame.Rect(ROOM.right - 12, ROOM.y + 180, 24, 50)
        return L

    def enter_layer(self):
        self.is_dream = self.layers[self.layer_i] == "dream"
        n = self.night
        self.p = max(0.45, 0.92 - 0.1 * (n - 1))
        if self.is_dream:
            k = random.randint(max(0, 2 - n // 2), max(1, 3 - n // 3))
            self.anom = set(random.sample(STRANGE, k))
            if random.random() < 0.5:
                self.anom.add(random.choice(COSMETIC))
        else:
            self.anom = set(random.sample(COSMETIC, random.randint(0, 1)))
        self.L = self.build_layout()
        self.fly_held = False
        self.lamp_pos = (VX, ROOM.centery)
        self.light_on = False
        self.closet_open = False
        self.closet_sealed = False
        self.shadow_ball = False
        self.lucid = False
        self.lucid_count = 0
        self.lucidity = 0.0
        self.altitude = 0.0
        self.flying = False
        self.clown_on = False
        self.clown_funny = 0.0
        self.clown_lead = False
        self.clown_arrived = False
        self.clown_bonus = 0.0
        self.cx = self.cy = 0.0
        self.clown_timer = random.uniform(11, 16) - n
        self.secret_timer = 4.0
        self.switch_broken = self.is_dream and random.random() < self.p
        self.six = self.is_dream and random.random() < self.p * 0.85
        self.clock_tell = self.is_dream and random.random() < self.p
        self.moon = self.is_dream and random.random() < self.p * 0.6
        self.dream_time = self.random_time()
        self.clock_reads = []
        self.clock_away = True
        self.notes = {"Clock": "-", "Fingers": "-", "Light": "-"}
        self.msgs = []
        self.decl_cd = 0.0
        self.scared = False
        self.state = "play"

    def random_time(self, garble=False):
        if garble:
            return f"{random.randint(13, 39)}:{random.randint(60, 99)}"
        return f"{random.randint(1, 4):02d}:{random.randint(0, 59):02d}"

    def fmt_real(self):
        m = int(self.real_minutes)
        h = (m // 60) % 12 or 12
        return f"{h:02d}:{m % 60:02d}"

    def msg(self, text):
        self.msgs.append(text)
        self.msgs = self.msgs[-3:]

    def object_at(self, pos):
        x, y = pos
        if self.clown_on and math.hypot(x - self.cx, y - (self.cy - 10)) < 34:
            return "clown"
        for nm in ("clock2", "clock", "switch", "mirror", "window", "door", "closet", "desk", "bed", "shadow"):
            if nm in self.L and self.L[nm].inflate(12, 12).collidepoint(x, y):
                return nm
        return None

    def interact(self, pos):
        nm = self.object_at(pos)
        if nm is None:
            return
        if nm != "clock":
            self.clock_away = True
        getattr(self, "use_" + nm)()

    def use_clown(self):
        if self.clown_lead:
            self.msg("He isn't chasing you. He wants you to follow him to the mirror.")
        elif self.lucid:
            self.msg("A sad, small clown. Right-click to change him with a thought.")
        else:
            self.msg("You can't look away from the painted smile.")

    def use_clock(self):
        if not self.clock_away:
            self.msg("You're still staring at the clock. Look at something else first, then check again.")
            return
        self.clock_away = False
        if self.is_dream:
            if self.clock_reads and self.clock_tell:
                self.dream_time = self.random_time(random.random() < 0.35)
            s = self.dream_time
        else:
            s = self.fmt_real()
        self.clock_reads.append(s)
        self.clock_reads = self.clock_reads[-3:]
        self.notes["Clock"] = " -> ".join(self.clock_reads)
        self.msg(f"The clock reads {s}.")

    def use_clock2(self):
        self.msg(f"A second clock? You don't own a second clock. It reads {self.random_time()}.")

    def use_switch(self):
        if self.is_dream and self.switch_broken:
            self.notes["Light"] = "no response"
            self.msg("Click. Click-click. The light doesn't respond.")
        else:
            self.light_on = not self.light_on
            self.notes["Light"] = "works"
            self.msg("Click. The light turns on." if self.light_on else "Click. The light turns off.")

    def use_closet(self):
        if self.closet_sealed:
            self.msg("The closet won't budge. You sealed it with a thought.")
            return
        self.closet_open = not self.closet_open
        if self.closet_open:
            if self.is_dream and not self.lucid and self.fear > 50:
                self.msg("You open the closet. Something in the back is smiling.")
            else:
                self.msg("You open the closet. Clothes. Darkness.")
        else:
            self.msg("You close the closet.")

    def use_mirror(self):
        if self.clown_lead:
            if self.clown_arrived and self.lucid:
                self.state = "end_secret"
            else:
                self.msg("Not yet. He's still walking toward it.")
            return
        if self.is_dream and random.random() < self.p:
            self.msg(random.choice([
                "Your reflection blinks a moment too late.",
                "Your reflection's hair is a different color.",
                "The reflection is smiling. You are not.",
            ]))
        else:
            self.msg("Your tired reflection stares back.")

    def use_bed(self):
        self.msg("Your bed. Still warm.")

    def use_window(self):
        if self.moon:
            self.msg("The moon fills half the sky.")
        else:
            self.msg("Streetlights. A quiet street.")

    def use_door(self):
        if self.is_dream and random.random() < self.p:
            self.msg("You open the door... onto this same room. You close it again.")
        else:
            self.msg("The hallway is dark. Better to stay in.")

    def use_desk(self):
        if self.is_dream and random.random() < self.p:
            self.msg("Your desk. The papers are covered in letters you can't read.")
        else:
            self.msg("Your desk. Homework you'll finish tomorrow. Probably.")

    def use_shadow(self):
        if self.shadow_ball:
            self.msg("A red ball, bouncing all by itself.")
        elif self.fear > 40:
            self.msg("The shadow in the corner is deeper than the corner.")
        else:
            self.msg("Just a dark corner.")

    def hands(self):
        self.clock_away = True
        n = 6 if self.six else 5
        self.notes["Fingers"] = str(n)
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
            if self.clown_on and self.clown_funny <= 0:
                self.msg("The clown shrinks a little, unsure of itself.")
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
            if self.night >= NIGHTS:
                self.state = "end_normal"
            else:
                self.state = "nightdone"
            return
        self.layer_i += 1
        self.fade("", f"You really are awake. {self.fmt_real()}. Your eyes grow heavy... and open again.", self.enter_layer)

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
            self.msg("The shadow in the corner curls up into a bouncing red ball.")
        elif nm == "closet" and not self.closet_sealed:
            self.closet_open = False
            self.closet_sealed = True
            self.msg("You will the closet shut. It slams and seals. Nothing comes out of there now.")
        else:
            self.msg("That doesn't need changing.")
            return
        self.lucidity -= 15

    def lose_lucid(self, text):
        self.lucid = False
        self.clean = False
        self.flying = False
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
        if not self.clown_on:
            self.spawn_clown()

    def escape(self):
        self.layer_i += 1
        self.fade("", "You rise through the ceiling, into white light... and wake up in your bed.", self.enter_layer)

    def spawn_clown(self, lead=False):
        L = self.L
        self.clown_on = True
        self.clown_funny = 0.0
        self.clown_lead = lead
        self.clown_arrived = False
        if lead:
            self.cx, self.cy = L["bed"].centerx, L["bed"].bottom + 20
            self.msg("The clown crawls out from under the bed, but he doesn't chase you. He walks to the mirror and looks back.")
            return
        srcs = ["bed", "mirror"]
        if not self.closet_sealed:
            srcs.append("closet")
        src = random.choice(srcs)
        if src == "closet":
            self.closet_open = True
            self.cx, self.cy = L["closet"].centerx, L["closet"].bottom + 22
            self.msg("The closet door creaks open by itself.")
        elif src == "bed":
            self.cx, self.cy = L["bed"].centerx, L["bed"].bottom + 20
            self.msg("Something slides out from under the bed.")
        else:
            self.cx, self.cy = L["mirror"].right + 26, L["mirror"].centery
            self.msg("Your reflection steps out of the mirror. It isn't you.")

    def update_clown(self, dt):
        if self.clown_funny > 0:
            self.clown_funny -= dt
            self.cx += math.sin(self.t * 1.7) * 40 * dt
            self.cy += math.cos(self.t * 1.3) * 40 * dt
            self.cx = max(ROOM.x + 20, min(ROOM.right - 20, self.cx))
            self.cy = max(ROOM.y + 20, min(ROOM.bottom - 20, self.cy))
            if self.clown_funny <= 0:
                self.msg("The duck pops. The clown is back, looking annoyed.")
            return
        if self.clown_lead:
            tx, ty = self.L["mirror"].right + 30, self.L["mirror"].centery
            d = math.hypot(tx - self.cx, ty - self.cy)
            if d > 4:
                self.cx += (tx - self.cx) / d * 55 * dt
                self.cy += (ty - self.cy) / d * 55 * dt
            elif not self.clown_arrived:
                self.clown_arrived = True
                self.msg("The mirror ripples like water. The clown waits for you.")
            return
        dx, dy = VX - self.cx, VY - self.cy
        d = math.hypot(dx, dy) or 1
        spd = 24 if self.lucid else 48 + self.fear * 0.9 + self.clown_bonus
        self.cx += dx / d * spd * dt
        self.cy += dy / d * spd * dt
        if not self.lucid and d < 260:
            self.fear += 1.5 * dt
        if d < 30 and self.altitude < 20:
            if self.lucid:
                self.lucidity -= 20
                self.cx = max(ROOM.x + 20, min(ROOM.right - 20, self.cx - dx / d * 140))
                self.cy = max(ROOM.y + 20, min(ROOM.bottom - 20, self.cy - dy / d * 140))
                self.msg("The clown pokes your nose. Your focus slips.")
            else:
                self.fear += 28
                self.clean = False
                self.clown_on = False
                self.clown_timer = 5.0
                self.msg("HONK. Cold gloves on your shoulders.")

    def update(self, dt):
        self.t += dt
        if self.state == "fade":
            self.fade_t += dt
            if self.fade_t >= 3.4:
                self.fade_next()
            return
        if self.state != "play":
            return
        self.real_minutes += dt / 12
        self.decl_cd -= dt
        keys = pygame.key.get_pressed()
        mx, my = pygame.mouse.get_pos()
        if my < HUD_Y:
            self.lamp_pos = (mx, my)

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
                    and self.lucid and not self.clown_lead):
                self.secret_timer -= dt
                if self.secret_timer <= 0:
                    self.spawn_clown(lead=True)
        elif not self.scared:
            self.fear = max(0.0, self.fear - 0.6 * dt)

        self.fear = max(0.0, min(100.0, self.fear))
        if self.fear >= 100:
            self.state = "over"

    def key(self, k):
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
        elif self.state in ("end_normal", "end_secret"):
            if enter or k == pygame.K_ESCAPE:
                self.state = "title"

    def mouse_down(self, pos, button):
        if self.state != "play":
            if button == 1:
                self.key(pygame.K_RETURN)
            return
        if pos[1] >= HUD_Y:
            if button != 1:
                return
            for bid, _, r in BUTTONS:
                if r.collidepoint(pos):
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
        if button == 1:
            self.interact(pos)
        elif button == 3:
            self.transform(pos)

    def quit(self):
        pygame.quit()
        sys.exit()

    def draw_clown(self, surf, x, y, alpha=255, funny=False, scale=1.0):
        s = pygame.Surface((80, 90), pygame.SRCALPHA)
        if funny:
            bob = math.sin(self.t * 6) * 3
            pygame.draw.ellipse(s, (250, 215, 40), (16, 40 + bob, 48, 34))
            pygame.draw.circle(s, (250, 215, 40), (52, 34 + bob), 14)
            pygame.draw.polygon(s, (255, 130, 0), [(62, 34 + bob), (76, 38 + bob), (62, 42 + bob)])
            pygame.draw.circle(s, (20, 20, 20), (56, 30 + bob), 3)
        else:
            pygame.draw.circle(s, (120, 40, 160), (40, 60), 20)
            pygame.draw.circle(s, (240, 240, 240), (40, 60), 20, 4)
            pygame.draw.circle(s, (255, 70, 40), (22, 32), 10)
            pygame.draw.circle(s, (255, 70, 40), (58, 32), 10)
            pygame.draw.circle(s, (245, 245, 245), (40, 34), 15)
            pygame.draw.polygon(s, (40, 160, 90), [(30, 22), (50, 22), (40, 2)])
            pygame.draw.circle(s, (255, 230, 0), (40, 3), 4)
            pygame.draw.circle(s, (10, 10, 10), (34, 30), 3)
            pygame.draw.circle(s, (10, 10, 10), (46, 30), 3)
            pygame.draw.circle(s, (230, 0, 0), (40, 36), 4)
            pygame.draw.arc(s, (200, 0, 0), (30, 32, 20, 14), math.pi + 0.3, 2 * math.pi - 0.3, 3)
        if scale != 1.0:
            s = pygame.transform.smoothscale(s, (int(80 * scale), int(90 * scale)))
        s.set_alpha(alpha)
        surf.blit(s, (x - s.get_width() // 2, y - s.get_height() * 2 // 3))

    def draw_world(self):
        s = self.world
        L = self.L
        s.fill((8, 8, 14))
        wall = (70, 40, 62) if "wall_hue" in self.anom else (46, 44, 62)
        pygame.draw.rect(s, wall, ROOM.inflate(32, 32))
        pygame.draw.rect(s, (58, 50, 44), ROOM)
        for y in range(ROOM.y + 40, ROOM.bottom, 40):
            pygame.draw.line(s, (48, 41, 36), (ROOM.x, y), (ROOM.right, y), 2)

        rug = L["rug"]
        rc = (40, 70, 95) if "rug_color" in self.anom else (95, 40, 50)
        pygame.draw.rect(s, rc, rug, border_radius=6)
        pygame.draw.rect(s, tuple(min(255, c + 30) for c in rc), rug.inflate(-20, -20), 2, border_radius=4)

        sh = L["shadow"]
        if self.shadow_ball:
            by = sh.centery - abs(math.sin(self.t * 3)) * 30
            pygame.draw.ellipse(s, (30, 25, 22), (sh.centerx - 14, sh.centery + 10, 28, 8))
            pygame.draw.circle(s, (210, 30, 30), (sh.centerx, int(by)), 14)
            pygame.draw.circle(s, (255, 120, 120), (sh.centerx - 4, int(by) - 5), 4)
        else:
            size = int(30 + self.fear * (0.9 if self.is_dream or self.scared else 0.3))
            blob = pygame.Surface((size * 2, size * 2), pygame.SRCALPHA)
            for r in range(size, 0, -4):
                pygame.draw.circle(blob, (0, 0, 0, int(140 * (1 - r / size)) + 40), (size, size), r)
            s.blit(blob, (sh.x + 10 - size // 2, sh.bottom - 10 - size * 3 // 2))

        bed = L["bed"]
        pygame.draw.rect(s, (70, 45, 30), bed, border_radius=6)
        pygame.draw.rect(s, (200, 200, 210), bed.inflate(-12, -12), border_radius=4)
        pygame.draw.rect(s, (50, 60, 110), (bed.x + 6, bed.y + 70, bed.w - 12, bed.h - 76), border_radius=4)
        if "pillows" in self.anom:
            pygame.draw.rect(s, (235, 235, 240), (bed.x + 14, bed.y + 14, 52, 40), border_radius=8)
            pygame.draw.rect(s, (235, 235, 240), (bed.x + 74, bed.y + 14, 52, 40), border_radius=8)
        else:
            pygame.draw.rect(s, (235, 235, 240), (bed.x + 24, bed.y + 14, bed.w - 48, 40), border_radius=8)

        desk = L["desk"]
        pygame.draw.rect(s, (80, 55, 35), desk, border_radius=4)
        pygame.draw.rect(s, (225, 225, 215), (desk.x + 20, desk.y + 20, 40, 30))
        pygame.draw.rect(s, (225, 225, 215), (desk.x + 66, desk.y + 26, 34, 26))
        lamp = (255, 220, 120) if self.light_on else (90, 85, 70)
        pygame.draw.circle(s, lamp, (desk.right - 30, desk.y + 30), 16)

        cl = L["closet"]
        pygame.draw.rect(s, (75, 50, 35), cl)
        if self.closet_open:
            pygame.draw.rect(s, (5, 5, 8), cl.inflate(-10, -10))
            pygame.draw.line(s, (95, 65, 45), (cl.x + 5, cl.bottom), (cl.x - 30, cl.bottom + 50), 8)
            pygame.draw.line(s, (95, 65, 45), (cl.right - 5, cl.bottom), (cl.right + 30, cl.bottom + 50), 8)
        else:
            pygame.draw.line(s, (40, 25, 18), (cl.centerx, cl.y + 6), (cl.centerx, cl.bottom - 6), 2)
            pygame.draw.circle(s, (200, 180, 90), (cl.centerx - 8, cl.centery), 3)
            pygame.draw.circle(s, (200, 180, 90), (cl.centerx + 8, cl.centery), 3)
        if self.closet_sealed:
            pulse = 120 + int(60 * math.sin(self.t * 4))
            pygame.draw.rect(s, (pulse, 80, 255), cl.inflate(6, 6), 3)

        for nm in ("clock", "clock2"):
            if nm in L:
                c = L[nm]
                pygame.draw.rect(s, (15, 15, 15), c, border_radius=3)
                pygame.draw.rect(s, (90, 90, 90), c, 2, border_radius=3)
                if c.w > c.h:
                    for i in range(4):
                        pygame.draw.rect(s, (200, 20, 20), (c.x + 8 + i * 11 + (4 if i > 1 else 0), c.centery - 4, 7, 8))
                else:
                    for i in range(4):
                        pygame.draw.rect(s, (200, 20, 20), (c.centerx - 4, c.y + 6 + i * 10, 8, 6))

        win = L["window"]
        moon = self.moon and self.is_dream
        pygame.draw.rect(s, (120, 140, 200) if moon else (40, 60, 100), win)
        pygame.draw.rect(s, (160, 160, 170), win, 2)

        mir = L["mirror"]
        mc = (150, 170, 190)
        if self.clown_lead and self.clown_arrived:
            v = int(120 + 100 * abs(math.sin(self.t * 3)))
            mc = (v, 80, 255)
        pygame.draw.rect(s, mc, mir)
        pygame.draw.rect(s, (90, 90, 100), mir, 2)

        door = L["door"]
        pygame.draw.rect(s, (90, 60, 40), door)
        pygame.draw.rect(s, (50, 35, 25), door, 2)
        pygame.draw.rect(s, (230, 230, 230), L["switch"], border_radius=3)
        pygame.draw.rect(s, (120, 120, 120), L["switch"].inflate(-12, -8))

        if self.clown_on:
            alpha = 120 if (self.lucid and not self.clown_lead) else 255
            if self.clown_lead:
                alpha = 200
            d = math.hypot(VX - self.cx, VY - self.cy)
            scale = (0.8 + max(0.0, 1 - d / 500) * 0.9) * (0.7 if self.lucid and not self.clown_lead else 1.0)
            self.draw_clown(s, int(self.cx), int(self.cy), alpha, self.clown_funny > 0, scale)

        hover = self.object_at(pygame.mouse.get_pos()) if pygame.mouse.get_pos()[1] < HUD_Y else None
        if hover and hover != "clown":
            pygame.draw.rect(s, ACCENT, self.L[hover].inflate(12, 12), 1, border_radius=4)

        alpha = 60 if self.light_on else 175
        radius = 150
        if self.lucid:
            alpha = max(30, alpha - 50)
            radius = 190
        dark = pygame.Surface((W, HUD_Y), pygame.SRCALPHA)
        dark.fill((*DARK, alpha))
        g = self.glow(radius, alpha)
        dark.blit(g, (self.lamp_pos[0] - radius, self.lamp_pos[1] - radius), special_flags=pygame.BLEND_RGBA_MIN)
        s.blit(dark, (0, 0))

        if self.lucid:
            tint = pygame.Surface((W, HUD_Y), pygame.SRCALPHA)
            tint.fill((120, 80, 255, 22))
            s.blit(tint, (0, 0))
            rnd = random.Random(int(self.t * 4))
            for _ in range(30):
                x = rnd.randint(ROOM.x, ROOM.right)
                y = (rnd.randint(ROOM.y, ROOM.bottom) - int(self.t * 30)) % HUD_Y
                s.fill((180, 220, 255), (x, y, 2, 2))

        if self.fear > 5:
            self.vignette.set_alpha(int(min(255, self.fear * 2.4)))
            s.blit(self.vignette, (0, 0))

        if hover:
            label = NAMES[hover] + ("   (right-click: change)" if self.lucid and hover in ("clown", "shadow", "closet") else "")
            img = self.f_small.render(label, True, TEXT)
            mx, my = pygame.mouse.get_pos()
            bx = min(mx + 16, W - img.get_width() - 10)
            pygame.draw.rect(s, BAR, (bx - 6, my + 14, img.get_width() + 12, 22))
            s.blit(img, (bx, my + 17))

    def draw_play(self):
        self.draw_world()
        amp = 0.0
        if "wobble" in self.anom:
            amp += 3.0
        if self.fear > 65:
            amp += (self.fear - 65) * 0.15
        ox = oy = 0
        if self.fear > 80:
            ox, oy = random.randint(-2, 2), random.randint(-2, 2)
        self.screen.fill(BAR)
        if self.altitude > 0:
            z = 1 + self.altitude / 250
            zw, zh = int(W * z), int(HUD_Y * z)
            zoomed = pygame.transform.scale(self.world, (zw, zh))
            self.world.blit(zoomed, (-(zw - W) // 2, -(zh - HUD_Y) // 2))
            if self.altitude >= 60:
                pygame.draw.rect(self.world, (255, 255, 255), (0, 0, W, HUD_Y), 3)
        if amp > 0:
            for y in range(0, HUD_Y, 4):
                off = int(math.sin(self.t * 2 + y * 0.03) * amp)
                self.screen.blit(self.world, (off + ox, y + oy), pygame.Rect(0, y, W, 4))
        else:
            self.screen.blit(self.world, (ox, oy))
        self.draw_hud()

    def bar(self, x, y, label, value, color, w=180, active=True):
        self.text(label, x, y, MUTED, self.f_small)
        pygame.draw.rect(self.screen, CTRL, (x, y + 18, w, 12))
        if active:
            pygame.draw.rect(self.screen, color, (x, y + 18, int(w * max(0, min(100, value)) / 100), 12))
        pygame.draw.rect(self.screen, BAR, (x, y + 18, w, 12), 1)

    def draw_hud(self):
        sc = self.screen
        pygame.draw.rect(sc, BAR, (0, HUD_Y, W, H - HUD_Y))
        pygame.draw.rect(sc, PANEL, (8, HUD_Y + 6, W - 16, 52))
        for i, m in enumerate(self.msgs[-2:][::-1]):
            self.text(m, 18, HUD_Y + 12 + i * 22, TEXT if i == 0 else MUTED, self.f_small)

        y = HUD_Y + 66
        self.text(f"NIGHT {self.night}/{NIGHTS}", 18, y + 8, ACCENT, self.f_med)
        self.bar(170, y, "FEAR", self.fear, DANGER)
        if self.lucid:
            self.bar(370, y, "LUCIDITY", self.lucidity, LUCID_C)
            self.bar(570, y, "ALTITUDE", self.altitude, TEXT, 140)
            cx = 570 + int(140 * 0.6)
            pygame.draw.line(sc, ACCENT, (cx, y + 14), (cx, y + 34), 2)
        else:
            self.bar(370, y, "LUCIDITY  (unaware)", 0, LUCID_C, active=False)
        nx = 730
        for i, (k, v) in enumerate(self.notes.items()):
            self.text(f"{k}: {v}", nx, y + i * 15 - 8, MUTED if v == "-" else TEXT, self.f_small)
        mpos = pygame.mouse.get_pos()
        for bid, label, r in BUTTONS:
            off = bid == "fly" and not self.lucid
            hot = r.collidepoint(mpos) and not off
            pygame.draw.rect(sc, CTRL, r)
            pygame.draw.rect(sc, ACCENT if hot or (bid == "fly" and self.flying) else BAR, r, 1)
            self.text(label, r.centerx, r.y + 4, MUTED if off else TEXT, self.f_small, True)

    def text(self, t, x, y, color, font, center=False):
        img = font.render(t, True, color)
        if center:
            x -= img.get_width() // 2
        self.screen.blit(img, (x, y))

    def lines(self, items, y, gap=30):
        for t, color, font in items:
            self.text(t, W // 2, y, color, font, True)
            y += gap

    def draw_title(self):
        self.screen.fill(BAR)
        self.text("LUCID", W // 2, 90, ACCENT, self.f_big, True)
        self.lines([
            ("You fall asleep in your room, and wake up... in your room.", TEXT, self.f_med),
            ("But something is slightly wrong.", TEXT, self.f_med),
            ("", TEXT, self.f_small),
            ("Click things to inspect them. Your cursor is your flashlight.", MUTED, self.f_small),
            ("Reality checks: read the clock, look at something else, read it again.", MUTED, self.f_small),
            ("Look at your hands and count your fingers. Try the light switch.", MUTED, self.f_small),
            ("Then decide: 'I'm dreaming' or 'I'm awake'. Wrong guesses feed the fear.", MUTED, self.f_small),
            ("", TEXT, self.f_small),
            ("While lucid: right-click the shadow, the closet or the clown to change it.", MUTED, self.f_small),
            ("Hold Fly, and let go once you pass the ceiling to wake up. Fly too high and the dream breaks.", MUTED, self.f_small),
            ("Every power costs lucidity. Run out, and the Sandman Clown comes back.", MUTED, self.f_small),
            ("", TEXT, self.f_small),
            ("Survive 5 nights.", TEXT, self.f_med),
        ], 190, 28)
        if int(self.t * 2) % 2 == 0:
            self.text("Click or press Enter to begin", W // 2, 590, ACCENT, self.f_med, True)
        self.text("Esc to quit", W // 2, 630, MUTED, self.f_small, True)

    def draw_fade(self):
        self.screen.fill((0, 0, 0))
        a = min(1.0, self.fade_t / 1.0, max(0.0, (3.4 - self.fade_t) / 0.8))
        c = lambda col: tuple(int(v * a) for v in col)
        if self.fade_title:
            self.text(self.fade_title, W // 2, 260, c(ACCENT), self.f_big, True)
        self.text(self.fade_text, W // 2, 350, c(TEXT), self.f_med, True)

    def draw_screen(self, title, tcolor, items, footer):
        self.screen.fill(BAR)
        self.text(title, W // 2, 120, tcolor, self.f_big, True)
        self.lines(items, 240, 34)
        self.text(footer, W // 2, 620, MUTED, self.f_small, True)

    def draw(self):
        if self.state == "title":
            self.draw_title()
        elif self.state == "fade":
            self.draw_fade()
        elif self.state == "play":
            self.draw_play()
        elif self.state == "nightdone":
            self.draw_screen("MORNING", ACCENT, [
                (f"Night {self.night} survived.", TEXT, self.f_med),
                ("Grey light through the window. Five fingers. The clock holds still.", MUTED, self.f_small),
                ("But tonight you'll have to sleep again.", MUTED, self.f_small),
            ], "Press Enter for the next night")
        elif self.state == "over":
            self.draw_screen("NIGHTMARE", DANGER, [
                ("The dream took over. The Sandman Clown has you.", TEXT, self.f_med),
                ("You never found out you were dreaming.", MUTED, self.f_small),
            ], "Enter: retry this night    Esc: menu")
        elif self.state == "end_normal":
            self.draw_screen("YOU WOKE UP", ACCENT, [
                ("Sunlight. Real sunlight.", TEXT, self.f_med),
                ("Five fingers. The clock reads 07:02, and then 07:02 again.", MUTED, self.f_small),
                ("The light switch clicks, and the light obeys.", MUTED, self.f_small),
                ("You are awake. Really.", TEXT, self.f_med),
                ("", TEXT, self.f_small),
                ("...some dreams belong to someone else.", MUTED, self.f_small),
            ], "Ending 1 of 2    Press Enter")
        elif self.state == "end_secret":
            self.screen.fill(BAR)
            self.draw_clown(self.screen, W // 2, 150, 255, False, 1.4)
            self.lines([
                ("You follow the clown through the mirror.", TEXT, self.f_med),
                ("His room is just like yours. Same bed. Same clock that won't hold still.", MUTED, self.f_small),
                ("He counts his fingers. Six. He counts again. Six.", MUTED, self.f_small),
                ("He has been trying to wake up for years.", TEXT, self.f_med),
                ("You hold out your hand. He takes it.", TEXT, self.f_med),
                ("", TEXT, self.f_small),
                ("SECRET ENDING - The Sandman's Dream", ACCENT, self.f_med),
            ], 260, 36)
            self.text("Ending 2 of 2    Press Enter", W // 2, 640, MUTED, self.f_small, True)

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
                if e.type == pygame.MOUSEBUTTONUP and e.button == 1 and self.state == "play":
                    self.fly_held = False
            self.update(dt)
            self.draw()
            pygame.display.flip()


if __name__ == "__main__":
    Game().run()
