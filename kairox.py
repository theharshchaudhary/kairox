"""
Kairox - play a mobile game on your Android phone from your PC with keyboard + mouse,
the way an emulator's key mapping works, but the game runs on the real phone.

  * Video/audio: scrcpy (USB, hardware encoder on the phone, ~30-40 ms glass to glass).
  * Control: Kairox starts its own control-only scrcpy-server on the phone and injects
    multi-touch directly. Every key / mouse button = one finger on one HUD button,
    WASD = a finger on the joystick, mouse = a finger dragging the camera.
  * Mouse is read with Windows Raw Input (raw sensor counts, no pointer acceleration).

One input -> one touch. No macros, no auto-aim, no recoil scripts.

Run:  py kairox.py            (or double-click kairox.bat)
"""

import ctypes
import ctypes.wintypes as wt
import glob
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

WINDOW_TITLE = "Kairox"
SCID = 0x4B52584F  # "KRXO", keeps our server separate from scrcpy's own
PORT = 27199
REMOTE_JAR = "/data/local/tmp/kairox-server.jar"
CREATE_NO_WINDOW = 0x08000000

# Android MotionEvent actions
DOWN, UP, MOVE = 0, 1, 2
KEYCODE_BACK = 4

# Pointer ids (any non-negative id = a finger)
PID_JOY = 10
PID_LOOK = 11
PID_LOOK2 = 13
LOOK_START_HOLD = 0.012
TAP_TIME = 0.06  # s: how long a quick-tap button is pressed  # s: a new camera touch stays still for ~1 frame before moving  # the look finger alternates ids so every re-centre is a clean new touch
PID_CURSOR = 12
PID_BUTTON_BASE = 100


LOG_SINK = None  # the GUI replaces this with its own function


def log(*a):
    text = " ".join(str(x) for x in a)
    if LOG_SINK:
        LOG_SINK(text)
    else:
        print("[kairox]", text, flush=True)


DEFAULT_CONFIG_PATH = os.path.join(HERE, "config.default.json")


def load_config():
    """Your settings live in config.json (created from config.default.json on first run)."""
    if not os.path.exists(CONFIG_PATH):
        shutil.copyfile(DEFAULT_CONFIG_PATH, CONFIG_PATH)
    with open(DEFAULT_CONFIG_PATH, encoding="utf-8") as f:
        default = json.load(f)
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    migrate_config(cfg)
    # fill in settings added in newer versions
    for k, v in default.items():
        if k not in cfg:
            cfg[k] = v
        elif isinstance(v, dict) and k != "buttons":
            for kk, vv in v.items():
                cfg[k].setdefault(kk, vv)
    return cfg


TAP_BUTTONS = {"scope", "jump", "crouch", "prone", "heal / medkit", "weapon 1", "weapon 2",
               "weapon 3 (melee)", "gloo wall", "revive", "reload", "grenade", "interact / pick", "skill",
               "bag", "map", "mic"}


def migrate_config(cfg):
    """Upgrade settings written by older Kairox versions."""
    v = cfg.get("config_version", 1)
    if v < 2:
        for name, b in cfg.get("buttons", {}).items():
            if name.lower() in TAP_BUTTONS and "mode" not in b:
                b["mode"] = "tap"
        look = cfg.setdefault("look", {})
        if look.get("reset_radius", 0.9) < 0.5:
            look["reset_radius"] = 0.9
        if abs(look.get("x", 0.6) - 0.8221) < 1e-3:  # old aim point from the first import
            look["x"], look["y"] = 0.6, 0.4
        cfg["config_version"] = 2
    if cfg.get("config_version", 1) < 3:
        cfg.setdefault("look", {}).setdefault("fire_drag", True)
        cfg["config_version"] = 3
    if cfg.get("config_version", 1) < 4:
        # BlueStacks limits pan moves to 125 Hz; steadier for games that read touch once per frame
        if cfg.setdefault("look", {}).get("rate_hz", 250) == 250:
            cfg["look"]["rate_hz"] = 125
        cfg["config_version"] = 4
    if cfg.get("config_version", 1) < 5:
        # Snapdragon encoders: low-latency mode sends each frame as soon as it is encoded
        # (other encoders ignore the unknown key)
        sc = cfg.setdefault("scrcpy", {})
        if sc.get("codec_options", "priority=0") == "priority=0":
            sc["codec_options"] = "priority=0,vendor.qti-ext-enc-low-latency.enable=1"
        cfg["config_version"] = 5
    if cfg.get("config_version", 1) < 6:
        # matched to the user's best BlueStacks scheme ("Tweaks" field): every mouse move is sent
        # (no 125 Hz limit) and the camera finger only resets at the screen edges
        look = cfg.setdefault("look", {})
        if look.get("rate_hz", 250) == 125:
            look["rate_hz"] = 250
        if look.get("reset_radius", 1.0) < 1.0:
            look["reset_radius"] = 1.0
        cfg["config_version"] = 6
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


# --------------------------------------------------------------------------- setup

def find_scrcpy(cfg):
    cands = []
    if cfg.get("scrcpy_dir"):
        cands.append(cfg["scrcpy_dir"])
    w = shutil.which("scrcpy")
    if w:
        cands.append(os.path.dirname(os.path.realpath(w)))
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                           "Genymobile.scrcpy*", "scrcpy-win64-*")
    cands += sorted(glob.glob(pattern), reverse=True)
    for c in cands:
        if os.path.isfile(os.path.join(c, "scrcpy.exe")) and os.path.isfile(os.path.join(c, "scrcpy-server")):
            return c
    raise RuntimeError("scrcpy not found. Install it with:  winget install Genymobile.scrcpy")


