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
else: shutil.make_archive(os.path.join("dist", "DockView-windows"), "zip", "dist", "DockView")
