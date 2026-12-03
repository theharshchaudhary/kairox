"""
Import a BlueStacks 5 control scheme (.cfg, exported from BlueStacks' Controls editor) into Kairox.

Brought over: Tap spots, the D-pad, Aim/pan/shoot (position, start/stop key, Y-axis ratio)
and Free look. Skipped (not fair-play or not supported): Script, Repeated-tap timing,
MOBA controls, Tilt, Zoom, Scroll.

BlueStacks positions are percentages of its own window (usually 16:9), your phone is 20:9 and the
game anchors its buttons to the screen edges, so expect to nudge a few buttons in the editor.
"""

import json
import re

_TABLE = {
    "space": "SPACE", "tab": "TAB", "escape": "ESC", "esc": "ESC", "return": "ENTER", "enter": "ENTER",
    "back": "BACKSPACE", "backspace": "BACKSPACE", "capital": "CAPS", "capslock": "CAPS", "capslk": "CAPS",
    "leftshift": "LSHIFT", "lshift": "LSHIFT", "lshiftkey": "LSHIFT", "shift": "LSHIFT", "shiftkey": "LSHIFT",
    "rightshift": "RSHIFT", "rshift": "RSHIFT", "rshiftkey": "RSHIFT",
    "leftctrl": "LCTRL", "lctrl": "LCTRL", "lcontrolkey": "LCTRL", "ctrl": "LCTRL", "control": "LCTRL",
    "controlkey": "LCTRL", "rightctrl": "RCTRL", "rctrl": "RCTRL", "rcontrolkey": "RCTRL",
    "leftalt": "LALT", "lalt": "LALT", "lmenu": "LALT", "alt": "LALT", "menu": "LALT",
    "rightalt": "RALT", "ralt": "RALT", "rmenu": "RALT",
    "oemtilde": "GRAVE", "oem3": "GRAVE", "tilde": "GRAVE", "grave": "GRAVE",
    "up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT",
    "add": "NUMADD", "subtract": "NUMSUB", "sub": "NUMSUB", "multiply": "NUMMUL", "divide": "NUMDIV",
    "decimal": "NUMDEL",
    "oemminus": "MINUS", "minus": "MINUS", "oemplus": "EQUALS", "plus": "EQUALS", "oemcomma": "COMMA",
    "comma": "COMMA", "oemperiod": "PERIOD", "period": "PERIOD", "oemquestion": "SLASH", "oem2": "SLASH",
    "oemopenbrackets": "LBRACKET", "oem4": "LBRACKET", "oemclosebrackets": "RBRACKET", "oem6": "RBRACKET",
    "oemsemicolon": "SEMICOLON", "oem1": "SEMICOLON", "oemquotes": "QUOTE", "oem7": "QUOTE",
    "oempipe": "BACKSLASH", "oem5": "BACKSLASH", "oembackslash": "BACKSLASH",
    "delete": "DELETE", "insert": "INSERT", "home": "HOME", "end": "END", "pageup": "PAGEUP",
    "prior": "PAGEUP", "pagedown": "PAGEDOWN", "next": "PAGEDOWN",
    "mouselbutton": "MOUSE_LEFT", "lbutton": "MOUSE_LEFT", "leftclick": "MOUSE_LEFT", "leftbutton": "MOUSE_LEFT",
    "mouserbutton": "MOUSE_RIGHT", "rbutton": "MOUSE_RIGHT", "rightclick": "MOUSE_RIGHT",
    "rightbutton": "MOUSE_RIGHT", "mousembutton": "MOUSE_MIDDLE", "mbutton": "MOUSE_MIDDLE",
    "middleclick": "MOUSE_MIDDLE", "middlebutton": "MOUSE_MIDDLE",
    "mousexbutton1": "MOUSE_X1", "xbutton1": "MOUSE_X1", "mousexbutton2": "MOUSE_X2", "xbutton2": "MOUSE_X2",
    "mousewheelup": "WHEEL_UP", "wheelup": "WHEEL_UP", "mousewheeldown": "WHEEL_DOWN", "wheeldown": "WHEEL_DOWN",
}