def scrcpy_version(scrcpy_dir):
    out = subprocess.run([os.path.join(scrcpy_dir, "scrcpy.exe"), "--version"], capture_output=True,
                         text=True, creationflags=CREATE_NO_WINDOW).stdout
    m = re.search(r"scrcpy (\S+)", out)
    if not m:
        raise RuntimeError("Could not read scrcpy version")
    return m.group(1)


class Adb:
    def __init__(self, path):
        self.path = path
        self.serial = None

    def base(self):
        return [self.path] + (["-s", self.serial] if self.serial else [])

    def cmd(self, *args, check=True, timeout=30):
        r = subprocess.run(self.base() + list(args), capture_output=True, text=True, timeout=timeout,
                           creationflags=CREATE_NO_WINDOW)
        if check and r.returncode != 0:
            raise RuntimeError("adb %s failed: %s" % (" ".join(args), (r.stderr or r.stdout).strip()))
        return r.stdout

    def pick_device(self, wanted=None):
        out = self.cmd("devices")
        devs = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                devs.append((parts[0], parts[1]))
        if wanted:
            devs = [d for d in devs if d[0] == wanted]
        ready = [s for s, st in devs if st == "device"]
        if not ready:
            if any(st == "unauthorized" for _, st in devs):
                raise RuntimeError("Phone is 'unauthorized': unlock it and accept the 'Allow USB debugging?' prompt.")
            raise RuntimeError("No phone found. Connect it by USB with USB debugging enabled.")
        usb = [s for s in ready if ":" not in s]  # prefer USB over wifi adb (lower latency)
        self.serial = (usb or ready)[0]
        return self.serial


# --------------------------------------------------------------------------- phone control

class Phone:
    """Control-only scrcpy-server session: injects touches / keys into the phone."""

    def __init__(self, adb, server_path, version):
        self.adb = adb
        self.server_path = server_path
        self.version = version
        self.sock = None
        self.proc = None
        self.alive = False
        self.size = (2412, 1080)  # logical display size (follows rotation)
        self.dims = (1080, 2412)  # (short side, long side)
        self.probe_sent = 0.0
        self.probe_manual = False
        self.screen_on = True

    def start(self):
        self.adb.cmd("push", self.server_path, REMOTE_JAR)
        self.adb.cmd("forward", "--remove", "tcp:%d" % PORT, check=False)
        self.adb.cmd("forward", "tcp:%d" % PORT, "localabstract:scrcpy_%08x" % SCID)
        args = self.adb.base() + [
            "shell", "CLASSPATH=" + REMOTE_JAR, "app_process", "/", "com.genymobile.scrcpy.Server",
            self.version, "scid=%08x" % SCID, "log_level=warn", "tunnel_forward=true",
            "video=false", "audio=false", "control=true", "send_device_meta=false",
            "send_dummy_byte=true", "clipboard_autosync=false", "stay_awake=true",
        ]
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     errors="replace", creationflags=CREATE_NO_WINDOW)
        deadline = time.time() + 10
        while True:
            s = None
            try:
                s = socket.create_connection(("127.0.0.1", PORT), timeout=2)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                if s.recv(1):
                    break
            except OSError:
                pass
            if s:
                s.close()
            if self.proc.poll() is not None:
                raise RuntimeError("Kairox server on the phone exited (see messages above)")
            if time.time() > deadline:
                raise RuntimeError("Could not connect to the Kairox server on the phone")
            time.sleep(0.1)
        s.settimeout(None)
        self.sock = s
        self.alive = True
        threading.Thread(target=self._drain, daemon=True).start()
        self._read_size()
        self.dims = tuple(sorted(self.size))  # (short, long); orientation comes from the mirror window

    def stop(self):
        self.alive = False
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.adb.cmd("forward", "--remove", "tcp:%d" % PORT, check=False)

    def _drain(self):
        try:
            while self.sock.recv(65536):
                # device messages are only used for the latency probe (contents are discarded)
                if self.probe_sent:
                    rtt = (time.perf_counter() - self.probe_sent) * 1000
                    self.probe_sent = 0.0
                    if self.probe_manual:
                        log("latency test: %.1f ms round trip to the phone's input controller "
                            "(under ~15 ms is good)" % rtt)
                    elif rtt > 40:
                        log("lag: phone input queue backed up (%.0f ms round trip)" % rtt)
        except OSError:
            pass
        self.alive = False

    def probe_latency(self, manual=True):
        if self.probe_sent and not manual and time.perf_counter() - self.probe_sent < 1.0:
            return  # previous automatic probe still in flight
        self.probe_manual = manual
        self.probe_sent = time.perf_counter()
        self.send(struct.pack(">BB", 8, 0))  # GET_CLIPBOARD, no copy key

    def _read_size(self):
        out = self.adb.cmd("shell", "dumpsys input | grep -m1 'Viewport INTERNAL'", check=False, timeout=5)
        m = re.search(r"logicalFrame=\[-?\d+, -?\d+, (\d+), (\d+)\]", out)
        if m:
            self.size = (int(m.group(1)), int(m.group(2)))

    def send(self, data):
        if not self.alive:
            return
        try:
            self.sock.sendall(data)
        except OSError:
            self.alive = False

    def touch(self, action, pid, x, y):
        w, h = self.size
        self.send(struct.pack(">BBqiiHHHii", 2, action, pid, int(round(x)), int(round(y)), w, h,
                              0 if action == UP else 0xFFFF, 0, 0))

    def scroll(self, x, y, v):
        w, h = self.size
        vv = int(max(-1.0, min(1.0, v / 16.0)) * 0x7FFF)
        self.send(struct.pack(">BiiHHhhi", 3, int(x), int(y), w, h, 0, vv, 0))

    def key(self, keycode):
        self.send(struct.pack(">BBiii", 0, 0, keycode, 0, 0))
        self.send(struct.pack(">BBiii", 0, 1, keycode, 0, 0))

    def set_screen(self, on):
        self.screen_on = on
        self.send(struct.pack(">BB", 10, 1 if on else 0))

    def start_app(self, package):
        name = package.encode()
        self.send(struct.pack(">BB", 16, len(name)) + name)


