<p align="center"><img src="docs/banner.png" alt="DockView: dock your console, see it on your PC"></p>

<p align="center">
  <img src="https://img.shields.io/badge/Linux%20%C2%B7%20Windows%20%C2%B7%20Mac-GTK%204-0ab9e6?style=flat-square&labelColor=12141d" alt="Linux, Windows and Mac, GTK 4">
  <img src="https://img.shields.io/badge/Python-3-ff3c28?style=flat-square&labelColor=12141d" alt="Python 3">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-6b7280?style=flat-square&labelColor=12141d" alt="MIT licence"></a>
</p>

<p align="center">
  <b>Put your Switch 1 in its dock, and it appears in a window on your PC.</b><br>
  Games, menus and sound, over your home network.
</p>

<p align="center">
  <a href="#install">Install</a> &nbsp;·&nbsp; <a href="#make-it-yours">Make it yours</a> &nbsp;·&nbsp; <a href="#keys">Keys</a> &nbsp;·&nbsp; <a href="#privacy">Privacy</a> &nbsp;·&nbsp; <a href="#how-it-works">How it works</a>
</p>

<p align="center"><img src="docs/docking.gif" width="640" alt="The console slides into the dock, and its picture rises out and fills the window"></p>
<p align="center"><sub>The app's own docking animation, with real gameplay streamed from the console. Game shown: Hollow Knight: Silksong, © Team Cherry.</sub></p>

> [!IMPORTANT]
> **Unofficial. Not affiliated with, authorised or endorsed by Nintendo.** Nintendo Switch and Joy-Con are trademarks of Nintendo.
> You need a console that can already run homebrew. DockView contains no games, keys, firmware or Nintendo code, doesn't decrypt
> or copy anything, and doesn't help with modifying a console. Please don't ask for that here.

## Why DockView

