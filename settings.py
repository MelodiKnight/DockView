"""The user's choices, kept in settings.json. Wrong or missing values fall back to the defaults."""
import ipaddress, json, os
from discord import webhook
from system import DATA

PATH = os.path.join(DATA, "settings.json")
BACKDROPS = {"home": "My home screen", "midnight": "Midnight", "ocean": "Ocean", "forest": "Forest", "plum": "Plum", "ember": "Ember", "black": "Black"}
JOYCONS = {"auto": "Same as my Switch", "neon": "Neon blue and red", "grey": "Grey", "lime": "Green and pink", "moss": "Green and gold", "accent": "Accent colour"}
DOCKS = {"black": "Black", "white": "White"}
BOOSTS = {"1": "Normal", "2": "Louder", "4": "Loudest"}
HIDES = {"2": "2 seconds", "4": "4 seconds", "8": "8 seconds"}
ACCENTS = ["#0ab9e6", "#ff3c28", "#4bd37b", "#a35be0", "#ff8a1f", "#ff5fa2", "#f2c230"]
DEFAULTS = dict(lan="", wifi="", volume=1.0, sharp=False, ai=True, ambient=True, menu_sound=True, menu_boost="1",
                accent=ACCENTS[0], backdrop="home", joycons="auto", dock="black", bar_hide="2",
                start_full=False, dock_full=False, hide_undocked=False, animation=True, click=True, discord=False, discord_icons="")
CHOICES = dict(backdrop=BACKDROPS, joycons=JOYCONS, dock=DOCKS, menu_boost=BOOSTS, bar_hide=HIDES)


def address(text):
    """A clean IPv4 address, "" for empty, or None if it is not one a Switch could have."""
    text = str(text).strip()
    if not text: return ""
    try: a = ipaddress.IPv4Address(text)
    except ValueError: return None
    return None if a.is_multicast or a.is_unspecified or a.is_reserved or a.is_loopback else str(a)


def valid(key, v):
    want = DEFAULTS[key]
    if key in ("lan", "wifi"): return isinstance(v, str) and address(v) is not None
    if key == "discord_icons": return isinstance(v, str) and webhook(v) is not None
    if key == "volume": return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1
    if key == "accent": return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdef" for c in v[1:].lower())
    if key in CHOICES: return isinstance(v, str) and v in CHOICES[key]
    return type(v) is type(want)


class Settings(dict):
    def __init__(self, path=PATH):
        super().__init__(DEFAULTS)
        self.path = path
        try:
            with open(path) as f: got = json.load(f)
        except (OSError, ValueError): got = {}
        if isinstance(got, dict): self.update({k: v for k, v in got.items() if k in DEFAULTS and valid(k, v)})

    def hosts(self): return list(dict.fromkeys(a for a in (address(self["lan"]), address(self["wifi"])) if a))

    def save(self):
        try:
            with open(os.open(self.path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: json.dump(dict(self), f, indent=1)
            os.replace(self.path + ".new", self.path)
        except OSError as e: print("settings not saved:", e, flush=True)
