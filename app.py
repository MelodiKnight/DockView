#!/usr/bin/env python3
"""DockView: shows your Switch in a window when you dock it."""
import argparse, math, os, shutil, struct, sys, tempfile, time, wave
import ctypes
if sys.platform == "linux": os.environ.setdefault("GSK_RENDERER", "gl")       # measured: half the processor use of the default for video, and no dropped frames
try: _c = ctypes.CDLL(None); _c.mallopt(-3, 32 << 20); _c.mallopt(-1, 256 << 20)       # reuse the 8 MB per picture instead of asking the system each time
except (OSError, AttributeError, TypeError): pass
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("Gdk", "4.0"); gi.require_version("Graphene", "1.0"); gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk
import cairo
from barmenu import BarMenu
import screens
import settings
import system
from picture import Picture
from fake_switch import FakeSwitch
from link import PORT, Link, Pulse, icon
from menus import Menus, Sound, load_key
from stream import Stream
from discord import Discord, webhook
from upscale import Upscaler


def click_file():
    path = os.path.join(tempfile.mkdtemp(prefix="dockview-"), "click.wav")
    with wave.open(path, "wb") as f:
        f.setparams((1, 2, 44100, 0, "NONE", ""))
        for i in range(6000):
            t = i / 44100
            v = math.sin(t * 2 * math.pi * 1900) * math.exp(-t * 160) * .5
            if t > .045: v += math.sin(t * 2 * math.pi * 950) * math.exp(-(t - .045) * 110) * .6
            f.writeframesraw(struct.pack("<h", int(max(-1, min(1, v)) * 30000)))
    return path


FADE = .2
GONE = 1.4                  # seconds; the module speaks at least once a second
MEMORY = os.path.join(system.DATA, "home.jpg")
CSS = """
window.dock { background: #0d0e11; }
.bar { background: rgba(22,24,30,.90); color: #f2f4f8; border-radius: 26px; padding: 8px 10px 8px 20px; margin: 22px;
       box-shadow: 0 10px 34px rgba(0,0,0,.5), inset 0 0 0 1px rgba(255,255,255,.09); }
.bar .name { font-weight: 700; }
.bar .sub { font-size: 12px; opacity: .62; }
.bar .lamp { font-size: 11px; color: #7b818c; margin-right: 11px; }
.bar .lamp.on { color: #4bd37b; }
.bar separator { background: rgba(255,255,255,.13); min-width: 1px; margin: 9px 7px; }
.bar button, .corner { min-width: 40px; min-height: 40px; padding: 0; border-radius: 20px; background: transparent; color: inherit; border: none; box-shadow: none; transition: background 140ms; }
.bar button:hover { background: rgba(255,255,255,.13); }
.bar button:active { background: rgba(255,255,255,.22); }
.bar button.quit:hover { background: #e5484d; color: #fff; }
.bar button:focus-visible, .corner:focus-visible { outline: 2px solid ACCENT; }
.bar scale trough { min-height: 5px; background: rgba(255,255,255,.2); border-radius: 3px; }
.bar scale highlight { background: ACCENT; border-radius: 3px; }
.bar scale slider { min-width: 15px; min-height: 15px; margin: -5px; background: #fff; border-radius: 8px; box-shadow: 0 1px 4px rgba(0,0,0,.4); border: none; }
.corner { background: rgba(22,24,30,.55); color: #f2f4f8; margin: 20px; min-height: 42px; padding: 0 18px; border-radius: 21px; font-weight: 600; box-shadow: inset 0 0 0 1px rgba(255,255,255,.1); }
.corner:hover { background: rgba(60,64,74,.8); }
.note { background: rgba(22,24,30,.92); color: #fff; border-radius: 18px; padding: 10px 20px; margin: 22px; font-weight: 600; box-shadow: 0 6px 24px rgba(0,0,0,.4), inset 0 0 0 1px rgba(255,255,255,.08); }
@define-color accent_bg_color ACCENT; @define-color accent_color ACCENT;
:root, window.dock, window.dock dialog { --accent-bg-color: ACCENT; --accent-color: ACCENT; --dialog-bg-color: #1a1d24; --dialog-fg-color: #f2f4f8; --window-fg-color: #f2f4f8;
  --card-bg-color: rgba(255,255,255,.065); --card-fg-color: #f2f4f8; --popover-bg-color: #272b34; --popover-fg-color: #f2f4f8; --headerbar-bg-color: transparent; --headerbar-fg-color: #f2f4f8; }
window.dock dialog sheet { background: #1a1d24; color: #f2f4f8; border-radius: 20px; box-shadow: 0 20px 60px rgba(0,0,0,.55), inset 0 0 0 1px rgba(255,255,255,.07); }
window.dock dialog headerbar { min-height: 54px; padding: 4px 8px; background: transparent; }
window.dock dialog row { background-color: transparent; }
window.dock dialog list.boxed-list { background: rgba(255,255,255,.06); color: #f2f4f8; }
window.dock dialog row switch { background: rgba(255,255,255,.2); border: none; }
window.dock dialog row switch:checked { background: ACCENT; }
window.dock dialog row switch slider { background: #fff; }
button.swatch { min-width: 24px; min-height: 24px; padding: 0; border-radius: 14px; border: 2px solid transparent; }
button.swatch:checked { box-shadow: 0 0 0 2px var(--window-fg-color); }
""" + "".join("button.swatch.s%s, button.swatch.s%s:checked { background: %s; }\n" % (h[1:], h[1:], h) for h in settings.ACCENTS)


