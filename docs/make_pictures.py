#!/usr/bin/env python3
"""Makes the README's banner and GIFs from the app's own drawing code. The game in them is made up. Needs ffmpeg and rsvg."""
import math, os, subprocess, sys, tempfile
import cairo
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import screens as sc
from gi.repository import Pango, PangoCairo

FPS = 25
TEAL, VIOLET = "#35e0c2", "#7b5cff"
sc.PAIRS["docs"] = (TEAL, VIOLET)


class Game:
    """A made-up little game: a cube hopping over hills at dusk."""
    def __init__(self): self.t = 0
    def surface(self):
        im = cairo.ImageSurface(cairo.FORMAT_RGB24, 1280, 720); c = cairo.Context(im); t = self.t
        g = cairo.LinearGradient(0, 0, 0, 560)
        for k, h in ((0, "#1b1446"), (.5, "#6a3a8c"), (.8, "#e8728a"), (1, "#ffc48a")): g.add_color_stop_rgba(k, *sc.rgb(h))
        c.set_source(g); c.paint()
        for i in range(46): sc.dot(c, i * 397 % 1280, i * 211 % 300, 1.2 + i % 3 * .6, "#ffffff", .35 + .3 * math.sin(i))
        sc.glow(c, 880, 400, 330, "#ffd9a0", .55); sc.dot(c, 880, 400, 74, "#fff0cf")
        for col, base, high, speed, n in (("#7a4a94", 440, 80, 14, 1.3), ("#4c3277", 510, 66, 34, 1.9), ("#2b2054", 590, 40, 80, 2.6)):
            c.move_to(0, 720)
            for x in range(0, 1290, 8):
                u = (x + t * speed) / 1280 * math.tau * n
                c.line_to(x, base - high * (.6 * math.sin(u) + .4 * math.sin(u * 2.3 + 1)))
            c.line_to(1280, 720); c.close_path(); c.set_source_rgba(*sc.rgb(col)); c.fill()
        sc.box(c, -30, 640, 1340, 100, 0, "#171235"); sc.box(c, -30, 640, 1340, 7, 0, TEAL)
        for i in range(-1, 6):
            x = i * 260 + 200 - t * 230 % 260
            sc.dot(c, x + 130, 520, 15, "#ffd75e"); sc.dot(c, x + 130, 520, 8, "#fff1b8")
        hop = abs(math.sin(t * 2.78)); y = 640 - 62 - 150 * hop
        sc.glow(c, 360, 644, 60 - 25 * hop, "#000000", .5, .15)
        c.save(); c.translate(360, y + 31); c.rotate(math.sin(t * 2.78) * .22)
        sc.shade(c, -31, -31, 62, 62, 14, "#8ff5e0", TEAL); sc.dot(c, 6, -5, 6, "#171235"); sc.dot(c, 22, -5, 6, "#171235"); c.restore()
        sc.box(c, 40, 34, 190, 50, 25, "#000000", .35); sc.dot(c, 68, 59, 12, "#ffd75e"); sc.text(c, f"× {12 + int(t * .9)}", 92, 68, 26, bold=True)
        return im


def gif(name, frames, w=800, h=450):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-vf",
        "split[a][b];[a]palettegen=stats_mode=diff:max_colors=240[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", os.path.join(HERE, name)], stdin=subprocess.PIPE)
    for im in frames: im.flush(); p.stdin.write(im.get_data())
    p.stdin.close(); p.wait()


def canvas(w=800, h=450): im = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h); return im, cairo.Context(im)


def model():
    m = sc.Model(lambda: m.now); m.now = 0.0; m.linked, m.battery = True, 84
    return m


def docking():
    sc.LOOK.update(backdrop="ocean", joycons="docs", dock="black")
    m, game = model(), Game(); dock, off, end = 1.0, 5.9, 7.6
    for i in range(int(end * FPS)):
        t = m.now = i / FPS
        if t >= dock and not m.docked and t < off: m.docked, m.dock_t, m.live = True, dock, game
        if t >= off and m.docked: m.docked, m.dock_t, m.live = False, off, None
        game.t = t; im, c = canvas(); sc.render(c, 800, 450, m, t); yield im


def looks():
    all_ = [("ocean", "docs", "black"), ("plum", ("#ff5fa2", "#ffd75e"), "white"), ("forest", "moss", "black"), ("ember", ("#ff8a1f", "#f2c230"), "white"), ("midnight", "grey", "black"), ("ocean", ("#4bd37b", "#0a84ff"), "white")]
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


def banner():
    W, H = 1600, 520
    im = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); c = cairo.Context(im)
    sc.path(c, 0, 0, W, H, 40); c.clip()
    g = cairo.LinearGradient(0, 0, W, H)
    for k, h in ((0, "#0d1020"), (.6, "#15163a"), (1, "#231a55")): g.add_color_stop_rgba(k, *sc.rgb(h))
    c.set_source(g); c.paint()
    sc.glow(c, 1190, 250, 560, VIOLET, .55, .8); sc.glow(c, 860, 520, 460, TEAL, .28, .7)
    c.save(); c.translate(1185, 40); game = Game(); game.t = 1.45       # the picture rising out of the dock
    s = .36; x, y = -1280 * s / 2, 22
    sc.glow(c, 0, 380, 330, "#000000", .7, .16)
    c.save(); sc.path(c, x - 7, y - 7, 1280 * s + 14, 720 * s + 14, 26); c.set_source_rgba(*sc.rgb("#0a0b12")); c.fill()
    sc.path(c, x, y, 1280 * s, 720 * s, 20); c.clip(); c.translate(x, y); c.scale(s, s); c.set_source_surface(game.surface()); c.paint(); c.restore()
    sc.shade(c, -165, 318, 330, 92, 22, "#f4f5fb", "#bfc4d8"); sc.box(c, -60, 354, 120, 10, 5, "#1a1c2c"); sc.dot(c, 138, 388, 4.5, "#2fd07a"); c.restore()
    png = tempfile.mktemp(suffix=".png"); subprocess.run(["rsvg-convert", "-w", "116", os.path.join(os.path.dirname(HERE), "icons", "dockview.svg"), "-o", png], check=True)
    c.set_source_surface(cairo.ImageSurface.create_from_png(png), 88, 92); c.paint(); os.remove(png)
    def words(s, x, y, size, weight, col, a=1):
        lay = PangoCairo.create_layout(c); f = Pango.FontDescription("Rubik, Noto Sans"); f.set_absolute_size(size * Pango.SCALE); f.set_weight(weight)
        lay.set_font_description(f); lay.set_text(s, -1); c.move_to(x, y - lay.get_baseline() / Pango.SCALE); c.set_source_rgba(*sc.rgb(col, a)); PangoCairo.show_layout(c, lay); c.new_path()
    words("DockView", 90, 316, 104, Pango.Weight.BOLD, "#ffffff"); words("Dock your console. See it on your PC.", 95, 374, 34, Pango.Weight.NORMAL, "#ffffff", .85)
    words("No capture card  ·  Linux  ·  Open source", 95, 424, 24, Pango.Weight.NORMAL, TEAL)
    im.write_to_png(os.path.join(HERE, "banner.png"))


if __name__ == "__main__": banner(); gif("docking.gif", docking()); gif("looks.gif", looks())