# --------------------------------------------------------------------------- win32

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT), ("dwFlags", wt.DWORD),
                ("hwndTarget", wt.HWND)]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateCursor.argtypes = [wt.HINSTANCE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_void_p, ctypes.c_void_p]
user32.CreateCursor.restype = wt.HANDLE
kernel32.GetTickCount.restype = wt.DWORD
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
user32.RegisterRawInputDevices.restype = wt.BOOL
user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT), wt.UINT]
user32.GetRawInputData.restype = wt.UINT
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowW.restype = wt.HWND
user32.GetForegroundWindow.restype = wt.HWND
user32.IsWindow.argtypes = [wt.HWND]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.ClipCursor.argtypes = [ctypes.POINTER(wt.RECT)]
user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.MsgWaitForMultipleObjectsEx.argtypes = [wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.DWORD]
user32.MsgWaitForMultipleObjectsEx.restype = wt.DWORD
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetCursor.argtypes = [wt.HANDLE]
user32.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.DWORD, wt.BYTE, wt.DWORD]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.GetCurrentThread.restype = wt.HANDLE
kernel32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.SetThreadPriority.argtypes = [wt.HANDLE, ctypes.c_int]
kernel32.GetModuleHandleW.restype = wt.HMODULE

WM_INPUT = 0x00FF
WM_SETCURSOR = 0x0020
WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x8, 0x80, 0x08000000
LWA_ALPHA = 0x2
HWND_TOPMOST = wt.HWND(-1)
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040
RID_INPUT = 0x10000003
RIM_TYPEMOUSE, RIM_TYPEKEYBOARD = 0, 1
RIDEV_INPUTSINK = 0x100
PM_REMOVE = 1
QS_ALLINPUT = 0x04FF
MWMO_INPUTAVAILABLE = 0x4

VK_NAMES = {0x08: "BACKSPACE", 0x09: "TAB", 0x0D: "ENTER", 0x1B: "ESC", 0x20: "SPACE", 0x14: "CAPS",
            0xC0: "GRAVE", 0x25: "LEFT", 0x26: "UP", 0x27: "RIGHT", 0x28: "DOWN", 0x2D: "INSERT",
            0x2E: "DELETE", 0x24: "HOME", 0x23: "END", 0x21: "PAGEUP", 0x22: "PAGEDOWN",
            0xBA: "SEMICOLON", 0xBB: "EQUALS", 0xBC: "COMMA", 0xBD: "MINUS", 0xBE: "PERIOD", 0xBF: "SLASH",
            0xDB: "LBRACKET", 0xDC: "BACKSLASH", 0xDD: "RBRACKET", 0xDE: "QUOTE"}
VK_NAMES.update({0x30 + i: str(i) for i in range(10)})
VK_NAMES.update({0x41 + i: chr(0x41 + i) for i in range(26)})
VK_NAMES.update({0x60 + i: "NUM%d" % i for i in range(10)})
VK_NAMES.update({0x70 + i: "F%d" % (i + 1) for i in range(24)})
VK_NAMES.update({0x6A: "NUMMUL", 0x6B: "NUMADD", 0x6D: "NUMSUB", 0x6E: "NUMDEL", 0x6F: "NUMDIV"})

MOUSE_FLAGS = [(0x0001, "MOUSE_LEFT", True), (0x0002, "MOUSE_LEFT", False),
               (0x0004, "MOUSE_RIGHT", True), (0x0008, "MOUSE_RIGHT", False),
               (0x0010, "MOUSE_MIDDLE", True), (0x0020, "MOUSE_MIDDLE", False),
               (0x0040, "MOUSE_X1", True), (0x0080, "MOUSE_X1", False),
               (0x0100, "MOUSE_X2", True), (0x0200, "MOUSE_X2", False)]
RI_MOUSE_WHEEL = 0x0400


def key_name(vkey, make, flags):
    e0 = bool(flags & 2)
    if vkey == 0x10:
        return "RSHIFT" if make == 0x36 else "LSHIFT"
    if vkey == 0x11:
        return "RCTRL" if e0 else "LCTRL"
    if vkey == 0x12:
        return "RALT" if e0 else "LALT"
    return VK_NAMES.get(vkey)


def as_list(v):
    if v is None:
        return []
    return [k.upper() for k in (v if isinstance(v, list) else [v])]


# --------------------------------------------------------------------------- mapper

