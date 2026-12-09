"""Curses TUI: an on-screen remote (clickable), status panel and log."""
import collections
import curses
import locale
import os
import sys
import textwrap
import time

from gi.repository import GLib

from . import hid

REMOTE_W = 38
REMOTE_H = 17
REMOTE_ROWS = [
    (2, "spread", ["power", "assistant"]),
    (4, "center", ["up"]),
    (5, "center", ["left", "ok", "right"]),
    (6, "center", ["down"]),
    (8, "spread", ["back", "home", "menu"]),
    (10, "spread", ["volup", "mute", "chup"]),
    (11, "spread", ["voldown", "guide", "chdown"]),
    (13, "spread", ["prev", "rewind", "playpause", "ffwd", "next"]),
    (15, "center", ["stop"]),
]

HELP = [
    ("↑↓←→", "D-pad", "Enter", "OK"),
    ("Esc ⌫", "Back", "h Home", "Home"),
    ("+ -", "Volume", "m", "Mute"),
    ("Space", "Play/Pause", ", .", "Rew / FFwd"),
    ("[ ]", "Prev / Next", "x", "Stop"),
    ("PgUp/Dn", "Channel", "g", "Guide"),
    ("u", "Menu", "a", "Assistant"),
    ("p", "Power", "L", "Long-press next"),
    ("t", "Send text", "i", "Live typing"),
    ("click", "Press", "r-click", "Long-press"),
    ("?", "Hide help", "q", "Quit"),
]

REMOTE_KEYS = {
    curses.KEY_UP: "up", curses.KEY_DOWN: "down",
    curses.KEY_LEFT: "left", curses.KEY_RIGHT: "right",
    "\n": "ok", "\r": "ok", curses.KEY_ENTER: "ok", "o": "ok",
    "\x1b": "back", curses.KEY_BACKSPACE: "back", "\x7f": "back",
    "\x08": "back", "b": "back",
    curses.KEY_HOME: "home", "h": "home",
    "+": "volup", "=": "volup", "-": "voldown", "_": "voldown",
    "m": "mute", " ": "playpause", ",": "rewind", ".": "ffwd",
    "[": "prev", "]": "next", "x": "stop",
    curses.KEY_PPAGE: "chup", curses.KEY_NPAGE: "chdown",
    "g": "guide", "u": "menu", "a": "assistant", "p": "power",
}

LIVE_KEYS = {
    curses.KEY_UP: hid.K_UP, curses.KEY_DOWN: hid.K_DOWN,
    curses.KEY_LEFT: hid.K_LEFT, curses.KEY_RIGHT: hid.K_RIGHT,
    "\n": hid.K_ENTER, "\r": hid.K_ENTER, curses.KEY_ENTER: hid.K_ENTER,
    curses.KEY_BACKSPACE: hid.K_BKSP, "\x7f": hid.K_BKSP, "\x08": hid.K_BKSP,
    "\t": hid.K_TAB, curses.KEY_DC: hid.K_DEL,
    curses.KEY_PPAGE: hid.K_PGUP, curses.KEY_NPAGE: hid.K_PGDN,
}


# Single-column ASCII stand-ins for terminals without UTF-8.
ASCII_TABLE = str.maketrans({
    "╭": "+", "╮": "+", "╰": "+", "╯": "+", "─": "-", "│": "|",
    "▲": "^", "▼": "v", "◀": "<", "▶": ">", "‖": "|", "■": "#",
    "●": "*", "◐": "o", "○": "o", "›": ">", "▏": "_", "·": "-",
    "✓": "+", "…": ".", "↑": "^", "↓": "v", "←": "<", "→": ">",
    "⌫": "<", "⚠": "!",
})

PAIRING_STEPS = [
    "1. Put the box in pairing mode. On the setup screen it searches by "
    "itself; otherwise hold the pairing button on the box for 5-10 s "
    "(or Settings > Remotes & Accessories > Pair accessory).",
    "2. Select the newest 'Onn-Remote' on the TV.",
    "3. Wait for 'keys live' here, then use the keys below.",
]


def layout_row(style, widths, left, inner):
    """X positions for one row of buttons inside the remote."""
    if style == "center":
        gap = 2
        total = sum(widths) + gap * (len(widths) - 1)
        x = left + (inner - total) // 2
        xs = []
        for w in widths:
            xs.append(x)
            x += w + gap
        return xs
    n = len(widths)
    free = inner - sum(widths)
    xs, x = [], left
    for i, w in enumerate(widths):
        xs.append(x)
        if n > 1:
            x += w + (free * (i + 1)) // (n - 1) - (free * i) // (n - 1)
    return xs


