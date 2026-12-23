#!/usr/bin/env python3
"""Builds the Windows or macOS app into dist/. Needs PyInstaller, Pillow and rsvg-convert; see .github/workflows/apps.yml."""
import os, platform, shutil, subprocess, sys
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); B = os.path.join(HERE, "build"); os.makedirs(B, exist_ok=True); os.chdir(ROOT)
png = os.path.join(B, "icon.png"); subprocess.run([shutil.which("rsvg-convert"), "-w", "1024", "-h", "1024", os.path.join("icons", "dockview.svg"), "-o", png], check=True)
im = Image.open(png).convert("RGBA")
im.save(os.path.join(B, "dockview.ico"), sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)]); im.save(os.path.join(B, "dockview.icns"))
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--workpath", B, "--distpath", "dist", os.path.join("packaging", "dockview.spec")], check=True)
if sys.platform == "darwin":
    stage = os.path.join(B, "dmg"); shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage)
    subprocess.run(["ditto", "dist/DockView.app", os.path.join(stage, "DockView.app")], check=True); os.symlink("/Applications", os.path.join(stage, "Applications"))
    subprocess.run(["hdiutil", "create", "-volname", "DockView", "-srcfolder", stage, "-ov", "-format", "UDZO", f"dist/DockView-mac-{platform.machine()}.dmg"], check=True)
else:                                                # the libraries in it come from MSYS2 and keep their own licences
    lic = os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "share", "licenses"); to = os.path.join("dist", "DockView", "licenses")
    shutil.copytree(lic, to, dirs_exist_ok=True); shutil.copy("LICENSE", os.path.join(to, "DockView-LICENSE.txt"))
    with open(os.path.join(to, "README.txt"), "w") as f: f.write("DockView is MIT licensed. It comes with GTK, Python and other libraries as separate files, built by MSYS2.\nTheir licences are in this folder; their source code is at https://packages.msys2.org\n")
    shutil.make_archive(os.path.join("dist", "DockView-windows"), "zip", "dist", "DockView")
