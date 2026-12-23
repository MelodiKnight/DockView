"""Game picture and sound from SysDVR (RTSP), decoded by ffmpeg.

Sound and picture leave ffmpeg through separate pipes that are always emptied at once. Anything that
arrives too late is dropped instead of queued, so a delay can never build up."""
import array, collections, fcntl, os, select, shutil, subprocess, termios, threading, time
import numpy as np
from gi.repository import GLib
from picture import H, W, Picture
from upscale import IN_SIZE

SHARP = f"scale={W}:{H}:flags=lanczos+accurate_rnd+full_chroma_int,cas=0.4,format=bgr0"
SIZE = W * H * 4
CHUNK = 1920                    # 10 ms of 48 kHz 16-bit stereo
MAX_CHUNKS = 8                  # never hold more than 80 ms of sound


def tied(cmd):
    """Make a helper stop when the app does, even after a crash. A paused one would otherwise keep the Switch busy."""
    exe = shutil.which("setpriv")
    return [exe, "--pdeathsig", "KILL", *cmd] if exe else cmd


def waiting(fd):
    """How many bytes are in a pipe. Readable but empty means it was closed."""
    n = array.array("i", [0]); fcntl.ioctl(fd, termios.FIONREAD, n); return n[0]


class Speaker:
    """Plays raw sound with little delay, dropping the oldest part when it falls behind."""
    def __init__(self):
        self.q, self.ready, self.closed = collections.deque(maxlen=MAX_CHUNKS), threading.Event(), False
        exe = shutil.which("pacat")
        self.p = exe and subprocess.Popen(
            [exe, "--playback", "--raw", "--format=s16le", "--rate=48000", "--channels=2", "--latency-msec=40",
             "--client-name=DockView", "--stream-name=Game sound"],
            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        if self.p:
            fcntl.fcntl(self.p.stdin, fcntl.F_SETPIPE_SZ, 4096)
            threading.Thread(target=self._play, daemon=True).start()

    def add(self, data):
        self.q.append(data); self.ready.set()

    def _play(self):
        try:
            while not self.closed:
                self.ready.wait(); self.ready.clear()
                while self.q and not self.closed: self.p.stdin.write(self.q.popleft())
        except (OSError, ValueError): pass           # player gone: carry on without sound

    def close(self):
        self.closed = True; self.ready.set()
        if self.p: self.p.kill(); self.p.wait()


def louder(data, v):
    if v == 1: return data
    return np.clip(np.frombuffer(data[:len(data) & ~1], "<i2") * v, -32768, 32767).astype("<i2").tobytes()


class Stream:
    def __init__(self, url, on_frame, up=None):
        self.up = up                                 # AI upscaler, or None to let ffmpeg enlarge
        self.url, self.on_frame = url, on_frame      # url None = test picture
        self.proc, self.retry, self.audio, self.said = None, 0, True, None
        self.volume, self.last = 1.0, 0.0            # last: when a frame or a new connection last came
        self.newest, self.pending, self.lock = None, False, threading.Lock()

    def input(self):
        if not self.url: return ["-re", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30"]
        return ["-fflags", "nobuffer", "-flags", "low_delay", "-threads", "1", "-analyzeduration", "1000000",
                "-rtsp_transport", "tcp", "-i", self.url]

    def command(self, sound_fd, ai=False):
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", *self.input(),
               "-map", "0:v:0", "-fps_mode", "passthrough", "-vf", "format=yuv420p" if ai else SHARP, "-f", "rawvideo", "pipe:1"]
        if sound_fd is not None:
            cmd += ["-map", "0:a:0", "-ar", "48000", "-ac", "2", "-flush_packets", "1", "-f", "s16le", f"pipe:{sound_fd}"]
        return cmd

    def go(self, url):                               # keep the connection; only a new address needs a new one
        if url != self.url: self.stop(); self.url = url
        self.start()

    def check(self):                                 # a dead connection can look like a quiet one
        if self.proc and time.monotonic() - self.last > 4: self.stop(); self.start()

    def start(self):
        if self.proc or self.retry: return
        self.last = time.monotonic()
        r = w = None
        if self.url and self.audio: r, w = os.pipe()
        ai = bool(self.up and self.up.ok)
        self.proc = subprocess.Popen(tied(self.command(w, ai)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     pass_fds=() if w is None else (w,))
        fcntl.fcntl(self.proc.stdout, fcntl.F_SETPIPE_SZ, 1 << 20)   # fewer round trips per frame
        if w is not None:
            os.close(w)
            threading.Thread(target=self._sound, args=(r,), daemon=True).start()
        threading.Thread(target=self._read, args=(self.proc, ai), daemon=True).start()

    def stop(self):
        if self.retry: GLib.source_remove(self.retry); self.retry = 0
        if self.proc:
            p, self.proc = self.proc, None
            p.kill()
        with self.lock: self.newest = None

    def _sound(self, fd):
        speaker = None
        with os.fdopen(fd, "rb") as f:
            while data := f.read(CHUNK):
                speaker = speaker or Speaker()
                speaker.add(louder(data, self.volume))
        if speaker: speaker.close()

    def _read(self, p, ai):
        size = IN_SIZE if ai else SIZE
        errors = []
        t = threading.Thread(target=lambda: errors.extend(p.stderr.read().decode(errors="replace").splitlines()), daemon=True)
        t.start()
        fd = p.stdout.fileno()
        while True:
            if ai:
                select.select([fd], [], [])
                if p is not self.proc or not waiting(fd): break
                data = self.up.frame(fd)
                if not data and self.up.ok: self.last = time.monotonic(); continue   # skipped, but the connection is alive
                if not data: p.kill(); break         # the next try works without it
            elif len(data := p.stdout.read(size)) < size: break
            self.last = time.monotonic()
            with self.lock:
                self.newest = (data, p)   # replaces a frame that was not shown yet
                ask, self.pending = not self.pending, True
            if ask: GLib.idle_add(self._show, priority=GLib.PRIORITY_DEFAULT)
        p.wait(); t.join(1)
        GLib.idle_add(self._ended, p, errors)

    def _show(self):
        with self.lock: got, self.newest, self.pending = self.newest, None, False
        if got and got[1] is self.proc:              # ignore frames from a stopped stream
            self.said = None
            self.on_frame(got[0] if isinstance(got[0], Picture) else Picture.raw(got[0]))
        return False

    def _ended(self, p, errors):
        if p is not self.proc: return False
        self.proc = None
        if any("matches no streams" in e for e in errors): self.audio = False   # only then is there really no sound
        why = errors[-1] if errors else "stream ended"
        if why != self.said: print("stream:", why, "(retrying)", flush=True)
        self.said = why
        self.on_frame(None)
        self.retry = GLib.timeout_add(300, self._again)
        return False

    def _again(self):
        self.retry = 0; self.start(); return False