def private_write(path, data):
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f: f.write(data)
    os.replace(path + ".new", path)


class View(Gtk.Widget):
    """Real pictures go straight to the graphics card; everything else is drawn with Cairo. Changes cross-fade."""
    def __init__(self, m, ups):
        super().__init__(hexpand=True, vexpand=True)
        self.ups = ups                               # function: the helpers that can make a glow
        self.m, self.kind, self.shown, self.before, self.fade_t = m, "drawn", None, None, -9.0
        self.ticking = 0; self.connect("map", lambda *_: self.animate())

        self.ambient, self.scene, self.scene_key, self.idle_t, self.live_t = True, None, None, -9.0, -9.0

    def now(self): return self.m.source() if self.m.docked and self.m.settled() else ("drawn", None)

    def resting(self): return not self.m.docked and self.m.clock() - self.m.dock_t > screens.SLIDE + .05

    def tick(self, *_):
        t = self.m.clock()
        if self.resting():                           # only the text moves, and hardly
            if self.m.linked:
                self.queue_draw(); self.ticking = 0; GLib.timeout_add(1000, self.animate); return False
            if t - self.idle_t < .05: return True
            self.idle_t = t
        kind, pic = self.now()
        if not pic or pic is not self.shown or t - max(self.fade_t, self.live_t) < 2 * FADE + .05: self.queue_draw(); return True
        if kind not in ("game", "live"): return True      # the others end by themselves
        self.ticking = 0; return False               # an unchanged picture needs no work; changed() starts it again

    def animate(self):
        if not self.ticking and self.get_mapped(): self.ticking = self.add_tick_callback(self.tick)
        return False

    def changed(self):
        """A new picture or state. Between two video pictures nothing has to run at all."""
        kind, pic = self.now()
        if not (pic and self.shown and kind == self.kind and kind in ("game", "live")): self.animate()
        elif pic is not self.shown: self.queue_draw()

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        area, t = Graphene.Rect().init(0, 0, w, h), self.m.clock()
        for u in self.ups(): u.glow = self.ambient and self.edges(w, h)      # only made when it can be seen
        kind, pic = self.now()
        if kind != self.kind:
            if pic and pic is not self.shown: self.before, self.fade_t = self.shown, t
            if pic and not self.shown: self.live_t = t
            self.kind = kind
        self.shown = pic
        if not pic:
            if self.resting(): self.rest(snap, w, h)
            else: screens.render(snap.append_cairo(area), w, h, self.m)
            return
        k = screens.ease((t - self.fade_t) / FADE)
        black = Gdk.RGBA(); black.parse("black"); snap.append_color(black, area)
        if self.ambient: self.glow(snap, pic, w, h, screens.ease((t - self.live_t) / (2 * FADE)))
        if k < 1 and self.before: self.put(snap, self.before, w, h)
        if k < 1: snap.push_opacity(k)
        self.put(snap, pic, w, h)
        if k < 1: snap.pop()
        else: self.before = None

    def rest(self, snap, w, h):
        """The empty dock: the scene is drawn once, then only the text on top."""
        f = self.get_scale_factor()
        key = (w, h, f, tuple(sorted(screens.LOOK.items())), tuple(self.m.joycons()), id(screens.wall))
        if key != self.scene_key:
            im = cairo.ImageSurface(cairo.FORMAT_RGB24, w * f, h * f); c = cairo.Context(im); c.scale(f, f)
            screens.idle(c, w, h, self.m); im.flush()
            self.scene = Gdk.MemoryTexture.new(w * f, h * f, Gdk.MemoryFormat.B8G8R8X8, GLib.Bytes.new(bytes(im.get_data())), im.get_stride()); self.scene_key = key
        snap.append_texture(self.scene, Graphene.Rect().init(0, 0, w, h))
        s = min(w / screens.W, h / screens.H); top = (h - screens.H * s) / 2 + 130 * s
        c = snap.append_cairo(Graphene.Rect().init(0, top, w, 100 * s)); screens.fit(c, w, h); screens.idle_text(c, self.m, self.m.clock())

    def edges(self, w, h):
        s = min(w / screens.W, h / screens.H)
        return w - screens.W * s >= 3 or h - screens.H * s >= 3

    def glow(self, snap, pic, w, h, k):
        """Fill the empty edges with a soft, dark copy of the picture."""
        s = min(w / screens.W, h / screens.H)
        if not self.edges(w, h) or k <= 0: return
        z = max(w / screens.W, h / screens.H) * 1.08
        if pic.soft:                                 # already blurred, so nearly free
            snap.push_clip(Graphene.Rect().init(0, 0, w, h)); snap.push_opacity(.5 * k)
            snap.append_scaled_texture(pic.soft, Gsk.ScalingFilter.LINEAR, Graphene.Rect().init((w - screens.W * z) / 2, (h - screens.H * z) / 2, screens.W * z, screens.H * z))
            snap.pop(); snap.pop(); return
        snap.push_clip(Graphene.Rect().init(0, 0, w, h)); snap.push_opacity(.5 * k); snap.push_blur(48)
        snap.append_scaled_texture(pic.texture, Gsk.ScalingFilter.TRILINEAR, Graphene.Rect().init((w - screens.W * z) / 2, (h - screens.H * z) / 2, screens.W * z, screens.H * z))
        snap.pop(); snap.pop(); snap.pop()

    def put(self, snap, pic, w, h):
        s = min(w / screens.W, h / screens.H)
        snap.append_scaled_texture(pic.texture, Gsk.ScalingFilter.TRILINEAR if screens.W * s < pic.texture.get_width() / 2 - 1 else Gsk.ScalingFilter.LINEAR,
            Graphene.Rect().init((w - screens.W * s) / 2, (h - screens.H * s) / 2, screens.W * s, screens.H * s))


