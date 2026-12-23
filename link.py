"""Connection to the Switch module: TCP, one JSON object per line. The Switch is the server."""
import concurrent.futures, ipaddress, json, socket, struct, threading, time
from system import Ping

PORT, ICON_PORT = 6970, 6973
CONNECT = 2.0
TIMEOUT = 4.0          # the module sends its state at least once a second


class Link(threading.Thread):
    def __init__(self, hosts, port, on_state, on_lost):
        super().__init__(daemon=True)
        self.hosts, self.port, self.on_state, self.on_lost = list(hosts), port, on_state, on_lost
        self.host = self.hosts[0] if self.hosts else ""      # the address that worked last
        self.answered = 0.0              # when the Switch last showed it is there, even if it refused
        self.since = 0.0                 # when the current connection was made
        self.sock = None
        self.stopped = threading.Event()

    def run(self):
        while not self.stopped.is_set():
            up, hosts = False, self.hosts
            if not hosts: self.stopped.wait(0.3); continue           # nothing set yet
            host = hosts[0]
            try:
                with socket.create_connection((host, self.port), timeout=CONNECT) as s:
                    s.settimeout(TIMEOUT)
                    up, buf, self.host = True, b"", host
                    self.since = self.answered = time.monotonic(); self.sock = s
                    while not self.stopped.is_set():
                        data = s.recv(4096)
                        if not data: break
                        self.answered = time.monotonic()
                        buf += data
                        *lines, buf = buf.split(b"\n")
                        if len(buf) > 65536: break
                        for line in lines:
                            try: msg = json.loads(line)
                            except ValueError: continue
                            if isinstance(msg, dict): self.on_state(msg)
            except (ConnectionRefusedError, ConnectionResetError):
                if host == self.host: self.answered = time.monotonic()
            except OSError:
                pass
            self.sock = None
            if up: self.on_lost()
            hosts.append(hosts.pop(0))     # Wi-Fi and LAN have different addresses: try the next
            self.stopped.wait(0.5)

    def use(self, hosts):                # other addresses from now on
        hosts = list(hosts)
        if self.host not in hosts: self.host = hosts[0] if hosts else ""; self.hosts = hosts; self.drop()
        else: self.hosts = hosts

    def drop(self):                      # the address is dead: look for the Switch elsewhere now
        try: self.sock and self.sock.shutdown(socket.SHUT_RDWR)
        except OSError: pass


class Pulse(threading.Thread):
    """Pings the Switch. A busy Switch still answers; undocking cuts the LAN adapter, so then nothing does."""
    EVERY = .3

    def __init__(self, link):
        super().__init__(daemon=True)
        self.link, self.host, self.last = link, None, 0.0      # last answer of this host, 0 = never

    def silent(self):
        """Seconds without an answer, or 0 if this address never answered pings."""
        return time.monotonic() - self.last if self.last and self.host == self.link.host else 0.0

    def run(self):
        try: ping = Ping()
        except OSError: return                                 # not allowed here: the slower check still works
        while not self.link.stopped.is_set():
            if self.link.host != self.host: self.host, self.last = self.link.host, 0.0
            end = time.monotonic() + self.EVERY
            if not self.host: time.sleep(self.EVERY); continue
            try:
                for t in ping.ask(self.host, end): self.last = t
            except OSError: pass
            time.sleep(max(0, end - time.monotonic()))


def icon(host, key, app, port=ICON_PORT):
    """The icon the console shows for this game or homebrew, as a JPEG. None if it has none; OSError if the module can't be asked."""
    with socket.create_connection((host, port), timeout=2) as s:
        s.settimeout(5); s.sendall(key.encode() + struct.pack("<Q", int(app, 16)))
        out = b""
        while len(out) < 4 or len(out) < 4 + min(struct.unpack("<I", out[:4])[0], 1 << 20):
            data = s.recv(65536)
            if not data: raise OSError("closed")
            out += data
    return out[4:] if out[4:6] == b"\xff\xd8" else None


def probe(host, port=PORT, timeout=2.0):
    """The state the module at this address sends, or None if there is none."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            s.settimeout(3); buf = b""
            while b"\n" not in buf and len(buf) < 65536:
                data = s.recv(4096)
                if not data: return None
                buf += data
        msg = json.loads(buf.split(b"\n")[0])
        return msg if isinstance(msg, dict) and "docked" in msg else None
    except (OSError, ValueError): return None


def find(known=()):
    """Every Switch with the module on this computer's home network: [(address, state)]."""
    mine = set()
    for target in [*known, "192.168.0.1", "10.0.0.1", "1.1.1.1"]:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:          # sends nothing, only asks which address would be used
            try: s.connect((target, 9)); mine.add(s.getsockname()[0])
            except OSError: pass
    nets = {ipaddress.ip_network(a + "/24", strict=False) for a in mine if ipaddress.ip_address(a).is_private and not a.startswith("127.")}
    hosts = [str(h) for n in list(nets)[:3] for h in n.hosts() if str(h) not in mine]
    with concurrent.futures.ThreadPoolExecutor(64) as pool:
        return [(h, s) for h, s in zip(hosts, pool.map(lambda h: probe(h, timeout=.8), hosts)) if s]
