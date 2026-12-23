"""Everything that differs between Linux, Windows and macOS."""
import os, shutil, socket, struct, subprocess, sys, time

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
LINUX = not (WINDOWS or MAC)
FLATPAK = os.environ.get("FLATPAK_ID")               # set when running inside a Flatpak
HERE = os.path.dirname(os.path.abspath(__file__))


def data_folder():
    """Where the key and settings live: next to the app on Linux, in the user's own app folder elsewhere."""
    if LINUX and not FLATPAK: return HERE
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share") if FLATPAK else os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local") if WINDOWS else os.path.expanduser("~/Library/Application Support")
    path = base if FLATPAK else os.path.join(base, "DockView"); os.makedirs(path, mode=0o700, exist_ok=True)
    return path


DATA = data_folder()
QUIET = dict(creationflags=subprocess.CREATE_NO_WINDOW) if WINDOWS else {}      # no black console windows


def tool(name):
    """A helper program. Apps opened from the Finder don't see Homebrew's folders, so look there too."""
    more = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"] if MAC else [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links"), os.path.dirname(sys.executable)] if WINDOWS else []
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(more))


FFMPEG_HELP = "Games need ffmpeg:  winget install Gyan.FFmpeg" if WINDOWS else "Games need ffmpeg:  brew install ffmpeg" if MAC else "Games need ffmpeg, please install it"


def tied(cmd):
    """Make a helper stop when the app does, even after a crash. A paused one would otherwise keep the Switch busy."""
    exe = LINUX and shutil.which("setpriv")
    return [exe, "--pdeathsig", "KILL", *cmd] if exe else cmd


def pipe_size(f, size):
    if LINUX:
        import fcntl
        fcntl.fcntl(f, fcntl.F_SETPIPE_SZ, size)


def on_stop_signal(act):
    """Close properly when asked to stop from outside. Windows has no such signals."""
    if WINDOWS: return
    import signal
    from gi.repository import GLib
    for sig in (signal.SIGTERM, signal.SIGINT): GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, act)


class Click:
    """Plays one short sound file."""
    def __init__(self): self.player = None if WINDOWS else tool("afplay") if MAC else shutil.which("pw-play") or shutil.which("paplay")

    def play(self, path):
        if WINDOWS:
            import winsound
            try: winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except RuntimeError: pass
        elif self.player: subprocess.Popen([self.player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def show_folder(path):
    if WINDOWS: os.startfile(path)
    else: subprocess.Popen(["open" if MAC else "xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- sound ----------
class Pacat:
    """Linux: PulseAudio or PipeWire."""
    def __init__(self):
        exe = shutil.which("pacat")
        if not exe: raise OSError("pacat is missing")
        self.p = subprocess.Popen([exe, "--playback", "--raw", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=40",
                                   "--client-name=DockView", "--stream-name=Game sound"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        pipe_size(self.p.stdin, 4096)

    def write(self, data): self.p.stdin.write(data)
    def close(self): self.p.kill(); self.p.wait()


class PortAudio:
    """Windows and macOS."""
    def __init__(self):
        if WINDOWS:                                  # sounddevice does not know the name MSYS2 gives this library
            import ctypes.util
            here = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "libportaudio.dll"); known = ctypes.util.find_library
            ctypes.util.find_library = lambda n: here if n == "portaudio" and os.path.exists(here) else known(n)
        try: import sounddevice as sd
        except (ImportError, OSError) as e: raise OSError(f"no sound: {e}") from e
        want = dict(samplerate=48000, channels=2, dtype="int16", latency="low")
        tries = [want]
        if WINDOWS:                                  # the modern sound system reacts much faster than the default one
            try:
                api = next(a for a in sd.query_hostapis() if "WASAPI" in a["name"])
                if api["default_output_device"] >= 0: tries.insert(0, dict(want, device=api["default_output_device"], extra_settings=sd.WasapiSettings(auto_convert=True)))
            except (StopIteration, TypeError, sd.PortAudioError): pass
        self.s, why = None, None
        for how in tries:
            try: self.s = sd.RawOutputStream(**how); self.s.start(); return
            except (sd.PortAudioError, ValueError) as e: why = e
        raise OSError(f"no sound: {why}")

    def write(self, data):
        try: self.s.write(data)
        except Exception as e: raise OSError(str(e)) from e      # unplugged headphones and the like

    def close(self):
        try: self.s.abort(); self.s.close()
        except Exception: pass


def sound_output(): return Pacat() if LINUX else PortAudio()


# ---------- network ----------
def answer_quickly(s):
    """The Switch sends in small steps and waits for each answer, so don't hold answers back. Linux forgets this, so repeat it."""
    if LINUX: s.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)


def answer_quickly_once(s):
    """The same for systems that remember it."""
    try:
        if WINDOWS:
            import ctypes
            one, got = ctypes.c_ulong(1), ctypes.c_ulong()
            f = ctypes.WinDLL("ws2_32").WSAIoctl
            f.argtypes = [ctypes.c_size_t, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            return f(s.fileno(), 0x98000017, ctypes.byref(one), 4, None, 0, ctypes.byref(got), None, None) == 0      # SIO_TCP_SET_ACK_FREQUENCY
        if MAC: s.setsockopt(socket.IPPROTO_TCP, 0x103, 1)       # TCP_SENDMOREACKS
    except (OSError, AttributeError): return False
    return True


def checksum(data):
    n = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while n >> 16: n = (n & 0xffff) + (n >> 16)
    return ~n & 0xffff


class Ping:
    """Asks a computer for a sign of life, without special rights. Raises OSError where that is not possible."""
    def __init__(self):
        self.n = 0
        if WINDOWS:
            import ctypes
            self.c, self.dll = ctypes, ctypes.WinDLL("iphlpapi")
            self.dll.IcmpCreateFile.restype = ctypes.c_void_p
            self.dll.IcmpSendEcho.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_ushort, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
            self.h = self.dll.IcmpCreateFile()
            if self.h in (None, ctypes.c_void_p(-1).value): raise OSError("no pings")
        else: self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)

    def ask(self, host, end):
        """Yields the time of every answer that comes before end."""
        if WINDOWS:
            to = struct.unpack("<I", socket.inet_aton(host))[0]; room = self.c.create_string_buffer(256)
            left = max(1, int((end - time.monotonic()) * 1000))
            if self.dll.IcmpSendEcho(self.h, to, b"dock", 4, None, room, 256, left) and struct.unpack_from("<II", room)[1] == 0: yield time.monotonic()
            return
        self.n = (self.n + 1) & 0xffff
        head = struct.pack("!BBHHH", 8, 0, 0, 0, self.n)         # Linux fills in the checksum and the id
        if MAC: head = struct.pack("!BBHHH", 8, 0, checksum(head), 0, self.n)
        self.s.sendto(head, (host, 0))
        while (left := end - time.monotonic()) > 0:
            self.s.settimeout(left)
            try: data, who = self.s.recvfrom(256)
            except TimeoutError: return
            if MAC: data = data[(data[0] & 15) * 4:]             # comes with the address part in front
            if who[0] == host and data[:1] == b"\0": yield time.monotonic()
