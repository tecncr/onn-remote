"""Switch the system bluetoothd between LE-only and its normal config.

Why: with classic Bluetooth (BR/EDR) enabled, an Android TV box sees the
computer as a dual-mode device and tries to connect over BR/EDR, which
fails ("Something went wrong"). In LE-only mode with bluetoothd's privacy
mode on, the computer advertises from a rotating resolvable private
address, so the box treats it as a fresh LE-only device and pairs over BLE.

The override is a systemd drop-in that starts bluetoothd with a copy of
main.conf (ControllerMode = le, Privacy = device). By default the drop-in
lives in /run, so a reboot undoes it.
"""
import glob
import os
import re
import shutil
import subprocess
import time

from . import system

MAIN_CONF = "/etc/bluetooth/main.conf"
# Must live in /etc/bluetooth: SELinux stops bluetoothd reading it elsewhere.
LE_CONF = "/etc/bluetooth/main-le.conf"
DROPIN_NAME = "onn-remote-le.conf"
RUNTIME_DROPIN_DIR = "/run/systemd/system/bluetooth.service.d"
PERSISTENT_DROPIN_DIR = "/etc/systemd/system/bluetooth.service.d"
BLUETOOTHD_CANDIDATES = ("/usr/libexec/bluetooth/bluetoothd",
                         "/usr/lib/bluetooth/bluetoothd",
                         "/usr/sbin/bluetoothd")


def bluetoothd_execstart():
    try:
        return subprocess.run(
            ["systemctl", "show", "bluetooth", "-p", "ExecStart", "--value"],
            capture_output=True, text=True, check=False).stdout
    except FileNotFoundError:
        return ""


def le_mode_active():
    return LE_CONF in bluetoothd_execstart()


def read_text(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def conf_is_current(le_conf_text, main_conf_text):
    """Whether an existing LE config matches what this version writes."""
    if le_conf_text is None:
        return False
    return le_conf_text == make_le_conf(main_conf_text or "")


def le_mode_state():
    """'off', 'on', or 'stale' (LE-only, but set up by an older version and
    missing current fixes)."""
    if not le_mode_active():
        return "off"
    if not conf_is_current(read_text(LE_CONF), read_text(MAIN_CONF)):
        return "stale"
    dropin = next((os.path.join(d, DROPIN_NAME)
                   for d in (RUNTIME_DROPIN_DIR, PERSISTENT_DROPIN_DIR)
                   if os.path.exists(os.path.join(d, DROPIN_NAME))), None)
    if dropin and "ExecStartPre" not in (read_text(dropin) or ""):
        return "stale"
    return "on"


def bluetoothd_path():
    m = re.search(r"path=(\S+bluetoothd)\b", bluetoothd_execstart())
    if m and os.path.exists(m.group(1)):
        return m.group(1)
    for p in BLUETOOTHD_CANDIDATES:
        if os.path.exists(p):
            return p
    return BLUETOOTHD_CANDIDATES[0]


def set_conf_key(lines, key, value, section="General"):
    """Set `key = value` in [section], replacing a commented default there
    if there is one, otherwise adding it (and the section) as needed."""
    lines = list(lines)
    pattern = re.compile(rf"^\s*#?\s*{re.escape(key)}\s*=")
    current = None
    start = end = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1]
            if current == section:
                start = i
            elif start is not None and end is None:
                end = i
            continue
        if current == section and pattern.match(line):
            lines[i] = f"{key} = {value}"
            return lines
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        return lines + [f"[{section}]", f"{key} = {value}"]
    lines.insert(start + 1, f"{key} = {value}")
    return lines


def make_le_conf(main_conf_text):
    lines = main_conf_text.splitlines()
    lines = set_conf_key(lines, "ControllerMode", "le")
    lines = set_conf_key(lines, "Privacy", "device")
    # Let a box that is already bonded pair again (it does that when you put
    # it in pairing mode). BlueZ's default, "never", silently rejects it and
    # the box loops on "Something went wrong".
    lines = set_conf_key(lines, "JustWorksRepairing", "always")
    # We only act as a GATT server. bluetoothd's GATT client would discover
    # the box's own services on connect, and some boxes send a Read By Type
    # response that crashes bluetoothd 5.88 (SIGFPE in read_by_type_cb).
    lines = set_conf_key(lines, "Client", "false", section="GATT")
    return "\n".join(lines) + "\n"


def dropin_text(bluetoothd, btmgmt=None):
    # Privacy can only be enabled while the adapter is powered off. After a
    # crash the adapter stays powered, so power it off before starting.
    pre = f"ExecStartPre=-{btmgmt} power off\n" if btmgmt else ""
    return ("# Written by onn-remote: run bluetoothd LE-only with privacy.\n"
            "# Remove with: onn-remote le-mode off\n"
            "[Service]\n" + pre + "ExecStart=\n"
            f"ExecStart={bluetoothd} -f {LE_CONF}\n")


