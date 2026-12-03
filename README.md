# kairox
Control your freefire movement on phone from your laptop/PC

Play Free Fire (or any landscape mobile game) **on your real phone** with a PC keyboard and mouse,
the way emulator key mapping works, without needing a graphics card. The game runs on the phone; the PC
only shows the screen and sends touches.

- **Low lag:** USB + [scrcpy](https://github.com/Genymobile/scrcpy) (hardware video encoder on the phone,
  h264, raw PCM audio).
- **Real multi-touch:** WASD, mouse-look and every button are separate fingers, so you can run, aim,
  shoot and jump at the same time.
- **Raw mouse:** aim uses Windows Raw Input (no pointer acceleration), with the cursor locked to the window.
- **Plug and play:** a settings app with a drag-and-drop control editor on a live screenshot of your game.
  No code or config editing.
- **Fair play:** one key = one finger on one button. No macros, no auto-aim, no recoil scripts.

## Setup (once)
1. Install Python 3 (python.org) and scrcpy: `winget install Genymobile.scrcpy`
   (the app offers to install scrcpy if it is missing).
2. On the phone: Settings -> About -> tap *Build number* 7 times -> Developer options -> turn on
   **USB debugging** (and on OnePlus/Oppo/Realme also **USB debugging (Security settings)** if present).
3. Plug the phone in and tap **Allow** (tick *Always allow from this computer*).

## Play
1. Double-click **Kairox.bat**.
2. First time: open Free Fire's Training Ground on the phone, then click **Edit button layout**, and drag
   each circle onto the matching button in the game. Click a circle to change its key, and choose
   **Hold** (fire, sprint) or **Quick tap** (jump, crouch, weapons, heal...). Save.
3. Press **START** and click the game window.

| Key | What it does |
| --- | --- |
| F1 | Hide + lock the mouse (it turns the camera, LMB fires, RMB scopes) / show it again for menus |
| hold X | Free cursor while aiming |
| hold V | Free look (look around without turning) |
| hold LMB (aim mode) | Fire; the mouse drags the fire button to aim while shooting (BlueStacks' shoot-and-drag). Can be turned off in Controls |
| Left click / right click (cursor mode) | Tap or drag on the phone / Back |
| F9 / F10 | Mouse sensitivity down/up (saved) |
| F7 | Phone screen off/on (keeps mirroring) |
| F8 | Write the cursor position to the log |
| F12 | Release all fingers |

### Coming from BlueStacks
In **Edit button layout**, click **Import from BlueStacks (.cfg)**. It opens BlueStacks' own folder
(`C:\ProgramData\BlueStacks_nxt\Engine\UserData\InputMapper\UserFiles`); pick `com.dts.freefireth.cfg`
and your scheme. Tap spots, the D-pad, Aim/pan/shoot (fire spot, free look, Y-axis ratio) and the
free-cursor keys come across. BlueStacks is 16:9 and phones are wider, so buttons are moved to keep the
same distance from the screen edge; check them on a screenshot and drag any that are off.
Not imported: scripts/macros, repeated tap timing, key combos, swipes, vehicle-only controls.

All settings (sensitivity, resolution, FPS, bitrate, audio, auto-start, auto-launch game) are in the app.
Your settings are saved in `config.json`; `config.default.json` is the factory layout.

## How it works
`app.py` is the settings app and layout editor; `kairox.py` is the engine. The engine starts scrcpy with
`--no-control` for video and audio. Separately, it pushes scrcpy's server to the phone and runs it in
control-only mode on its own socket. It then turns Raw Input keyboard and mouse events into
`INJECT_TOUCH_EVENT` messages, one pointer id per finger.
