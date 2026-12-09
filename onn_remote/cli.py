"""Command-line entry point."""
import argparse
import logging
import os
import signal
import sys
import warnings

from . import __version__, lemode, state, system

DESCRIPTION = """\
Use this computer as a Bluetooth LE remote for onn, Google TV and
Android TV boxes, for example while the real remote is lost.

  onn-remote                 start the remote (TUI)
  onn-remote doctor          check that everything needed is in place
  onn-remote reset           forget paired boxes and pair again from scratch
  onn-remote le-mode on      switch bluetoothd to LE-only (needs admin rights)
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
    sub.add_parser("doctor", help="check that everything needed is in place")
    reset = sub.add_parser("reset", help="forget paired boxes and give this "
                                         "computer a new Bluetooth identity")
    reset.add_argument("-y", "--yes", action="store_true",
                       help="don't ask for confirmation")
    le = sub.add_parser("le-mode", help="switch bluetoothd LE-only on or off")
    le.add_argument("state", choices=["on", "off"])
    le.add_argument("--persist", action="store_true",
                    help="keep LE-only across reboots")
    sub.add_parser("status", help="show LE mode, adapter and paired devices")
    sub.add_parser("regen-identity",
                   help="(internal, run as root by `reset`)")
    if argv is None:
        argv = sys.argv[1:]
    return ap.parse_args(argv)


def ask(question, default=True):
    if not sys.stdin.isatty():
        return default
    suffix = " [Y/n] " if default else " [y/N] "
    try:
        answer = input(question + suffix).strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("y", "yes")


def offer_le_mode(args):
    """Make sure bluetoothd is LE-only and current. Returns True if this
    run switched it on."""
    if args.no_le_check:
        return False
    current = lemode.le_mode_state()
    if current == "on":
        return False
    if not sys.stdin.isatty():
        print("warning: bluetoothd is not in (current) LE-only mode, so the "
              "box will probably fail to pair. Run: onn-remote le-mode on",
              file=sys.stderr)
        return False
    if current == "stale":
        question = ("LE-only mode was set up by an older version of "
                    "onn-remote and misses fixes.\nRefresh it now? This "
                    "restarts Bluetooth and needs admin rights.")
    else:
        question = ("Android TV boxes can only pair with this computer while "
                    "Bluetooth runs in LE-only mode.\nSwitch to LE-only "
                    "until the next reboot? It needs admin rights, and "
                    "headphones and other\nclassic Bluetooth devices won't "
                    "connect meanwhile.")
    if not ask(question):
        print("Continuing without LE-only mode; the box will probably fail "
              "to pair.")
        return False
    try:
        rc = system.run_as_root("le-mode", "on")
    except RuntimeError as e:
        print(f"Can't switch: {e}. Run `onn-remote le-mode on` as root.")
        return False
    return rc == 0 and current == "off"


def reset_cmd(args):
    """Forget paired boxes (user level) and regenerate the identity key
    (root), so boxes pair again from scratch."""
    try:
        import dbus
    except ImportError:
        from .doctor import install_hint
        sys.exit("dbus-python is missing: " + install_hint())
    bus = dbus.SystemBus()
    om = dbus.Interface(bus.get_object("org.bluez", "/"),
                        "org.freedesktop.DBus.ObjectManager")
    remembered = state.load_boxes()
    paired = []
    for path, ifaces in sorted(om.GetManagedObjects().items()):
        d = ifaces.get("org.bluez.Device1")
        if d and d.get("Paired"):
            paired.append((str(path), str(d.get("Address")),
                           str(d.get("Alias") or "")))

    boxes = [p for p in paired if p[1] in remembered]
    others = [p for p in paired if p[1] not in remembered]
    selected = list(boxes)
    if boxes:
        print("TV boxes paired with onn-remote:")
        for _, addr, name in boxes:
            print(f"  {addr}  {name}")
    if others and sys.stdin.isatty() and not args.yes:
        print("Other paired devices (a box paired with an older version of "
              "onn-remote may be here):")
        for i, (_, addr, name) in enumerate(others, 1):
            print(f"  {i}. {addr}  {name}")
        picks = input("Numbers to forget as well (e.g. 1 3), or Enter for "
                      "none: ").split()
        for pick in picks:
            if pick.isdigit() and 1 <= int(pick) <= len(others):
                selected.append(others[int(pick) - 1])

    if not args.yes and not ask(
            "\nForget the devices above and give this computer a new "
            "Bluetooth identity,\nso the box pairs with it as a brand-new "
            "remote? Bluetooth restarts; it needs admin rights."):
        print("Nothing changed.")
        return
    for path, addr, name in selected:
        adapter = path.rsplit("/", 1)[0]
        try:
            dbus.Interface(bus.get_object("org.bluez", adapter),
                           "org.bluez.Adapter1").RemoveDevice(path)
            print(f"Forgot {addr} {name}")
        except dbus.exceptions.DBusException as e:
            print(f"Couldn't forget {addr}: {e.get_dbus_message()}")
    state.forget_boxes([a for _, a, _ in selected])
    rc = system.run_as_root("regen-identity")
    if rc != 0:
        sys.exit("Couldn't reset the Bluetooth identity.")
    print("\nDone. Now run `onn-remote`, put the box in pairing mode (hold its "
          "pairing button)\nand select the newest 'Onn-Remote'.")


def regen_identity_cmd():
    if os.geteuid() != 0:
        system.exec_as_root("regen-identity")
    n = lemode.regenerate_identity()
    print(f"New Bluetooth identity generated ({n} adapter"
          f"{'s' if n != 1 else ''}).")


def run_remote(args):
    try:
        import dbus
        import dbus.mainloop.glib
        from gi.repository import GLib
    except (ImportError, ValueError):
        from .doctor import install_hint
        sys.exit("Missing Python modules (dbus-python / PyGObject). "
                 f"Install them with:\n  {install_hint()}")
    from .controller import Controller
    from .fifo import attach_fifo
    from .tui import TUI

    try:
        lock = state.acquire_lock()
    except state.AlreadyRunning as e:
        sys.exit(f"onn-remote is already running (pid {e.pid or '?'}). "
                 "Only one copy can use Bluetooth at a time.")

    if not args.headless and not sys.stdin.isatty():
        args.headless = True
    enabled_now = offer_le_mode(args)

    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    try:
        bus = dbus.SystemBus()
    except dbus.exceptions.DBusException as e:
        sys.exit(f"Can't reach the D-Bus system bus: {e}")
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

    def quit_():
        loop.quit()
        return False

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, quit_)
    try:
        if ui:
            ui.start()
        loop.run()
    finally:
        if ui:
            ui.stop()
        ctl.shutdown()
        os.close(lock)

    if lemode.le_mode_active() and sys.stdin.isatty():
        if enabled_now and ask(
                "Restore normal Bluetooth now (headphones, etc.)? The box "
                "can't reconnect until you\nrun onn-remote again.",
                default=False):
            system.run_as_root("le-mode", "off")
        else:
            print("Bluetooth stays in LE-only mode until reboot. Restore it "
                  "any time with: onn-remote le-mode off")


def main(argv=None):
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    # dbus-python logs harmless introspection errors to stderr when
    # bluetoothd restarts; they would scribble over the TUI.
    logging.getLogger("dbus.proxies").setLevel(logging.CRITICAL)
    args = parse_args(argv)
    if args.cmd == "le-mode":
        lemode.le_mode(args.state, args.persist)
    elif args.cmd == "status":
        lemode.status()
    elif args.cmd == "doctor":
        from . import doctor
        sys.exit(doctor.run())
    elif args.cmd == "reset":
        reset_cmd(args)
    elif args.cmd == "regen-identity":
        regen_identity_cmd()
    else:
        run_remote(args)
