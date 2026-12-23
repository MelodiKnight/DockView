# DockView

Shows your own docked Switch 1 in a window on your Linux PC, over your home network. No capture card.

![DockView waiting for the console](docs/idle.png)

**Unofficial. Not affiliated with, authorised or endorsed by Nintendo.** Nintendo Switch and Joy-Con are trademarks of Nintendo.
DockView needs a console that can already run homebrew. It contains no games, keys, firmware or Nintendo code, does not
decrypt or copy anything, and does not help with modifying a console. Please don't ask for that here.

## What it does

- Opens your console's picture when you dock it, and notices when you undock it
- Games as 30 fps video with sound, menus as clean pictures with sound
- Enlarges 720p to 1080p on the graphics card, optionally with AI ([ArtCNN](https://github.com/Artoriuz/ArtCNN))
- Settings for addresses, picture, sound, colours and window behaviour

## What you need

**PC:** Linux with Python 3, GTK 4, libadwaita, PyGObject, pycairo, numpy, Pillow and ffmpeg. `pacat` (PulseAudio or PipeWire) for sound.
For enlarging on the graphics card also a C compiler, pkg-config, libplacebo, Vulkan headers and libjpeg-turbo.

On Arch:

    sudo pacman -S --needed python gtk4 libadwaita python-gobject python-cairo python-numpy python-pillow ffmpeg libpulse gcc pkgconf libplacebo vulkan-headers vulkan-icd-loader libjpeg-turbo

**Console:** Atmosphère, [SysDVR](https://github.com/exelix11/SysDVR) set to RTSP mode for game video, and the module from this project for everything else.

## Install

1. On the PC, run `./install.sh`, then start DockView once. It makes your secret key, `~/.local/share/dockview/key.txt`.
2. Build the module with Docker:

       cd switch-module
       docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/work" -w /work devkitpro/devkita64 make

3. Copy what is inside `switch-module/sd/` to the root of the SD card, copy `key.txt` to `config/dockview/key.txt` on the SD card, and reboot the console.
4. In DockView, open Settings and enter the console's address, or press Search.

`./install.sh --remove` takes the app out again. To remove the module, delete `atmosphere/contents/420000000000D0CC` from the SD card.

To try the app without a console: `python3 app.py --demo` (D docks, G starts a game, H goes home).

## Keys

| Key | Does |
|---|---|
| F, Esc | fullscreen, leave it |
| M, Up / Down | mute, volume |
| P | screenshot, to Pictures/DockView |
| T | smooth video or sharp pictures for games |
| , | settings |
| Q | quit |

## Privacy

Use this only on a network you trust: **nothing is encrypted.**

- Port 6970 tells any device on the network whether the console is docked, the running game, the game list, battery and controllers.
- Ports 6971 (menu pictures) and 6972 (menu sound) need the key, but the key and pictures can be read by someone who can watch the traffic.
- The module changes no settings. It only writes its own log, `config/dockview/log.txt`.
- "Find my Switch" asks every address on your home network, and only when you press it.

`key.txt`, `settings.json` and `home.jpg` (a picture of your home screen) are private and listed in `.gitignore`.

## How it works

**State.** The module sends one JSON object per line on port 6970, on every change and at least once a second:

    {"docked": true, "docks": 123, "screen": "home|controllers|game|sleep", "title": "", "battery": 76, "charging": true, "theme": "light|dark",
     "games": ["..."], "selected": 0,
     "controllers": [{"id": 1, "type": "joycon_pair|joycon_left|joycon_right|pro",
                      "status": "connecting|connected", "player": 1, "colors": ["#19b5d8", "#ff4b55"]}]}

`docks` changes with every real docking, so a lost connection does not replay the docking animation.

**Undocking.** The console counts as undocked when neither pings nor the module answer for 1.4 seconds.

**Pictures.** `upscaler/upscale` draws every picture into one of 8 shared pictures (DMA-BUF) and the window shows it from there, so pixels
don't pass through the processor. Where that is not possible they are sent back instead (`DOCKVIEW_PIPE=1` forces it). Every frame needs a new
texture object, because GTK may keep a copy of what a texture showed first.

**Module test on a PC:** `cd switch-module && gcc -D_GNU_SOURCE test/host.c source/core.c source/net.c -lpthread -o /tmp/host && /tmp/host`

## MacShell menu (optional)

If you use [MacShell](https://github.com/MelodiKnight/MacShell-Plus), this adds DockView's settings and buttons to its menu bar:

    python3 ~/.local/share/dockview/macshell/install.py

Run it again after a MacShell update. `--remove` takes it out.

## Licence

MIT, see `LICENSE`. `upscaler/ArtCNN_C4F16_DS.glsl` is MIT, © 2024 Joao Chrisostomo and Kacper Michajłow, with its licence in the file.