def bs_key(k):
    """BlueStacks key name -> Kairox key name (None if empty / unsupported)."""
    if not k or not isinstance(k, str):
        return None
    k = k.strip()
    if not k or "+" in k.strip("+"):  # key combos ("Shift + F") are not supported
        return None
    low = k.lower().replace(" ", "").replace("_", "")
    if low in _TABLE:
        return _TABLE[low]
    if len(k) == 1 and k.isalnum():
        return k.upper()
    m = re.fullmatch(r"d(\d)", low)
    if m:
        return m.group(1)
    m = re.fullmatch(r"(?:numpad|num|kp)(\d)", low)
    if m:
        return "NUM" + m.group(1)
    m = re.fullmatch(r"f(\d{1,2})", low)
    if m and 1 <= int(m.group(1)) <= 24:
        return "F" + m.group(1)
    return None


def _num(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _get(d, *names, default=None):
    """Case-insensitive field lookup."""
    lower = {k.lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in lower and lower[n.lower()] not in (None, ""):
            return lower[n.lower()]
    return default


def _keys(c, *names):
    out = []
    for n in names:
        for suffix in ("", "_alt1", "_alt2"):
            k = bs_key(_get(c, n + suffix))
            if k and k not in out:
                out.append(k)
    return out


def _name(c, keys, fallback):
    g = _get(c, "Guidance")
    if isinstance(g, dict):
        for v in g.values():
            if isinstance(v, str) and v.strip():
                return v.strip()
    for n in ("Name", "Description", "GuidanceCategory"):
        v = _get(c, n)
        if isinstance(v, str) and v.strip() and v.strip().upper() not in ("MISC", "DEFAULT"):
            return v.strip()
    return "%s %s" % (fallback, "/".join(keys)) if keys else fallback


def read_schemes(path):
    """Returns list of (name, scheme_dict) found in the file."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    schemes = _get(data, "ControlSchemes", default=None)
    if schemes is None and isinstance(data, dict) and _get(data, "GameControls") is not None:
        schemes = [data]
    if not isinstance(schemes, list):
        raise ValueError("No control schemes found in this file")
    return [(_get(s, "Name", default="Scheme %d" % (i + 1)), s) for i, s in enumerate(schemes)]


def remap_x(x, src_aspect, dst_aspect):
    """Move a 0..1 x position from a src_aspect screen to a dst_aspect screen.
    Game HUDs keep buttons at a fixed distance (in screen heights) from the nearest side edge,
    and keep centre elements centred."""
    if abs(src_aspect - dst_aspect) < 1e-3:
        return x
    k = src_aspect / dst_aspect
    if x < 0.4:
        return x * k
    if x > 0.6:
        return 1 - (1 - x) * k
    return 0.5 + (x - 0.5) * k


def _cond(c):
    return (_get(c, "EnableCondition", default="") or "").strip()


def convert(scheme, src_aspect=16 / 9, dst_aspect=16 / 9):
    """Convert one BlueStacks scheme -> dict(joystick, look, buttons, toggle_key, free_key,
    y_ratio, sensitivity, report)."""
    out = {"joystick": None, "look": None, "buttons": [], "toggle_key": None, "free_key": None,
           "y_ratio": None, "sensitivity": None, "report": []}
    skipped = {}

    def skip(what):
        skipped[what] = skipped.get(what, 0) + 1

    def pos(x, y):
        x, y = _num(x), _num(y)
        if x is None or y is None:
            return None
        x = remap_x(min(max(x / 100, 0), 1), src_aspect, dst_aspect)
        return round(x, 4), round(min(max(y / 100, 0), 1), 4)

    controls = [c for c in (_get(scheme, "GameControls", default=[]) or []) if isinstance(c, dict)]
    # "Smart" schemes enable different controls depending on what is on screen. Most in-match controls
    # share one condition; prefer those when a key appears more than once.
    conds = {}
    for c in controls:
        conds[_cond(c)] = conds.get(_cond(c), 0) + 1
    base = max(conds, key=conds.get) if conds else ""

    taps = []  # (priority, order, button)
    for order, c in enumerate(controls):
        t = str(c.get("$type", "")).split(",")[0].split(".")[-1].strip().lower()
        cat = str(_get(c, "GuidanceCategory", default="")).lower()
        if t == "dpad":
            p = pos(_get(c, "X"), _get(c, "Y"))
            if p and out["joystick"] is None:
                r = _num(_get(c, "XRadius", "Radius"), 8.0) / 100 * src_aspect  # % of width -> screen heights
                out["joystick"] = {"x": p[0], "y": p[1], "radius": round(min(max(r, 0.04), 0.25), 3),
                                   "up": _keys(c, "KeyUp"), "down": _keys(c, "KeyDown"),
                                   "left": _keys(c, "KeyLeft"), "right": _keys(c, "KeyRight")}
        elif t == "pan":
            if out["look"] is not None:
                continue
            p = pos(_get(c, "X"), _get(c, "Y"))
            if p:
                out["look"] = {"x": p[0], "y": p[1]}
            k = _keys(c, "KeyStartStop")
            if k:
                out["toggle_key"] = k[0]
            out["sensitivity"] = _num(_get(c, "Sensitivity"))
            out["y_ratio"] = _num(_get(c, "SensitivityRatioY"))
            if str(_get(c, "MouseAcceleration", default="false")).lower() == "true":
                out["report"].append("BlueStacks mouse acceleration was ON (Kairox always uses raw input)")
            if str(_get(c, "IsShootOnClickEnabled", default="true")).lower() != "false":
                fire = _keys(c, "KeyAction") or ["MOUSE_LEFT"]
                fp = pos(_get(c, "LButtonX"), _get(c, "LButtonY"))
                if fp:
                    taps.append((0, order, {"name": "Fire", "keys": fire, "x": fp[0], "y": fp[1]}))
            if str(_get(c, "IsLookAroundEnabled", default="false")).lower() == "true":
                lk = _keys(c, "KeyLookAround")
                lp = pos(_get(c, "LookAroundX"), _get(c, "LookAroundY"))
                if lk and lp:
                    taps.append((0, order, {"name": "Free look", "type": "freelook", "keys": lk,
                                            "x": lp[0], "y": lp[1], "radius": 0.3}))
        elif t == "script":
            name = _name(c, [], "").lower()
            k = _keys(c, "Key")
            if k and ("free mouse" in name or "mouse cursor" in name):
                if "hold" in name:
                    out["free_key"] = k[0]
                else:
                    out["toggle_key"] = k[0]
            else:
                skip("Script (macro)")
        elif t in ("tap", "taprepeat", "quickselectwheel"):
            raw = str(_get(c, "Key", default="") or "")
            if "+" in raw.strip("+"):
                skip("key combo (e.g. Ctrl + 1)")
                continue
            if cat == "driving":
                skip("Driving-only control (only active in vehicles)")
                continue
            keys = _keys(c, "Key")
            p = pos(_get(c, "X"), _get(c, "Y"))
            if not keys or not p:
                continue
            prio = 0 if _cond(c) in (base, "") else 1
            taps.append((prio, order, {"name": _name(c, keys, "Tap"), "keys": keys, "x": p[0], "y": p[1]}))
            if t == "taprepeat":
                skip("Repeated tap (imported as a normal tap)")
        elif t in ("swipe", "smartscroll"):
            skip("Swipe / scroll")
        else:
            skip(t or "unknown")

    # one key = one spot: keep the best candidate for every key
    used = set()
    for prio, order, b in sorted(taps, key=lambda x: (x[0], x[1])):
        keys = [k for k in b["keys"] if k not in used]
        if not keys:
            skip("duplicate key for another screen state")
            continue
        used.update(keys)
        b["keys"] = keys
        out["buttons"].append(b)
    if out["joystick"]:
        for d in ("up", "down", "left", "right"):
            out["joystick"][d] = [k for k in out["joystick"][d] if k not in used]
    for k, n in sorted(skipped.items()):
        out["report"].append("skipped %d x %s" % (n, k))
    return out
