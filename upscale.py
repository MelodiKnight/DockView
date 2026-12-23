"""Enlarging on the graphics card (AI or plain), through the small helper in upscaler/. Optional.

Finished pictures normally stay on the graphics card: the helper draws into a few shared pictures and only says
which one is done. Where that is not possible the pixels are sent back instead, which costs more."""
import os, socket, struct, subprocess, threading
from gi.repository import Gdk, GLib
from picture import H, W, Picture
from system import LINUX, pipe_size

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "upscaler")
IN_W, IN_H = 1280, 720
IN_SIZE = IN_W * IN_H * 3 // 2
GLOW_W, GLOW_H = 160, 90                             # as in upscale.c
GLOW = GLOW_W * GLOW_H * 4
SLOTS, SHARED = 8, "<QQQ"                            # as in upscale.c
XR24 = int.from_bytes(b"XR24", "little")


class Slots:
    """The shared pictures of one helper. They stay valid for as long as something still shows one."""
    def __init__(self): self.info, self.free, self.lock = [], [], threading.Lock()

    def take(self):
        with self.lock: return self.free.pop(0) if self.free else None

    def give(self, i):
        with self.lock: self.free.append(i)          # to the back, so it is left alone for as long as possible

    def __del__(self):
        for fd, *_ in self.info: os.close(fd)


class Lease:
    """One shared picture in use. It is only drawn over once nobody holds this any more."""
    def __init__(self, slots, i): self.slots, self.i = slots, i

    def texture(self):
        # A new one for every frame: GTK may keep a copy of what a texture showed first, so using one again shows old frames.
        fd, modifier, offset, stride = self.slots.info[self.i]
        b = Gdk.DmabufTextureBuilder()
        b.set_display(Gdk.Display.get_default()); b.set_width(W); b.set_height(H); b.set_fourcc(XR24); b.set_modifier(modifier)
        b.set_n_planes(1); b.set_fd(0, fd); b.set_offset(0, offset); b.set_stride(0, stride)
        t = b.build(None, None)
        t.weak_ref(lambda lease=self: None)          # GTK may keep the texture longer than we do
        return t

    def __del__(self): self.slots.give(self.i)


def shareable():
    if not LINUX or os.environ.get("DOCKVIEW_PIPE"): return set()
    d = Gdk.Display.get_default()
    f = d and d.get_dmabuf_formats()
    return {m for c, m in (f.get_format(i) for i in range(f.get_n_formats())) if c == XR24} if f else set()


class Upscaler:
    """Stays running, because starting takes over a second. If it ever fails, ok turns False for good."""
    def __init__(self, photo=False, ai=True):        # photo: menu pictures (JPEG) instead of video
        self.ok, self.ready, self.p, self.lock, self.photo, self.ai = False, False, None, threading.Lock(), photo, ai     # ready: warmed up
        self.asleep = False                          # nobody can see the window: take frames in, but do nothing with them
        self.slots, self.glow = None, False          # glow: also make a small soft copy for the empty edges
        self.size = IN_SIZE                          # of a video frame
        if not LINUX: return                         # the helper is only built there; ffmpeg enlarges instead
        self.modifiers = shareable()
        try: self._launch(bool(self.modifiers))
        except OSError as e: print("graphics card scaling off:", e, flush=True); return
        self.ok = True
        threading.Thread(target=self._warm, daemon=True).start()

    def _launch(self, share):
        cmd = [os.path.join(HERE, "upscale"), os.path.join(HERE, "ArtCNN_C4F16_DS.glsl"), *map(str, (IN_W, IN_H, W, H)), "photo" if self.photo else "video", "share" if share else "pipe"]
        self.sock = None
        if share:
            self.sock, theirs = socket.socketpair()
            with theirs: self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=theirs, bufsize=0)
            self.sock.settimeout(10)
        else:
            self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            pipe_size(self.p.stdout, 1 << 20)
        pipe_size(self.p.stdin, 1 << 20)

    def _meet(self):
        slots = Slots()
        for i in range(SLOTS):
            data, fds, *_ = socket.recv_fds(self.sock, struct.calcsize(SHARED), 1)
            if len(data) != struct.calcsize(SHARED) or not fds: raise OSError("no shared pictures")
            modifier, offset, stride = struct.unpack(SHARED, data)
            slots.info.append((fds[0], modifier, offset, stride))
            if modifier not in self.modifiers: raise OSError("picture layout not known to the window")
        slots.free = list(range(SLOTS)); self.slots = slots

    def _warm(self):
        with self.lock:
            if self.sock:
                try: self._meet()
                except OSError as e:
                    if not self.ok: return           # closed meanwhile
                    print("pictures take the long way:", e, flush=True)
                    self.p.kill(); self.p.wait()
                    try: self._launch(False)
                    except OSError: self.ok = False; return
            blank = bytes(self.size)
            if self.photo:
                import io
                from PIL import Image
                f = io.BytesIO(); Image.new("RGB", (IN_W, IN_H)).save(f, "JPEG"); blank = f.getvalue()
            for ai in (False, True): self._frame(blank, ai)

    def frame(self, data):
        """One frame in, one Picture out. None: it failed (then ok is False), every shared picture is in use, or it is asleep.
        data: the bytes, or the number of a pipe to take them from."""
        with self.lock: return self._frame(data, self.ai)

    def _skip(self, data):
        left = 0 if isinstance(data, bytes) else self.size           # still has to be taken out of the pipe
        while left and (got := os.read(data, left)): left -= len(got)

    def _move(self, fd, size):
        """From pipe to pipe inside the system, without passing through here. Says whether the frame was complete."""
        while size:
            n = os.splice(fd, self.p.stdin.fileno(), size)
            if not n: break
            size -= n
        whole, view = not size, memoryview(bytes(size))              # fill up a frame that was cut off, to stay in step
        while view: view = view[self.p.stdin.write(view):]
        return whole

    def _frame(self, data, ai):
        if not self.ok: return None
        if self.asleep and self.ready: self._skip(data); return None
        lease = None
        if self.sock:
            i = self.slots.take()
            if i is None: self._skip(data); return None
            lease = Lease(self.slots, i)
        try:
            glow, whole = self.glow, True
            self.p.stdin.write(bytes((lease.i if lease else 0, ai + 2 * glow)))
            if isinstance(data, bytes):
                view = memoryview(struct.pack("<I", len(data)) + data if self.photo else data)
                while view: view = view[self.p.stdin.write(view):]
            else: whole = self._move(data, self.size)
            said = self._take(self.sock.recv_into if lease else self.p.stdout.readinto, 1)
            if said == b"\xff": return None           # not a picture it can use
            if lease:
                out = Picture(lease=lease)
            else:
                out = Picture.raw(self._take(self.p.stdout.readinto, W * H * 4))
            if glow: out.soft = Gdk.MemoryTexture.new(GLOW_W, GLOW_H, Gdk.MemoryFormat.B8G8R8X8, GLib.Bytes.new(self._take(self.sock.recv_into if lease else self.p.stdout.readinto, GLOW)), GLOW_W * 4)
            self.ready = True
            return out if whole else None
        except (OSError, ValueError) as e:
            if self.ok: print("graphics card scaling off:", e, flush=True)
            self.ok = self.ready = False
            return None

    @staticmethod
    def _take(read, size):
        data, have = bytearray(size), 0
        into = memoryview(data)
        while have < size:
            n = read(into[have:])
            if not n: raise OSError("helper stopped")
            have += n
        return bytes(data)

    def close(self):
        self.ok = self.ready = False
        if self.p: self.p.kill(); self.p.wait()