class TUI:
    def __init__(self, ctl, loop):
        self.ctl = ctl
        self.loop = loop
        self.mode = "remote"   # remote | text | live
        self.text = ""
        self.long_armed = False
        self.show_help = True
        self.flash = {}
        self.rects = {}
        self.redraw_pending = False
        self.scr = None
        self.unicode = True
        self.c = collections.defaultdict(int)
        ctl.listeners.append(self.request_draw)
        ctl.prompt_fn = self.prompt

    # ---- lifecycle ------------------------------------------------------

    def start(self):
        os.environ.setdefault("ESCDELAY", "25")
        try:
            locale.setlocale(locale.LC_ALL, "")
        except locale.Error:
            pass
        self.unicode = "utf" in (locale.getpreferredencoding(False) or "").lower()
        self.scr = curses.initscr()
        curses.noecho()
        curses.cbreak()
        self.scr.keypad(True)
        self.scr.nodelay(True)
        if hasattr(curses, "set_escdelay"):
            curses.set_escdelay(25)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        curses.mousemask(curses.BUTTON1_PRESSED | curses.BUTTON3_PRESSED)
        curses.mouseinterval(0)
        self._init_colors()
        GLib.io_add_watch(sys.stdin.fileno(), GLib.IO_IN, self._on_input)
        self.draw()

    def stop(self):
        if self.scr:
            self.scr.keypad(False)
            curses.nocbreak()
            curses.echo()
            curses.endwin()
            self.scr = None

    def _init_colors(self):
        if not curses.has_colors():
            self.c.update(btn=curses.A_REVERSE, hot=curses.A_BOLD,
                          chip=curses.A_REVERSE, chipwarn=curses.A_REVERSE)
            return
        curses.start_color()
        try:
            curses.use_default_colors()
            bg = -1
        except curses.error:
            bg = curses.COLOR_BLACK
        rich = curses.COLORS >= 256
        pairs = {
            "accent": (curses.COLOR_CYAN, bg),
            "ok": (curses.COLOR_GREEN, bg),
            "warn": (curses.COLOR_YELLOW, bg),
            "err": (curses.COLOR_RED, bg),
            "dim": (244 if rich else curses.COLOR_WHITE, bg),
            "btn": (255 if rich else curses.COLOR_WHITE,
                    238 if rich else curses.COLOR_BLUE),
            "hot": (curses.COLOR_BLACK, curses.COLOR_CYAN),
            "chip": (curses.COLOR_BLACK, curses.COLOR_GREEN),
            "chipwarn": (curses.COLOR_BLACK, curses.COLOR_YELLOW),
            "frame": (240 if rich else curses.COLOR_WHITE, bg),
        }
        for i, (name, (fg, b)) in enumerate(pairs.items(), start=1):
            curses.init_pair(i, fg, b)
            self.c[name] = curses.color_pair(i)
        if not rich:
            self.c["dim"] |= curses.A_DIM
        self.c["btn"] |= curses.A_BOLD
        self.c["hot"] |= curses.A_BOLD

    # ---- input ----------------------------------------------------------

    def _on_input(self, fd, cond):
        while self.scr:
            try:
                key = self.scr.get_wch()
            except curses.error:
                break
            self._handle(key)
        self.draw()
        return True

    def _handle(self, k):
        if k == curses.KEY_RESIZE:
            return
        if k == "\x0c":  # Ctrl-L: full repaint
            self.scr.clear()
            return
        if self.mode == "text":
            self._handle_text(k)
        elif self.mode == "live":
            if k == "\x1b":
                self.mode = "remote"
            elif k in LIVE_KEYS:
                self.ctl.type_key(LIVE_KEYS[k])
            elif isinstance(k, str) and k in hid.ASCII_MAP:
                self.ctl.type_text(k)
        elif k == curses.KEY_MOUSE:
            self._mouse()
        elif k == "q":
            self.loop.quit()
        elif k == "?":
            self.show_help = not self.show_help
        elif k == "L":
            self.long_armed = not self.long_armed
        elif k == "t":
            self.mode, self.text = "text", ""
        elif k == "i":
            self.mode = "live"
        elif k in REMOTE_KEYS:
            self.press(REMOTE_KEYS[k], self.long_armed)
            self.long_armed = False

    def _handle_text(self, k):
        if k in ("\n", "\r", curses.KEY_ENTER):
            if self.text:
                skipped = self.ctl.type_text(self.text)
                note = f" ({skipped} unsupported skipped)" if skipped else ""
                self.ctl.log(f"Typed {len(self.text) - skipped} chars{note}")
            self.mode, self.text = "remote", ""
        elif k == "\x1b":
            self.mode, self.text = "remote", ""
        elif k in (curses.KEY_BACKSPACE, "\x7f", "\x08"):
            self.text = self.text[:-1]
        elif isinstance(k, str) and k.isprintable():
            self.text += k

    def _mouse(self):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error:
            return
        for bid, (y, x, w) in self.rects.items():
            if my == y and x <= mx < x + w:
                long = bool(bstate & curses.BUTTON3_PRESSED) or self.long_armed
                self.press(bid, long)
                self.long_armed = False
                return

    def press(self, bid, long=False):
        self.ctl.press(bid, long)
        duration = hid.LONG_PRESS_MS / 1000 if long else 0.18
        self.flash[bid] = time.monotonic() + duration
        GLib.timeout_add(60, self._flash_tick)

    def _flash_tick(self):
        now = time.monotonic()
        self.flash = {k: v for k, v in self.flash.items() if v > now}
        self.draw()
        return bool(self.flash)

    def prompt(self, text):
        """Blocking one-line prompt on the status bar (pairing codes)."""
        s = self.scr
        if not s:
            return input(text).strip()
        h, _ = s.getmaxyx()
        s.nodelay(False)
        curses.echo()
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        s.move(h - 1, 0)
        s.clrtoeol()
        s.addstr(h - 1, 0, " PAIRING ", self.c["chipwarn"])
        s.addstr(" " + text)
        s.refresh()
        try:
            value = s.getstr(h - 1, len(text) + 10, 16).decode().strip()
        finally:
            curses.noecho()
            s.nodelay(True)
            try:
                curses.curs_set(0)
            except curses.error:
                pass
        return value

    # ---- drawing --------------------------------------------------------

    def request_draw(self):
        if self.scr and not self.redraw_pending:
            self.redraw_pending = True
            GLib.idle_add(self._idle_draw)

    def _idle_draw(self):
        self.redraw_pending = False
        self.draw()
        return False

    def put(self, y, x, text, attr=0, maxw=None):
        h, w = self.scr.getmaxyx()
        if y < 0 or y >= h or x >= w:
            return
        limit = w - x - (1 if y == h - 1 else 0)
        if maxw is not None:
            limit = min(limit, maxw)
        if limit <= 0:
            return
        if not self.unicode:
            text = text.translate(ASCII_TABLE)
        try:
            self.scr.addstr(y, x, text[:limit], attr)
        except curses.error:
            pass

    def draw(self):
        if not self.scr:
            return
        s = self.scr
        s.erase()
        h, w = s.getmaxyx()
        if h < REMOTE_H + 3 or w < REMOTE_W + 2:
            self.put(0, 0, f"Terminal too small ({w}x{h}); "
                           f"need at least {REMOTE_W + 2}x{REMOTE_H + 3}")
            s.refresh()
            return
        self.put(0, 1, "onn-remote", self.c["accent"] | curses.A_BOLD)
        self.put(0, 12, "· Bluetooth LE remote for Android TV boxes",
                 self.c["dim"])
        self._draw_remote(2, 1)
        if w >= REMOTE_W + 44:
            self._draw_panel(2, REMOTE_W + 3, w - REMOTE_W - 4, h - 4)
        else:
            self._draw_panel(REMOTE_H + 3, 1, w - 2, h - REMOTE_H - 5)
        self._draw_bar(h - 1, w)
        s.refresh()

    def _draw_remote(self, oy, ox):
        ctl, c = self.ctl, self.c
        self.put(oy, ox, "╭" + "─" * (REMOTE_W - 2) + "╮", c["frame"])
        for y in range(1, REMOTE_H - 1):
            self.put(oy + y, ox, "│", c["frame"])
            self.put(oy + y, ox + REMOTE_W - 1, "│", c["frame"])
        self.put(oy + REMOTE_H - 1, ox, "╰" + "─" * (REMOTE_W - 2) + "╯",
                 c["frame"])
        title = f" {ctl.name} "
        self.put(oy, ox + (REMOTE_W - len(title)) // 2, title,
                 c["accent"] | curses.A_BOLD)
        if ctl.keys_live:
            led, attr = "●", c["ok"]
        elif ctl.connected:
            led, attr = "◐", c["warn"]
        else:
            led, attr = "○", c["dim"]
        self.put(oy + 1, ox + REMOTE_W - 4, led, attr | curses.A_BOLD)

        self.rects = {}
        now = time.monotonic()
        for row, style, ids in REMOTE_ROWS:
            labels = [f" {ctl.buttons[i][0]} " for i in ids]
            xs = layout_row(style, [len(l) for l in labels], ox + 2,
                            REMOTE_W - 4)
            for bid, label, x in zip(ids, labels, xs):
                hot = self.flash.get(bid, 0) > now
                self.put(oy + row, x, label, c["hot"] if hot else c["btn"])
                self.rects[bid] = (oy + row, x, len(label))

    def _para(self, y, x, text, attr, width, max_lines):
        """Draw wrapped text; returns the next free row."""
        lines = textwrap.wrap(text, max(10, width - 1),
                              subsequent_indent="   ")[:max_lines]
        for line in lines:
            self.put(y, x, line, attr, width)
            y += 1
        return y

    def _chip(self, y, x, text, attr):
        self.put(y, x, f" {text} ", attr)
        return x + len(text) + 3

    def _draw_panel(self, oy, ox, pw, ph):
        ctl, c = self.ctl, self.c
        y = oy
        self.put(y, ox, "STATUS", c["accent"] | curses.A_BOLD)
        y += 1
        self.put(y, ox, "Bluetooth", c["dim"])
        if not ctl.bluez_up:
            self.put(y, ox + 11, "bluetoothd is not running", c["err"])
        elif not ctl.adapter_path:
            self.put(y, ox + 11, "no adapter yet", c["warn"], pw - 11)
        elif ctl.le_state == "on":
            self.put(y, ox + 11, f"LE-only ✓  {ctl.adapter_addr}", c["ok"],
                     pw - 11)
        elif ctl.le_state == "stale":
            self.put(y, ox + 11, "LE-only, outdated: quit and run "
                     "`onn-remote le-mode on`", c["warn"], pw - 11)
        else:
            self.put(y, ox + 11, "classic ON: quit and run "
                     "`onn-remote le-mode on`", c["warn"], pw - 11)
        y += 1
        self.put(y, ox, "Advertise", c["dim"])
        if ctl.connected:
            self.put(y, ox + 11, "paused while connected", c["dim"])
        elif ctl.advertising:
            self.put(y, ox + 11, f"● as '{ctl.name}'", c["ok"])
        else:
            self.put(y, ox + 11, "○ not advertising", c["warn"])
        y += 1
        self.put(y, ox, "TV box", c["dim"])
        if ctl.connected:
            self.put(y, ox + 11, ctl.device_name or "?", curses.A_BOLD, pw - 11)
            y += 1
            x = self._chip(y, ox + 11, "connected", c["chip"])
            if ctl.paired:
                x = self._chip(y, x, "paired", c["chip"])
            if ctl.keys_live:
                self._chip(y, x, "keys live", c["chip"])
            else:
                self._chip(y, x, "setting up keys…", c["chipwarn"])
        else:
            self.put(y, ox + 11, "not connected", c["warn"], pw - 11)
        y += 2

        if ctl.hint:
            y = self._para(y, ox, "⚠ " + ctl.hint, c["warn"] | curses.A_BOLD,
                           pw, 4) + 1
        if not ctl.connected and ph - (y - oy) > 12:
            self.put(y, ox, "HOW TO PAIR", c["accent"] | curses.A_BOLD)
            y += 1
            for step in PAIRING_STEPS:
                y = self._para(y, ox, step, 0, pw, 3)
            y += 1

        if self.show_help and ph - (y - oy) > len(HELP) + 4:
            self.put(y, ox, "KEYS", c["accent"] | curses.A_BOLD)
            y += 1
            for k1, d1, k2, d2 in HELP:
                self.put(y, ox, f"{k1:>8}", curses.A_BOLD)
                self.put(y, ox + 9, d1, c["dim"])
                if pw > 44:
                    self.put(y, ox + 22, f"{k2:>8}", curses.A_BOLD)
                    self.put(y, ox + 31, d2, c["dim"], pw - 31)
                y += 1
            y += 1

        rows = ph - (y - oy)
        if rows >= 2:
            self.put(y, ox, "LOG", c["accent"] | curses.A_BOLD)
            y += 1
            for stamp, msg in list(ctl.logs)[-(rows - 1):]:
                self.put(y, ox, stamp, c["dim"])
                self.put(y, ox + 9, msg, 0, pw - 9)
                y += 1

    def _draw_bar(self, y, w):
        c = self.c
        if self.mode == "text":
            x = self._chip(y, 0, "TEXT", c["chipwarn"])
            self.put(y, x, "› " + self.text + "▏", curses.A_BOLD)
            hint = "Enter send · Esc cancel"
            self.put(y, max(x + len(self.text) + 4, w - len(hint) - 1), hint,
                     c["dim"])
        elif self.mode == "live":
            x = self._chip(y, 0, "LIVE TYPING", c["chipwarn"])
            self.put(y, x, "every key goes to the TV · Esc to leave", c["dim"])
        else:
            x = self._chip(y, 0, "REMOTE", c["chip"])
            if self.long_armed:
                x = self._chip(y, x, "LONG-PRESS NEXT", c["chipwarn"])
            self.put(y, x, "t text · i live typing · L long-press · "
                           "? help · q quit", c["dim"])
