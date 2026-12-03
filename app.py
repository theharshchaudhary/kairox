"""
Kairox app - settings window + visual control editor.
Start it with Kairox.bat (or: pyw app.py).
"""

import base64
import copy
import json
import math
import os
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import kairox as K

DEFAULT_CONFIG_PATH = os.path.join(K.HERE, "config.default.json")

PRETTY = {"MOUSE_LEFT": "LMB", "MOUSE_RIGHT": "RMB", "MOUSE_MIDDLE": "MMB", "MOUSE_X1": "M4",
          "MOUSE_X2": "M5", "WHEEL_UP": "Wheel↑", "WHEEL_DOWN": "Wheel↓", "GRAVE": "`",
          "SPACE": "Space", "LCTRL": "LCtrl", "RCTRL": "RCtrl", "LSHIFT": "LShift", "RSHIFT": "RShift",
          "LALT": "LAlt", "RALT": "RAlt", "TAB": "Tab", "CAPS": "Caps", "ESC": "Esc", "ENTER": "Enter"}
RESERVED = {"F6", "F7", "F8", "F9", "F10", "F11", "F12"}
GAMES = ["com.dts.freefireth", "com.dts.freefiremax"]

BG = "#15171c"
PANEL = "#1e2129"
FG = "#e8e8ea"
MUTED = "#9aa0aa"
ACCENT = "#ff7a1a"
GOOD = "#3ccf6e"
BAD = "#ff5050"


def pretty(k):
    return PRETTY.get(k, k)


def keys_text(keys):
    return " / ".join(pretty(k) for k in keys) if keys else "(none)"


def tk_key_name(e):
    special = {"Shift_L": "LSHIFT", "Shift_R": "RSHIFT", "Control_L": "LCTRL", "Control_R": "RCTRL",
               "Alt_L": "LALT", "Alt_R": "RALT"}
    if e.keysym in special:
        return special[e.keysym]
    return K.VK_NAMES.get(e.keycode)


def capture_key(parent, title="Press a key"):
    """Modal: returns the key / mouse button name the user presses, or None."""
    result = {"key": None}
    w = tk.Toplevel(parent)
    w.title(title)
    w.configure(bg=PANEL)
    w.transient(parent)
    w.resizable(False, False)
    tk.Label(w, text="Press a key, or click / scroll a mouse button\ninside this box",
             bg=PANEL, fg=FG, font=("Segoe UI", 12), padx=30, pady=20).pack()
    box = tk.Label(w, text="◎", bg="#2a2e38", fg=ACCENT, font=("Segoe UI", 28), width=12, height=2)
    box.pack(padx=20, pady=(0, 10))
    tk.Label(w, text="Esc = cancel", bg=PANEL, fg=MUTED).pack(pady=(0, 12))

    def done(name):
        result["key"] = name
        w.destroy()

    def on_key(e):
        if e.keysym == "Escape":
            done(None)
            return "break"
        name = tk_key_name(e)
        if name:
            done(name)
        return "break"

    mouse = {1: "MOUSE_LEFT", 2: "MOUSE_MIDDLE", 3: "MOUSE_RIGHT", 4: "MOUSE_X1", 5: "MOUSE_X2"}
    for n, name in mouse.items():
        box.bind("<Button-%d>" % n, lambda e, nm=name: done(nm))
    box.bind("<MouseWheel>", lambda e: done("WHEEL_UP" if e.delta > 0 else "WHEEL_DOWN"))
    w.bind("<KeyPress>", on_key)
    w.update_idletasks()
    x = parent.winfo_rootx() + parent.winfo_width() // 2 - w.winfo_width() // 2
    y = parent.winfo_rooty() + parent.winfo_height() // 2 - w.winfo_height() // 2
    w.geometry("+%d+%d" % (max(x, 0), max(y, 0)))
    w.grab_set()
    w.focus_force()
    parent.wait_window(w)
    return result["key"]


# =========================================================================== layout editor