| What you get | How |
|---|---|
| 🔌 **No capture card** | Your home network carries picture and sound |
| ⚡ **Knows when you dock** | Opens the picture when you dock, and notices when you undock |
| 🎮 **Games and menus** | Games as 30 fps video, menus as clean pictures, both with sound |
| ✨ **Sharper in 1080p** | Enlarged on your graphics card, with AI if you like ([ArtCNN](https://github.com/Artoriuz/ArtCNN)) |
| 💬 **Discord activity** | Shows the game you're playing on your profile, with its icon, if you turn it on |
| 🎒 **Discord without the PC** | With the add-on [DockView Go](https://github.com/MelodiKnight/DockView-Go), the console does it itself, also away from home |
| 🪶 **Light** | Pictures stay on the graphics card, and scaling pauses while the window is hidden |

## Make it yours

<p align="center"><img src="docs/looks.gif" width="800" alt="The dock scene in different colours and backgrounds"></p>

Pick the background, the dock and the accent colour. The controllers can take the colours of your real ones.

<p align="center"><img src="docs/settings.png" alt="The settings for picture, look and window"></p>

## Install

**On the console**, whatever computer you use: Atmosphère, [SysDVR](https://github.com/exelix11/SysDVR) in RTSP mode for game video,
and the module from this project for everything else.

### 1. Get the app

#### 🐧 Linux

**Easiest: Flatpak.** Get `DockView-linux.flatpak` from the [newest release](../../releases/latest) and open it, or run:

```sh
flatpak install --user ./DockView-linux.flatpak
```

Everything DockView needs comes with it, ffmpeg included. The MacShell menu only works with the script below.

<details>
<summary><b>Or install it with the script</b></summary>

You need Python 3, GTK 4, libadwaita, PyGObject, pycairo, numpy, Pillow and ffmpeg, plus `pacat` (PulseAudio or PipeWire) for sound.
Enlarging on the graphics card also needs a C compiler, pkg-config, libplacebo, Vulkan headers and libjpeg-turbo. Then run `./install.sh`.

On Arch, this gets everything:

```sh
sudo pacman -S --needed python gtk4 libadwaita python-gobject python-cairo python-numpy python-pillow ffmpeg libpulse gcc pkgconf libplacebo vulkan-headers vulkan-icd-loader libjpeg-turbo
```

</details>

#### 🪟 Windows and 🍎 Mac

> [!NOTE]
> **New, and not yet tried with a real console.** Both are built and checked automatically with a pretend one.
> [Tell us how it runs for you](../../issues/new?template=feedback.yml), good or bad.

**[⬇ Download from the newest release](../../releases/latest)**

| | Windows | Mac with Apple chip |
|---|---|---|
| **File** | `DockView-windows.zip` | `DockView-mac-arm64.dmg` |
| **Install** | Unpack it anywhere and open `DockView.exe` | Open it and drag DockView to Applications |
| **For games** | `winget install Gyan.FFmpeg` | `brew install ffmpeg` |
| **First start** | *More info → Run anyway* | *System Settings → Privacy & Security → Open Anyway* |

The warning at the first start appears because the apps aren't signed. There's no AI upscaling on Windows and Mac yet: the processor enlarges the picture instead.

### 2. Connect the console

1. Start DockView once. It makes your secret key, `key.txt`: press *Show* in the settings to find it. If you used the script, it's in `~/.local/share/dockview`.
2. Get `DockView-switch-module.zip` from the [newest release](../../releases/latest).
3. Unpack it to the root of the SD card, copy `key.txt` to `config/dockview/key.txt` on the SD card, and reboot the console.
4. In DockView, open Settings and enter the console's address, or press Search.

> [!TIP]
> No console at hand? `python3 app.py --demo` pretends to have one: **D** docks, **G** starts a game, **H** goes home.

<details>
<summary><b>Build the module yourself</b></summary>

With Docker; the finished files are then in `switch-module/sd/`:

```sh
cd switch-module
docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/work" -w /work devkitpro/devkita64 make
```

</details>

<details>
<summary><b>Remove it again</b></summary>

Flatpak: `flatpak uninstall io.github.MelodiKnight.dockview`. Script: `./install.sh --remove`, which keeps your key and settings. To remove the module, delete
`atmosphere/contents/420000000000D0CC` from the SD card.

</details>

## Keys

| Key | Does | | Key | Does |
|:---:|---|---|:---:|---|
| <kbd>F</kbd> | Fullscreen | | <kbd>P</kbd> | Screenshot, to Pictures/DockView |
| <kbd>Esc</kbd> | Leave fullscreen | | <kbd>T</kbd> | Smooth video or sharp pictures |
| <kbd>M</kbd> | Mute | | <kbd>,</kbd> | Settings |
| <kbd>↑</kbd> <kbd>↓</kbd> | Volume | | <kbd>Q</kbd> | Quit |

## Privacy

> [!WARNING]
> Use this only on a network you trust: **nothing is encrypted.**

- Port 6970 tells any device on the network whether the console is docked, the running game, the game list, battery and controllers.
- Ports 6971 (menu pictures), 6972 (menu sound) and 6973 (icons) need the key, but the key and pictures can be read by someone who can watch the traffic.
- The module changes no settings. It only writes its own log, `config/dockview/log.txt`.
- "Find my Switch" asks every address on your home network, and only when you press it.

Discord activity is off until you turn it on. Then the game's name and how long you've played go to the Discord app on your computer, only while you're docked. The icon can come straight from your console, homebrew included: make a new webhook in a Discord server of your own (*Edit Channel → Integrations → Webhooks*) and paste its link into the settings. DockView stores each icon as that webhook's profile picture; anyone with the picture's link can open it. The link is stored in `settings.json`; keep it private, because anyone who has it can post in that channel.
If DockView Go runs on the console, it takes care of Discord, and DockView on the PC stays quiet. So the game shows only once.

Without a webhook, homebrew has no icon. For games, DockView then fetches two public lists of games about once a week and looks your game up on your own computer. The list in `data/` only has links to Nintendo's own server, made from [titledb](https://github.com/blawar/titledb).

`key.txt`, `settings.json`, `sent-icons.json` and `home.jpg` (a picture of your home screen) are private and listed in `.gitignore`.

## How it works

<details>
<summary><b>Messages, undocking and pictures</b></summary>

**State.** The module sends one JSON object per line on port 6970, on every change and at least once a second:

    {"docked": true, "docks": 123, "screen": "home|controllers|game|sleep", "title": "", "app": "0100000000010000", "battery": 76, "charging": true, "theme": "light|dark",
     "games": ["..."], "selected": 0,
     "controllers": [{"id": 1, "type": "joycon_pair|joycon_left|joycon_right|pro",
                      "status": "connecting|connected", "player": 1, "colors": ["#19b5d8", "#ff4b55"]}]}

`app` is the program id of the running game, and missing when nothing runs. `docks` changes with every real docking, so a lost connection does not replay the docking animation.

**Undocking.** The console counts as undocked when neither pings nor the module answer for 1.4 seconds.

**Pictures.** `upscaler/upscale` draws every picture into one of 8 shared pictures (DMA-BUF) and the window shows it from there, so pixels
don't pass through the processor. Where that is not possible they are sent back instead (`DOCKVIEW_PIPE=1` forces it). Every frame needs a new
texture object, because GTK may keep a copy of what a texture showed first.

**Module test on a PC:** `cd switch-module && gcc -D_GNU_SOURCE test/host.c source/core.c source/net.c -lpthread -o /tmp/host && /tmp/host`

**The pictures on this page:** `python3 docs/make_pictures.py` draws the banner and GIFs with the app's own code. The game pictures in `docs/` belong to Team Cherry and are not covered by the licence below.

</details>

<details>
<summary><b>Menu for MacShell (optional)</b></summary>

If you use [MacShell](https://github.com/MelodiKnight/MacShell-Plus), this adds DockView's settings and buttons to its menu bar:

```sh
python3 ~/.local/share/dockview/macshell/install.py
```

Run it again after a MacShell update. `--remove` takes it out.

</details>

## Licence

MIT, see [`LICENSE`](LICENSE), except for the game pictures in `docs/`. `upscaler/ArtCNN_C4F16_DS.glsl` is MIT, © 2024 Joao Chrisostomo and Kacper Michajłow, with its licence in the file.