class Kairox:
    def __init__(self, cfg, phone, scrcpy_proc):
        self.phone = phone
        self.scrcpy_proc = scrcpy_proc
        self.hwnd_scrcpy = None
        self.focused = False
        self.aim = False
        self.free_cursor = False
        self.keys_down = set()
        self.releases = {}        # key name -> list of release callbacks
        self.fingers = {}         # pointer id -> (x, y) in device pixels
        self.joy_dirs = set()
        self.look_acc = [0.0, 0.0]
        self.scheduled = []       # (time, callback)
        self.lock_pt = None
        self.last_house = 0.0
        self.last_clip = 0.0
        self.running = True
        self.pending_cfg = None   # set from another thread to hot-reload the layout
        self.hider = None
        self.freelook = None      # (pid, button) while the free-look key is held
        self.input_delay_max = 0  # ms the oldest raw-input report waited (per report period)
        self.input_count = 0
        self.last_lag_check = time.time()
        self.firedrag = None      # (pid, button) while fire is held in "aim with the fire button" mode
        self.look_pid = PID_LOOK
        self.look_hold_until = 0.0
        self.last_look_send = 0.0
        self.last_look_move = 0.0
        self.look_interval = 1.0 / 250
        self.apply_config(cfg)

    # ---------------- config
    def apply_config(self, cfg):
        self.cfg = cfg
        self.toggle_key = cfg.get("toggle_aim_key", "F1").upper()
        self.free_key = (cfg.get("free_cursor_key") or "").upper()
        self.look_interval = 1.0 / max(60, min(1000, cfg["look"].get("rate_hz", 250)))
        self.bindings = {}
        j = cfg["joystick"]
        for d in ("up", "down", "left", "right"):
            for k in as_list(j.get(d)):
                self.bindings.setdefault(k, []).append(("joy", d))
        for i, (name, b) in enumerate(cfg["buttons"].items()):
            for k in as_list(b.get("keys")):
                self.bindings.setdefault(k, []).append(("btn", name, PID_BUTTON_BASE + i, b))

    def save_config(self):
        save_config(self.cfg)

    # ---------------- geometry
    def px(self, nx, ny):
        w, h = self.phone.size
        return nx * w, ny * h

    def content_rect(self):
        r = wt.RECT()
        user32.GetClientRect(self.hwnd_scrcpy, ctypes.byref(r))
        p = wt.POINT(0, 0)
        user32.ClientToScreen(self.hwnd_scrcpy, ctypes.byref(p))
        cw, ch = r.right, r.bottom
        w, h = self.phone.size
        s = min(cw / w, ch / h) if cw and ch else 1
        vw, vh = w * s, h * s
        return p.x + (cw - vw) / 2, p.y + (ch - vh) / 2, vw, vh

    def cursor_norm(self, clamp=False):
        if not self.hwnd_scrcpy:
            return None
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        x0, y0, w, h = self.content_rect()
        if w <= 0 or h <= 0:
            return None
        nx, ny = (pt.x - x0) / w, (pt.y - y0) / h
        if clamp:
            return min(max(nx, 0.0), 1.0), min(max(ny, 0.0), 1.0)
        if 0 <= nx <= 1 and 0 <= ny <= 1:
            return nx, ny
        return None

    # ---------------- fingers
    def fdown(self, pid, x, y):
        if pid in self.fingers:
            return False
        self.fingers[pid] = (x, y)
        self.phone.touch(DOWN, pid, x, y)
        return True

    def fmove(self, pid, x, y):
        if pid in self.fingers:
            self.fingers[pid] = (x, y)
            self.phone.touch(MOVE, pid, x, y)

    def fup(self, pid):
        if pid in self.fingers:
            x, y = self.fingers.pop(pid)
            self.phone.touch(UP, pid, x, y)

    def release_all(self):
        for pid in list(self.fingers):
            self.fup(pid)
        self.joy_dirs.clear()
        self.releases.clear()
        self.keys_down.clear()
        self.scheduled.clear()
        self.look_acc = [0.0, 0.0]
        self.freelook = None
        self.firedrag = None

    # ---------------- modes
    def aim_active(self):
        return self.aim and not self.free_cursor and self.focused

    def set_aim(self, on):
        self.aim = on
        log("mouse LOCKED + hidden (aim)" if on else "mouse UNLOCKED + visible (menus)")
        self.update_cursor_lock()

    def update_cursor_lock(self):
        if self.aim_active():
            x0, y0, w, h = self.content_rect()
            # lock the cursor in the middle of the game and hide it (like an emulator's shooting mode)
            self.lock_pt = (int(x0 + w / 2), int(y0 + h / 2))
            user32.SetCursorPos(*self.lock_pt)
            self.clip()
            self.show_hider()
        else:
            self.hide_hider()
            self.drop_look()
            if self.lock_pt:
                user32.ClipCursor(None)
                x0, y0, w, h = self.content_rect()
                user32.SetCursorPos(int(x0 + w / 2), int(y0 + h / 2))
                self.lock_pt = None

    def show_hider(self):
        """A tiny almost-invisible window under the locked cursor that sets an empty cursor shape."""
        if self.hider and self.lock_pt:
            x, y = self.lock_pt
            user32.SetWindowPos(self.hider, HWND_TOPMOST, x - 40, y - 40, 80, 80,
                                SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def hide_hider(self):
        if self.hider:
            user32.ShowWindow(self.hider, 0)

    def clip(self):
        if self.lock_pt:
            x, y = self.lock_pt
            user32.ClipCursor(ctypes.byref(wt.RECT(x, y, x + 1, y + 1)))
            self.last_clip = time.time()

    # ---------------- input events
    def on_key(self, name, down):
        if down:
            if name in self.keys_down:
                return  # auto-repeat
            self.keys_down.add(name)
        else:
            if name not in self.keys_down:
                return
            self.keys_down.discard(name)
            for fn in self.releases.pop(name, []):
                fn()
            if name == self.free_key and self.free_cursor:
                self.free_cursor = False
                self.update_cursor_lock()
            return

        if self.hotkey(name):
            return
        if name == self.toggle_key:
            self.set_aim(not self.aim)
            return
        if name == self.free_key and self.aim:
            self.free_cursor = True
            self.update_cursor_lock()
            return

        rel = []
        if name.startswith("MOUSE_") and not self.aim_active():
            self.cursor_button(name, rel)
        else:
            for act in self.bindings.get(name, ()):
                self.action_down(act, rel)
        if rel:
            self.releases[name] = rel

    def cursor_button(self, name, rel):
        if name == "MOUSE_LEFT":
            p = self.cursor_norm()
            if p and self.fdown(PID_CURSOR, *self.px(*p)):
                rel.append(lambda: self.fup(PID_CURSOR))
        elif name == "MOUSE_RIGHT":
            self.phone.key(KEYCODE_BACK)

    def action_down(self, act, rel):
        if act[0] == "joy":
            d = act[1]
            self.joy_dirs.add(d)
            self.update_joystick()

            def r():
                self.joy_dirs.discard(d)
                self.update_joystick()
            rel.append(r)
        elif act[0] == "btn":
            _, name, pid, b = act
            x, y = self.px(b["x"], b["y"])
            if b.get("type") == "freelook":
                # hold: the mouse drags the game's free-look (eye) button instead of the camera
                if self.freelook or not self.aim_active():
                    return
                self.drop_look()
                if self.fdown(pid, x, y):
                    self.freelook = (pid, b)

                    def r():
                        self.fup(pid)
                        self.freelook = None
                        self.look_acc = [0.0, 0.0]
                    rel.append(r)
                return
            if ("MOUSE_LEFT" in b.get("keys", ()) and self.aim_active() and not self.freelook
                    and self.cfg["look"].get("fire_drag", True)):
                # like BlueStacks' Aim/pan/shoot "drag from the fire button" mode: lift the camera
                # finger, press fire, and let the mouse drag the fire finger (Free Fire turns the
                # camera when the fire button is dragged). Release: the camera finger comes back.
                self.drop_look()
                if self.fdown(pid, x, y):
                    self.firedrag = (pid, b)
                    self.look_hold_until = time.perf_counter() + LOOK_START_HOLD

                    def r():
                        self.fup(pid)
                        self.firedrag = None
                        self.look_acc = [0.0, 0.0]
                    rel.append(r)
                return
            if b.get("mode") == "tap":
                # quick tap: a held finger on the right side can steal the camera in some games
                if self.fdown(pid, x, y):
                    self.scheduled.append((time.time() + TAP_TIME, lambda p=pid: self.fup(p)))
                return
            if self.fdown(pid, x, y):
                rel.append(lambda: self.fup(pid))

    def wheel(self, notches):
        if not self.focused:
            return
        if self.aim_active():
            key = "WHEEL_UP" if notches > 0 else "WHEEL_DOWN"
            for act in self.bindings.get(key, ()):
                if act[0] == "btn":
                    _, name, pid, b = act
                    if self.fdown(pid, *self.px(b["x"], b["y"])):
                        self.scheduled.append((time.time() + 0.05, lambda p=pid: self.fup(p)))
        else:
            p = self.cursor_norm()
            if p:
                self.phone.scroll(*self.px(*p), notches)

    def mouse_move(self, dx, dy):
        if self.aim_active():
            look = self.cfg["look"]
            s = look.get("sensitivity", 1.0)
            self.look_acc[0] += dx * s
            self.look_acc[1] += dy * s * look.get("y_ratio", 1.0) * (-1 if look.get("invert_y") else 1)
        elif PID_CURSOR in self.fingers:
            p = self.cursor_norm(clamp=True)
            if p:
                self.fmove(PID_CURSOR, *self.px(*p))

    def update_joystick(self):
        dx = ("right" in self.joy_dirs) - ("left" in self.joy_dirs)
        dy = ("down" in self.joy_dirs) - ("up" in self.joy_dirs)
        if dx == 0 and dy == 0:
            self.fup(PID_JOY)
            return
        j = self.cfg["joystick"]
        cx, cy = self.px(j["x"], j["y"])
        r = j["radius"] * min(self.phone.size)
        n = math.hypot(dx, dy)
        tx, ty = cx + dx / n * r, cy + dy / n * r
        if self.fdown(PID_JOY, cx, cy):
            pass
        self.fmove(PID_JOY, tx, ty)

    def flush_look(self):
        ax, ay = self.look_acc
        if not (ax or ay) or not self.aim_active():
            self.look_acc = [0.0, 0.0]
            return
        now = time.perf_counter()
        if now < self.look_hold_until or now - self.last_look_send < self.look_interval:
            return  # sent very recently: keep accumulating, the loop wakes up again shortly
        self.last_look_send = now
        ix, iy = int(ax), int(ay)  # keep sub-pixel remainder for the next flush
        if ix == 0 and iy == 0:
            return
        self.look_acc = [ax - ix, ay - iy]
        if self.freelook:
            pid, b = self.freelook
            if pid not in self.fingers:
                return
            ox, oy = self.px(b["x"], b["y"])
            R = b.get("radius", 0.3) * min(self.phone.size)
            x, y = self.fingers[pid]
            nx, ny = x + ix, y + iy
            d = math.hypot(nx - ox, ny - oy)
            if d > R:  # the eye button cannot be dragged further: stop at the edge
                nx, ny = ox + (nx - ox) * R / d, oy + (ny - oy) * R / d
            self.fmove(pid, nx, ny)
            return
        look = self.cfg["look"]
        w, h = self.phone.size
        m = 0.03 * min(w, h)  # keep the finger this far from the screen edges
        if self.firedrag:
            pid, b = self.firedrag
            if pid not in self.fingers:
                return
            x, y = self.fingers[pid]
            nx, ny = x + ix, y + iy
            if not (m <= nx <= w - m and m <= ny <= h - m):
                # reached a screen edge (e.g. pulling down against recoil): keep the fire finger
                # down so shooting never stops, and hand the camera over to the normal aim finger.
                # (BlueStacks lifts and re-presses fire here, which pauses firing for a frame.)
                self.firedrag = None
                self.look_acc = [self.look_acc[0] + ix, self.look_acc[1] + iy]
                return
            self.fmove(pid, nx, ny)
            return
        ox, oy = self.px(look["x"], look["y"])
        R = look.get("reset_radius", 0.45) * min(w, h)
        pid = self.look_pid
        if pid not in self.fingers:
            self.fdown(pid, ox, oy)
            self.look_hold_until = time.perf_counter() + LOOK_START_HOLD
            self.look_acc = [self.look_acc[0] + ix, self.look_acc[1] + iy]  # keep it for after the hold
            return
        x, y = self.fingers[pid]
        nx, ny = x + ix, y + iy
        if math.hypot(nx - ox, ny - oy) > R or not (m <= nx <= w - m and m <= ny <= h - m):
            # out of room: lift this finger and start a NEW touch (other pointer id) at the origin,
            # so the game sees a fresh drag instead of one finger jumping backwards
            self.fup(pid)
            pid = self.look_pid = PID_LOOK2 if pid == PID_LOOK else PID_LOOK
            self.fdown(pid, ox, oy)
            self.look_hold_until = time.perf_counter() + LOOK_START_HOLD
            self.look_acc = [self.look_acc[0] + ix, self.look_acc[1] + iy]
            self.last_look_move = time.perf_counter()
            return
        self.fmove(pid, nx, ny)
        self.last_look_move = time.perf_counter()

    def drop_look(self):
        self.firedrag = None
        self.fup(PID_LOOK)
        self.fup(PID_LOOK2)
        self.look_acc = [0.0, 0.0]

    def recentre_look_if_idle(self):
        """While the mouse is still, quietly lift a look finger that drifted far from the origin,
        so the next movement has the full area and resets rarely happen mid-flick."""
        pid = self.look_pid
        if pid not in self.fingers or time.perf_counter() - self.last_look_move < 0.5:
            return
        look = self.cfg["look"]
        ox, oy = self.px(look["x"], look["y"])
        x, y = self.fingers[pid]
        R = look.get("reset_radius", 0.45) * min(self.phone.size)
        if math.hypot(x - ox, y - oy) > 0.25 * R:
            self.fup(pid)
            self.look_pid = PID_LOOK2 if pid == PID_LOOK else PID_LOOK

    # ---------------- hotkeys
    def hotkey(self, name):
        if name == "F12":
            self.release_all()
            self.aim = False
            self.update_cursor_lock()
            log("PANIC: all fingers released, cursor mode")
        elif name == "F9" or name == "F10":
            look = self.cfg["look"]
            look["sensitivity"] = round(look.get("sensitivity", 1.0) * (0.9 if name == "F9" else 1.1), 3)
            self.save_config()
            log("look sensitivity = %s" % look["sensitivity"])
        elif name == "F8":
            p = self.cursor_norm()
            if p:
                log('cursor position:  "x": %.4f, "y": %.4f' % p)
        elif name == "F11":
            self.phone.probe_latency()
        elif name == "F7":
            self.phone.set_screen(not self.phone.screen_on)
            log("phone screen " + ("ON" if self.phone.screen_on else "OFF (still mirrored)"))
        elif name == "F6":
            try:
                self.pending_cfg = load_config()
            except Exception as e:
                log("config error:", e)
        else:
            return False
        return True

    # ---------------- raw input
    def on_raw_input(self, lparam):
        size = wt.UINT(0)
        hdr = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 16
        user32.GetRawInputData(lparam, RID_INPUT, None, ctypes.byref(size), hdr)
        if size.value == 0 or size.value > len(self._rawbuf):
            return
        n = user32.GetRawInputData(lparam, RID_INPUT, self._rawbuf, ctypes.byref(size), hdr)
        if n == 0xFFFFFFFF or not self.focused:
            return
        buf = self._rawbuf.raw
        rtype = struct.unpack_from("<I", buf, 0)[0]
        o = hdr
        if rtype == RIM_TYPEMOUSE:
            us_flags, bflags, bdata, _raw, lx, ly = struct.unpack_from("<H2xHhIii", buf, o)
            if (lx or ly) and not (us_flags & 1):  # relative motion only
                self.mouse_move(lx, ly)
            if bflags:
                for flag, name, down in MOUSE_FLAGS:
                    if bflags & flag:
                        self.on_key(name, down)
                if bflags & RI_MOUSE_WHEEL:
                    self.wheel(bdata / 120.0)
        elif rtype == RIM_TYPEKEYBOARD:
            make, flags, _res, vkey = struct.unpack_from("<HHHH", buf, o)
            if vkey == 0xFF:
                return
            name = key_name(vkey, make, flags)
            if name:
                self.on_key(name, not (flags & 1))

    # ---------------- housekeeping
    def find_scrcpy_window(self):
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != self.scrcpy_proc.pid:
                return None
        return hwnd

    def housekeeping(self):
        now = time.time()
        if now - self.last_lag_check >= 2.0:
            # lag watchdog: PC side (raw input waiting in our queue) and phone side (control round trip)
            if self.input_delay_max > 20:
                log("lag: PC input queue backed up %d ms (%d mouse/key reports/s)"
                    % (self.input_delay_max, self.input_count / (now - self.last_lag_check)))
            self.input_delay_max = 0
            self.input_count = 0
            self.last_lag_check = now
            if self.aim_active():
                self.phone.probe_latency(manual=False)
        if self.pending_cfg is not None:
            cfg, self.pending_cfg = self.pending_cfg, None
            self.release_all()
            self.apply_config(cfg)
            log("controls reloaded")
        if self.scheduled:
            due = [cb for t, cb in self.scheduled if t <= now]
            self.scheduled = [(t, cb) for t, cb in self.scheduled if t > now]
            for cb in due:
                cb()
        if now - self.last_house < 0.05:
            return
        self.last_house = now
        if self.scrcpy_proc.poll() is not None:
            log("scrcpy window closed")
            self.running = False
            return
        if not self.phone.alive:
            log("lost connection to the phone")
            self.running = False
            return
        if not self.hwnd_scrcpy or not user32.IsWindow(self.hwnd_scrcpy):
            self.hwnd_scrcpy = self.find_scrcpy_window()
        if self.hwnd_scrcpy:
            r = wt.RECT()
            user32.GetClientRect(self.hwnd_scrcpy, ctypes.byref(r))
            if r.right and r.bottom:
                short, long_ = self.phone.dims
                self.phone.size = (long_, short) if r.right >= r.bottom else (short, long_)
        focused = bool(self.hwnd_scrcpy) and user32.GetForegroundWindow() == self.hwnd_scrcpy
        if focused != self.focused:
            self.focused = focused
            if not focused:
                self.release_all()
                self.free_cursor = False
                self.hide_hider()
                if self.lock_pt:
                    user32.ClipCursor(None)
                    self.lock_pt = None
            else:
                self.update_cursor_lock()
        elif self.aim_active() and now - self.last_clip > 0.25:
            self.update_cursor_lock() if not self.lock_pt else self.clip()

    # ---------------- main loop
    def run(self):
        set_dpi_aware()
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)  # 1 ms timer resolution instead of 15.6 ms
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x80)  # HIGH_PRIORITY_CLASS
            kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 2)  # THREAD_PRIORITY_HIGHEST
        except Exception:
            pass
        self._rawbuf = ctypes.create_string_buffer(256)
        hinst = kernel32.GetModuleHandleW(None)

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_INPUT:
                try:
                    self.on_raw_input(lparam)
                except Exception:
                    log(traceback.format_exc())
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = "KairoxRawInput%d" % id(self)
        user32.RegisterClassW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(0, wc.lpszClassName, "kairox-input", 0, 0, 0, 0, 0,
                                      None, None, hinst, None)
        # The hider sits under the locked cursor, so Windows sends it a message for every mouse
        # report. Use the plain Windows window procedure (no Python per message) and a transparent
        # class cursor; WS_EX_NOACTIVATE keeps clicks from taking focus away from the game window.
        self._hider_proc = WNDPROC(ctypes.cast(user32.DefWindowProcW, ctypes.c_void_p).value)
        self._blank_cursor = user32.CreateCursor(hinst, 0, 0, 32, 32, bytes([0xFF]) * 128, bytes(128))
        hc = WNDCLASSW()
        hc.lpfnWndProc = self._hider_proc
        hc.hCursor = self._blank_cursor
        hc.hInstance = hinst
        hc.lpszClassName = "KairoxCursorHider%d" % id(self)
        user32.RegisterClassW(ctypes.byref(hc))
        self.hider = user32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                                            hc.lpszClassName, "", WS_POPUP, 0, 0, 80, 80,
                                            None, None, hinst, None)
        user32.SetLayeredWindowAttributes(self.hider, 0, 1, LWA_ALPHA)  # alpha 1/255: invisible but clickable

        devs = (RAWINPUTDEVICE * 2)(RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK, hwnd),
                                    RAWINPUTDEVICE(1, 6, RIDEV_INPUTSINK, hwnd))
        if not user32.RegisterRawInputDevices(devs, 2, ctypes.sizeof(RAWINPUTDEVICE)):
            raise ctypes.WinError(ctypes.get_last_error())

        msg = wt.MSG()
        try:
            while self.running:
                if self.look_acc[0] or self.look_acc[1] or self.look_hold_until > time.perf_counter():
                    timeout = 2
                elif self.scheduled:
                    timeout = 5
                else:
                    timeout = 50
                user32.MsgWaitForMultipleObjectsEx(0, None, timeout, QS_ALLINPUT, MWMO_INPUTAVAILABLE)
                # raw input first, handled directly; measure how long reports waited in the queue
                now_tick = kernel32.GetTickCount()
                while user32.PeekMessageW(ctypes.byref(msg), None, WM_INPUT, WM_INPUT, PM_REMOVE):
                    delay = (now_tick - msg.time) & 0xFFFFFFFF
                    if delay < 10000 and delay > self.input_delay_max:
                        self.input_delay_max = delay
                    self.input_count += 1
                    try:
                        self.on_raw_input(msg.lParam)
                    except Exception:
                        log(traceback.format_exc())
                    if msg.wParam == 0:  # RIM_INPUT (foreground): let Windows clean up
                        user32.DefWindowProcW(msg.hWnd, msg.message, msg.wParam, msg.lParam)
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    user32.DispatchMessageW(ctypes.byref(msg))
                # all pending mouse motion has been accumulated: send one touch move for it
                self.flush_look()
                self.recentre_look_if_idle()
                self.housekeeping()
        finally:
            user32.ClipCursor(None)
            self.release_all()
            devs = (RAWINPUTDEVICE * 2)(RAWINPUTDEVICE(1, 2, 0x1, None), RAWINPUTDEVICE(1, 6, 0x1, None))
            user32.RegisterRawInputDevices(devs, 2, ctypes.sizeof(RAWINPUTDEVICE))  # RIDEV_REMOVE
            user32.DestroyWindow(hwnd)
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass
            if self.hider:
                user32.DestroyWindow(self.hider)
                self.hider = None


