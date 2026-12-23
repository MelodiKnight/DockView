"""Every drawn screen. Pure Cairo on a virtual 1280x720 canvas, so it can be tested without a window."""
import math, time
import cairo, gi
from PIL import Image, ImageFilter
gi.require_version("Pango", "1.0"); gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

W, H = 1280, 720
FONT = "Noto Sans, Segoe UI, Helvetica Neue"         # the last two for Windows and macOS
SLIDE, ZOOM = 0.75, 0.55          # docking animation lengths, seconds
CLICK_AT = 0.62                   # when the console hits the dock
CONSOLE = (317, 645, 275)          # x, width, height of the console in the dock scene
REST_Y = 262                       # its height when docked
WAIT_LIVE = 2.5                    # how long to wait for a real menu picture before drawing one
TILE_COLOURS = ["#e4572e", "#2e86ab", "#7bb662", "#f3a712", "#8f5bb5", "#2a9d8f"]
BLUE, RED = "#19b5d8", "#ff4b55"
SCENES = {"midnight": ("#23252b", "#101216", "#5b7fb8"), "ocean": ("#123a5a", "#071521", "#2f9be0"), "forest": ("#17392e", "#081510", "#3fbf8a"),
          "plum": ("#35234a", "#120b1b", "#a35be0"), "ember": ("#43211f", "#160a0a", "#e0643f"), "black": ("#000000", "#000000", "#3a4660")}
PAIRS = {"neon": ("#0ab9e6", "#ff3c28"), "grey": ("#828282", "#828282"), "lime": ("#1edc00", "#ff3278"), "moss": ("#1f6b45", "#d8b45a")}
LOOK = dict(accent=BLUE, backdrop="midnight", joycons="auto", dock="black")      # what the user picked
wall = None                                        # blurred home screen, for the "home" backdrop
area = (0, 0, W, H)                                # the whole window, in canvas units


def rgb(h, a=1.0):
    h = str(h).lstrip("#")
    try:
        return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)
    except ValueError:
        return (.5, .5, .5, a)


def clamp(x): return max(0.0, min(1.0, x))
def ease(x): x = clamp(x); return x * x * (3 - 2 * x)
def lerp(a, b, t): return a + (b - a) * t


def box(c, x, y, w, h, r, fill=None, a=1.0, stroke=None, lw=2):
    r = min(r, w / 2, h / 2)
    c.new_sub_path()
    for cx, cy, s in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0), (x+r, y+h-r, 90), (x+r, y+r, 180)):
        c.arc(cx, cy, r, math.radians(s), math.radians(s + 90))
    c.close_path()
    if fill:
        c.set_source_rgba(*rgb(fill, a)); c.fill_preserve()
    if stroke:
        c.set_source_rgba(*rgb(stroke, a)); c.set_line_width(lw); c.stroke_preserve()
    c.new_path()


def dot(c, x, y, r, fill, a=1.0):
    c.new_path(); c.arc(x, y, r, 0, math.tau); c.set_source_rgba(*rgb(fill, a)); c.fill()


def text(c, s, x, y, size, col="#ffffff", a=1.0, align="l", bold=False, maxw=None):
    """Pango, so titles in any language work. y is the baseline."""
    lay = PangoCairo.create_layout(c)
    f = Pango.FontDescription(FONT)
    f.set_absolute_size(size * Pango.SCALE); f.set_weight(Pango.Weight.SEMIBOLD if bold else Pango.Weight.NORMAL)
    lay.set_font_description(f); lay.set_text(str(s), -1)
    if maxw:
        lay.set_ellipsize(Pango.EllipsizeMode.END)
        if lay.get_pixel_size()[0] > maxw: lay.set_width(int(maxw * Pango.SCALE))
    w = lay.get_pixel_size()[0]
    c.move_to(x - {"l": 0, "c": w / 2, "r": w}[align], y - lay.get_baseline() / Pango.SCALE)
    c.set_source_rgba(*rgb(col, a)); PangoCairo.show_layout(c, lay); c.new_path()
    return w