class Bar(Gtk.Revealer):
    """Controls that appear when the mouse moves and fade away again."""
    def __init__(self, app):
        super().__init__(transition_type=Gtk.RevealerTransitionType.CROSSFADE, transition_duration=180,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self.app, self.timer, self.inside, self.last = app, 0, False, None
        box = Gtk.Box(spacing=3); box.add_css_class("bar")
        self.lamp = Gtk.Label(label="●"); self.lamp.add_css_class("lamp"); box.append(self.lamp)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, margin_end=10)
        self.title = Gtk.Label(ellipsize=3, max_width_chars=24, xalign=0); self.title.add_css_class("name")
        self.sub = Gtk.Label(ellipsize=3, max_width_chars=28, xalign=0); self.sub.add_css_class("sub")
        names.append(self.title); names.append(self.sub); box.append(names); box.append(Gtk.Separator())
        self.mute = self.button(box, "audio-volume-high-symbolic", "Mute (M)", app.toggle_mute)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, .05)
        self.scale.set_size_request(120, -1); self.scale.set_draw_value(False); self.scale.set_tooltip_text("Volume (Up / Down)")
        self.scale.connect("value-changed", lambda s: app.set_volume(s.get_value())); box.append(self.scale); box.append(Gtk.Separator())
        self.full = self.button(box, "view-fullscreen-symbolic", "Fullscreen (F)", app.toggle_full)
        self.button(box, "emblem-system-symbolic", "Settings (,)", app.open_settings)
        if not system.LINUX: self.button(box, "window-minimize-symbolic", "Minimise", lambda: app.win.minimize())
        self.button(box, "window-close-symbolic", "Close (Q)", lambda: app.win.close()).add_css_class("quit")
        self.set_child(box)
        over = Gtk.EventControllerMotion(); over.connect("enter", lambda *_: self.hover(True)); over.connect("leave", lambda *_: self.hover(False))
        self.add_controller(over)

    def button(self, box, icon, tip, act):
        b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER); b.connect("clicked", lambda *_: act()); box.append(b)
        return b

    def hover(self, yes): self.inside = yes; self.wake()

    def moved(self, _c, x, y):
        if self.last != (x, y): self.last = (x, y); self.wake()     # GTK also reports motion when nothing moved

    def show_state(self):
        m = self.app.m
        self.title.set_text((m.title or "Game") if m.docked and m.screen == "game" else {"controllers": "Controllers", "sleep": "Sleeping"}.get(m.screen, "Home screen") if m.docked else "DockView")
        self.sub.set_text(("Docked" if m.docked else "Not docked") + f"  ·  {m.battery}%{' ⚡' if m.charging else ''}" if m.linked else "Not connected")
        (self.lamp.add_css_class if m.linked else self.lamp.remove_css_class)("on")

    def wake(self):
        self.show_state()
        self.set_reveal_child(True); self.app.win.set_cursor(None)
        if self.timer: GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int(self.app.s["bar_hide"]) * 1000 + 300, self.rest)

    def rest(self):
        self.timer = 0
        if self.inside or self.app.prefs: self.wake(); return False
        self.set_reveal_child(False); self.app.win.set_cursor_from_name("none"); return False