# --------------------------------------------------------------------------- main

def launch_scrcpy(scrcpy_dir, serial, cfg):
    sc = cfg.get("scrcpy", {})
    args = [os.path.join(scrcpy_dir, "scrcpy.exe"), "-s", serial, "--no-control",
            "--window-title=" + WINDOW_TITLE, "--shortcut-mod=rctrl",
            "--video-codec=" + sc.get("video_codec", "h264"),
            "--max-size=%d" % sc.get("max_size", 1600),
            "--max-fps=%d" % sc.get("max_fps", 90),
            "--video-bit-rate=" + str(sc.get("bit_rate", "12M")),
            "--print-fps"]
    if sc.get("codec_options", "priority=0,vendor.qti-ext-enc-low-latency.enable=1"):
        args.append("--video-codec-options=" + sc.get("codec_options", "priority=0,vendor.qti-ext-enc-low-latency.enable=1"))  # 0 = real-time
    if sc.get("audio", True):
        args += ["--audio-codec=raw", "--audio-buffer=%d" % sc.get("audio_buffer_ms", 40)]
    else:
        args += ["--no-audio"]
    if sc.get("fullscreen"):
        args.append("--fullscreen")
    args += sc.get("extra_args", [])
    return subprocess.Popen(args, cwd=scrcpy_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace", creationflags=CREATE_NO_WINDOW)


FPS_RE = re.compile(r"(\d+) fps(?: \(\+(\d+) frames? skipped\))?")


def pipe_to_log(proc, prefix, target_fps=None):
    """Forward scrcpy output to the log. FPS lines (one per second) are only shown when frames
    are dropped by the phone (low fps) or skipped by the PC (frames arrived faster than shown)."""
    state = {"last": 0.0, "low": 0}

    def run():
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            m = FPS_RE.search(line)
            if m:
                fps, skipped = int(m.group(1)), int(m.group(2) or 0)
                state["low"] = state["low"] + 1 if target_fps and fps < target_fps * 0.85 else 0
                now = time.time()
                if (skipped or state["low"] >= 2) and now - state["last"] > 5:
                    state["last"] = now
                    why = []
                    if state["low"]:
                        why.append("phone sent only %d fps (normal on still menus)" % fps)
                    if skipped:
                        why.append("PC skipped %d frames" % skipped)
                    log("video: " + ", ".join(why))
                continue
            log(prefix + line)
    threading.Thread(target=run, daemon=True).start()


def set_dpi_aware():
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


class DeviceWatcher:
    """Cheap status check used by the GUI for plug-and-play."""

    def __init__(self, scrcpy_dir):
        self.adb = Adb(os.path.join(scrcpy_dir, "adb.exe"))
        self.names = {}

    def status(self, wanted=None):
        """Returns (state, serial, name) with state in ready / unauthorized / offline / none."""
        try:
            out = self.adb.cmd("devices", timeout=10)
        except Exception:
            return "none", None, None
        devs = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and (not wanted or parts[0] == wanted):
                devs.append((parts[0], parts[1]))
        ready = [s for s, st in devs if st == "device"]
        if ready:
            usb = [s for s in ready if ":" not in s]
            serial = (usb or ready)[0]
            if serial not in self.names:
                a = Adb(self.adb.path)
                a.serial = serial
                name = ""
                for prop in ("ro.vendor.oplus.market.name", "ro.product.marketname",
                             "ro.product.vendor.marketname", "ro.product.model"):
                    name = a.cmd("shell", "getprop " + prop, check=False, timeout=5).strip()
                    if name:
                        break
                self.names[serial] = name or serial
            return "ready", serial, self.names[serial]
        if any(st == "unauthorized" for _, st in devs):
            return "unauthorized", None, None
        if devs:
            return "offline", None, None
        return "none", None, None

    def screenshot_png(self, serial):
        r = subprocess.run([self.adb.path, "-s", serial, "exec-out", "screencap", "-p"], capture_output=True,
                           timeout=20, creationflags=CREATE_NO_WINDOW)
        if r.returncode != 0 or r.stdout[1:4] != b"PNG":
            raise RuntimeError("screenshot failed")
        return r.stdout


class Session:
    """One play session: control server + scrcpy window + input mapper. run() blocks."""

    def __init__(self, cfg, scrcpy_dir):
        self.cfg = cfg
        self.scrcpy_dir = scrcpy_dir
        self.stopping = False
        self.mapper = None
        self.phone = None
        self.scrcpy_proc = None

    def stop(self):
        self.stopping = True
        if self.mapper:
            self.mapper.running = False

    def reload(self, cfg):
        self.cfg = cfg
        if self.mapper:
            self.mapper.pending_cfg = cfg

    def run(self):
        cfg = self.cfg
        try:
            version = scrcpy_version(self.scrcpy_dir)
            adb = Adb(os.path.join(self.scrcpy_dir, "adb.exe"))
            serial = adb.pick_device(cfg.get("serial"))
            log("phone %s, scrcpy %s" % (serial, version))
            self.phone = Phone(adb, os.path.join(self.scrcpy_dir, "scrcpy-server"), version)
            self.phone.start()
            pipe_to_log(self.phone.proc, "phone: ")
            log("control channel connected (display %dx%d)" % self.phone.size)
            if self.stopping:
                return
            if cfg.get("launch_app_on_start") and cfg.get("launch_app"):
                self.phone.start_app(cfg["launch_app"])
            self.scrcpy_proc = launch_scrcpy(self.scrcpy_dir, serial, cfg)
            pipe_to_log(self.scrcpy_proc, "scrcpy: ", self.cfg.get("scrcpy", {}).get("max_fps", 60))
            self.mapper = Kairox(cfg, self.phone, self.scrcpy_proc)
            if self.stopping:
                return
            if cfg.get("screen_off_while_playing"):
                time.sleep(1.5)  # let scrcpy start capturing first
                self.phone.set_screen(False)
            log("ready - click the game window. %s = aim mode on/off, hold %s = free cursor"
                % (self.mapper.toggle_key, self.mapper.free_key))
            self.mapper.run()
        except Exception as e:
            log("ERROR: %s" % e)
        finally:
            if self.phone:
                if not self.phone.screen_on:
                    self.phone.set_screen(True)
                    time.sleep(0.1)
                self.phone.stop()
            if self.scrcpy_proc and self.scrcpy_proc.poll() is None:
                self.scrcpy_proc.terminate()
            log("stopped")


def main():
    """Headless mode: py kairox.py"""
    cfg = load_config()
    s = Session(cfg, find_scrcpy(cfg))
    try:
        s.run()
    except KeyboardInterrupt:
        s.stop()


if __name__ == "__main__":
    main()
