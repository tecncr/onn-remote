"""HID definitions: report descriptor, remote buttons and text typing.

Pure data and helpers, no Bluetooth or D-Bus dependencies.
"""

KBD_REPORT_ID = 1
CONSUMER_REPORT_ID = 2

# Report 1: keyboard (modifier byte, reserved byte, 6 key slots).
# Report 2: consumer control (one 16-bit usage, little endian).
REPORT_MAP = bytes([
    0x05, 0x01,              # Usage Page (Generic Desktop)
    0x09, 0x06,              # Usage (Keyboard)
    0xA1, 0x01,              # Collection (Application)
    0x85, KBD_REPORT_ID,     #   Report ID
    0x05, 0x07,              #   Usage Page (Keyboard/Keypad)
    0x19, 0xE0, 0x29, 0xE7,  #   Usage Min/Max (modifiers)
    0x15, 0x00, 0x25, 0x01,  #   Logical Min 0 / Max 1
    0x75, 0x01, 0x95, 0x08,  #   Report Size 1, Count 8
    0x81, 0x02,              #   Input (Data, Var, Abs)
    0x75, 0x08, 0x95, 0x01,  #   Report Size 8, Count 1
    0x81, 0x01,              #   Input (Const) - reserved byte
    0x75, 0x08, 0x95, 0x06,  #   Report Size 8, Count 6
    0x15, 0x00, 0x25, 0x65,  #   Logical Min 0 / Max 101
    0x05, 0x07,              #   Usage Page (Keyboard/Keypad)
    0x19, 0x00, 0x29, 0x65,  #   Usage Min 0 / Max 101
    0x81, 0x00,              #   Input (Data, Array)
    0xC0,                    # End Collection
    0x05, 0x0C,              # Usage Page (Consumer)
    0x09, 0x01,              # Usage (Consumer Control)
    0xA1, 0x01,              # Collection (Application)
    0x85, CONSUMER_REPORT_ID,  # Report ID
    0x15, 0x00, 0x26, 0xFF, 0x03,  # Logical Min 0 / Max 1023
    0x19, 0x00, 0x2A, 0xFF, 0x03,  # Usage Min 0 / Max 1023
    0x75, 0x10, 0x95, 0x01,  #   Report Size 16, Count 1
    0x81, 0x00,              #   Input (Data, Array)
    0xC0,                    # End Collection
])

SHIFT = 0x02

# Keyboard page usages
K_ENTER, K_BKSP, K_TAB = 0x28, 0x2A, 0x2B
K_RIGHT, K_LEFT, K_DOWN, K_UP = 0x4F, 0x50, 0x51, 0x52
K_PGUP, K_DEL, K_PGDN = 0x4B, 0x4C, 0x4E

LONG_PRESS_MS = 900


def kbd(usage, mod=0):
    """Keyboard action."""
    return ("kbd", mod, usage)


def cc(usage):
    """Consumer-control action."""
    return ("cc", usage)


# Remote buttons: id -> (label shown in the TUI, HID action).
# Consumer usages go through Linux hid-input on the box and end up as
# Android key codes (e.g. 0x0223 AC Home -> KEYCODE_HOME).
BUTTONS = {
    "power":     ("Power",     cc(0x0030)),
    "assistant": ("Assistant", cc(0x0221)),
    "up":        ("  ▲  ",     kbd(K_UP)),
    "left":      (" ◀ ",       kbd(K_LEFT)),
    "ok":        ("  OK  ",    kbd(K_ENTER)),
    "right":     (" ▶ ",       kbd(K_RIGHT)),
    "down":      ("  ▼  ",     kbd(K_DOWN)),
    "back":      ("Back",      cc(0x0224)),
    "home":      ("Home",      cc(0x0223)),
    "menu":      ("Menu",      cc(0x0040)),
    "volup":     ("Vol +",     cc(0x00E9)),
    "voldown":   ("Vol -",     cc(0x00EA)),
    "mute":      ("Mute",      cc(0x00E2)),
    "chup":      ("Ch +",      cc(0x009C)),
    "chdown":    ("Ch -",      cc(0x009D)),
    "guide":     ("Guide",     cc(0x008D)),
    "prev":      ("|◀◀",       cc(0x00B6)),
    "rewind":    ("◀◀",        cc(0x00B4)),
    "playpause": ("▶‖",        cc(0x00CD)),
    "ffwd":      ("▶▶",        cc(0x00B3)),
    "next":      ("▶▶|",       cc(0x00B5)),
    "stop":      ("■ Stop",    cc(0x00B7)),
}

# The codes the physical onn remote sends for the D-pad (consumer
# Menu Pick/Up/Down/Left/Right). Selected with --dpad consumer.
CONSUMER_DPAD = {
    "ok": cc(0x0041), "up": cc(0x0042), "down": cc(0x0043),
    "left": cc(0x0044), "right": cc(0x0045),
}


def buttons_for(dpad="keyboard"):
    """Button table, optionally with the consumer-page D-pad."""
    table = dict(BUTTONS)
    if dpad == "consumer":
        for key, action in CONSUMER_DPAD.items():
            table[key] = (table[key][0], action)
    return table


def build_ascii_map():
    """Printable ASCII -> (modifier, usage) for a US keyboard layout."""
    m = {}
    for i, c in enumerate("abcdefghijklmnopqrstuvwxyz"):
        m[c] = (0, 0x04 + i)
        m[c.upper()] = (SHIFT, 0x04 + i)
    for i, c in enumerate("1234567890"):
        m[c] = (0, 0x1E + i)
    for i, c in enumerate("!@#$%^&*()"):
        m[c] = (SHIFT, 0x1E + i)
    for c, k in {" ": 0x2C, "-": 0x2D, "=": 0x2E, "[": 0x2F, "]": 0x30,
                 "\\": 0x31, ";": 0x33, "'": 0x34, "`": 0x35, ",": 0x36,
                 ".": 0x37, "/": 0x38}.items():
        m[c] = (0, k)
    for c, k in {"_": 0x2D, "+": 0x2E, "{": 0x2F, "}": 0x30, "|": 0x31,
                 ":": 0x33, '"': 0x34, "~": 0x35, "<": 0x36, ">": 0x37,
                 "?": 0x38}.items():
        m[c] = (SHIFT, k)
    return m


ASCII_MAP = build_ascii_map()


def reports(action):
    """Return (kind, press_report, release_report) for an action."""
    if action[0] == "kbd":
        _, mod, usage = action
        return "kbd", bytes([mod, 0, usage, 0, 0, 0, 0, 0]), bytes(8)
    _, usage = action
    return "cc", usage.to_bytes(2, "little"), bytes(2)


def text_actions(text):
    """Actions that type text; returns (actions, unsupported_char_count)."""
    actions, skipped = [], 0
    for ch in text:
        if ch == "\n":
            actions.append(kbd(K_ENTER))
        elif ch in ASCII_MAP:
            mod, usage = ASCII_MAP[ch]
            actions.append(kbd(usage, mod))
        else:
            skipped += 1
    return actions, skipped
