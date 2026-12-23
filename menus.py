"""Live pictures of the Switch's own menus, from the module. One picture is asked for at a time, so nothing queues up."""
import os, secrets, socket, struct, threading, time
from gi.repository import GLib
from picture import Picture
from stream import CHUNK, Speaker, louder

SOUND_PORT = 6972
PORT, KEY_LEN, BIGGEST = 6971, 32, 1 << 20


def load_key(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "key.txt")):
    """The secret shared with the Switch. Made on first use; the same file goes on the SD card."""
    if not os.path.exists(path):
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: f.write(secrets.token_hex(KEY_LEN // 2))
    with open(path) as f: return f.read().strip()


def exactly(s, n):
    out = bytearray()
    while len(out) < n:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)     # the Switch sends in small steps and waits for each answer
        part = s.recv(n - len(out))
        if not part: raise OSError("closed")
        out += part
    return bytes(out)


class Menus(threading.Thread):
    def __init__(self, host, key, on_picture, port=PORT, up=None):
        super().__init__(daemon=True)
        self.up = up
        self.host, self.key, self.on_picture, self.port = host, key.encode(), on_picture, port   # host is a function
        self.wanted, self.count, self.newest = threading.Event(), 0, None
        self.raw, self.ready = None, threading.Event()
        threading.Thread(target=self._unpack, daemon=True).start()

    def want(self, yes): (self.wanted.set if yes else self.wanted.clear)()

    def run(self):
        while True:
            self.wanted.wait()
            try:
                with socket.create_connection((self.host(), self.port), timeout=2) as s:
                    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    s.settimeout(4)
                    s.sendall(self.key)
                    self._pictures(s)
            except OSError: pass
            self.raw = None; GLib.idle_add(self.on_picture, None)
            if self.wanted.is_set(): time.sleep(1)

    def _unpack(self):                               # always the newest picture; skipped ones are never seen
        last = pic = None
        while True:
            self.ready.wait(); self.ready.clear()
            data = self.raw
            if not data or (self.up and self.up.asleep): continue
            ai = self.up and self.up.ready and (id(self.up), self.up.ai)     # a still menu gets the better picture once the AI is ready
            if (data, ai) != last:
                try: last, pic = (data, ai), Picture.jpeg(data, self.up)
                except OSError: continue
            if self.raw is not None and self.wanted.is_set(): GLib.idle_add(self.on_picture, pic, priority=GLib.PRIORITY_DEFAULT)

    def _pictures(self, s):
        s.sendall(b"pp")                             # one being taken while one is on its way
        failed = 0
        while True:
            t = time.monotonic()
            size = struct.unpack("<I", exactly(s, 4))[0]
            if size > BIGGEST: raise OSError("bad size")
            data = exactly(s, size)
            if not self.wanted.is_set(): return
            failed = 0 if size else failed + 1
            self.newest = data or self.newest
            if failed > 20: return
            time.sleep(max(0, 1 / 30 - (time.monotonic() - t)))
            s.sendall(b"p")                          # the Switch takes the next one while this one is unpacked
            if size:
                self.count += 1
                self.raw = data; self.ready.set()


class Sound(threading.Thread):
    """Sound of the home menu, from the module. SysDVR only has the sound of games."""
    def __init__(self, host, key, stream, port=SOUND_PORT):
        super().__init__(daemon=True)
        self.host, self.key, self.stream, self.port = host, key.encode(), stream, port      # stream holds the volume
        self.wanted, self.count, self.boost = threading.Event(), 0, 1.0

    def want(self, yes): (self.wanted.set if yes else self.wanted.clear)()

    def run(self):
        while True:
            self.wanted.wait()
            speaker = None
            try:
                host = self.host()
                with socket.create_connection((host, self.port), timeout=2) as s:
                    s.settimeout(.5)
                    s.sendall(self.key)
                    rest, heard = b"", time.monotonic()
                    while self.wanted.is_set() and self.host() == host and time.monotonic() - heard < 4:
                        try: data = s.recv(16384)                # docking changes the address, which leaves this one dead
                        except TimeoutError: continue
                        heard = time.monotonic()
                        if not data: break
                        self.count += len(data)
                        speaker = speaker or Speaker()
                        rest += data
                        while len(rest) >= CHUNK: speaker.add(louder(rest[:CHUNK], self.stream.volume * self.boost)); rest = rest[CHUNK:]
            except OSError: pass
            if speaker: speaker.close()
            if self.wanted.is_set(): time.sleep(1)
