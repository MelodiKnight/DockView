"""Shows the game you play on your Discord profile, through the Discord app on this computer. Off unless you turn it on."""
import itertools, json, os, struct, sys, threading, time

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


def activity(game, since, below=False):
    """The game itself is the title. below: under our own name instead, for a Discord that does not take the title."""
    if not game: return None
    game = game[:128].ljust(2)
    return {"type": 0, **({"details": game, "status_display_type": 2} if below else {"name": game}), "timestamps": {"start": int(since * 1000)}, "instance": False}


class Discord(threading.Thread):
    def __init__(self, app_id=None):
        super().__init__(daemon=True)
        self.app_id, self.want, self.since, self.change, self.said, self.shown = app_id or APP_ID, "", 0.0, threading.Event(), None, None
        self.count, self.running = itertools.count(1), False

    def show(self, game):
        """The game being played, or "" for nothing. Returns at once."""
        if game == self.want: return
        self.want, self.since = game, time.time(); self.change.set()
        if game and self.app_id and not self.running: self.running = True; self.start()

    def send(self, line, game):
        def put(below): return line.ask(1, {"cmd": "SET_ACTIVITY", "nonce": str(next(self.count)), "args": {"pid": os.getpid(), "activity": activity(game, self.since, below)}})
        if (put(False).get("data") or {}).get("name") != game[:128].ljust(2) and game: put(True)

    def run(self):
        line = None
        while True:
            self.change.wait(None if self.shown == self.want else 15); self.change.clear()
            game = self.want
            if game == self.shown: continue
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
