<div align="center">

# 🎮 Kairox

**Play mobile shooters on your real phone with a PC keyboard and mouse.**
<br>
Emulator-style key mapping without the emulator, so no gaming GPU is needed.

<sub>Free Fire on PC without an emulator · BlueStacks alternative for low-end PCs · keyboard and mouse for Android games · scrcpy key mapper</sub>

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Android](https://img.shields.io/badge/android-USB%20debugging-3DDC84?logo=android&logoColor=white)
[![Powered by scrcpy](https://img.shields.io/badge/powered%20by-scrcpy-8A2BE2)](https://github.com/Genymobile/scrcpy)

</div>

---

Emulators like BlueStacks need a strong PC. Your phone already runs the game well. **Kairox leaves
the game on the phone**: your PC only shows the screen and turns your keyboard and mouse into
touches over USB. If your phone runs the game smoothly, you can play it with a keyboard and mouse.

Kairox was built for **Free Fire**, but its layout editor works with any landscape touch game.

## ✨ Features

| | |
| --- | --- |
| 🖱️ **Real mouse aim** | Raw Input mouse (no Windows acceleration), locked and hidden while you aim, the same way emulator shooting mode works. |
| ✋ **True multi-touch** | WASD, the camera, fire and every button are separate fingers, so you can run, aim, shoot and jump at once. |
| 🔫 **Shoot-and-drag** | Holding fire drags the fire button with the mouse, so aim stays smooth while spraying, the way BlueStacks' *Aim, pan & shoot* works. |
| 🧩 **Drag-and-drop editor** | Place controls on a live screenshot of your game. Click a bubble and press a key to bind it. Each button can be **Hold** or **Quick tap**. |
| 📥 **BlueStacks import** | Bring your BlueStacks 5 `.cfg` scheme across: button positions, D-pad, aim, free look and sensitivity. |
| ⚡ **Low latency** | USB with scrcpy's hardware H.264 encoder (low-latency mode on Snapdragon), 1 ms timers and a high-priority input thread. |
| 🔌 **Plug and play** | A settings app with auto-detect and auto-start, which can open the game for you. No config files to edit. |
| 🧘 **Fair play** | One key presses one finger on one button. No macros, auto-aim, recoil scripts or repeated taps. |

## 📋 Requirements

- **Windows 10 or 11**
- **Python 3.10+** from [python.org](https://www.python.org/downloads/) (includes Tkinter and the `py` launcher)
- **[scrcpy](https://github.com/Genymobile/scrcpy) 2.0+**, installed with `winget install Genymobile.scrcpy`. The app offers to install it for you.
- An **Android phone** with a USB cable (Android 11+ to hear game sound on the PC)

## 🚀 Quick start

**1. Enable USB debugging on the phone (once)**

> Settings → About phone → tap **Build number** 7 times → Developer options → turn on **USB debugging**
> <br>On OnePlus, Oppo and Realme phones, also turn on **USB debugging (Security settings)** if you see it.

**2. Get Kairox**

Download **`Kairox-vX.Y.Z.zip`** from the [latest release](https://github.com/theharshchaudhary/kairox/releases/latest)
and extract it, or clone the repo:

```bash
git clone https://github.com/theharshchaudhary/kairox.git
```

**3. Run it**

Double-click **`Kairox.bat`**, or run `py app.py`. Plug the phone in and tap **Allow** on the phone
(tick *Always allow from this computer*).

**4. Map your controls (first time)**

Open the game's training area on the phone, click **✎ Edit button layout** and drag each bubble onto
the matching button in the game. If you use BlueStacks, click **Import from BlueStacks (.cfg)** instead.

**5. Play**

Press **START**, click the game window, then press **F1** to lock the mouse and start aiming.

## ⌨️ Controls

The default layout follows BlueStacks' Free Fire scheme. Every key can be changed in the editor.

| Key | Action |
| --- | --- |
| `F1` | Lock and hide the mouse for aiming / unlock it for menus |
| Mouse | Turn the camera |
| `LMB` / `RMB` | Fire / Scope |
| `W` `A` `S` `D` | Move |
| `Space` · `C` · `Z` · `LShift` | Jump · Crouch · Prone · Sprint |
| `1` `2` `3` | Weapon 1 · Weapon 2 · Melee |
| `4` · `5` · `G` | Heal · Gloo wall · Grenade |
| `R` · `F` · `B` · `E` | Reload · Interact · Revive · Skill |
| `Tab` · `M` · `T` | Bag · Map · Mic |
| hold `V` | Free look (look around without turning) |
| hold `X` | Free cursor while aiming |

**While the mouse is unlocked:** left click taps or drags on the phone, and right click is *Back*.

**Hotkeys**

| Key | Action |
| --- | --- |
| `F9` / `F10` | Sensitivity down / up (saved) |
| `F7` | Phone screen off / on (mirroring continues) |
| `F11` | Measure input latency to the phone |
| `F12` | Panic: release every finger |
| `F6` | Reload settings |

## ⚙️ Settings

All settings are in the app and saved to `config.json`. `config.default.json` is the factory layout.

- **Controls:** sensitivity, Y-axis ratio, invert Y, aim update rate, shoot-and-drag, F1 and free-cursor keys
- **Layout editor:** positions, keys, Hold / Quick tap, D-pad size, camera start point and pan area, free-look range
- **Video & audio:** resolution, FPS, bitrate, codec, game sound on the PC, fullscreen
- **Game:** auto-launch the game, auto-start when the phone is plugged in, turn the phone screen off while playing

### Coming from BlueStacks?

In the editor, click **Import from BlueStacks (.cfg)**. It opens
`C:\ProgramData\BlueStacks_nxt\Engine\UserData\InputMapper\UserFiles`. Pick your game's `.cfg` and a
scheme. Tap spots, the D-pad, Aim/pan/shoot (fire spot, free look, sensitivity, Y ratio) and the
free-cursor keys are imported. BlueStacks runs at 16:9 and most phones are wider, so each button keeps
its distance from the nearest screen edge. Check them on the screenshot and nudge any that are off.

Not imported: scripts and macros, repeated-tap timing, key combos, swipes and vehicle-only controls.

## 🛠️ Tips and troubleshooting

<details>
<summary><b>The phone is not detected</b></summary>

- Use a data cable, not a charge-only one, and try another USB port.
- Unlock the phone and accept the **Allow USB debugging** prompt.
- On OnePlus, Oppo and Realme, also enable **USB debugging (Security settings)**.
</details>

<details>
<summary><b>The mouse feels a little behind</b></summary>

The game runs on the phone, so every frame has to be encoded, sent over USB and decoded. Keys feel
instant, but mouse aim is where you notice that delay most. To keep it low:

- **Video & audio → resolution 1280** (default 1600): smaller frames encode and decode faster.
- In the game, use **Smooth / High FPS** graphics so the phone holds a steady frame rate.
- Use a **USB 3** port and close background apps on the phone.
- Check the **Log** tab. Kairox reports `lag:` and `video:` lines when the PC or the phone falls behind.
</details>

<details>
<summary><b>The camera stops turning or jumps</b></summary>

- Put the camera start point (the crosshair in the editor) on an **empty** part of the screen.
- Raise **Pan area** in the editor so the camera finger resets less often.
- Set crouch, jump, weapons and similar buttons to **Quick tap**. A finger held on the right side can
  take over the camera in some games.
</details>

<details>
<summary><b>Buttons are in the wrong place</b></summary>

Open the editor, press **↻** to take a fresh screenshot, and drag the bubbles onto the buttons.
</details>

## 🔍 How it works

```
 PC                                                    Phone (USB)
┌──────────────────────────────┐                      ┌──────────────────────────────┐
│ app.py      settings + editor│                      │                              │
│ kairox.py   engine           │                      │   scrcpy-server (video)      │
│   Raw Input keys + mouse ────┼── touch events ────▶ │   scrcpy-server (control)    │
│   one pointer id per finger  │                      │        │ injects touches     │
│                              │                      │        ▼                     │
│ scrcpy window  ◀─────────────┼── H.264 + audio ──── │   the game                   │
└──────────────────────────────┘                      └──────────────────────────────┘
```

1. **Video and audio:** Kairox starts scrcpy with `--no-control`. The phone's hardware encoder streams the screen to a window on the PC.
2. **Input:** Kairox pushes scrcpy's server to the phone and runs a second, control-only instance on its own socket.
3. **Mapping:** keys and the mouse are read with Windows Raw Input and converted into scrcpy `INJECT_TOUCH_EVENT` messages, one Android pointer per finger: joystick, camera, fire and each button.
4. **Camera:** mouse movement drags a virtual finger from a start point. Near the screen edge it lifts and presses again with a new pointer id, so the game sees a fresh drag instead of a jump.

```
app.py              settings app and drag-and-drop layout editor (Tkinter)
kairox.py           engine: device/scrcpy setup, Raw Input, touch mapping (also runs headless)
bluestacks.py       BlueStacks 5 .cfg importer
config.default.json factory layout and settings
Kairox.bat          double-click launcher
```

## 🧘 Fair play

Kairox does what your thumbs would do, with keys instead. Each key or mouse button holds one finger
on one on-screen button for as long as you hold it. It has **no** macros, auto-fire, aim assist, recoil
control or timed tap sequences, and the BlueStacks importer skips scripts for the same reason.

Kairox is an independent project and is **not affiliated with Garena, Free Fire or BlueStacks**.
Games set their own rules about input devices and third-party tools. Check them for any game you
play; you use Kairox at your own risk.

## 🤝 Contributing

Issues and pull requests are welcome, especially:

- default layouts for more games and phones
- testing on different phones and Android versions
- latency measurements and improvements

Run `python kairox.py` to start the engine without the GUI, which is useful for debugging. Please
keep the fair-play rule: one input maps to one finger.

## 🙏 Credits

- **[scrcpy](https://github.com/Genymobile/scrcpy)** by Genymobile (Apache 2.0) does the screen mirroring and touch injection.
- **[QtScrcpy](https://github.com/barry-ran/QtScrcpy)** inspired the mouse-to-touch camera approach.

## 📄 License

[MIT](LICENSE). Free to use, change and share.