def clear_manual_static_addr():
    """Undo a static address set by hand with btmgmt. bluetoothd doesn't
    know about it and then stops answering GATT requests."""
    if not shutil.which("btmgmt"):
        return
    info = subprocess.run(["btmgmt", "info"], capture_output=True,
                          text=True).stdout
    current = next((l for l in info.splitlines() if "current settings" in l),
                   "")
    if "static-addr" in current:
        for cmd in (["power", "off"], ["static-addr", "00:00:00:00:00:00"]):
            subprocess.run(["btmgmt"] + cmd, capture_output=True)


def _remove_dropins():
    for d in (RUNTIME_DROPIN_DIR, PERSISTENT_DROPIN_DIR):
        p = os.path.join(d, DROPIN_NAME)
        if os.path.exists(p):
            os.remove(p)


def restart_bluetoothd():
    subprocess.run(["systemctl", "stop", "bluetooth"], check=True)
    if shutil.which("btmgmt"):
        subprocess.run(["btmgmt", "power", "off"], capture_output=True)
    subprocess.run(["systemctl", "start", "bluetooth"], check=True)
    time.sleep(2)


def le_mode(state, persist=False):
    if os.geteuid() != 0:
        system.exec_as_root("le-mode", state, *(["--persist"] if persist else []))

    if state == "on":
        was_active = le_mode_active()
        try:
            with open(MAIN_CONF) as f:
                base = f.read()
        except FileNotFoundError:
            base = ""
        new_conf = make_le_conf(base)
        try:
            with open(LE_CONF) as f:
                unchanged = f.read() == new_conf
        except FileNotFoundError:
            unchanged = False
        with open(LE_CONF, "w") as f:
            f.write(new_conf)
        os.chmod(LE_CONF, 0o644)
        if shutil.which("restorecon"):
            subprocess.run(["restorecon", LE_CONF], check=False)

        target = PERSISTENT_DROPIN_DIR if persist else RUNTIME_DROPIN_DIR
        _remove_dropins()
        os.makedirs(target, exist_ok=True)
        with open(os.path.join(target, DROPIN_NAME), "w") as f:
            f.write(dropin_text(bluetoothd_path(), shutil.which("btmgmt")))
        subprocess.run(["systemctl", "daemon-reload"], check=True)

        if was_active and unchanged:
            print("bluetoothd is already LE-only; nothing to restart.")
        else:
            clear_manual_static_addr()
            restart_bluetoothd()
            print("bluetoothd restarted in LE-only mode (with privacy).")
        print("Classic Bluetooth devices (headphones, etc.) won't connect until "
              "you run: onn-remote le-mode off"
              + ("" if persist else "\n(A reboot also restores normal mode.)"))
    else:
        _remove_dropins()
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        clear_manual_static_addr()
        subprocess.run(["systemctl", "restart", "bluetooth"], check=True)
        if os.path.exists(LE_CONF):
            os.remove(LE_CONF)
        print("bluetoothd restored to its normal configuration.")


def regenerate_identity():
    """Give bluetoothd a new identity resolving key (needs root).

    A box that paired before keeps whatever it cached about the remote (such
    as its HID report map). With a new IRK it can't recognise the computer
    any more and pairs with it as a brand-new remote.
    """
    removed = 0
    subprocess.run(["systemctl", "stop", "bluetooth"], check=True)
    try:
        for path in glob.glob("/var/lib/bluetooth/*/identity"):
            os.remove(path)
            removed += 1
    finally:
        if shutil.which("btmgmt"):
            subprocess.run(["btmgmt", "power", "off"], capture_output=True)
        subprocess.run(["systemctl", "start", "bluetooth"], check=True)
        time.sleep(2)
    return removed


def status():
    print("LE-only mode:", {"on": "on", "off": "off",
                            "stale": "on (outdated config: run "
                                     "`onn-remote le-mode on` to refresh)"}
          [le_mode_state()])
    try:
        import dbus
        bus = dbus.SystemBus()
        om = dbus.Interface(bus.get_object("org.bluez", "/"),
                            "org.freedesktop.DBus.ObjectManager")
        for path, ifaces in sorted(om.GetManagedObjects().items()):
            a = ifaces.get("org.bluez.Adapter1")
            if a:
                print(f"Adapter {path}: {a.get('Address')} "
                      f"({a.get('AddressType')}), "
                      f"powered={bool(a.get('Powered'))}")
            d = ifaces.get("org.bluez.Device1")
            if d and (d.get("Paired") or d.get("Connected")):
                print(f"  {d.get('Address')}  {d.get('Alias')}: "
                      f"paired={bool(d.get('Paired'))} "
                      f"connected={bool(d.get('Connected'))}")
    except Exception as e:  # noqa: BLE001 - status is best effort
        print("BlueZ not reachable:", e)
