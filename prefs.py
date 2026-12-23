"""The settings dialog."""
import json, threading
import gi
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk
import link
import settings as st
from discord import APP_ID, fetch, webhook
from system import DATA, FLATPAK, LINUX, show_folder

KEYS = [("Fullscreen", "F"), ("Mute", "M"), ("Volume", "↑  ↓"), ("Screenshot", "P"), ("Smooth or sharp games", "T"), ("Settings", ","), ("Quit", "Q")]


def rgba(h): c = Gdk.RGBA(); c.parse(h); return c


class Prefs(Adw.PreferencesDialog):
    def __init__(self, app):
        super().__init__(title="Settings", content_width=600, content_height=620)
        self.app, self.s, self.busy = app, app.s, False
        self.closed = False
        self.connect("closed", lambda *_: setattr(self, "closed", True))
        self.sync, self.first = {}, self.switch_page()            # sync: key -> show its value, when it changed elsewhere
        self.add(self.first); self.add(self.picture_page()); self.add(self.look_page()); self.add(self.window_page())
        self.live(); GLib.timeout_add(1000, self.live)

    # ---------- small builders ----------
    def page(self, title, icon, *groups):
        p = Adw.PreferencesPage(title=title, icon_name=icon)
        for g in groups: p.add(g)
        return p

    def group(self, title, *rows, about=""):
        g = Adw.PreferencesGroup(title=title, description=about)
        for r in rows: g.add(r)
        return g

    def toggle(self, key, title, sub=""):
        r = Adw.SwitchRow(title=title, subtitle=sub, active=self.s[key])
        r.connect("notify::active", lambda r, _: self.app.change(key, r.get_active()))
        self.sync[key] = r.set_active
        return r

    def choice(self, key, title, sub=""):
        names = list(st.CHOICES[key])
        r = Adw.ComboRow(title=title, subtitle=sub, model=Gtk.StringList.new(list(st.CHOICES[key].values())), selected=names.index(self.s[key]))
        r.connect("notify::selected", lambda r, _: self.app.change(key, names[r.get_selected()]))
        self.sync[key] = lambda v: r.set_selected(names.index(v))
        return r

    # ---------- pages ----------
    def switch_page(self):
        self.status = Adw.ActionRow(title="Status"); self.lamp = Gtk.Label(label="●"); self.status.add_prefix(self.lamp)
        self.rows = {k: self.entry(k, t) for k, t in (("lan", "Docked address (LAN)"), ("wifi", "Handheld address (Wi-Fi)"))}
        self.test = self.action("Test both addresses", "Checks whether your Switch answers", "Test", self.do_test)
        self.find = self.action("Find my Switch", "Looks through your home network, if its address changed", "Search", self.do_find)
        return self.page("Switch", "network-wired-symbolic", self.group("", self.status),
            self.group("Addresses", *self.rows.values(), about="Shown on your Switch under System Settings → Internet → Connection Status. One is enough if you only use one."),
            self.group("", self.test, self.find, *([] if LINUX and not FLATPAK else [self.action("Key for your Switch", "key.txt goes on the SD card, into config/dockview", "Show", lambda: show_folder(DATA))])))

    def entry(self, key, title):
        r = Adw.EntryRow(title=title, text=self.s[key], show_apply_button=True, input_purpose=Gtk.InputPurpose.FREE_FORM)
        r.connect("changed", lambda r: r.remove_css_class("error"))
        r.connect("apply", lambda r: self.set_address(key, r))
        return r

    def hook_row(self):
        r = Adw.PasswordEntryRow(title="Webhook link for icons (optional)", text=self.s["discord_icons"], show_apply_button=True)
        r.connect("changed", lambda r: r.remove_css_class("error"))
        r.connect("apply", self.set_hook)
        return r

    def set_hook(self, row):
        link = webhook(row.get_text())
        if link is None: row.add_css_class("error"); self.say("That is not a webhook link. It starts with https://discord.com/api/webhooks/"); return
        if not link: self.app.change("discord_icons", ""); self.say("Webhook removed"); return
        def look():
            try: json.loads(fetch(link))["id"]; bad = None
            except (OSError, ValueError, KeyError, TypeError) as e: bad = "Discord does not know this webhook" if getattr(e, "code", 0) in (401, 404) else "Could not reach Discord, try again"
            GLib.idle_add(done, bad)
        def done(bad):
            if not bad: self.app.change("discord_icons", link)
            if self.closed: return
            if bad: row.add_css_class("error")
            self.say(bad or "Webhook works, saved")
        threading.Thread(target=look, daemon=True).start()

    def action(self, title, sub, label, act):
        r = Adw.ActionRow(title=title, subtitle=sub); r.button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
        r.button.connect("clicked", lambda *_: act()); r.add_suffix(r.button); r.set_activatable_widget(r.button)
        return r

    def picture_page(self):
        games = Adw.ComboRow(title="Games", subtitle="Sharp shows clean pictures, but fewer per second",
                             model=Gtk.StringList.new(["Smooth video", "Sharp pictures"]), selected=int(self.s["sharp"]))
        games.connect("notify::selected", lambda r, _: self.app.change("sharp", r.get_selected() == 1))
        self.sync["sharp"] = lambda v: games.set_selected(int(v))
        return self.page("Picture", "video-display-symbolic",
            self.group("Picture", games, *([self.toggle("ai", "AI upscaling", "Cleaner edges in 1080p. Uses your graphics card")] if LINUX else []),
                       self.toggle("ambient", "Fill empty edges", "Soft glow of the picture instead of black bars")),
            self.group("Sound", self.toggle("menu_sound", "Home screen sound"), self.choice("menu_boost", "Home screen volume", "The menus are much quieter than games")))

    def look_page(self):
        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, margin_top=10, margin_bottom=10); first, swatches = None, {}
        self.sync["accent"] = lambda v: swatches[v].set_active(True) if v in swatches else None
        for h in st.ACCENTS:
            b = Gtk.ToggleButton(active=self.s["accent"] == h, tooltip_text=h, valign=Gtk.Align.CENTER); b.add_css_class("swatch"); b.add_css_class("s" + h[1:])
            b.update_property([Gtk.AccessibleProperty.LABEL], ["Accent colour " + h])
            if first: b.set_group(first)
            first = first or b
            swatches[h] = b
            b.connect("toggled", lambda b, h=h: b.get_active() and self.accent(h)); box.append(b)
        own = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title="Accent colour"), rgba=rgba(self.s["accent"]), valign=Gtk.Align.CENTER, tooltip_text="Your own colour")
        own.connect("notify::rgba", lambda b, _: self.own_accent(b.get_rgba())); box.append(own); self.own = own
        row = Adw.ActionRow(title="Accent colour"); row.add_suffix(box)
        return self.page("Look", "applications-graphics-symbolic", self.group("Colours", row, self.choice("backdrop", "Background", "Behind the dock")),
            self.group("Dock", self.choice("joycons", "Joy-Con colours"), self.choice("dock", "Dock")),
            self.group("Controls", self.choice("bar_hide", "Hide controls after")))

    def accent(self, h):
        self.app.change("accent", h)
        if not self.own.get_rgba().equal(rgba(h)): self.own.set_rgba(rgba(h))

    def own_accent(self, c): self.app.change("accent", "#%02x%02x%02x" % tuple(round(v * 255) for v in (c.red, c.green, c.blue)))

    def window_page(self):
        keys = []
        for name, k in KEYS:
            r = Adw.ActionRow(title=name); l = Gtk.Label(label=k); l.add_css_class("dim-label"); r.add_suffix(l); keys.append(r)
        reset = self.action("Reset all settings", "Keeps your Switch's addresses and the webhook", "Reset", self.do_reset); reset.button.add_css_class("destructive-action")
        return self.page("Window", "preferences-system-symbolic",
            self.group("Window", self.toggle("start_full", "Open in fullscreen"), self.toggle("dock_full", "Fullscreen when docked", "And back to a window when you undock"),
                       self.toggle("hide_undocked", "Hide while undocked", "Comes back when you dock")),
            self.group("Docking", self.toggle("animation", "Docking animation"), self.toggle("click", "Docking sound")),
            *([self.group("Discord", self.toggle("discord", "Show my game on Discord", "Your friends see what you play while docked. Needs the Discord app"), self.hook_row(),
                about="With a webhook, your profile shows the icons from your Switch, for homebrew too. DockView stores each one as the webhook's picture, so make a new one just for this: Edit Channel → Integrations → Webhooks. Keep the link private.")] if APP_ID else []),
            self.group("Keyboard", *keys), self.group("", reset))

    # ---------- behaviour ----------
    def live(self):
        if self.closed: return False
        m = self.app.m
        ok = m.linked
        self.status.set_title("Connected" if ok else "Not connected")
        self.status.set_subtitle(f"{'Docked' if m.docked else 'Not docked'}  ·  {self.app.link.host}  ·  Battery {m.battery}%" if ok else "Looking for your Switch…" if self.s.hosts() or self.app.fake else "Enter an address below, or search for your Switch")
        self.lamp.remove_css_class("success"); self.lamp.remove_css_class("dim-label"); self.lamp.add_css_class("success" if ok else "dim-label")
        return True

    def set_address(self, key, row):
        a = st.address(row.get_text())
        if a is None: row.add_css_class("error"); self.say("That is not a valid address, like 192.168.1.50"); return False
        other = "wifi" if key == "lan" else "lan"
        if not a and not self.s[other]: row.add_css_class("error"); self.say("Keep at least one address"); return False
        row.remove_css_class("error")
        if row.get_text() != a: row.set_text(a)
        if a != self.s[key]: self.app.change(key, a); self.say("Address saved")
        return True

    def say(self, text): self.add_toast(Adw.Toast(title=text, timeout=3))

    def work(self, row, job, done):
        """Run job on a thread, then done(result) here, unless the dialog was closed."""
        if self.busy: return
        self.busy = True
        for r in (self.test, self.find): r.button.set_sensitive(False)
        def finish(result):
            self.busy = False
            for r in (self.test, self.find): r.button.set_sensitive(True)
            if not self.closed: done(result)
            return False
        def run():
            try: result = job()
            except Exception as e: print("settings:", repr(e), flush=True); result = None
            GLib.idle_add(finish, result)
        threading.Thread(target=run, daemon=True).start()

    def do_test(self):
        typed = {k: st.address(r.get_text()) for k, r in self.rows.items()}
        for k, a in typed.items():
            if a is None: self.rows[k].add_css_class("error")
        todo = {k: a for k, a in typed.items() if a}
        if not todo: self.say("Enter an address first"); return
        self.test.set_subtitle("Testing…")
        def done(got):
            names = {"lan": "LAN", "wifi": "Wi-Fi"}
            self.test.set_subtitle("  ·  ".join(f"{names[k]}: {'answers' if (got or {}).get(k) else 'no answer'}" for k in todo) + ("" if any((got or {}).values()) else "\nIs the Switch awake?"))
        self.work(self.test, lambda: {k: link.probe(a) for k, a in todo.items()}, done)

    def do_find(self):
        self.find.set_subtitle("Searching, this takes a few seconds…")
        def done(found):
            if not found: self.find.set_subtitle("Not found. Is the Switch awake and on the same network?"); return
            words = []
            for host, state in found:
                if host in self.s.hosts(): words.append(f"{host} is already set"); continue
                key = "lan" if state.get("docked") else "wifi"
                self.rows[key].set_text(host); self.set_address(key, self.rows[key]); words.append(f"{host} saved as {'docked' if key == 'lan' else 'handheld'} address")
            self.find.set_subtitle("  ·  ".join(words))
        self.work(self.find, lambda: link.find(self.s.hosts()), done)

    def do_reset(self):
        d = Adw.AlertDialog(heading="Reset all settings?", body="Colours, picture, sound and window settings go back to normal. Your Switch's addresses and the webhook stay.")
        d.add_response("no", "Cancel"); d.add_response("yes", "Reset"); d.set_response_appearance("yes", Adw.ResponseAppearance.DESTRUCTIVE); d.set_close_response("no")
        d.connect("response", lambda _d, r: r == "yes" and (self.app.reset(), self.close())); d.present(self)