def shade(c, x, y, w, h, r, top, bottom, a=1.0, sideways=False):
    """Rounded box with a gradient."""
    g = cairo.LinearGradient(x, y, x + w if sideways else x, y if sideways else y + h)
    g.add_color_stop_rgba(0, *rgb(top, a)); g.add_color_stop_rgba(1, *rgb(bottom, a))
    path(c, x, y, w, h, r); c.set_source(g); c.fill()


def path(c, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    c.new_sub_path()
    for cx, cy, s in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0), (x+r, y+h-r, 90), (x+r, y+r, 180)):
        c.arc(cx, cy, r, math.radians(s), math.radians(s + 90))
    c.close_path()


def glow(c, x, y, r, col, a, squash=1.0):
    c.save(); c.translate(x, y); c.scale(1, squash)
    g = cairo.RadialGradient(0, 0, 0, 0, 0, r)
    g.add_color_stop_rgba(0, *rgb(col, a)); g.add_color_stop_rgba(.5, *rgb(col, a * .35)); g.add_color_stop_rgba(1, *rgb(col, 0))
    c.set_source(g); c.arc(0, 0, r, 0, math.tau); c.fill(); c.restore()


def mix(h, k, other="#000000"):
    a, b = rgb(h), rgb(other)
    return "#" + "".join(f"{round(255 * lerp(p, q, k)):02x}" for p, q in zip(a[:3], b[:3]))


