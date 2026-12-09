"""`onn-remote doctor`: check everything a remote needs and say how to fix
whatever is missing."""
import os
import shutil
import sys

from . import lemode, state, system

OK, WARN, FAIL = "ok", "warn", "fail"
SYMBOLS = {OK: "✓", WARN: "!", FAIL: "✗"}


def install_hint():
    if shutil.which("dnf"):
        return "sudo dnf install python3-dbus python3-gobject"
    if shutil.which("apt"):
        return "sudo apt install python3-dbus python3-gi"
    if shutil.which("pacman"):
        return "sudo pacman -S python-dbus python-gobject"
    if shutil.which("zypper"):
        return "sudo zypper install python3-dbus-python python3-gobject"
    return "install your distribution's dbus-python and PyGObject packages"


def check_python():
    ok = sys.version_info >= (3, 9)
    return (OK if ok else FAIL, f"Python {sys.version.split()[0]}",
            None if ok else "onn-remote needs Python 3.9 or newer")


def check_modules():
    missing = []
    try:
        import dbus  # noqa: F401
    except ImportError:
        missing.append("dbus-python")
    try:
        import gi  # noqa: F401
        from gi.repository import GLib  # noqa: F401
    except (ImportError, ValueError):
        missing.append("PyGObject")
    if missing:
        return (FAIL, "Python modules: missing " + ", ".join(missing),
                install_hint())
    return OK, "Python modules: dbus-python, PyGObject", None


def check_systemd():
    if shutil.which("systemctl"):
        return OK, "systemd", None
    return (FAIL, "systemd not found",
            "LE-only mode is set up through a systemd drop-in")


def check_bluetoothd():
    active = system.systemd_unit_active("bluetooth")
    if active:
        return OK, "bluetoothd is running", None
    return (FAIL, "bluetoothd is not running",
            "sudo systemctl enable --now bluetooth")


def check_bluez_version():
    v = system.bluez_version(lemode.bluetoothd_path())
    if v is None:
        return WARN, "BlueZ version unknown", "install BlueZ (bluez package)"
    text = f"BlueZ {v[0]}.{v[1]}"
    if v < system.MIN_BLUEZ:
        need = ".".join(map(str, system.MIN_BLUEZ))
        return FAIL, text, f"BlueZ {need} or newer is needed"
    return OK, text, None


def check_rfkill():
    blocks = system.rfkill_bluetooth()
    if not blocks:
        return WARN, "No Bluetooth rfkill switch found", (
            "this usually means there is no Bluetooth adapter")
    if any(hard for _, _, hard in blocks):
        return FAIL, "Bluetooth is hard-blocked", (
            "turn it on with the laptop's wireless switch or key")
    if any(soft for _, soft, _ in blocks):
        return WARN, "Bluetooth is turned off (soft-blocked)", (
            "rfkill unblock bluetooth  (onn-remote also tries this itself)")
    return OK, "Bluetooth is not blocked", None


def check_adapter():
    try:
        import dbus
        bus = dbus.SystemBus()
        om = dbus.Interface(bus.get_object("org.bluez", "/"),
                            "org.freedesktop.DBus.ObjectManager")
        objs = om.GetManagedObjects()
    except Exception as e:  # noqa: BLE001
        return FAIL, "Can't talk to BlueZ", str(e)
    adapters = [(p, i) for p, i in objs.items() if "org.bluez.Adapter1" in i]
    if not adapters:
        return FAIL, "No Bluetooth adapter", (
            "plug in a Bluetooth adapter or enable it in the BIOS")
    le = [(p, i) for p, i in adapters
          if "org.bluez.LEAdvertisingManager1" in i
          and "org.bluez.GattManager1" in i]
    if not le:
        return FAIL, "Adapter has no Bluetooth LE support", (
            "a Bluetooth 4.0+ adapter is needed")
    path, ifaces = le[0]
    a = ifaces["org.bluez.Adapter1"]
    text = f"Adapter {path.rsplit('/', 1)[-1]} {a.get('Address')}"
    if not a.get("Powered"):
        return WARN, text + " (off)", "onn-remote turns it on by itself"
    return OK, text, None


def check_le_mode():
    s = lemode.le_mode_state()
    if s == "on":
        return OK, "LE-only mode is on", None
    if s == "stale":
        return WARN, "LE-only mode is on but set up by an older version", (
            "onn-remote le-mode on")
    return WARN, "LE-only mode is off", (
        "onn-remote le-mode on  (onn-remote offers to do it when it starts)")


def check_escalation():
    tool = system.escalation_tool()
    if os.geteuid() == 0 or tool:
        return OK, f"Admin rights via {tool or 'root'}", None
    return FAIL, "Neither sudo nor pkexec found", (
        "LE-only mode needs admin rights once per boot")


def check_instance():
    try:
        fd = state.acquire_lock()
        os.close(fd)
        return OK, "No other onn-remote running", None
    except state.AlreadyRunning as e:
        return WARN, f"onn-remote is already running (pid {e.pid or '?'})", (
            "only one copy can run at a time")


CHECKS = [check_python, check_modules, check_systemd, check_bluetoothd,
          check_bluez_version, check_rfkill, check_adapter, check_le_mode,
          check_escalation, check_instance]


def run(stream=sys.stdout):
    worst = OK
    for check in CHECKS:
        try:
            level, text, fix = check()
        except Exception as e:  # noqa: BLE001 - a check must never crash
            level, text, fix = WARN, f"{check.__name__} failed", str(e)
        print(f" {SYMBOLS[level]} {text}", file=stream)
        if fix:
            print(f"     → {fix}", file=stream)
        if level == FAIL or (level == WARN and worst == OK):
            worst = level
    print(file=stream)
    if worst == OK:
        print("Everything looks good. Run `onn-remote` and pair the box.",
              file=stream)
    elif worst == WARN:
        print("Should work; see the notes above.", file=stream)
    else:
        print("Fix the items marked ✗ first.", file=stream)
    return 1 if worst == FAIL else 0