class App(Adw.Application):
    def __init__(self, args, saved=None):
        super().__init__(application_id=system.FLATPAK or "local.dockview")
        self.args, self.m, self.win = args, screens.Model(), None
        self.fake = FakeSwitch() if args.demo else None
        self.s, self.prefs, self.link, self.menus, self.sound2 = saved or settings.Settings(), None, None, None, None
        self.discord = Discord(os.path.dirname(MEMORY), None if args.demo else lambda app: icon(self.link.host, load_key(), app)); self.discord.icons.hook = webhook(self.s["discord_icons"]) or ""
        self.up = self.up2 = None                    # AI upscaling of games and menus
        self.stream = Stream(None, self.on_frame); self.stream.on_missing = lambda: self.tell(system.FFMPEG_HELP, 8000)
        self.lost = 0

    def do_activate(self):
        if self.win: self.win.present(); return
        self.hold()                                  # stay alive while the window is hidden
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.area = View(self.m, lambda: [u for u in (self.up, self.up2) if u])
        self.note = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE, halign=Gtk.Align.CENTER, valign=Gtk.Align.START, can_target=False)
        self.note_text = Gtk.Label(); self.note_text.add_css_class("note"); self.note.set_child(self.note_text); self.note_timer = 0
        self.win = Adw.ApplicationWindow(application=self, title="DockView", default_width=1280, default_height=720); self.win.add_css_class("dock")
        if system.LINUX: self.win.set_decorated(False)       # elsewhere this would also take away the edges for resizing
        self.bar = Bar(self)
        over = Gtk.Overlay(); over.set_child(self.area); over.add_overlay(self.bar); over.add_overlay(self.note)
        gear = Gtk.Button(tooltip_text="Settings (,)"); gear.add_css_class("corner"); gear.connect("clicked", lambda *_: self.open_settings())
        gear.set_child(Adw.ButtonContent(icon_name="emblem-system-symbolic", label="Settings"))
        self.corner = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE, halign=Gtk.Align.END, valign=Gtk.Align.START, child=gear, reveal_child=True); over.add_overlay(self.corner)
        handle = Gtk.WindowHandle(); handle.set_child(over); self.win.set_content(handle)     # drag anywhere to move
        moves = Gtk.EventControllerMotion(); moves.connect("motion", self.bar.moved); self.win.add_controller(moves)
        self.win.connect("notify::fullscreened", lambda w, _: self.bar.full.set_icon_name("view-restore-symbolic" if w.is_fullscreen() else "view-fullscreen-symbolic"))
        self.muted, self.volume, self.timed, self.loose = False, float(self.s["volume"]), False, None
        self.bar.scale.set_value(self.volume); self.set_volume(self.volume)
        try:
            with open(MEMORY, "rb") as f: self.m.memory = Picture.jpeg(f.read())
        except OSError: pass
        self.m.sketch = bool(self.fake)
        self.repaint_wall()
        system.on_stop_signal(lambda: (self.win.close(), False)[1])
        self.win.connect("close-request", lambda *_: (self.shutdown_all(), False)[1])
        keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE); keys.connect("key-pressed", self.on_key); self.win.add_controller(keys)
        self.clicker = system.Click()
        self.sound = click_file()
        if self.s["start_full"]: self.win.fullscreen()
        self.win.present()
        hosts, port = (["127.0.0.1"], self.fake.port) if self.fake else (self.args.ip or self.s.hosts(), PORT)
        self.link = Link(hosts, port, lambda s: GLib.idle_add(self.on_state, s, priority=GLib.PRIORITY_DEFAULT),
                         lambda: GLib.idle_add(self.on_lost, priority=GLib.PRIORITY_DEFAULT))       # never behind the drawing, also on a slow computer
        self.link.start()
        self.pulse = Pulse(self.link); self.pulse.start()
        GLib.timeout_add(200, self.unplugged)
        GLib.timeout_add(500, self.watch)
        self.menus = None if self.fake else Menus(lambda: self.link.host, load_key(), self.on_menu)
        self.sound2 = None if self.fake else Sound(lambda: self.link.host, load_key(), self.stream)
        if self.menus: self.menus.start(); self.sound2.start()
        for k in settings.DEFAULTS: self.effect(k)
        self.win.connect("notify::suspended", lambda *_: self.sleep())
        self.barmenu = BarMenu(self) if not self.fake else BarMenu(self, os.path.dirname(self.sound))        # a trial run has its own
        act = Gio.SimpleAction.new("menu", GLib.VariantType.new("s")); act.connect("activate", lambda _a, v: self.barmenu.run(v.get_string())); self.add_action(act)
        self.win.connect("notify::fullscreened", lambda *_: self.barmenu.publish())
        self.barmenu.publish()
        if not hosts: GLib.timeout_add(600, lambda: (self.open_settings(), False)[1])
        GLib.timeout_add(1000, lambda: (self.bar.get_reveal_child() and self.bar.show_state(), self.barmenu.publish(), True)[2])

    # ---------- settings ----------
    def change(self, key, value):
        if not settings.valid(key, value) or self.s[key] == value: return
        self.s[key] = value; self.s.save(); self.effect(key)
        if self.prefs and key in self.prefs.sync: self.prefs.sync[key](value)
        self.barmenu.publish()

    def effect(self, key):
        """Make one setting count, now."""
        v = self.s[key]
        if key in ("lan", "wifi"):
            self.m.hint = "Check that it is awake and on the same network" if self.s.hosts() or self.args.ip or self.fake else "Open Settings and enter its address"
            if not (self.fake or self.args.ip) and self.link.hosts != self.s.hosts() and set(self.link.hosts) != set(self.s.hosts()): self.link.use(self.s.hosts())
        elif key == "accent": self.css.load_from_string(CSS.replace("ACCENT", v)); screens.LOOK["accent"] = v
        elif key in ("backdrop", "joycons", "dock"): screens.LOOK[key] = v
        elif key == "ambient": self.area.ambient = v
        elif key == "animation": self.m.animate = v
        elif key == "sharp": self.m.sharp = v; self.choose()
        elif key == "menu_sound": self.choose()
        elif key == "menu_boost" and self.sound2: self.sound2.boost = float(v)
        elif key == "hide_undocked" and not v: self.win.present()
        elif key == "ai": self.use_ai(v)
        elif key == "discord": self.tell_discord()
        elif key == "discord_icons": self.discord.use(webhook(v) or "")
        self.area.queue_draw(); self.area.animate()

    def sleep(self):
        """On another workspace or covered: no need to enlarge pictures. The sound goes on."""
        for u in (self.up, self.up2):
            if u: u.asleep = self.win.is_suspended()
        self.area.changed()

    def use_ai(self, yes):
        if not self.up:                              # also used without AI: much less work than enlarging on the processor
            self.up, self.up2 = Upscaler(ai=yes), None if self.fake else Upscaler(photo=True, ai=yes)
            self.stream.up = self.up
            if self.menus: self.menus.up = self.up2
        self.up.ai = yes
        if self.up2: self.up2.ai = yes

    def reset(self):
        for k, v in settings.DEFAULTS.items():
            if k not in ("lan", "wifi", "volume", "discord_icons"): self.change(k, v)

    def open_settings(self):
        if self.prefs: return
        from prefs import Prefs                      # only when needed, so the app opens faster
        self.prefs = Prefs(self); self.prefs.connect("closed", lambda *_: setattr(self, "prefs", None))
        self.win.set_cursor(None); self.prefs.present(self.win)

    def repaint_wall(self):
        try: screens.wall = screens.blurred(self.m.memory) if self.m.memory else None
        except (ValueError, TypeError, cairo.Error) as e: print("no home background:", e, flush=True)

    def on_state(self, s):
        self.m.linked = True
        if self.lost: GLib.source_remove(self.lost); self.lost = 0
        was = self.m.docked
        if s.get("docked") is False and "battery" in s: self.loose = self.link.since       # said by the Switch, not guessed here
        self.m.apply(s)
        if self.m.docked and not was:
            self.win.present(); self.corner.set_reveal_child(False)
            if self.s["dock_full"]: self.win.fullscreen()
            GLib.timeout_add(int(screens.CLICK_AT * 1000) if self.s["animation"] else 10, self.click)
        elif was and not self.m.docked:
            self.repaint_wall(); self.corner.set_reveal_child(True)
            if self.s["dock_full"]: self.win.unfullscreen()
            GLib.timeout_add(int(screens.SLIDE * 1000) + 100, self.hide)
        # Connecting takes seconds, so stay connected for as long as a game is open, also while the home menu is in front.
        if self.m.docked and (self.m.screen == "game" or self.m.title): self.stream.go(None if self.fake else f"rtsp://{self.link.host}:6666/")
        else: self.stream.stop()
        if not (self.m.docked and self.m.screen == "game"):
            self.timed = False
            if self.m.frame: self.m.hold, self.m.hold_t, self.m.frame = self.m.frame, self.m.clock(), None
        self.choose(); self.area.changed(); self.tell_discord()
        return False

    def tell_discord(self): self.discord.show(self.m.title if self.s["discord"] and self.m.docked and not self.m.go else "", self.m.app)

    def choose(self):                                # menu pictures are only needed while there is no game video
        game = self.m.screen == "game" and self.m.frame          # the video, which also has the sound of the game
        want = self.m.docked and (self.m.sharp or not game)
        if self.menus: self.menus.want(want); self.sound2.want(self.m.docked and not game and self.s["menu_sound"])
        if not want: self.m.live = None

    def on_menu(self, pic):
        m = self.m
        if m.live and not pic: m.hold, m.hold_t = m.live, m.clock()
        m.live = pic if m.docked and (m.sharp or not (m.screen == "game" and m.frame)) else None
        self.area.changed()
        return False

    def watch(self):
        """Remember the home screen for the next docking, and revive a dead game connection."""
        m = self.m
        if m.docked and m.screen == "game" and m.clock() - m.screen_t > 4: self.stream.check()
        if m.live and m.screen == "home" and m.clock() - m.screen_t > 3 and m.clock() - getattr(self, "saved", -99) > 30:
            self.saved, m.memory = m.clock(), m.live
            try: private_write(MEMORY, self.menus.newest)
            except OSError: pass
        return True

    def set_volume(self, v):
        self.volume = v
        if v > 0: self.muted = False
        self.stream.volume = 0.0 if self.muted else v * v             # squared: sounds more even
        self.bar.mute.set_icon_name("audio-volume-muted-symbolic" if self.muted or v == 0 else "audio-volume-high-symbolic")

    def toggle_mute(self):
        self.muted = not self.muted
        self.stream.volume = 0.0 if self.muted else self.volume ** 2
        self.bar.mute.set_icon_name("audio-volume-muted-symbolic" if self.muted else "audio-volume-high-symbolic")
        self.tell("Muted" if self.muted else "Sound on"); self.barmenu.publish()

    def toggle_sharp(self):
        self.change("sharp", not self.m.sharp); self.bar.wake()
        self.tell("Games: sharper, less smooth" if self.m.sharp else "Games: smooth video")

    def toggle_full(self): (self.win.unfullscreen if self.win.is_fullscreen() else self.win.fullscreen)()

    def screenshot(self):
        pic = self.m.source()[1] if self.m.docked else None
        if not pic or self.m.source()[0] == "memory": self.tell("Nothing to save yet"); return
        folder = os.path.join(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~"), "DockView")
        try:
            os.makedirs(folder, exist_ok=True)
            ok = pic.texture.save_to_png(os.path.join(folder, GLib.DateTime.new_now_local().format("%Y-%m-%d %H-%M-%S.png")))
        except OSError: ok = False
        self.tell("Saved to Pictures / DockView" if ok else "Could not save the screenshot")

    def tell(self, text, ms=1800):
        self.note_text.set_text(text); self.note.set_reveal_child(True)
        if self.note_timer: GLib.source_remove(self.note_timer)
        def done(): self.note_timer = 0; self.note.set_reveal_child(False); return False
        self.note_timer = GLib.timeout_add(ms, done)

    def on_lost(self):
        self.m.linked = False; self.area.changed()
        # Short drops should not look like undocking. Docking can also move the Switch from Wi-Fi to LAN,
        # which takes a while, so wait longer just after docking.
        if not self.lost: self.lost = GLib.timeout_add(30000 if self.moving() else 8000, self.gone); self.lost_t = time.monotonic()
        return False

    def moving(self):
        """Just docked, and still on the connection that saw it undocked: that one dies when LAN takes over from Wi-Fi."""
        return self.m.docked and self.m.clock() - self.m.moved_t < 20 and self.link.since == self.loose

    def unplugged(self):
        """Undocking: neither pings nor the module answer any more. """
        m, t = self.m, time.monotonic()
        if m.docked and not self.moving() and self.pulse.silent() > GONE and t - self.link.answered > GONE:
            print("undocked: no answer", flush=True)
            self.link.drop()
            self.on_state({"docked": False}); m.linked = False
        return True

    def gone(self):
        t = time.monotonic()                         # starting a big game can keep it busy: still there if it answers at all
        if t - self.link.answered < 5 and t - self.lost_t < 60: return True
        self.lost = 0; self.on_state({"docked": False}); self.m.linked = False; return False

    def hide(self):
        if self.s["hide_undocked"] and not (self.m.docked or self.prefs): self.win.set_visible(False)
        return False

    def click(self):
        if self.s["click"]: self.clicker.play(self.sound)
        return False

    def on_frame(self, f):
        if not (self.m.docked and self.m.screen == "game"): return            # leftovers while the menu is in front
        if f and not self.timed: self.timed = True; print(f"game picture after {(self.m.clock() - self.m.screen_t) * 1000:.0f} ms", flush=True)
        self.m.frame = f
        self.choose(); self.area.changed()

    def on_key(self, _c, val, _code, _mods):
        if self.prefs: return False                  # typing an address must not press shortcuts
        k = (Gdk.keyval_name(val) or "").lower()
        if k in ("f11", "f"): self.toggle_full()
        elif k == "escape" and self.win.is_fullscreen(): self.win.unfullscreen()
        elif k == "m": self.toggle_mute()
        elif k == "t": self.toggle_sharp()
        elif k == "p": self.screenshot()
        elif k in ("up", "down"): self.bar.scale.set_value(self.volume + (.1 if k == "up" else -.1)); self.tell(f"Volume {round(self.volume * 100)}%")
        elif k == "comma": self.open_settings()
        elif k == "q": self.win.close()
        elif self.fake: self.fake.press(k)
        else: return False
        return True

    def shutdown_all(self):
        self.s["volume"] = round(self.volume, 3); self.s.save()
        self.barmenu.close(); self.link.stopped.set(); self.stream.stop(); self.up and self.up.close(); self.up2 and self.up2.close(); shutil.rmtree(os.path.dirname(self.sound), ignore_errors=True); self.quit()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--demo", action="store_true", help="use a fake Switch controlled by the keyboard")
    g.add_argument("--ip", nargs="+", metavar="ADDRESS", help="use these addresses this time instead of the ones in the settings")
    ap.add_argument("--keep-open", action="store_true", help=argparse.SUPPRESS)      # now a setting
    ap.add_argument("--selfcheck", metavar="FOLDER", help=argparse.SUPPRESS)                 # for testing builds
    args = ap.parse_args()
    if args.selfcheck:
        sys.modules["app"] = sys.modules["__main__"]
        import selfcheck
        args.demo = True; sys.exit(selfcheck.run(args.selfcheck, args))
    App(args).run([])