class Model:
    """What the Switch last told us, plus the animation clocks."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.docked, self.dock_t = False, -99.0
        self.moved_t, self.animate = -99.0, True   # when it was really docked or undocked
        self.screen, self.screen_t = "home", -99.0
        self.go = False                  # the add-on on the console takes care of Discord
        self.title, self.app, self.battery, self.charging = "", "", 100, False
        self.games, self.selected, self.pads = [], 0, []
        self.pad_t, self.toast = {}, None
        self.hint = "Check that it is awake and on the same network"
        self.linked, self.theme, self.docks = False, "light", None
        self.sketch = False                     # demo only: draw a home screen instead of waiting for the real one
        self.sharp = False                      # show games as clean pictures instead of smooth video
        self.frame = None                       # latest game picture
        self.live = None                        # latest picture of the Switch's own menus
        self.memory = None                      # real picture of your home screen from last time
        self.hold, self.hold_t = None, -99.0    # last game picture, kept until the menu picture arrives

    def picture(self):
        """The real picture to show now, or None if the screen has to be drawn."""
        return self.source()[1]

    def source(self):
        if self.screen == "game" and self.frame and not (self.sharp and self.live): return "game", self.frame
        if self.live: return "live", self.live
        if self.hold and (self.clock() - self.hold_t < 1.5 or not self.linked): return "hold", self.hold
        if self.memory and self.screen == "home" and self.clock() - self.dock_t < 12: return "memory", self.memory
        return "drawn", None

    def joycons(self):
        """Colours of the first Joy-Con pair, so the docked console looks like yours."""
        if LOOK["joycons"] == "accent": return [LOOK["accent"]] * 2
        if LOOK["joycons"] in PAIRS: return PAIRS[LOOK["joycons"]]
        for p in self.pads:
            c = p.get("colors")
            if p.get("type") == "joycon_pair" and isinstance(c, list) and len(c) == 2: return c
        return [BLUE, RED]

    def apply(self, s):
        """Merge one message. Unknown keys and wrong types are ignored."""
        now = self.clock()
        docks = s.get("docks")                  # a number that changes with every real docking
        if isinstance(s.get("docked"), bool) and s["docked"] != self.docked:
            again = s["docked"] and docks is not None and docks == self.docks
            self.docked, self.dock_t = s["docked"], -99.0 if again or not self.animate else now      # only the connection was gone: no animation
            if not again: self.moved_t = now
        if docks is not None: self.docks = docks
        if s.get("screen") in ("home", "controllers", "game", "sleep") and s["screen"] != self.screen:
            self.screen, self.screen_t = s["screen"], now
        if s.get("theme") in ("light", "dark"): self.theme = s["theme"]
        if isinstance(s.get("title"), str): self.title = s["title"]
        self.go = s.get("go") is True
        self.app = s["app"] if isinstance(s.get("app"), str) else ""
        if isinstance(s.get("battery"), (int, float)): self.battery = max(0, min(100, int(s["battery"])))
        if isinstance(s.get("charging"), bool): self.charging = s["charging"]
        if isinstance(s.get("games"), list): self.games = [str(g) for g in s["games"]][:12]
        if isinstance(s.get("selected"), int): self.selected = max(0, s["selected"])
        if isinstance(s.get("controllers"), list):
            new = [p for p in s["controllers"] if isinstance(p, dict)][:8]
            old = {p.get("id"): p.get("status") for p in self.pads}
            for p in new:
                if old.get(p.get("id")) != p.get("status"):
                    self.pad_t[p.get("id")] = now
                    self.toast = (p, now)
            ids = {p.get("id") for p in new}
            for p in self.pads:
                if p.get("id") not in ids:
                    self.pad_t.pop(p.get("id"), None)
                    self.toast = ({**p, "status": "disconnected"}, now)
            self.pads = new

    def settled(self): return self.clock() - self.dock_t > SLIDE + ZOOM


# ---------- controllers ----------
def joycon(c, x, y, h, col, left, a=1.0):
    w = h * .335
    r = w * .52
    c.new_sub_path()
    if left:
        c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); c.line_to(x + w, y); c.line_to(x + w, y + h)
        c.arc(x + r, y + h - r, r, .5 * math.pi, math.pi)
    else:
        c.arc(x + w - r, y + r, r, -.5 * math.pi, 0); c.arc(x + w - r, y + h - r, r, 0, .5 * math.pi)
        c.line_to(x, y + h); c.line_to(x, y)
    c.close_path()
    g = cairo.LinearGradient(x, 0, x + w, 0)
    edge, mid = mix(col, .22), mix(col, .1, "#ffffff")
    for k, v in ((0, edge if left else mix(col, .1)), (.35, mid), (.7, col), (1, mix(col, .1) if left else edge)): g.add_color_stop_rgba(k, *rgb(v, a))
    c.set_source(g); c.fill()
    cx, dark = x + w / 2, "#1c1e22"
    stick, btn = (y + h * .27, y + h * .53) if left else (y + h * .55, y + h * .27)
    dot(c, cx, stick + h * .006, w * .27, mix(col, .45), a); dot(c, cx, stick, w * .24, "#141518", a)
    dot(c, cx, stick - h * .004, w * .19, "#33363d", a); dot(c, cx, stick - h * .004, w * .13, "#25282d", a)
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        dot(c, cx + dx * w * .22, btn + dy * w * .22, w * .098, dark, a)
    sx = x + w * (.74 if left else .26)             # minus / plus
    box(c, sx - w * .07, y + h * .105, w * .14, w * .045, 1, dark, a)
    if not left: box(c, sx - w * .0225, y + h * .105 - w * .0475, w * .045, w * .14, 1, dark, a)
    ex, ey = x + w * (.66 if left else .34), y + h * (.7 if left else .74)
    if left: box(c, ex - w * .075, ey, w * .15, w * .15, 2, dark, a)
    else: dot(c, ex, ey, w * .085, dark, a)


def pro(c, x, y, w, a=1.0):
    h = w * .62
    c.new_path()
    c.move_to(x + w*.2, y); c.line_to(x + w*.8, y)
    c.curve_to(x + w*.98, y, x + w*1.02, y + h*.9, x + w*.95, y + h)
    c.curve_to(x + w*.84, y + h*1.06, x + w*.78, y + h*.7, x + w*.68, y + h*.7)
    c.line_to(x + w*.32, y + h*.7)
    c.curve_to(x + w*.22, y + h*.7, x + w*.16, y + h*1.06, x + w*.05, y + h)
    c.curve_to(x - w*.02, y + h*.9, x + w*.02, y, x + w*.2, y)
    c.close_path()
    g = cairo.LinearGradient(0, y, 0, y + h); g.add_color_stop_rgba(0, *rgb("#737986", a)); g.add_color_stop_rgba(1, *rgb("#454952", a))
    c.set_source(g); c.fill()
    for px, py in ((.25, .26), (.62, .5)):
        dot(c, x + w*px, y + h*py, w*.075, "#17191d", a); dot(c, x + w*px, y + h*py, w*.05, "#555b66", a)
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        dot(c, x + w*.77 + dx*w*.055, y + h*.26 + dy*w*.055, w*.026, "#c9ced8", a)
    box(c, x + w*.34, y + h*.46, w*.11, w*.035, 2, "#17191d", a)
    box(c, x + w*.3775, y + h*.4, w*.035, w*.11, 2, "#17191d", a)


def pad_art(c, p, cx, cy, size, a=1.0):
    cols = p.get("colors") if isinstance(p.get("colors"), list) else []
    l, r = (cols + [BLUE, RED][len(cols):])[:2]
    kind = p.get("type")
    if kind == "pro":
        pro(c, cx - size * .6, cy - size * .37, size * 1.2, a)
    elif kind in ("joycon_left", "joycon_right"):
        joycon(c, cx - size * .18, cy - size / 2, size, l if kind == "joycon_left" else r, kind == "joycon_left", a)
    else:
        joycon(c, cx - size * .42, cy - size / 2, size, l, True, a)
        joycon(c, cx + size * .06, cy - size / 2, size, r, False, a)


def spinner(c, x, y, r, now, a=1.0):
    for i in range(8):
        ang = i * math.tau / 8
        dot(c, x + math.cos(ang) * r, y + math.sin(ang) * r, r * .2, LOOK["accent"], a * (.15 + .85 * ((i / 8 - now * 1.1) % 1)))


def backdrop(c, light=.0):
    x, y, w, h = area
    top, bottom, _ = SCENES.get(LOOK["backdrop"], SCENES["midnight"])
    if LOOK["backdrop"] == "home" and wall:
        k = max(w / wall.get_width(), h / wall.get_height())
        c.save(); c.translate(x + (w - wall.get_width() * k) / 2, y + (h - wall.get_height() * k) / 2); c.scale(k, k)
        c.set_source_surface(wall); c.get_source().set_extend(cairo.EXTEND_PAD); c.paint(); c.restore()
        return
    g = cairo.LinearGradient(0, y, 0, y + h); g.add_color_stop_rgba(0, *rgb(top)); g.add_color_stop_rgba(1, *rgb(bottom))
    c.set_source(g); c.paint()


def controllers(c, m, now):
    backdrop(c)
    text(c, "Controllers", 70, 78, 30, bold=True)
    c.set_source_rgba(1, 1, 1, .25); c.rectangle(40, 104, 1200, 1.5); c.fill()
    busy = any(p.get("status") == "connecting" for p in m.pads)
    ready = sum(p.get("status") == "connected" for p in m.pads)
    n = max(4, len(m.pads)); cols = 4; small = n > 4
    ch = 178 if small else 330
    for i in range(8 if small else 4):
        x, y = 70 + (i % cols) * 290, 150 + (i // cols) * (ch + 18)
        p = m.pads[i] if i < len(m.pads) else None
        cx, cy, size = x + 135, y + ch * .42, ch * .5
        if not p:
            pulse = .25 + .2 * math.sin(now * 2.4 - i * .7)
            c.set_dash([10, 8]); box(c, x, y, 270, ch, 16, stroke="#ffffff", a=pulse); c.set_dash([])
            text(c, "Press L + R", cx, y + ch / 2 + 6, 19, a=.35 + pulse * .6, align="c")
            continue
        age, linking = now - m.pad_t.get(p.get("id"), -99), p.get("status") == "connecting"
        edge = "#19b5d8" if linking else "#4bd37b"
        glow(c, cx, y + ch / 2, ch * .95, edge, .16 if linking else .16 + .3 * (1 - ease(age / .8)))
        shade(c, x, y, 270, ch, 18, "#31353d", "#23262c"); box(c, x, y, 270, ch, 18, stroke=edge, a=.9, lw=2.5)
        if linking:
            for k in range(3):                  # radio waves while pairing
                t = (now * .7 + k / 3) % 1
                c.arc(cx, cy, size * (.45 + .5 * t), 0, math.tau)
                c.set_source_rgba(*rgb("#19b5d8", .5 * (1 - t))); c.set_line_width(3); c.stroke()
            pad_art(c, p, cx, cy, size * .8, .45 + .25 * math.sin(now * 6))
        else:
            pad_art(c, p, cx, cy, size * (1 + .18 * math.sin(clamp(age / .35) * math.pi)))
        num = p.get("player") if isinstance(p.get("player"), int) else i + 1
        for k in range(4):                      # player lights
            on = (int(now * 7) % 4 == k) if linking else k < num
            box(c, cx - 38 + k * 21, y + ch * .76, 13, 7, 2, "#6dff8f" if on else "#474c55")
        text(c, "Connecting…" if linking else f"Player {num}", cx, y + ch * .92, 18, align="c", bold=not linking)
    msg = "Trying to connect…" if busy else (f"{ready} connected" if ready else "Hold the pairing button, or press L + R")
    w = text(c, msg, 640, 613, 21, align="c", a=.9)
    if busy: spinner(c, 640 - w / 2 - 28, 606, 11, now)


# ---------- home ----------
def status_bar(c, m, ink):
    text(c, time.strftime("%H:%M"), 1046, 66, 25, ink, align="r")
    for k in range(3):
        c.new_path(); c.arc(1080, 66, 5 + k * 7, math.radians(225), math.radians(315))
        c.set_source_rgba(*rgb(ink)); c.set_line_width(4); c.stroke()
    text(c, f"{m.battery}%", 1168, 65, 20, ink, align="r")
    box(c, 1180, 47, 40, 21, 4, stroke=ink, lw=2.5); box(c, 1222, 53, 4, 9, 1, ink)
    box(c, 1184, 51, max(2, 32 * m.battery / 100), 13, 2,
        "#3bb273" if m.charging else ("#e4572e" if m.battery < 16 else ink))


def game_art(c, i, x, y, s):
    c.save(); c.rectangle(x, y, s, s); c.clip()
    c.set_source_rgba(*rgb(TILE_COLOURS[i % 6])); c.paint()
    dot(c, x + s * .75, y + s * .25, s * .16, "#ffffff", .8)
    for k, a in ((0, .25), (1, .35)):
        c.move_to(x - 10, y + s); c.line_to(x + s * (.3 + .35 * k), y + s * (.42 + .12 * k))
        c.line_to(x + s * (1 + .3 * k), y + s); c.close_path(); c.set_source_rgba(0, 0, 0, a); c.fill()
    c.restore()


def icon(c, k, x, y, ink):
    """Online, news, shop, album, controllers, settings, sleep."""
    col = ["#e60012", "#d9483b", "#f08a24", "#2f8fc4", ink, ink, ink][k]
    c.set_source_rgba(*rgb(col)); c.set_line_width(3.5); c.new_path()
    if k == 0:
        c.arc(x, y, 14, 0, math.tau); c.stroke(); c.save(); c.translate(x, y); c.scale(.45, 1); c.arc(0, 0, 14, 0, math.tau); c.restore(); c.stroke()
        c.move_to(x - 14, y); c.line_to(x + 14, y); c.stroke()
    elif k == 1:
        box(c, x-15, y-12, 30, 21, 4, col); c.move_to(x-6, y+8); c.line_to(x+4, y+8); c.line_to(x-6, y+16); c.close_path(); c.set_source_rgba(*rgb(col)); c.fill()
        box(c, x-9, y-6, 18, 3, 1, "#ffffff"); box(c, x-9, y, 12, 3, 1, "#ffffff")
    elif k == 2:
        box(c, x-14, y-7, 28, 21, 4, col); c.arc(x, y-7, 7, math.pi, 0); c.set_source_rgba(*rgb(col)); c.stroke()
    elif k == 3:
        box(c, x-15, y-12, 30, 24, 4, col); dot(c, x+7, y-5, 3.5, "#ffffff")
        c.move_to(x-12, y+9); c.line_to(x-4, y-3); c.line_to(x+3, y+5); c.line_to(x+6, y+2); c.line_to(x+12, y+9); c.close_path(); c.set_source_rgb(1, 1, 1); c.fill()
    elif k == 4:
        for left in (True, False): joycon(c, x - 12.5 if left else x + 1.5, y - 16, 32, ink, left)
    elif k == 5:
        for j in range(8):
            c.save(); c.translate(x, y); c.rotate(j * math.tau / 8); box(c, -3.5, -16, 7, 9, 2, ink); c.restore()
        c.arc(x, y, 9, 0, math.tau); c.set_line_width(5); c.set_source_rgba(*rgb(ink)); c.stroke()
    else:
        c.arc(x, y+1, 12, math.radians(-50), math.radians(230)); c.stroke(); c.move_to(x, y-15); c.line_to(x, y-1); c.stroke()


def home(c, m, now):
    dark = m.theme == "dark"
    bg, ink, disc, accent = ("#2d2d2d", "#ffffff", "#505050", "#00ffcc") if dark else ("#ebebeb", "#2d2d2d", "#ffffff", "#3250f0")
    c.set_source_rgba(*rgb(bg)); c.paint()
    dot(c, 100, 60, 30, "#19b5d8"); dot(c, 100, 52, 10.5, "#ffffff"); c.arc(100, 81, 17, math.pi, 0); c.set_source_rgb(1, 1, 1); c.fill()
    status_bar(c, m, ink)
    games = m.games or ["No games reported yet"]
    sel, s, y = min(m.selected, len(games) - 1), 256, 172
    off = max(0, sel - 3) * (s + 14)
    for i, g in enumerate(games):
        x = 100 + i * (s + 14) - off
        if x > W or x < -s: continue
        game_art(c, i, x, y, s)
        if i == sel:
            pulse = .5 + .5 * math.sin(now * 4)
            box(c, x - 7, y - 7, s + 14, s + 14, 6, stroke=mix("#00b4d8", pulse, "#6ff3ff"), lw=5)
            text(c, g, max(100, min(x + s / 2, W - 250)), y - 24, 22, accent, align="c", maxw=460)
    for k in range(7):
        x = 640 + (k - 3) * 90
        dot(c, x, 537, 35, "#000000", .10); dot(c, x, 535, 35, disc); icon(c, k, x, 535, "#ffffff" if dark else "#6b6b6b")
    c.set_source_rgba(*rgb(ink, .8)); c.rectangle(30, 647, 1220, 1.2); c.fill()
    ready = [p for p in m.pads if p.get("status") == "connected"]
    for i, p in enumerate(ready[:8]):
        pad_art(c, p, 84 + i * 54, 684, 34)
    if not ready: text(c, "No controllers", 66, 691, 18, ink, a=.7)
    dot(c, 1130, 684, 13, ink); text(c, "A", 1130, 690, 16, bg, align="c", bold=True)
    text(c, "Start", 1152, 691, 20, ink)


def starting(c, m, now):
    """While the first real menu picture is on its way."""
    backdrop(c); spinner(c, 640, 340, 20, now)
    if now - m.dock_t > WAIT_LIVE: text(c, "Waiting for your Switch's screen…", 640, 408, 19, a=.65, align="c")


def game(c, m, now):
    backdrop(c)
    text(c, m.title or "Game", 640, 330, 34, align="c", bold=True, maxw=1000)
    spinner(c, 640, 410, 16, now); text(c, "Waiting for the picture…", 640, 472, 18, a=.6, align="c")


def sleep(c, m, now):
    c.set_source_rgb(.02, .02, .03); c.paint()
    a = .35 + .15 * math.sin(now * 1.5)
    dot(c, 640, 340, 34, "#8fa3c8", a); dot(c, 656, 328, 30, "#050508")
    text(c, "Sleeping", 640, 425, 22, a=a, align="c")


def toast(c, m, now):
    if not m.toast or m.screen in ("controllers", "sleep"): return
    p, t = m.toast; st = p.get("status"); age = now - t
    linking = st == "connecting"
    if not linking and age > 3: return
    k = ease(age / .25) * (1 if linking else 1 - ease((age - 2.7) / .3))
    x = W - 350 * k
    box(c, x + 2, 78, 330, 48, 14, "#000000", .25); shade(c, x, 74, 330, 48, 14, "#363a43", "#262930", .97)
    pad_art(c, p, x + 46, 98, 34, .4 if st == "disconnected" else 1)
    text(c, {"connecting": "Controller connecting…", "connected": "Controller connected"}.get(st, "Controller disconnected"),
         x + 84, 104, 17)
    if linking: spinner(c, x + 308, 98, 8, now)


def content(c, m, now):
    c.save()
    pic = m.picture()
    if pic:                                     # the real screen: no drawings or pop-ups on top
        s = pic.surface()
        c.rectangle(0, 0, W, H); c.clip()
        c.scale(W / s.get_width(), H / s.get_height()); c.set_source_surface(s); c.paint(); c.restore()
        return
    {"home": home if m.sketch else starting, "controllers": controllers, "game": game, "sleep": sleep}[m.screen](c, m, now)
    fade = 1 - clamp((now - m.screen_t) / .25)
    if fade > 0: c.set_source_rgba(0, 0, 0, fade); c.paint()
    toast(c, m, now); c.restore()


# ---------- dock ----------
def console(c, m, y, lit):
    x, w, h = CONSOLE
    jw = h * .335
    l, r = m.joycons()
    joycon(c, x, y, h, l, True); joycon(c, x + w - jw, y, h, r, False)
    bx, bw = x + jw, w - 2 * jw
    shade(c, bx, y, bw, h, 5, "#3a3d44", "#1b1d21"); box(c, bx + 3, y + 3, bw - 6, h - 6, 5, "#0b0c0e")
    sw, sh = 372, 209
    sx, sy = bx + (bw - sw) / 2, y + (h - sh) / 2
    shade(c, sx, sy, sw, sh, 1, "#31405a" if lit else "#101216", "#1a2333" if lit else "#090a0c")
    c.save(); c.rectangle(sx, sy, sw, sh); c.clip()               # soft reflection on the glass
    c.move_to(sx + sw * .55, sy); c.line_to(sx + sw, sy); c.line_to(sx + sw, sy + sh); c.line_to(sx + sw * .8, sy + sh); c.close_path()
    c.set_source_rgba(1, 1, 1, .035); c.fill(); c.restore()


def dock_scene(c, m, now, words=True):
    backdrop(c)
    white = LOOK["dock"] == "white"
    light = SCENES.get(LOOK["backdrop"], SCENES["midnight"])[2]
    t = clamp((now - m.dock_t) / SLIDE)
    hit = CLICK_AT / SLIDE
    k = min(1, t / hit) ** 2 if m.docked else 1 - ease(t)
    after = clamp((t - hit) / (1 - hit))
    bounce = 6 * math.sin(after * math.pi) if m.docked else 0
    on = m.docked and t >= hit
    glow(c, 640, 400, 620, light, .20 + (.22 * (1 - after) + .06 if on else 0), .62)
    glow(c, 640, 592, 420, "#000000", .75, .10)                    # shadow on the table
    x, y, w, h = 402, 300, 476, 288
    shade(c, x + 10, y - 16, w - 20, 60, 14, "#1d1f24", "#0c0d0f")   # back wall and slot
    if k > 0: console(c, m, lerp(-330 + area[1], REST_Y, k) - bounce, on)
    shade(c, x, y, w, h, 22, *(("#f4f5f7", "#c9cdd4") if white else ("#34373f", "#1b1d21")))
    box(c, x + 1, y + 1, w - 2, h - 2, 21, stroke="#ffffff", a=.05, lw=1.5)
    mark = "#aeb3bc" if white else "#4a4e57"
    c.set_source_rgba(1, 1, 1, .8 if white else .16); c.rectangle(x + 22, y + .5, w - 44, 1.5); c.fill()
    box(c, 604, 424, 72, 40, 10, stroke=mark, lw=3); box(c, 612, 432, 56, 24, 4, stroke=mark, lw=2)   # plain console mark
    if on: glow(c, 846, 560, 26 + 34 * (1 - after), "#6dff8f", .55)
    dot(c, 846, 560, 4, "#7dffa0" if on else "#9ba1ab" if white else "#3f434b")
    if words and not m.docked: idle_text(c, m, now, ease((t - .75) / .25))


def idle_text(c, m, now, fade=1.0):
    if fade > 0:
        head = "Dock your Switch" if m.linked else "Looking for your Switch…"
        sub = f"Connected  ·  Battery {m.battery}%" if m.linked else m.hint
        tw = text(c, head, 640, 176, 27, a=fade * .95, align="c", bold=True)
        if m.linked: dot(c, 640 - tw / 2 - 22, 167, 5.5, "#4bd37b", fade)
        else: spinner(c, 640 - tw / 2 - 28, 167, 10, now, fade)
        text(c, sub, 640, 212, 17, a=fade * .6, align="c")


def fit(c, w, h):
    """Centre the canvas in the window. Backgrounds may paint past its edges."""
    global area
    s = min(w / W, h / H)
    area = (-(w / s - W) / 2, -(h / s - H) / 2, w / s, h / s)
    c.translate((w - W * s) / 2, (h - H * s) / 2); c.scale(s, s)


def idle(c, w, h, m):
    """The empty dock without its text, which never moves."""
    fit(c, w, h); dock_scene(c, m, m.dock_t + 99, words=False)


def blurred(pic):
    """A soft, dark version of a picture, small enough to draw quickly."""
    s = pic.surface()
    im = Image.frombuffer("RGB", (s.get_width(), s.get_height()), bytes(s.get_data()), "raw", "BGRX", s.get_stride(), 1)
    im = im.resize((96, 54), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(5)).resize((640, 360), Image.Resampling.BICUBIC).point(lambda v: int(v * .42 + 6))
    return cairo.ImageSurface.create_for_data(bytearray(im.convert("RGBA").tobytes("raw", "BGRA")), cairo.FORMAT_RGB24, 640, 360, 640 * 4)


def render(c, w, h, m, now=None):
    now = m.clock() if now is None else now
    c.set_source_rgb(0, 0, 0); c.paint()
    fit(c, w, h)
    z = ease((now - m.dock_t - SLIDE) / ZOOM) if m.docked else 0
    if z < 1: dock_scene(c, m, now)
    if z <= 0: return
    if z >= 1: content(c, m, now); return
    sc = lerp(.30, 1, z)                            # the picture rises out of the dock and fills the window
    x, y, r = (W - W * sc) / 2, lerp(210, 0, z), lerp(26, 0, z)
    c.set_source_rgba(0, 0, 0, .45 * z); c.paint()
    c.push_group()
    glow(c, 640, y + H * sc / 2, W * sc * .75, "#000000", .5, .62)
    path(c, x, y, W * sc, H * sc, r); c.clip()
    c.translate(x, y); c.scale(sc, sc); content(c, m, now)
    c.pop_group_to_source(); c.paint_with_alpha(min(1, z * 3))
