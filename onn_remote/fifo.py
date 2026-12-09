"""Named-pipe control, for scripts and headless use.

One command per line:
  <button>          press a button, e.g. `home`, `down`
  <button>*N        press it N times, e.g. `down*3`
  long:<button>     long-press, e.g. `long:home`
  type:<text>       type text into the focused field
Several button words may share a line: `down*2 right ok`.
"""
import os

from gi.repository import GLib


def handle_line(ctl, line):
    cmd = line.strip()
    if not cmd:
        return
    if cmd.startswith("type:"):
        text = cmd[len("type:"):]
        skipped = ctl.type_text(text)
        ctl.log(f"[fifo] typed {len(text) - skipped} chars")
        return
    for word in cmd.split():
        long = word.startswith("long:")
        name, _, count = word[len("long:"):].partition("*") if long \
            else word.partition("*")
        if name not in ctl.buttons or (count and not count.isdigit()):
            ctl.log(f"[fifo] unknown command: {word}")
            continue
        for _ in range(int(count or 1)):
            ctl.press(name, long)
        ctl.log(f"[fifo] {word}")


def attach_fifo(ctl, path):
    if not os.path.exists(path):
        os.mkfifo(path, 0o600)
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    os.open(path, os.O_WRONLY)  # keep a writer open so reads never hit EOF
    buf = bytearray()

    def on_data(fd_, cond):
        buf.extend(os.read(fd_, 4096))
        while b"\n" in buf:
            line, _, rest = bytes(buf).partition(b"\n")
            buf[:] = rest
            handle_line(ctl, line.decode("utf-8", "replace"))
        return True

    GLib.io_add_watch(fd, GLib.IO_IN, on_data)
