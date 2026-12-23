# PyInstaller: builds DockView.exe (Windows) and DockView.app (macOS). Run through build.py.
import os, sys
ROOT = os.path.dirname(SPECPATH); MAC = sys.platform == "darwin"; ICON = os.path.join(SPECPATH, "build", "dockview.icns" if MAC else "dockview.ico")
extra = []
if not MAC:                                          # MSYS2 keeps it among its other libraries
    extra = [(os.path.join(os.path.dirname(sys.executable), "libportaudio.dll"), ".")]
a = Analysis([os.path.join(ROOT, "app.py")], pathex=[ROOT], binaries=extra, hiddenimports=["prefs", "selfcheck", "sounddevice", "gi.repository.Adw", "gi.repository.Graphene", "gi.repository.Gsk", "gi.repository.PangoCairo"],
    hooksconfig={"gi": {"module-versions": {"Gtk": "4.0", "Gdk": "4.0", "Gsk": "4.0", "Adw": "1"}, "icons": ["Adwaita", "hicolor"], "themes": [], "languages": ["en"]}}, excludes=["tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="DockView", console=False, icon=ICON)
out = COLLECT(exe, a.binaries, a.datas, name="DockView")
if MAC:
    app = BUNDLE(out, name="DockView.app", icon=ICON, bundle_identifier="local.dockview", version="1.0.0",
        info_plist={"NSHighResolutionCapable": True, "LSApplicationCategoryType": "public.app-category.utilities",
                    "NSLocalNetworkUsageDescription": "DockView talks to your console over your home network."})