class LayoutEditor(tk.Toplevel):
    """BlueStacks-style controls editor: key bubbles over a live screenshot of the game."""

    BUBBLE = 17
    BS_DIR = r"C:\ProgramData\BlueStacks_nxt\Engine\UserData\InputMapper\UserFiles"

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Kairox - Controls editor")
        self.configure(bg=BG)
        cfg = app.cfg
        self.joy = copy.deepcopy(cfg["joystick"])
        self.look = copy.deepcopy(cfg["look"])
        self.buttons = [dict(name=n, **copy.deepcopy(b)) for n, b in cfg["buttons"].items()]
        self.toggle_key = cfg.get("toggle_aim_key", "F1")
        self.free_key = cfg.get("free_cursor_key", "X")
        self.sel = None          # ("btn", i) | ("joy",) | ("joydir", d) | ("look",)
        self.drag = None
        self.place_mode = None   # "tap" | "dpad" | "aim" | "freelook"
        self.photo = None
        self.aspect = 2412 / 1080

        sw = self.winfo_screenwidth()
        self.disp_w = min(1300, sw - int(380 * self.winfo_fpixels("1i") / 96.0))
        self.disp_h = int(self.disp_w / self.aspect)

        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True)
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=10)
        self.info = tk.Label(left, text="Taking a screenshot of your phone...", bg=BG, fg=MUTED,
                             font=("Segoe UI", 10), anchor="w")
        self.info.pack(fill="x")
        self.canvas = tk.Canvas(left, width=self.disp_w, height=self.disp_h, bg="#0b0c0f",
                                highlightthickness=1, highlightbackground="#333", cursor="arrow")
        self.canvas.pack(pady=(6, 0))
        self.status = tk.Label(left, text="", bg=BG, fg=ACCENT, anchor="w", font=("Segoe UI", 10))
        self.status.pack(fill="x", pady=(6, 0))

        scale = self.winfo_fpixels("1i") / 96.0  # Windows display scaling (125%, 150%...)
        self.panel = tk.Frame(main, bg=PANEL, width=int(340 * scale))
        self.panel.pack(side="left", fill="y")
        self.panel.pack_propagate(False)
        self.build_panel()

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        self.canvas.bind("<ButtonPress-3>", self.on_right)
        self.bind("<KeyPress>", self.on_key)

        # tall enough for the fine-tune panel, but never taller than the screen
        sh = self.winfo_screenheight()
        self.minsize(0, min(sh - int(130 * scale), int(800 * scale)))
        self.geometry("+%d+%d" % (int(10 * scale), int(10 * scale)))
        self.redraw()
        self.show_tune()
        self.load_screenshot()
        self.focus_force()

    # ------------------------------------------------------------------ panel
    def build_panel(self):
        p = self.panel
        hdr = tk.Frame(p, bg=PANEL)
        hdr.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(hdr, text="Controls editor", bg=PANEL, fg=FG, font=("Segoe UI", 14, "bold")).pack(side="left")
        ttk.Button(hdr, text="\u21bb", width=3, command=self.load_screenshot).pack(side="right")

        tk.Label(p, text="Control scheme", bg=PANEL, fg=MUTED).pack(anchor="w", padx=16)
        ttk.Button(p, text="\u2913  Import from BlueStacks (.cfg)", command=self.import_bluestacks).pack(
            fill="x", padx=16, pady=(4, 12))

        tk.Label(p, text="Add controls", bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16)
        tk.Label(p, text="Click a control, then click on the screen to place it.\n"
                         "Click a bubble and press a key to bind it. Right-click to fine-tune.",
                 bg=PANEL, fg=MUTED, justify="left", wraplength=320, font=("Segoe UI", 9)).pack(
            anchor="w", padx=16, pady=(2, 8))
        grid = tk.Frame(p, bg=PANEL)
        grid.pack(padx=12, fill="x")
        grid.columnconfigure(0, weight=1, uniform="t")
        grid.columnconfigure(1, weight=1, uniform="t")
        tiles = [("\u25cf", "Tap spot", "tap"), ("\u2725", "D-pad", "dpad"),
                 ("\u2316", "Aim, pan\nand shoot", "aim"), ("\u25c9", "Free look", "freelook")]
        self.tiles = {}
        for i, (icon, label, mode) in enumerate(tiles):
            f = tk.Frame(grid, bg="#2a2e38", cursor="hand2")
            f.grid(row=i // 2, column=i % 2, padx=4, pady=4, sticky="nsew")
            a = tk.Label(f, text=icon, bg="#2a2e38", fg=FG, font=("Segoe UI Symbol", 18))
            a.pack(pady=(8, 0))
            b = tk.Label(f, text=" ".join(label.split()), bg="#2a2e38", fg=FG, font=("Segoe UI", 9))
            b.pack(pady=(0, 8))
            for w in (f, a, b):
                w.bind("<Button-1>", lambda e, m=mode: self.set_place_mode(m))
            self.tiles[mode] = (f, a, b)

        bottom = tk.Frame(p, bg=PANEL)
        bottom.pack(fill="x", side="bottom", padx=12, pady=12)
        self.tune = tk.Frame(p, bg=PANEL)
        self.tune.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        ttk.Button(bottom, text="Reset", command=self.reset_defaults).pack(side="left", expand=True, fill="x")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="left", expand=True, fill="x", padx=6)
        ttk.Button(bottom, text="Save", command=self.save).pack(side="left", expand=True, fill="x")

    def set_place_mode(self, mode):
        self.place_mode = None if self.place_mode == mode else mode
        for m, ws in self.tiles.items():
            col = ACCENT if m == self.place_mode else "#2a2e38"
            fg = "#111" if m == self.place_mode else FG
            for w in ws:
                w.config(bg=col)
                if isinstance(w, tk.Label):
                    w.config(fg=fg)
        if self.place_mode:
            self.status.config(text="Click on the game screen to place it")
            self.canvas.config(cursor="crosshair")
        else:
            self.status.config(text="")
            self.canvas.config(cursor="arrow")

    # ------------------------------------------------------------------ screenshot
    def load_screenshot(self, tries=0):
        st = self.app.device
        if st[0] != "ready" and tries < 6 and self.app.watcher:
            self.after(500, lambda: self.load_screenshot(tries + 1))
            return
        if st[0] != "ready":
            self.info.config(text="Phone not connected - editing on a blank screen.", fg=MUTED)
            return
        self.info.config(text="Taking a screenshot of your phone...", fg=MUTED)

        def work():
            try:
                png = self.app.watcher.screenshot_png(st[1])
                self.after(0, lambda: self.show_png(png))
            except Exception as e:
                msg = "Screenshot failed: %s" % e
                self.after(0, lambda: self.info.config(text=msg, fg=BAD))
        threading.Thread(target=work, daemon=True).start()

    def show_png(self, png):
        if not self.winfo_exists():
            return
        try:
            img = tk.PhotoImage(data=base64.b64encode(png))
        except tk.TclError as e:
            self.info.config(text="Could not read screenshot: %s" % e, fg=BAD)
            return
        w, h = img.width(), img.height()
        if h > w:
            self.info.config(text="Your phone is in portrait. Open Free Fire (Training Ground is best), "
                                  "then press \u21bb to retake the screenshot.", fg=ACCENT)
            return
        self.aspect = w / h
        k = max(1, math.ceil(w / self.disp_w))
        self.photo = img.subsample(k, k)
        self.disp_w, self.disp_h = self.photo.width(), self.photo.height()
        self.canvas.config(width=self.disp_w, height=self.disp_h)
        self.info.config(text="Your game screen. Drag bubbles onto the game's buttons.", fg=FG)
        self.redraw()

    # ------------------------------------------------------------------ drawing
    def to_px(self, nx, ny):
        return nx * self.disp_w, ny * self.disp_h

    def bubble(self, x, y, text, tags, selected=False, r=None, fill="#f2f2f2", fg="#111"):
        r = r or self.BUBBLE
        c = self.canvas
        t = c.create_text(x, y, text=text, fill=fg, font=("Segoe UI", 9, "bold"), tags=tags)
        bb = c.bbox(t)
        rx = max(r, (bb[2] - bb[0]) / 2 + 7)   # pill shape for long names like "Space"
        ry = r
        if selected:
            c.create_oval(x - rx - 4, y - ry - 4, x + rx + 4, y + ry + 4, outline=ACCENT, width=3, tags=tags)
        o = c.create_oval(x - rx, y - ry, x + rx, y + ry, fill=fill, outline="#bbb", tags=tags)
        c.tag_lower(o, t)

    def caption(self, x, y, text, tags, color=FG):
        t = self.canvas.create_text(x, y, text=text, fill=color, font=("Segoe UI", 8), tags=tags)
        bb = self.canvas.bbox(t)
        bg = self.canvas.create_rectangle(bb[0] - 3, bb[1] - 1, bb[2] + 3, bb[3] + 1, fill="#000",
                                          outline="", stipple="gray50", tags=tags)
        self.canvas.tag_lower(bg, t)

    def redraw(self):
        c = self.canvas
        c.delete("all")
        if self.photo:
            c.create_image(0, 0, image=self.photo, anchor="nw")
        h = self.disp_h
        # D-pad: white ring with a bubble per direction (like BlueStacks)
        x, y = self.to_px(self.joy["x"], self.joy["y"])
        r = self.joy["radius"] * h
        sel = self.sel and self.sel[0] in ("joy", "joydir")
        c.create_oval(x - r, y - r, x + r, y + r, outline=ACCENT if sel else "#f2f2f2", width=3, tags=("joy",))
        c.create_line(x - r * 0.5, y - r * 0.5, x + r * 0.5, y + r * 0.5, fill="#f2f2f2", width=2, tags=("joy",))
        c.create_line(x - r * 0.5, y + r * 0.5, x + r * 0.5, y - r * 0.5, fill="#f2f2f2", width=2, tags=("joy",))
        for d, dx, dy in (("up", 0, -1), ("down", 0, 1), ("left", -1, 0), ("right", 1, 0)):
            keys = self.joy.get(d, [])
            self.bubble(x + dx * r * 0.62, y + dy * r * 0.62, pretty(keys[0]) if keys else "?",
                        ("joydir", d), selected=self.sel == ("joydir", d), r=14)
        # Aim, pan and shoot
        x, y = self.to_px(self.look["x"], self.look["y"])
        sel = self.sel == ("look",)
        if sel:
            rr = self.look.get("reset_radius", 0.2) * h
            c.create_oval(x - rr, y - rr, x + rr, y + rr, outline="#f2f2f2", dash=(4, 4), tags=("look",))
        c.create_oval(x - 26, y - 26, x + 26, y + 26, outline=ACCENT if sel else "#f2f2f2", width=2, tags=("look",))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            c.create_line(x + dx * 18, y + dy * 18, x + dx * 34, y + dy * 34, fill="#f2f2f2", width=2,
                          tags=("look",))
        self.bubble(x, y, pretty(self.toggle_key), ("look",), r=15)
        self.caption(x - 62, y, "X %.2f" % self.look.get("sensitivity", 1.0), ("look",))
        self.caption(x + 62, y, "%.2f Y" % self.look.get("y_ratio", 1.0), ("look",))
        # tap spots / free look
        for i, b in enumerate(self.buttons):
            x, y = self.to_px(b["x"], b["y"])
            tag = ("btn", str(i))
            sel = self.sel == ("btn", i)
            keys = b.get("keys", [])
            label = pretty(keys[0]) if keys else "?"
            if len(keys) > 1:
                label += "+"
            if b.get("type") == "freelook":
                if sel:
                    rr = b.get("radius", 0.3) * h
                    c.create_oval(x - rr, y - rr, x + rr, y + rr, outline="#f2f2f2", dash=(2, 4), tags=tag)
                self.bubble(x, y, "\u25c9 " + label, tag, selected=sel, r=20, fill="#cfe8ff")
            else:
                self.bubble(x, y, label, tag, selected=sel)
            if sel:
                self.caption(x, y + self.BUBBLE + 12, b["name"], tag, ACCENT)

    # ------------------------------------------------------------------ mouse
    def hit(self, event):
        items = self.canvas.find_overlapping(event.x - 2, event.y - 2, event.x + 2, event.y + 2)
        order = []
        for it in reversed(items):
            tags = self.canvas.gettags(it)
            if "btn" in tags:
                order.append((0, ("btn", int([t for t in tags if t.isdigit()][0]))))
            elif "joydir" in tags:
                order.append((1, ("joydir", [t for t in tags if t in ("up", "down", "left", "right")][0])))
            elif "look" in tags:
                order.append((2, ("look",)))
            elif "joy" in tags:
                order.append((3, ("joy",)))
        return min(order)[1] if order else None

    def model(self, sel):
        if sel[0] == "btn":
            return self.buttons[sel[1]]
        if sel[0] in ("joy", "joydir"):
            return self.joy
        return self.look

    def on_press(self, e):
        self.focus_set()
        nx, ny = round(e.x / self.disp_w, 4), round(e.y / self.disp_h, 4)
        if self.place_mode:
            mode = self.place_mode
            self.set_place_mode(mode)  # toggles off
            if mode == "tap":
                self.add_button(nx, ny)
            elif mode == "freelook":
                self.add_button(nx, ny, freelook=True)
            elif mode == "dpad":
                self.joy.update(x=nx, y=ny)
                self.sel = ("joy",)
            elif mode == "aim":
                self.look.update(x=nx, y=ny)
                self.sel = ("look",)
            self.redraw()
            self.show_tune()
            return
        s = self.hit(e)
        self.sel = s
        if s:
            m = self.model(s)
            px, py = self.to_px(m["x"], m["y"])
            self.drag = (s, px - e.x, py - e.y)
            if s[0] == "btn":
                self.status.config(text="%s - press a key to bind it" % self.buttons[s[1]]["name"])
            elif s[0] == "joydir":
                self.status.config(text="Move %s - press a key to bind it" % s[1])
            elif s[0] == "look":
                self.status.config(text="Aim, pan and shoot - press a key to set the show/hide + lock key")
        else:
            self.status.config(text="")
        self.redraw()
        self.show_tune()

    def on_drag(self, e):
        if not self.drag:
            return
        s, ox, oy = self.drag
        m = self.model(s)
        m["x"] = round(min(max((e.x + ox) / self.disp_w, 0), 1), 4)
        m["y"] = round(min(max((e.y + oy) / self.disp_h, 0), 1), 4)
        self.redraw()

    def on_right(self, e):
        s = self.hit(e)
        if s:
            self.sel = s
            self.redraw()
            self.show_tune()

    # ------------------------------------------------------------------ keys
    def on_key(self, e):
        if isinstance(self.focus_get(), (tk.Entry, ttk.Entry)):
            return
        if e.keysym == "Escape":
            self.sel = None
            self.set_place_mode(None) if self.place_mode else None
            self.redraw()
            self.show_tune()
            return "break"
        if e.keysym == "Delete" and self.sel and self.sel[0] == "btn":
            self.delete_selected()
            return "break"
        if not self.sel:
            return
        name = tk_key_name(e)
        if name:
            self.assign(name, replace=True)
        return "break"

    def check_key(self, k):
        if k in RESERVED:
            self.status.config(text="%s is a Kairox hotkey (F6-F10, F12) - pick another key." % k)
            return False
        return True

    def take_key(self, key, keep=None, keep_dir=None):
        taken = []
        for b in self.buttons:
            if b is not keep and key in b.get("keys", []):
                b["keys"].remove(key)
                taken.append(b["name"])
        for d in ("up", "down", "left", "right"):
            if d != keep_dir and key in self.joy.get(d, []):
                self.joy[d].remove(key)
                taken.append("Move " + d)
        if self.toggle_key == key and keep != "toggle":
            taken.append("show/hide mouse (now unset!)")
        if self.free_key == key and keep != "free":
            self.free_key = ""
            taken.append("free cursor")
        return taken

    def assign(self, k, replace):
        """Bind key k to the selected control (BlueStacks: select a bubble, press a key)."""
        if not self.check_key(k):
            return
        s = self.sel
        if s[0] == "btn":
            b = self.buttons[s[1]]
            taken = self.take_key(k, keep=b)
            if replace:
                b["keys"] = [k]
            elif k not in b["keys"]:
                b["keys"].append(k)
        elif s[0] == "joydir":
            taken = self.take_key(k, keep_dir=s[1])
            self.joy[s[1]] = [k] if replace else self.joy.get(s[1], []) + [k]
        elif s[0] == "look":
            if k.startswith("MOUSE_") or k.startswith("WHEEL"):
                self.status.config(text="Use a keyboard key for show/hide mouse.")
                return
            taken = self.take_key(k, keep="toggle")
            self.toggle_key = k
        else:
            return
        self.status.config(text=("%s bound. Removed from: %s" % (pretty(k), ", ".join(taken))) if taken
                           else "%s bound" % pretty(k))
        self.redraw()
        self.show_tune()

    def assign_captured(self, replace):
        k = capture_key(self, "Press a key or mouse button")
        if k:
            self.assign(k, replace)

    # ------------------------------------------------------------------ edits
    def add_button(self, nx, ny, freelook=False):
        names = {b["name"] for b in self.buttons}
        base = "Free look" if freelook else "Tap"
        n, name = 1, base
        while name in names:
            n += 1
            name = "%s %d" % (base, n)
        b = {"name": name, "keys": [], "x": nx, "y": ny}
        if freelook:
            b.update(type="freelook", radius=0.3)
        self.buttons.append(b)
        self.sel = ("btn", len(self.buttons) - 1)
        self.status.config(text="Now press the key for %s" % name)
        self.redraw()
        self.show_tune()

    def delete_selected(self):
        if self.sel and self.sel[0] == "btn":
            del self.buttons[self.sel[1]]
            self.sel = None
            self.redraw()
            self.show_tune()

    def reset_defaults(self):
        if not messagebox.askyesno("Kairox", "Reset all controls to the default layout?", parent=self):
            return
        try:
            with open(DEFAULT_CONFIG_PATH, encoding="utf-8") as f:
                d = json.load(f)
        except Exception as e:
            messagebox.showerror("Kairox", "Could not read default layout: %s" % e, parent=self)
            return
        self.joy = d["joystick"]
        self.look.update({k: d["look"][k] for k in ("x", "y", "reset_radius", "y_ratio") if k in d["look"]})
        self.buttons = [dict(name=n, **b) for n, b in d["buttons"].items()]
        self.toggle_key = d.get("toggle_aim_key", "F1")
        self.free_key = d.get("free_cursor_key", "X")
        self.sel = None
        self.redraw()
        self.show_tune()

    def import_bluestacks(self):
        from tkinter import filedialog
        import bluestacks
        path = filedialog.askopenfilename(
            parent=self, title="Choose a BlueStacks control scheme (.cfg)",
            initialdir=self.BS_DIR if os.path.isdir(self.BS_DIR) else os.path.expanduser("~"),
            filetypes=[("BlueStacks controls", "*.cfg"), ("All files", "*.*")])
        if not path:
            return
        try:
            schemes = bluestacks.read_schemes(path)
        except Exception as e:
            messagebox.showerror("Kairox", "Could not read this file:\n%s" % e, parent=self)
            return
        idx = self.pick_scheme(schemes)
        if idx is None:
            return
        r = bluestacks.convert(schemes[idx][1], 16 / 9, self.aspect)
        if r["joystick"]:
            self.joy = r["joystick"]
        if r["look"]:
            self.look.update(r["look"])
        if r["y_ratio"]:
            self.look["y_ratio"] = r["y_ratio"]
        if r["sensitivity"]:
            self.look["bluestacks_sensitivity"] = r["sensitivity"]
        if r["toggle_key"]:
            self.toggle_key = r["toggle_key"]
        if r["free_key"]:
            self.free_key = r["free_key"]
        self.buttons = r["buttons"]
        self.sel = None
        self.redraw()
        self.show_tune()
        msg = ("Imported '%s': %d buttons.\n\n" % (schemes[idx][0], len(r["buttons"])) +
               "\n".join(r["report"]) +
               "\n\nBlueStacks' screen is 16:9 and your phone is wider, so check every bubble sits on its "
               "button and drag the ones that don't. Then press Save.")
        messagebox.showinfo("Kairox", msg, parent=self)

    def pick_scheme(self, schemes):
        if len(schemes) == 1:
            return 0
        w = tk.Toplevel(self)
        w.title("Choose a scheme")
        w.configure(bg=PANEL)
        w.transient(self)
        tk.Label(w, text="Which control scheme?", bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold")).pack(
            padx=20, pady=(14, 6))
        lb = tk.Listbox(w, bg="#2a2e38", fg=FG, selectbackground=ACCENT, height=min(10, len(schemes)),
                        width=40, font=("Segoe UI", 10), activestyle="none")
        sel = 0
        for i, (name, s) in enumerate(schemes):
            tag = []
            if s.get("Selected"):
                tag.append("in use")
                sel = i
            if s.get("BuiltIn"):
                tag.append("built-in")
            lb.insert("end", "%s%s" % (name, ("   (" + ", ".join(tag) + ")") if tag else ""))
        lb.selection_set(sel)
        lb.pack(padx=20)
        res = {"i": None}

        def ok():
            cur = lb.curselection()
            res["i"] = cur[0] if cur else None
            w.destroy()
        ttk.Button(w, text="Import", command=ok).pack(pady=12)
        lb.bind("<Double-Button-1>", lambda e: ok())
        w.grab_set()
        self.wait_window(w)
        return res["i"]

    def save(self):
        buttons = {}
        for b in self.buttons:
            name = (b.get("name") or "Button").strip() or "Button"
            base, n = name, 2
            while name in buttons:
                name = "%s %d" % (base, n)
                n += 1
            entry = {k: v for k, v in b.items() if k != "name"}
            buttons[name] = entry
        cfg = self.app.cfg
        cfg["joystick"] = self.joy
        cfg["look"].update(self.look)
        cfg["buttons"] = buttons
        cfg["toggle_aim_key"] = self.toggle_key
        cfg["free_cursor_key"] = self.free_key
        self.app.save()
        self.app.reload_session()
        self.app.refresh_settings()
        self.app.log("controls saved")
        self.destroy()

    # ------------------------------------------------------------------ fine-tune panel
    def show_tune(self):
        for w in self.tune.winfo_children():
            w.destroy()
        t = self.tune

        def head(text):
            tk.Label(t, text=text, bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(4, 4))

        def note(text):
            tk.Label(t, text=text, bg=PANEL, fg=MUTED, wraplength=290, justify="left",
                     font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

        def slider(label, lo, hi, get, set_, fmt="%.2f"):
            row = tk.Frame(t, bg=PANEL)
            row.pack(fill="x", pady=(6, 0))
            tk.Label(row, text=label, bg=PANEL, fg=MUTED).pack(side="left")
            val = tk.Label(row, text=fmt % get(), bg=PANEL, fg=FG)
            val.pack(side="right")
            v = tk.DoubleVar(value=get())

            def on(_=None):
                set_(round(v.get(), 2))
                val.config(text=fmt % get())
                self.redraw()
            ttk.Scale(t, from_=lo, to=hi, variable=v, command=on).pack(fill="x")

        if not self.sel:
            head("Selected control")
            note("Nothing selected.\n\nShow/hide + lock mouse: %s\nHold for free cursor: %s\n\n"
                 "Tip: open Free Fire's Training Ground, press \u21bb, then drag each bubble onto its "
                 "button." % (pretty(self.toggle_key), pretty(self.free_key) or "(none)"))
            row = tk.Frame(t, bg=PANEL)
            row.pack(fill="x", pady=8)
            tk.Label(row, text="Free cursor key", bg=PANEL, fg=MUTED).pack(side="left")

            def set_free():
                k = capture_key(self, "Hold-to-free-cursor key")
                if k and self.check_key(k) and not k.startswith(("MOUSE_", "WHEEL")):
                    self.take_key(k, keep="free")
                    self.free_key = k
                    self.redraw()
                    self.show_tune()
            ttk.Button(row, text="Change", command=set_free).pack(side="right")
            return
        kind = self.sel[0]
        if kind == "btn":
            b = self.buttons[self.sel[1]]
            head("Free look" if b.get("type") == "freelook" else "Tap spot")
            tk.Label(t, text="Name", bg=PANEL, fg=MUTED).pack(anchor="w")
            name = tk.StringVar(value=b["name"])
            ttk.Entry(t, textvariable=name).pack(fill="x")
            name.trace_add("write", lambda *_: b.__setitem__("name", name.get()))
            tk.Label(t, text="Keys:  " + keys_text(b.get("keys", [])), bg=PANEL, fg=ACCENT,
                     font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(8, 2))
            row = tk.Frame(t, bg=PANEL)
            row.pack(fill="x")
            ttk.Button(row, text="Set key / mouse", command=lambda: self.assign_captured(True)).pack(
                side="left", expand=True, fill="x")
            ttk.Button(row, text="+ Alt key", command=lambda: self.assign_captured(False)).pack(
                side="left", expand=True, fill="x", padx=(6, 0))
            if b.get("type") == "freelook":
                slider("Drag range", 0.1, 0.5, lambda: b.get("radius", 0.3), lambda v: b.__setitem__("radius", v))
                note("Hold the key: the mouse drags the game's eye (free look) button, so you look around "
                     "without turning. Release to snap back.")
            else:
                mode = tk.StringVar(value=b.get("mode", "hold"))

                def set_mode():
                    if mode.get() == "tap":
                        b["mode"] = "tap"
                    else:
                        b.pop("mode", None)
                row = tk.Frame(t, bg=PANEL)
                row.pack(fill="x", pady=(10, 0))
                tk.Label(row, text="When pressed", bg=PANEL, fg=MUTED).pack(side="left")
                ttk.Radiobutton(row, text="Quick tap", value="tap", variable=mode,
                                command=set_mode).pack(side="right")
                ttk.Radiobutton(row, text="Hold", value="hold", variable=mode,
                                command=set_mode).pack(side="right", padx=(0, 8))
                note("Hold: the finger stays down while you hold the key (fire, sprint). "
                     "Quick tap: one short tap per key press (jump, crouch, weapons, heal...). "
                     "Quick tap keeps aiming smooth, because a finger left on the right side of the "
                     "screen can take over the camera.")
            ttk.Button(t, text="Delete", command=self.delete_selected).pack(anchor="w", pady=(10, 0))
        elif kind in ("joy", "joydir"):
            head("D-pad")
            for d in ("up", "left", "down", "right"):
                tk.Label(t, text="%-6s %s" % (d.capitalize(), keys_text(self.joy.get(d, []))), bg=PANEL,
                         fg=FG, font=("Consolas", 10)).pack(anchor="w")
            slider("Size", 0.04, 0.25, lambda: self.joy["radius"], lambda v: self.joy.__setitem__("radius", v))
            note("Click a direction bubble and press a key to change it. Make the ring about as big as "
                 "the game's joystick.")
        else:
            head("Aim, pan and shoot")
            tk.Label(t, text="Show/hide + lock mouse:  " + pretty(self.toggle_key), bg=PANEL, fg=ACCENT,
                     font=("Segoe UI", 10, "bold")).pack(anchor="w")
            slider("Sensitivity (X)", 0.1, 5.0, lambda: self.look.get("sensitivity", 1.0),
                   lambda v: self.look.__setitem__("sensitivity", v))
            slider("Y-axis sensitivity ratio", 0.3, 2.5, lambda: self.look.get("y_ratio", 1.0),
                   lambda v: self.look.__setitem__("y_ratio", v))
            slider("Pan area", 0.15, 1.0, lambda: self.look.get("reset_radius", 0.45),
                   lambda v: self.look.__setitem__("reset_radius", v))
            bs = self.look.get("bluestacks_sensitivity")
            note(("Your BlueStacks sensitivity was %.2f. Kairox uses the same scale as BlueStacks "
                  "(1 mouse count = sensitivity x 1 pixel on a 1080p-tall screen), but Free Fire's own "
                  "in-game sensitivity may differ between the emulator and your phone, so fine-tune with "
                  "F9/F10. " % bs if bs else "") +
                 "The crosshair is where the virtual finger starts dragging: put it on an EMPTY spot "
                 "(dragging over other buttons is fine). Fire is the tap spot bound to LMB.")


# =========================================================================== main window

class App:
    def __init__(self):
        K.set_dpi_aware()
        self.root = tk.Tk()
        self.root.title("Kairox")
        self.root.configure(bg=BG)
        self.root.minsize(520, 560)
        self.logq = queue.Queue()
        K.LOG_SINK = self.logq.put
        self.cfg = K.load_config()
        self._cfg_mtime = self.cfg_mtime()
        self.session = None
        self.thread = None
        self.device = ("none", None, None)
        self.prev_ready = False
        self.user_stopped = False
        self.watcher = None
        self.scrcpy_dir = None

        self.style()
        self.build()
        try:
            self.scrcpy_dir = K.find_scrcpy(self.cfg)
            self.watcher = K.DeviceWatcher(self.scrcpy_dir)
            threading.Thread(target=self.watch_loop, daemon=True).start()
        except RuntimeError:
            self.set_status("scrcpy is not installed", BAD)
            self.root.after(300, self.offer_install)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.tick)

    # ---------------- ui
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10))
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", "#2a2e38")], foreground=[("selected", FG)])
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED, font=("Segoe UI", 9))
        s.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=PANEL,
                    indicatorforeground=ACCENT, indicatormargin=(0, 0, 8, 0), focuscolor=BG)
        s.map("TCheckbutton", background=[("active", BG)],
              indicatorbackground=[("selected", ACCENT), ("active", "#353a46")],
              indicatorforeground=[("selected", "#111")])
        s.configure("TButton", background="#2a2e38", foreground=FG, borderwidth=0, padding=(10, 5))
        s.map("TButton", background=[("active", "#353a46")])
        s.configure("Big.TButton", font=("Segoe UI", 14, "bold"), padding=(10, 12), background=ACCENT,
                    foreground="#111")
        s.map("Big.TButton", background=[("active", "#ff9440")])
        s.configure("TCombobox", fieldbackground=PANEL, background="#2a2e38", foreground=FG,
                    arrowcolor=FG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        s.configure("Horizontal.TScale", background=BG, troughcolor=PANEL)

    def build(self):
        r = self.root
        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(head, text="KAIROX", bg=BG, fg=ACCENT, font=("Segoe UI", 20, "bold")).pack(side="left")
        tk.Label(head, text="  phone games with keyboard + mouse", bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left", pady=(8, 0))

        st = tk.Frame(r, bg=PANEL)
        st.pack(fill="x", padx=16, pady=8)
        self.dot = tk.Label(st, text="●", bg=PANEL, fg=MUTED, font=("Segoe UI", 16))
        self.dot.pack(side="left", padx=(12, 6), pady=8)
        self.status_lbl = tk.Label(st, text="Looking for your phone...", bg=PANEL, fg=FG,
                                   font=("Segoe UI", 11), anchor="w", justify="left", wraplength=420)
        self.status_lbl.pack(side="left", fill="x", expand=True)

        self.start_btn = ttk.Button(r, text="▶  START", style="Big.TButton", command=self.toggle)
        self.start_btn.pack(fill="x", padx=16, pady=(4, 4))
        self.var_auto = self.bool_var(("auto_start",))
        ttk.Checkbutton(r, text="Start automatically when the phone is plugged in",
                        variable=self.var_auto).pack(anchor="w", padx=16, pady=(0, 8))

        nb = ttk.Notebook(r)
        nb.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        nb.add(self.tab_controls(nb), text="Controls")
        nb.add(self.tab_video(nb), text="Video & audio")
        nb.add(self.tab_game(nb), text="Game")
        nb.add(self.tab_log(nb), text="Log")

    def bool_var(self, path):
        v = tk.BooleanVar(value=bool(self.get(path)))
        v.trace_add("write", lambda *_: self.set(path, v.get()))
        return v

    def get(self, path, default=None):
        d = self.cfg
        for p in path[:-1]:
            d = d.setdefault(p, {})
        return d.get(path[-1], default)

    def set(self, path, value):
        d = self.cfg
        for p in path[:-1]:
            d = d.setdefault(p, {})
        d[path[-1]] = value
        self.save()

    def slider(self, parent, label, path, lo, hi, fmt="%.2f", default=1.0):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=6)
        ttk.Label(f, text=label).pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x")
        v = tk.DoubleVar(value=self.get(path, default))
        val = ttk.Label(row, text=fmt % v.get(), width=6)

        def on(_=None):
            x = round(v.get(), 2)
            val.config(text=fmt % x)
            d = self.cfg
            for p in path[:-1]:
                d = d[p]
            d[path[-1]] = x  # live: the running session reads the same dict
            self.save_later()
        ttk.Scale(row, from_=lo, to=hi, variable=v, command=on).pack(side="left", fill="x", expand=True)
        val.pack(side="left", padx=6)
        return v, val

    def combo(self, parent, label, path, values, note=None, cast=str):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=5)
        ttk.Label(f, text=label, width=22).pack(side="left")
        v = tk.StringVar(value=str(self.get(path)))
        cb = ttk.Combobox(f, textvariable=v, values=[str(x) for x in values], width=22)
        cb.pack(side="left")

        def on(*_):
            try:
                self.set(path, cast(v.get()))
            except ValueError:
                pass
        v.trace_add("write", on)
        if note:
            ttk.Label(f, text=note, style="Muted.TLabel").pack(side="left", padx=8)
        return v

    def tab_controls(self, nb):
        t = ttk.Frame(nb, padding=14)
        self.key_labels = {}
        ttk.Button(t, text="✎  Edit button layout (drag & drop on your game screen)",
                   command=self.open_editor).pack(fill="x", pady=(0, 10))
        self.sens_var, self.sens_lbl = self.slider(t, "Sensitivity  (default 1.00, F9 / F10 while playing)",
                                                   ("look", "sensitivity"), 0.1, 5.0)
        self.yr_var, self.yr_lbl = self.slider(t, "Y-axis sensitivity ratio  (default 1.00)",
                                               ("look", "y_ratio"), 0.3, 2.5)
        self.var_inv = self.bool_var(("look", "invert_y"))
        ttk.Checkbutton(t, text="Invert mouse Y", variable=self.var_inv).pack(anchor="w", pady=4)
        self.rate_var = self.combo(t, "Aim update rate (Hz)", ("look", "rate_hz"), [60, 125, 250],
                                   note="125 = BlueStacks. Lower if the camera jitters", cast=int)
        self.rate_var.trace_add("write", lambda *_: self.root.after(300, self.reload_session))
        self.var_fd = self.bool_var(("look", "fire_drag"))
        ttk.Checkbutton(t, text="Aim with the fire button while shooting (BlueStacks shoot-and-drag)",
                        variable=self.var_fd).pack(anchor="w", pady=(0, 4))

        for label, key in (("Show/hide + lock mouse", "toggle_aim_key"), ("Hold for free cursor", "free_cursor_key")):
            row = ttk.Frame(t)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, width=22).pack(side="left")
            lbl = ttk.Label(row, text=pretty(self.cfg.get(key, "")), foreground=ACCENT,
                            font=("Segoe UI", 11, "bold"), width=8)
            lbl.pack(side="left")
            self.key_labels[key] = lbl

            def change(k=key, l=lbl):
                name = capture_key(self.root)
                if name and name not in RESERVED:
                    self.set((k,), name)
                    l.config(text=pretty(name))
                    self.reload_session()
            ttk.Button(row, text="Change", command=change).pack(side="left")

        help_txt = ("How to play\n"
                    "• Press START, click the game window.\n"
                    "• F1 hides + locks the mouse: it turns the camera, left click fires, right "
                    "click scopes. Press F1 again to show the cursor (menus, bag, map).\n"
                    "• Hold X while aiming for a quick free cursor, hold V to free-look.\n"
                    "• Cursor mode: left click = tap/drag on the phone, right click = Back.\n\n"
                    "Hotkeys: F9/F10 sensitivity  •  F7 phone screen on/off  •  "
                    "F8 log cursor position  •  F12 release all fingers")
        tk.Label(t, text=help_txt, bg=PANEL, fg=MUTED, justify="left", wraplength=460, padx=10,
                 pady=10, font=("Segoe UI", 9)).pack(fill="x", pady=(12, 0))
        return t

    def tab_video(self, nb):
        t = ttk.Frame(nb, padding=14)
        self.combo(t, "Resolution (long side)", ("scrcpy", "max_size"), [1080, 1280, 1600, 1920, 2400],
                   "lower = less lag", int)
        self.combo(t, "Max FPS", ("scrcpy", "max_fps"), [60, 90, 120], None, int)
        self.combo(t, "Bitrate", ("scrcpy", "bit_rate"), ["4M", "8M", "12M", "16M", "24M"],
                   "higher = sharper")
        self.combo(t, "Video codec", ("scrcpy", "video_codec"), ["h264", "h265"], "h264 = lowest lag")
        self.var_audio = self.bool_var(("scrcpy", "audio"))
        ttk.Checkbutton(t, text="Play game sound on the PC", variable=self.var_audio).pack(anchor="w", pady=4)
        self.combo(t, "Audio buffer (ms)", ("scrcpy", "audio_buffer_ms"), [20, 30, 40, 60, 100],
                   "lower = less delay, may crackle", int)
        self.var_fs = self.bool_var(("scrcpy", "fullscreen"))
        ttk.Checkbutton(t, text="Fullscreen game window", variable=self.var_fs).pack(anchor="w", pady=4)
        ttk.Label(t, text="Changes here apply the next time you press START.\n"
                         "Lowest lag: USB 3 port, good cable, h264, 1600 or lower.",
                  style="Muted.TLabel").pack(anchor="w", pady=(12, 0))
        return t

    def tab_game(self, nb):
        t = ttk.Frame(nb, padding=14)
        self.var_launch = self.bool_var(("launch_app_on_start",))
        ttk.Checkbutton(t, text="Open the game on the phone when I press START",
                        variable=self.var_launch).pack(anchor="w", pady=4)
        self.combo(t, "Game package", ("launch_app",), GAMES, "Free Fire / Free Fire MAX")
        self.var_screen = self.bool_var(("screen_off_while_playing",))
        ttk.Checkbutton(t, text="Turn the phone's screen off while playing (cooler, saves battery)",
                        variable=self.var_screen).pack(anchor="w", pady=(10, 4))
        ttk.Label(t, text="Phone tips for less lag: turn on the phone's Game Mode / performance mode, "
                         "keep it charging and cool, close background apps.",
                  style="Muted.TLabel", wraplength=460).pack(anchor="w", pady=(12, 0))
        return t

    def tab_log(self, nb):
        t = ttk.Frame(nb, padding=8)
        self.logbox = tk.Text(t, bg="#0b0c0f", fg="#c8ccd4", insertbackground=FG, relief="flat",
                              font=("Consolas", 9), height=12, wrap="word", state="disabled")
        self.logbox.pack(fill="both", expand=True)
        return t

    # ---------------- helpers
    def log(self, text):
        self.logq.put(text)

    def save(self):
        try:
            K.save_config(self.cfg)
            self._cfg_mtime = self.cfg_mtime()
        except Exception as e:
            self.log("could not save settings: %s" % e)

    @staticmethod
    def cfg_mtime():
        try:
            return os.path.getmtime(K.CONFIG_PATH)
        except OSError:
            return None

    def check_cfg_file(self):
        """config.json was changed outside the app (or by the engine): adopt it."""
        m = self.cfg_mtime()
        if m is None or m == getattr(self, "_cfg_mtime", None):
            return
        self._cfg_mtime = m
        try:
            new = K.load_config()
        except Exception as e:
            self.log("settings file is not valid, keeping current settings: %s" % e)
            return
        if new != self.cfg:
            self.cfg.clear()
            self.cfg.update(new)  # same dict object: the running engine keeps its reference
            self.refresh_settings()
            self.reload_session()
            self.log("settings reloaded from config.json")

    def save_later(self):
        if getattr(self, "_save_job", None):
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(400, self.save)

    def set_status(self, text, color):
        self.status_lbl.config(text=text)
        self.dot.config(fg=color)

    def refresh_settings(self):
        """Update the main window after the editor changed keys / sensitivity."""
        for key, lbl in self.key_labels.items():
            lbl.config(text=pretty(self.cfg.get(key, "")))
        look = self.cfg["look"]
        self.sens_var.set(look.get("sensitivity", 1.0))
        self.sens_lbl.config(text="%.2f" % look.get("sensitivity", 1.0))
        self.yr_var.set(look.get("y_ratio", 1.0))
        self.yr_lbl.config(text="%.2f" % look.get("y_ratio", 1.0))
        self.var_fd.set(bool(look.get("fire_drag", True)))
        if self.rate_var.get() != str(look.get("rate_hz", 125)):
            self.rate_var.set(str(look.get("rate_hz", 125)))
        self.var_inv.set(bool(look.get("invert_y", False)))

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def reload_session(self):
        if self.session:
            self.session.reload(self.cfg)

    # ---------------- device watch / auto start
    def watch_loop(self):
        import time
        while True:
            try:
                self.device = self.watcher.status(self.cfg.get("serial"))
            except Exception:
                self.device = ("none", None, None)
            time.sleep(1.5)

    def tick(self):
        self._tick_n = getattr(self, "_tick_n", 0) + 1
        if self._tick_n % 10 == 0:
            self.check_cfg_file()
        while True:
            try:
                line = self.logq.get_nowait()
            except queue.Empty:
                break
            self.logbox.config(state="normal")
            self.logbox.insert("end", line + "\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")

        if self.watcher:
            state, serial, name = self.device
            ready = state == "ready"
            if self.running():
                self.set_status("Playing on %s  -  click the game window" % (name or serial), GOOD)
            elif ready:
                self.set_status("%s connected - ready" % name, GOOD)
            elif state == "unauthorized":
                self.set_status("Phone found but not allowed yet: unlock it and tap 'Allow' on the "
                                "USB debugging prompt (tick 'Always allow').", ACCENT)
            elif state == "offline":
                self.set_status("Phone is connecting...", ACCENT)
            else:
                self.set_status("Plug in your phone (USB debugging on)", MUTED)
            if ready and not self.prev_ready:
                self.user_stopped = False
            if ready and self.cfg.get("auto_start") and not self.running() and not self.user_stopped:
                self.start()
            self.prev_ready = ready

        self.start_btn.config(text="■  STOP" if self.running() else "▶  START")
        # reflect F9/F10 changes made while playing
        s = self.cfg["look"].get("sensitivity", 1.0)
        if abs(self.sens_var.get() - s) > 1e-6:
            self.sens_var.set(s)
            self.sens_lbl.config(text="%.2f" % s)
        self.root.after(150, self.tick)

    # ---------------- actions
    def toggle(self):
        if self.running():
            self.user_stopped = True
            self.session.stop()
        else:
            self.start()

    def start(self):
        if self.running() or not self.scrcpy_dir:
            return
        if self.device[0] != "ready":
            self.set_status("Phone not connected", BAD)
            return
        self.session = K.Session(self.cfg, self.scrcpy_dir)
        self.thread = threading.Thread(target=self.session.run, daemon=True)
        self.thread.start()

    def open_editor(self):
        if getattr(self, "editor", None) and self.editor.winfo_exists():
            self.editor.lift()
            return
        self.editor = LayoutEditor(self)

    def offer_install(self):
        if not messagebox.askyesno("Kairox", "Kairox needs scrcpy (free, open source) to show the phone "
                                             "screen. Install it now with winget?"):
            return
        self.set_status("Installing scrcpy...", ACCENT)

        def work():
            r = subprocess.run(["winget", "install", "--id", "Genymobile.scrcpy", "-e",
                                "--accept-source-agreements", "--accept-package-agreements"],
                               capture_output=True, text=True, creationflags=K.CREATE_NO_WINDOW)
            self.log(r.stdout[-2000:])
            try:
                self.scrcpy_dir = K.find_scrcpy(self.cfg)
                self.watcher = K.DeviceWatcher(self.scrcpy_dir)
                threading.Thread(target=self.watch_loop, daemon=True).start()
            except RuntimeError:
                self.log("scrcpy install failed")
        threading.Thread(target=work, daemon=True).start()

    def on_close(self):
        if self.running():
            self.session.stop()
            self.thread.join(timeout=4)
        self.save()
        self.root.destroy()


if __name__ == "__main__":
    App().root.mainloop()
