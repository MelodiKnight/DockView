"""Pretends to be the Switch module, so the app can be used without a console."""
import json, socket, threading

GAMES = ["Sky Meadow", "Turbo Karts", "Pixel Quest", "Deep Blue", "Night Market", "Robo Garden"]
KINDS = ["joycon_pair", "pro", "joycon_left", "joycon_right"]


class FakeSwitch:
    def __init__(self, port=0):
        self.lock = threading.RLock()
        self.clients, self.next_id = [], 1
        self.state = dict(docked=False, screen="home", title="", battery=76, charging=False,
                          games=GAMES, selected=0, controllers=[])
        self.srv = socket.create_server(("127.0.0.1", port))
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _accept(self):
        while True:
            try: s, _ = self.srv.accept()
            except OSError: return
            with self.lock: self.clients.append(s)
            self.send()

    def _heartbeat(self):
        tick = threading.Event()
        while not tick.wait(1): self.send()

    def send(self):
        with self.lock:
            data = json.dumps(self.state).encode() + b"\n"
            for s in self.clients[:]:
                try: s.sendall(data)
                except OSError: self.clients.remove(s)

    def set(self, **kw):
        with self.lock: self.state.update(kw)
        self.send()

    def press(self, key):
        s = self.state
        if key == "d": self.set(docked=not s["docked"], charging=not s["docked"])
        elif key == "h": self.set(screen="home", title="")
        elif key == "c": self.set(screen="controllers")
        elif key == "g": self.set(screen="game", title=GAMES[s["selected"]])
        elif key == "s": self.set(screen="sleep")
        elif key in ("left", "right"):
            self.set(selected=(s["selected"] + (1 if key == "right" else -1)) % len(GAMES))
        elif key == "a": self.add_pad()
        elif key == "x" and s["controllers"]: self.set(controllers=s["controllers"][:-1])

    def add_pad(self, delay=2.5):
        with self.lock:
            pads = self.state["controllers"]
            if len(pads) >= 8: return
            used = {p["player"] for p in pads}
            pad = dict(id=self.next_id, type=KINDS[(self.next_id - 1) % 4], status="connecting",
                       player=next(n for n in range(1, 9) if n not in used))
            self.next_id += 1
            self.set(controllers=pads + [pad])
        def done():
            with self.lock:
                self.set(controllers=[{**p, "status": "connected"} if p["id"] == pad["id"] else p
                                      for p in self.state["controllers"]])
        t = threading.Timer(delay, done); t.daemon = True; t.start()
