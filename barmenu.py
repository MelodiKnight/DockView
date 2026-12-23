"""The app's own menu in MacShell's menu bar.

The app describes its menu in a small file; MacShell draws it and sends the chosen entry back through the
app's "menu" action. Entries: l label, k shortcut or value, c ticked, do command, page submenu, off, stay
(keeps the menu open), dot colour, ask (confirm first), sep line."""
import json, os
import settings as st
from discord import APP_ID
from system import FLATPAK, LINUX

FOLDER = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "dockview")
ACCENT_NAMES = dict(zip(st.ACCENTS, ("Blue", "Red", "Green", "Purple", "Orange", "Pink", "Yellow")))
SEP = {"sep": True}
BUTTONS = ("mute", "shot", "full", "settings", "addresses", "test", "find", "reset")


def describe(app):
    s, m = app.s, app.m
    def flip(key, label): return {"l": label, "c": s[key], "do": "flip:" + key, "stay": True}
    def pick(key, names): return [{"l": n, "c": s[key] == v, "do": f"set:{key}={v}", "stay": True} for v, n in names.items()]
    def sub(page, label, value=""): return {"l": label, "k": value, "page": page}
    def named(key): return st.CHOICES[key][s[key]]
    where = ((m.title or "Game") if m.screen == "game" else {"controllers": "Controllers", "sleep": "Sleeping"}.get(m.screen, "Home Screen")) if m.docked else "Not Docked"
    accent = [{"l": n, "c": s["accent"] == h, "do": f"set:accent={h}", "stay": True, "dot": h} for h, n in ACCENT_NAMES.items()]
    if s["accent"] not in ACCENT_NAMES: accent.append({"l": "My Colour", "c": True, "off": True, "dot": s["accent"]})
    return {
        "main": [
            {"l": f"{where}  ·  {m.battery}%{' ⚡' if m.charging else ''}" if m.linked else "Switch Not Connected", "off": True}, SEP,
            {"l": "Settings…", "k": ",", "do": "settings"}, SEP,
            {"l": "Mute", "k": "M", "c": app.muted, "do": "mute"},
            {"l": "Save Screenshot", "k": "P", "do": "shot", "off": not m.docked},
            {"l": "Exit Full Screen" if app.win.is_fullscreen() else "Enter Full Screen", "k": "F", "do": "full"}, SEP,
            sub("games", "Games", "Sharp" if s["sharp"] else "Smooth"), sub("picture", "Picture"), sub("sound", "Home Screen Sound", named("menu_boost") if s["menu_sound"] else "Off"),
            sub("look", "Look"), sub("window", "Window & Docking"), sub("switch", "Switch"), SEP,
            {"l": "Reset All Settings…", "do": "reset", "ask": True}],
        "pages": {
            "games": {"title": "Games", "items": [{"l": "Smooth Video", "c": not s["sharp"], "do": "set:sharp=0", "stay": True}, {"l": "Sharp Pictures", "c": s["sharp"], "do": "set:sharp=1", "stay": True}]},
            "picture": {"title": "Picture", "items": [flip("ai", "AI Upscaling"), flip("ambient", "Fill Empty Edges")]},
            "sound": {"title": "Home Screen Sound", "items": [flip("menu_sound", "Play Sound"), SEP, *pick("menu_boost", st.BOOSTS)]},
            "look": {"title": "Look", "items": [sub("accent", "Accent Colour", ACCENT_NAMES.get(s["accent"], "My Colour")), sub("backdrop", "Background", named("backdrop")),
                sub("joycons", "Joy-Cons", named("joycons")), sub("dock", "Dock", named("dock")), sub("bar_hide", "Hide Controls After", named("bar_hide"))]},
            "accent": {"title": "Accent Colour", "up": "look", "items": accent},
            **{k: {"title": t, "up": "look", "items": pick(k, st.CHOICES[k])} for k, t in (("backdrop", "Background"), ("joycons", "Joy-Con Colours"), ("dock", "Dock"), ("bar_hide", "Hide Controls After"))},
            "window": {"title": "Window & Docking", "items": [flip("start_full", "Open in Full Screen"), flip("dock_full", "Full Screen When Docked"), flip("hide_undocked", "Hide While Undocked"), SEP,
                flip("animation", "Docking Animation"), flip("click", "Docking Sound"), *([SEP, flip("discord", "Show Game on Discord")] if APP_ID else [])]},
            "switch": {"title": "Switch", "items": [{"l": "Docked Address…", "k": s["lan"] or "None", "do": "addresses"}, {"l": "Handheld Address…", "k": s["wifi"] or "None", "do": "addresses"}, SEP,
                {"l": "Test Both Addresses…", "do": "test"}, {"l": "Find My Switch…", "do": "find"}]}}}


class BarMenu:
    def __init__(self, app, folder=FOLDER):
        self.app, self.path, self.last = app, os.path.join(folder, "menu.json"), None

    def publish(self):
        """Tell MacShell what the menu looks like now. Cheap when nothing changed."""
        if not LINUX or FLATPAK: return              # MacShell looks for the normally installed app
        text = json.dumps(describe(self.app), ensure_ascii=False)
        if text == self.last: return
        try:
            os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
            with open(self.path + ".new", "w") as f: f.write(text)
            os.replace(self.path + ".new", self.path); self.last = text
        except OSError as e: print("menu bar:", e, flush=True); self.last = text

    def close(self):
        try: os.remove(self.path)
        except OSError: pass

    def run(self, command):
        """Do what was chosen. Anything unknown is ignored."""
        app, (what, _, rest) = self.app, command.partition(":")
        if what == "flip" and type(st.DEFAULTS.get(rest)) is bool: app.change(rest, not app.s[rest])
        elif what == "set":
            key, _, value = rest.partition("=")
            if key == "sharp" and value in ("0", "1"): app.change(key, value == "1")
            elif key == "accent" or key in st.CHOICES: app.change(key, value)
        elif command == "mute": app.toggle_mute()
        elif command == "shot": app.screenshot()
        elif command == "full": app.toggle_full()
        elif command == "settings": app.open_settings()
        elif command == "reset": app.reset(); app.tell("Settings are back to normal")
        elif command in ("addresses", "test", "find"):
            app.open_settings(); app.prefs.set_visible_page(app.prefs.first)
            if command == "test": app.prefs.do_test()
            elif command == "find": app.prefs.do_find()
        self.publish()
