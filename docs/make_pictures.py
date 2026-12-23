#!/usr/bin/env python3
"""Makes the README's banner and GIFs and the link preview from the app's own drawing code. Needs ffmpeg and rsvg.

    make_pictures.py [FOLDER OF RECORDED FRAMES, 25 per second]"""
import os, subprocess, sys, tempfile
import cairo
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import screens as sc
from gi.repository import Pango, PangoCairo

FPS = 25
BLUE, RED = "#0ab9e6", "#ff3c28"


class Game:
    """Gameplay for the pictures: docs/gameplay.jpg, or a folder of numbered recorded frames given on the command line."""
    def __init__(self, folder=None):
        self.files = sorted(os.path.join(folder, f) for f in os.listdir(folder)) if folder else [os.path.join(HERE, "gameplay.jpg")]
        self.t, self.kept = 0, None
    def surface(self):
        f = self.files[max(0, min(len(self.files) - 1, round(self.t * FPS)))]
        if not self.kept or self.kept[0] != f:
            im = Image.open(f).convert("RGBA"); self.kept = f, cairo.ImageSurface.create_for_data(bytearray(im.tobytes("raw", "BGRA")), cairo.FORMAT_RGB24, *im.size, im.width * 4)
        return self.kept[1]


def gif(name, frames, w=800, h=450, small=False):
    # real gameplay makes big files: fewer frames, a smaller picture and less noise
    pre = "fps=50/3,scale=640:-1:flags=lanczos,hqdn3d=3:2:6:6," if small else ""
    pal, dith = ("stats_mode=full:max_colors=200", 5) if small else ("stats_mode=diff:max_colors=240", 4)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-vf",
        f"{pre}split[a][b];[a]palettegen={pal}[p];[b][p]paletteuse=dither=bayer:bayer_scale={dith}:diff_mode=rectangle", os.path.join(HERE, name)], stdin=subprocess.PIPE)
    for im in frames: im.flush(); p.stdin.write(im.get_data())
    p.stdin.close(); p.wait()


def canvas(w=800, h=450): im = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h); return im, cairo.Context(im)


def model():
    m = sc.Model(lambda: m.now); m.now = 0.0; m.linked, m.battery = True, 84
    return m


def docking(folder=None):
    sc.LOOK.update(backdrop="ocean", joycons="neon", dock="black")
    m, game = model(), Game(folder); dock, off, end = 1.0, 5.9, 7.6
    for i in range(int(end * FPS)):
        t = m.now = i / FPS
        if t >= dock and not m.docked and t < off: m.docked, m.dock_t, m.live = True, dock, game
        if t >= off and m.docked: m.docked, m.dock_t, m.live = False, off, None
        game.t = t - dock - sc.SLIDE; im, c = canvas(); sc.render(c, 800, 450, m, t); yield im


def looks():
    all_ = [("ocean", "neon", "black"), ("plum", ("#ff5fa2", "#ffd75e"), "white"), ("forest", "moss", "black"), ("ember", ("#ff8a1f", "#f2c230"), "white"), ("midnight", "grey", "black"), ("ocean", ("#4bd37b", "#0a84ff"), "white")]
    m = model(); m.docked, m.dock_t, stills = True, -9, []
    for back, pair, dock in all_:
        if isinstance(pair, tuple): sc.PAIRS["own"] = pair; pair = "own"
        sc.LOOK.update(backdrop=back, joycons=pair, dock=dock); im, c = canvas(); sc.fit(c, 800, 450); sc.dock_scene(c, m, 99, words=False); stills.append(im)
    hold, fade = 26, 9
    for i, a in enumerate(stills):
        b = stills[(i + 1) % len(stills)]
        for k in range(hold + fade):
            im, c = canvas(); c.set_source_surface(a); c.paint()
            if k >= hold: c.set_source_surface(b); c.paint_with_alpha(sc.ease((k - hold + 1) / (fade + 1)))
            yield im


