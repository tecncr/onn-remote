"""Command-line entry point."""
import argparse
import os
import signal
import subprocess
import sys
import warnings

from . import __version__, lemode

DESCRIPTION = """\
Use this computer as a Bluetooth LE remote for onn, Google TV and
Android TV boxes, for example while the real remote is lost.

  onn-remote                 start the remote (TUI)
  onn-remote le-mode on      switch bluetoothd to LE-only (needs sudo)
  onn-remote le-mode off     restore normal Bluetooth (headphones, etc.)
  onn-remote status          show LE mode, adapter and paired devices
"""


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="onn-remote", description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version",
                    version=f"onn-remote v{__version__}")
    ap.add_argument("--name", default="Onn-Remote",
                    help="name to advertise (default: %(default)s)")
    ap.add_argument("--appearance", default="0x03C1",
                    help="BLE appearance value (default: %(default)s, keyboard)")
    ap.add_argument("--adapter", default=None,
                    help="Bluetooth adapter to use, e.g. hci1")
    ap.add_argument("--io-cap", default="NoInputNoOutput",
                    choices=["NoInputNoOutput", "DisplayYesNo",
                             "KeyboardOnly", "KeyboardDisplay"],
                    help="pairing IO capability (default: %(default)s)")
    ap.add_argument("--dpad", choices=["keyboard", "consumer"],
                    default="keyboard",
                    help="send D-pad/OK as keyboard arrows + Enter (default) "
                         "or as the consumer codes the real remote uses")
    ap.add_argument("--fifo", metavar="PATH",
                    help="also read commands from this named pipe "
                         "(see docs/scripting.md)")
    ap.add_argument("--headless", action="store_true",
                    help="no TUI, print the log to stdout (use with --fifo)")
    ap.add_argument("--no-le-check", action="store_true",
                    help="don't offer to switch bluetoothd to LE-only")

    sub = ap.add_subparsers(dest="cmd", metavar="COMMAND")
    le = sub.add_parser("le-mode", help="switch bluetoothd LE-only on or off")
    le.add_argument("state", choices=["on", "off"])
    le.add_argument("--persist", action="store_true",
                    help="keep LE-only across reboots")
    sub.add_parser("status", help="show LE mode, adapter and paired devices")
    return ap.parse_args(argv)


def offer_le_mode(args):
    if args.no_le_check or lemode.le_mode_active():
        return
    if not sys.stdin.isatty():
        print("warning: bluetoothd still has classic Bluetooth enabled, so the "
              "box will probably fail to pair. Run: onn-remote le-mode on",
              file=sys.stderr)
        return
    print("bluetoothd has classic Bluetooth enabled. Android TV boxes then "
          "try a classic\nconnection to this computer and pairing fails.\n"
          "Switch bluetoothd to LE-only until the next reboot? It needs sudo,"
          " and\nclassic devices such as headphones won't connect meanwhile."
          " [Y/n] ", end="", flush=True)
    if input().strip().lower() in ("", "y", "yes"):
        pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        subprocess.run(["sudo", "env", f"PYTHONPATH={pkg_parent}",
                        sys.executable, "-m", "onn_remote", "le-mode", "on"],
                       check=False)


def run_remote(args):
    try:
        import dbus
        import dbus.mainloop.glib
        from gi.repository import GLib
    except ImportError as e:
        sys.exit(f"Missing dependency ({e.name}). Install your distribution's "
                 "dbus-python and PyGObject packages, e.g.\n"
                 "  Fedora: sudo dnf install python3-dbus python3-gobject\n"
                 "  Debian/Ubuntu: sudo apt install python3-dbus python3-gi")
    from .controller import Controller
    from .fifo import attach_fifo
    from .tui import TUI

    if not args.headless and not sys.stdin.isatty():
        args.headless = True
    offer_le_mode(args)

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    try:
        bus = dbus.SystemBus()
    except dbus.exceptions.DBusException as e:
        sys.exit(f"Cannot reach the D-Bus system bus: {e}")
    loop = GLib.MainLoop()
    ctl = Controller(bus, name=args.name,
                     appearance=int(args.appearance, 0),
                     adapter=args.adapter, io_cap=args.io_cap,
                     dpad=args.dpad, echo_logs=args.headless)
    if args.fifo:
        attach_fifo(ctl, args.fifo)

    ui = None
    if not args.headless:
        ui = TUI(ctl, loop)
        ui.start()

    def quit_():
        loop.quit()
        return False

    add_signal = GLib.unix_signal_add
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        add_signal(GLib.PRIORITY_DEFAULT, sig, quit_)
    try:
        loop.run()
    finally:
        if ui:
            ui.stop()
        ctl.shutdown()
    if lemode.le_mode_active():
        print("bluetoothd is still LE-only. Restore normal Bluetooth with: "
              "onn-remote le-mode off")


def main(argv=None):
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    args = parse_args(argv)
    if args.cmd == "le-mode":
        lemode.le_mode(args.state, args.persist)
    elif args.cmd == "status":
        lemode.status()
    else:
        run_remote(args)
