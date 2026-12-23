"""One picture from the Switch, scaled to 1080p, usable by the graphics card (texture) and by Cairo (surface)."""
import io
import cairo, gi
import numpy as np
from PIL import Image, ImageFilter
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib

W, H = 1920, 1080
SHARPEN = ImageFilter.Kernel((3, 3), (0, -1, 0, -1, 8, -1, 0, -1, 0))


class Picture:
    def __init__(self, texture=None, lease=None):    # lease: a picture that is already on the graphics card
        self._texture, self._lease, self._surface, self.soft = texture, lease, None, None      # soft: small blurred copy

    @property
    def texture(self):                               # shared pictures must be opened by the main thread
        if not self._texture: self._texture = self._lease.texture()
        return self._texture

    @classmethod
    def raw(cls, data, glow=False):                  # 32-bit BGRX, as ffmpeg sends it
        pic = cls(Gdk.MemoryTexture.new(W, H, Gdk.MemoryFormat.B8G8R8X8, GLib.Bytes.new(data), W * 4))
        if glow:                                     # a tiny blurred copy is far cheaper than blurring the whole picture in the window
            small = np.frombuffer(data, np.uint8).reshape(H, W, 4)[6::12, 6::12].copy()
            soft = Image.frombuffer("RGBX", (W // 12, H // 12), small.tobytes(), "raw", "RGBX", 0, 1).convert("RGB").filter(ImageFilter.GaussianBlur(4)).convert("RGBX")      # colour order does not matter to a blur
            pic.soft = Gdk.MemoryTexture.new(W // 12, H // 12, Gdk.MemoryFormat.B8G8R8X8, GLib.Bytes.new(soft.tobytes()), W // 12 * 4)
        return pic

    @classmethod
    def jpeg(cls, data, up=None):                    # up: the AI upscaler for menu pictures
        if up and up.ready:                          # unpacked and enlarged by the helper, AI or plain
            if big := up.frame(data): return big
        try: im = Image.open(io.BytesIO(data)).convert("RGB")
        except (OSError, ValueError) as e: raise OSError("bad picture") from e
        im = im.filter(SHARPEN).resize((W, H), Image.Resampling.LANCZOS)     # sharpening first is twice as fast
        return cls.raw(im.tobytes("raw", "BGRX"), bool(up and up.glow))

    def surface(self):                               # only needed during animations
        if not self._surface:
            d = Gdk.TextureDownloader.new(self.texture)
            d.set_format(Gdk.MemoryFormat.B8G8R8X8)
            data, stride = d.download_bytes()
            self._surface = cairo.ImageSurface.create_for_data(
                bytearray(data.get_data()), cairo.FORMAT_RGB24, self.texture.get_width(), self.texture.get_height(), stride)
        return self._surface
