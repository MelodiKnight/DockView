"""app.py --selfcheck FOLDER: runs the app with a pretend Switch, saves pictures of it and says what works. For testing builds."""
import io, json, os, platform, socket, tempfile, time, traceback
from gi.repository import Adw, GLib, Graphene, Gtk
import app as main
import screens, settings, stream, system
from picture import Picture


class Listener:
    """Takes the sound instead of a real output, for machines without one."""
    got = 0
    def write(self, data): Listener.got += len(data); time.sleep(len(data) / 192000)
    def close(self): pass


def run(folder, args):
    os.makedirs(folder, exist_ok=True); T = tempfile.mkdtemp(); main.MEMORY = os.path.join(T, "home.jpg")
    a, R = main.App(args, settings.Settings(os.path.join(T, "settings.json"))), {}
    a.s.update(backdrop="ocean", joycons="neon", volume=0.0, ai=not os.environ.get("CI"))
    frames, test, sound = [0], [None], [0]

    def step(name, f):
        def go():
            try: R[name] = f()
            except Exception: R[name] = "FAILED " + traceback.format_exc()[-600:]
            return False
        return go

    def shot(name):
        w, end, node = a.win, time.monotonic() + 1, None
        while not node and time.monotonic() < end:           # between two frames there is nothing to take a picture of
            W, H = w.get_width(), w.get_height(); sn = Gtk.Snapshot(); Gtk.WidgetPaintable.new(w).snapshot(sn, W, H); node = sn.to_node()
            if not node: GLib.MainContext.default().iteration(False); time.sleep(.005)
        return f"{W}x{H}" if w.get_renderer().render_texture(node, Graphene.Rect().init(0, 0, W, H)).save_to_png(os.path.join(folder, name + ".png")) else "FAILED"

    def facts():
        r = type(a.win.get_renderer()).__name__
        return dict(system=platform.platform(), machine=platform.machine(), gtk=".".join(map(str, (Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version()))), adw=Adw.VERSION_S, renderer=r, ffmpeg=system.tool("ffmpeg") or "missing", data=os.path.basename(system.DATA))

    def ping(): p = system.Ping(); return sum(1 for _ in p.ask("127.0.0.1", time.monotonic() + .5)) > 0 or "FAILED no answer"

    def quick():
        with socket.create_server(("127.0.0.1", 0)) as srv, socket.create_connection(srv.getsockname()) as s: system.answer_quickly(s); return system.answer_quickly_once(s)

    def jpeg():
        from PIL import Image
        f = io.BytesIO(); Image.new("RGB", (1280, 720), "#204080").save(f, "JPEG"); return Picture.jpeg(f.getvalue()).surface().get_width() == 1920

    def output():
        try: o = system.sound_output()
        except OSError as e: return f"none here: {e}"
        for _ in range(20): o.write(bytes(stream.CHUNK))
        o.close(); return "opened and played"

    def video():                                     # the same route as a real game: picture and sound leave ffmpeg separately
        system.sound_output = Listener
        class Test(stream.Stream):
            def input(self): return ["-re", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30[out0];sine=frequency=440:sample_rate=48000[out1]"]
        def count(f): sound[0] += f is not None
        test[0] = Test("test", count); test[0].start(); return True

    def video_end():
        test[0].stop(); return dict(frames=sound[0], sound_seconds=round(Listener.got / 192000, 1)) if sound[0] > need() and Listener.got > 192000 else f"FAILED frames={sound[0]} sound={Listener.got}"

    def need(): return 20 if os.environ.get("CI") or type(a.win.get_renderer()).__name__ == "CairoRenderer" else 60       # no graphics card: test machines are slow

    old = a.on_frame
    def on_frame(f): frames[0] += f is not None; old(f)
    a.stream.on_frame = on_frame
    icons = lambda: [n for n in ("window-close-symbolic", "emblem-system-symbolic", "audio-volume-high-symbolic", "view-fullscreen-symbolic", "window-minimize-symbolic", "network-wired-symbolic", "video-display-symbolic") if not Gtk.IconTheme.get_for_display(a.win.get_display()).has_icon(n)] or "all there"
    plan = [(1500, "facts", facts), (1600, "icons", icons), (1700, "ping", ping), (2400, "quick_answers", quick), (2500, "jpeg", jpeg), (2800, "sound_output", output), (3600, "1-idle", lambda: shot("1-idle")),
            (4000, "dock", lambda: a.fake.press("d")), (4500, "2-docking", lambda: shot("2-docking")), (6500, "docked", lambda: a.m.docked or "FAILED"),
            (6600, "game", lambda: a.fake.press("g")), (10500, "bar", lambda: a.bar.wake()), (11200, "3-game", lambda: shot("3-game")), (11300, "game_frames", lambda: frames[0] if frames[0] > need() else f"FAILED only {frames[0]}"),
            (11500, "undock", lambda: a.fake.press("d")), (12000, "video", video), (13500, "settings", lambda: a.open_settings()), (14600, "4-settings", lambda: shot("4-settings")), (18000, "video_and_sound", video_end),
            (18200, "upscaler", lambda: ("works, pictures stay on the graphics card" if a.up.slots else "works, pictures are copied") if a.up and a.up.ok and a.up.ready else "not used"), (18300, "undocked", lambda: not a.m.docked or "FAILED"), (18800, "end", lambda: a.shutdown_all())]
    for ms, name, f in plan: GLib.timeout_add(ms, step(name, f))
    a.run([])
    bad = [k for k, v in R.items() if str(v).startswith("FAILED") or v is False] + [n for _, n, _ in plan if n not in R]
    R["result"] = "all good" if not bad else "failed: " + ", ".join(bad)
    with open(os.path.join(folder, "report.json"), "w", encoding="utf-8") as f: json.dump(R, f, indent=1)
    print(json.dumps(R, indent=1), flush=True)
    return 1 if bad else 0
