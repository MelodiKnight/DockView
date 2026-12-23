"""Shows the game you play on your Discord profile, through the Discord app on this computer. Off unless you turn it on."""
import base64, hashlib, itertools, json, os, re, struct, sys, threading, time, urllib.error, urllib.request

APP_ID = os.environ.get("DOCKVIEW_DISCORD_ID", "1585396236863938602")       # the number of the application at discord.com/developers; it is not a secret
EVERY = 5                                                # Discord does not want changes more often
FOLDERS = ("", "app/com.discordapp.Discord", "snap.discord", ".flatpak/dev.vencord.Vesktop/xdg-run")


def places():
    for i in range(10):
        if sys.platform == "win32": yield rf"\\.\pipe\discord-ipc-{i}"; continue
        for base in dict.fromkeys(filter(None, (os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")))): yield from (os.path.join(base, f, f"discord-ipc-{i}") for f in FOLDERS)
        yield f"/tmp/discord-ipc-{i}"


class Line:
    """The connection to Discord: every message is a kind, a length and JSON, and gets an answer."""
    def __init__(self, app_id):
        for path in places():
            try:
                if sys.platform == "win32": f = open(path, "r+b", buffering=0); self.write, self.read, self.close = f.write, f.read, f.close
                else:
                    import socket
                    s = socket.socket(socket.AF_UNIX); s.settimeout(5)
                    try: s.connect(path)
                    except OSError: s.close(); raise
                    self.write, self.read, self.close = s.sendall, s.recv, s.close
                break
            except OSError: continue
        else: raise OSError("Discord is not open")
        try:
            if self.ask(0, {"v": 1, "client_id": app_id}).get("evt") != "READY": raise OSError("Discord did not get ready")
        except BaseException: self.close(); raise

    def take(self, n):
        out = b""
        while len(out) < n:
            part = self.read(n - len(out))
            if not part: raise OSError("Discord closed")
            out += part
        return out

    def ask(self, kind, what):
        data = json.dumps(what).encode(); self.write(struct.pack("<II", kind, len(data)) + data)
        while True:
            kind, size = struct.unpack("<II", self.take(8))
            if size > 1 << 20: raise OSError("strange answer from Discord")
            data = self.take(size)
            if kind == 3: self.write(struct.pack("<II", 4, size) + data); continue      # it only asks if we are still here
            got = json.loads(data)
            if kind == 2 or got.get("evt") == "ERROR": raise OSError(f"Discord: {(got.get('data') or got).get('message')}")
            return got


SWITCH = "https://raw.githubusercontent.com/MelodiKnight/dockview/main/data/switch-icons.json"       # the icons games have on the console, see data/make_icons.py
ESHOP = "https://img-eshop.cdn.nintendo.net/i/{}.jpg"
LIST = "https://discord.com/api/v9/applications/detectable"      # every game Discord knows, for the few that are not in there
PICTURE = "https://cdn.discordapp.com/app-icons/{}/{}.png?size=512"


def plain(name): return "".join(c for c in name.casefold().replace("&", "and") if c.isalnum())


def fetch(url, body=None, headers={}):
    import ssl
    safe = ssl.create_default_context()
    try: import certifi; safe.load_verify_locations(certifi.where())         # packaged apps on macOS bring their own
    except ImportError: pass
    with urllib.request.urlopen(urllib.request.Request(url, body, {"User-Agent": "game-activity/1.0", **headers}), timeout=15, context=safe) as f: return f.read()


class Pictures:
    """The icon of a game from public lists, for when the Switch's own can't be used. The whole lists are fetched about once a week, so nobody learns which game was looked up."""
    WEEK = 7 * 86400

    def __init__(self, folder): self.path, self.known, self.tried = os.path.join(folder, "game-icons.json"), None, -1e9

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f: self.known = json.load(f)
            return time.time() - os.path.getmtime(self.path) < self.WEEK
        except (OSError, ValueError): return False

    def fetch(self):
        known, failed = {}, None
        try:
            got = json.loads(fetch(SWITCH)); links = [ESHOP.format(base64.b64decode(i + "=").hex()) for i in got["icons"]]
            known = {name: links[n] for name, n in got["names"].items()}
        except Exception as e: failed = e
        try:
            for g in json.loads(fetch(LIST)):
                pic = g.get("cover_image_hash") or g.get("icon_hash")       # many icons are tiny
                if pic: known.setdefault(plain(g["name"]), PICTURE.format(g["id"], pic))
        except Exception as e: failed = failed or e
        if not known: raise failed
        with open(self.path + ".new", "w", encoding="utf-8") as f: json.dump(known, f, separators=(",", ":"), ensure_ascii=False)
        os.replace(self.path + ".new", self.path); self.known = known

    def of(self, game):
        if self.known is None or time.monotonic() - self.tried > self.WEEK:
            if not self.load() and time.monotonic() - self.tried > 3600:
                self.tried = time.monotonic()
                try: self.fetch()
                except Exception as e: print("discord: no game pictures:", e, flush=True)
        return (self.known or {}).get(plain(game))


def webhook(text):
    """A clean webhook link, "" for empty, or None if it is not one. Whoever has the link can post there, so it is never printed."""
    text = str(text).strip()
    if not text: return ""
    m = re.fullmatch(r"https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/(?:v\d+/)?webhooks/(\d{5,25})/([\w-]{20,120})/?", text, re.ASCII)
    return f"https://discord.com/api/webhooks/{m[1]}/{m[2]}" if m else None


class Icons:
    """The console's own icon for whatever is running, homebrew too. Discord only takes links, so each icon is posted once
    to a channel of the user, through a webhook. Links to pictures there end after a day; asking for the message gives a new one."""
    def __init__(self, folder, ask):
        self.path, self.ask, self.hook = os.path.join(folder, "sent-icons.json"), ask, ""       # ask: app id -> JPEG
        self.data = {"hook": "", "sent": {}, "apps": {}}                    # sent: picture -> message, link. apps: app id -> picture
        try:
            with open(self.path, encoding="utf-8") as f: got = json.load(f)
            if isinstance(got["hook"], str) and all(len(v) == 2 for v in got["sent"].values()) and isinstance(got["apps"], dict): self.data = got
        except (OSError, ValueError, TypeError, KeyError, AttributeError): pass

    def save(self):
        try:
            with open(self.path + ".new", "w", encoding="utf-8") as f: json.dump(self.data, f)
            os.replace(self.path + ".new", self.path)
        except OSError: pass

    @staticmethod
    def link(message):
        try: return str(message["id"]), str(message["attachments"][0]["url"])
        except (KeyError, IndexError, TypeError): raise OSError("strange answer about the icon")

    @staticmethod
    def lasts(url):
        """Whether the link still works for an hour. The end is in the link, as a hexadecimal time."""
        m = re.search(r"[?&]ex=([0-9a-f]+)", url)
        return bool(m) and int(m[1], 16) > time.time() + 3600

    def send(self, hook, game, jpeg):
        line = "----" + hashlib.sha256(jpeg).hexdigest()[:32]
        words = json.dumps({"content": game[:200], "allowed_mentions": {"parse": []}, "flags": 4096})       # no mentions, no notification
        body = (f'--{line}\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n{words}\r\n'
                f'--{line}\r\nContent-Disposition: form-data; name="files[0]"; filename="icon.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode() + jpeg + f"\r\n--{line}--\r\n".encode()
        return self.link(json.loads(fetch(hook + "?wait=true", body, {"Content-Type": "multipart/form-data; boundary=" + line})))

    def of(self, app, game):
        hook = self.hook
        if not (app and self.ask and hook): return None
        place = hook.split("/")[-2]
        if self.data["hook"] != place: self.data = {"hook": place, "sent": {}, "apps": {}}
        for wait in (0, 2, 4):                      # the console is busy while a game starts
            time.sleep(wait)
            try: jpeg = self.ask(app); break
            except (OSError, ValueError) as e: jpeg = None; print("discord: no icon from the Switch:", e, flush=True)
        name = hashlib.sha256(jpeg).hexdigest() if jpeg else self.data["apps"].get(app)
        got = self.data["sent"].get(name)
        if got and self.lasts(got[1]): self.data["apps"][app] = name; return got[1]
        try:
            if got:
                try: got = self.link(json.loads(fetch(f"{hook}/messages/{got[0]}")))
                except urllib.error.HTTPError as e:
                    if e.code != 404: raise
                    got = None                      # someone deleted the message
            if not got and jpeg: got = self.send(hook, game, jpeg)
        except (OSError, ValueError) as e: print("discord: icon not posted:", e, flush=True); return None
        if not got: return None
        self.data["sent"][name] = got; self.data["apps"][app] = name; self.save()
        return got[1]


def activity(game, since, below=False, picture=None):
    """The game itself is the title. below: under our own name instead, for a Discord that does not take the title."""
    if not game: return None
    game = game[:128].ljust(2)
    return {"type": 0, **({"details": game, "status_display_type": 2} if below else {"name": game}), "timestamps": {"start": int(since * 1000)}, **({"assets": {"large_image": picture, "large_text": game}} if picture else {}), "instance": False}


class Discord(threading.Thread):
    def __init__(self, folder, ask=None, app_id=None):
        super().__init__(daemon=True)
        self.pictures, self.icons, self.app = Pictures(folder), Icons(folder, ask), ""
        self.app_id, self.want, self.since, self.change, self.said, self.shown = app_id or APP_ID, "", 0.0, threading.Event(), None, None
        self.count, self.running, self.redo = itertools.count(1), False, False

    def show(self, game, app=""):
        """The game being played and its program id, or "" for nothing. Returns at once."""
        if game == self.want: return
        self.app = app; self.want, self.since = game, time.time(); self.change.set()
        if game and self.app_id and not self.running: self.running = True; self.start()

    def use(self, hook):
        """The webhook for icons, or "" for none."""
        if hook == self.icons.hook: return
        self.icons.hook = hook; self.redo = True; self.change.set()

    def send(self, line, game):
        picture = (self.icons.of(self.app, game) or self.pictures.of(game)) if game else None
        def put(below): return line.ask(1, {"cmd": "SET_ACTIVITY", "nonce": str(next(self.count)), "args": {"pid": os.getpid(), "activity": activity(game, self.since, below, picture)}})
        if (put(False).get("data") or {}).get("name") != game[:128].ljust(2) and game: put(True)

    def run(self):
        line = None
        while True:
            self.change.wait(None if self.shown == self.want else 15); self.change.clear()
            game = self.want
            if game == self.shown and not (self.redo and game): continue
            self.redo = False
            try:
                if game and not line: line = Line(self.app_id)
                if line: self.send(line, game)
                self.shown, self.said = game, None
                if not game and line: line.close(); line = None
            except (OSError, ValueError) as e:       # not open, or closed meanwhile: try again now and then
                if line: line.close(); line = None
                if not game: self.shown = ""
                if str(e) != self.said: self.said = str(e); print("discord:", e, flush=True)
            time.sleep(EVERY)