def backdrop(c, W, H, *glows):
    g = cairo.LinearGradient(0, 0, W, H)
    for k, h in ((0, "#0c0d13"), (.55, "#12141d"), (1, "#171820")): g.add_color_stop_rgba(k, *sc.rgb(h))
    c.set_source(g); c.paint()
    for g in glows: sc.glow(c, *g, .85)


def console(c, cx, top, scale=1.0):                  # the picture rising out of the dock
    c.save(); c.translate(cx, top); c.scale(scale, scale); game = Game()
    s = .36; x, y = -1280 * s / 2, 22
    sc.glow(c, 0, 380, 330, "#000000", .7, .16)
    c.save(); sc.path(c, x - 7, y - 7, 1280 * s + 14, 720 * s + 14, 26); c.set_source_rgba(*sc.rgb("#0a0b12")); c.fill()
    sc.path(c, x, y, 1280 * s, 720 * s, 20); c.clip(); c.translate(x, y); pic = game.surface(); c.scale(1280 * s / pic.get_width(), 720 * s / pic.get_height()); c.set_source_surface(pic); c.get_source().set_filter(cairo.FILTER_BEST); c.paint(); c.restore()
    sc.shade(c, -165, 318, 330, 92, 22, "#f4f5fb", "#bfc4d8"); sc.box(c, -60, 354, 120, 10, 5, "#1a1c2c"); sc.dot(c, 138, 388, 4.5, "#2fd07a"); c.restore()


def icon(c, x, y, size):
    png = tempfile.mktemp(suffix=".png"); subprocess.run(["rsvg-convert", "-w", str(size), os.path.join(os.path.dirname(HERE), "icons", "dockview.svg"), "-o", png], check=True)
    c.set_source_surface(cairo.ImageSurface.create_from_png(png), x, y); c.paint(); os.remove(png)


def words(c, s, x, y, size, weight, col, a=1):
    lay = PangoCairo.create_layout(c); f = Pango.FontDescription("Rubik, Noto Sans"); f.set_absolute_size(size * Pango.SCALE); f.set_weight(weight)
    lay.set_font_description(f); lay.set_text(s, -1); c.move_to(x, y - lay.get_baseline() / Pango.SCALE); c.set_source_rgba(*sc.rgb(col, a)); PangoCairo.show_layout(c, lay); c.new_path()


def banner():
    W, H = 1600, 520
    im = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); c = cairo.Context(im)
    sc.path(c, 0, 0, W, H, 40); c.clip()
    backdrop(c, W, H, (930, 300, 470, BLUE, .42), (1450, 260, 470, RED, .40)); console(c, 1185, 40); icon(c, 88, 92, 116)
    words(c, "DockView", 90, 316, 104, Pango.Weight.BOLD, "#ffffff"); words(c, "Dock your console. See it on your PC.", 95, 374, 34, Pango.Weight.NORMAL, "#ffffff", .85)
    words(c, "No capture card  ·  Linux  ·  Open source", 95, 424, 24, Pango.Weight.NORMAL, BLUE)
    im.write_to_png(os.path.join(HERE, "banner.png"))


def social():
    """The preview when someone posts the link: GitHub, Settings, Social preview. Shown small, so few and big words."""
    im, c = canvas(1280, 640)
    backdrop(c, 1280, 640, (650, 360, 470, BLUE, .46), (1230, 300, 470, RED, .44)); console(c, 925, 56, 1.2); icon(c, 68, 104, 128)
    words(c, "DockView", 70, 356, 104, Pango.Weight.BOLD, "#ffffff")
    words(c, "Dock your console.", 75, 424, 42, Pango.Weight.NORMAL, "#ffffff", .9); words(c, "See it on your PC.", 75, 476, 42, Pango.Weight.NORMAL, "#ffffff", .9)
    words(c, "No capture card needed", 75, 540, 32, Pango.Weight.MEDIUM, BLUE)
    im.flush(); im.write_to_png(os.path.join(HERE, "social-preview.png"))


if __name__ == "__main__": banner(); social(); gif("docking.gif", docking(*sys.argv[1:2]), small=True); gif("looks.gif", looks())
