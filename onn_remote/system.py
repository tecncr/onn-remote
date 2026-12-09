"""System helpers: rfkill, BlueZ version, privilege escalation."""
import glob
import os
import re
import shutil
import subprocess
import sys

MIN_BLUEZ = (5, 56)


def rfkill_bluetooth(root="/sys/class/rfkill"):
    """[(name, soft_blocked, hard_blocked)] for Bluetooth rfkill switches."""
    result = []
    for d in sorted(glob.glob(os.path.join(root, "rfkill*"))):
        try:
            with open(os.path.join(d, "type")) as f:
                if f.read().strip() != "bluetooth":
                    continue
            with open(os.path.join(d, "soft")) as f:
                soft = f.read().strip() == "1"
            with open(os.path.join(d, "hard")) as f:
                hard = f.read().strip() == "1"
        except OSError:
            continue
        result.append((os.path.basename(d), soft, hard))
    return result


def rfkill_unblock():
    """Try to lift a soft block. Usually allowed for the logged-in user."""
    if not shutil.which("rfkill"):
        return False
    return subprocess.run(["rfkill", "unblock", "bluetooth"],
                          capture_output=True).returncode == 0


def parse_version(text):
    m = re.search(r"(\d+)\.(\d+)", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def bluez_version(bluetoothd="/usr/libexec/bluetooth/bluetoothd"):
    for exe in (bluetoothd, shutil.which("bluetoothd"),
                "/usr/lib/bluetooth/bluetoothd", "/usr/sbin/bluetoothd"):
        if exe and os.path.exists(exe):
            try:
                out = subprocess.run([exe, "--version"], capture_output=True,
                                     text=True, timeout=5).stdout
            except (OSError, subprocess.TimeoutExpired):
                continue
            v = parse_version(out)
            if v:
                return v
    if shutil.which("bluetoothctl"):
        out = subprocess.run(["bluetoothctl", "--version"],
                             capture_output=True, text=True).stdout
        return parse_version(out)
    return None


def systemd_unit_active(unit):
    if not shutil.which("systemctl"):
        return None
    return subprocess.run(["systemctl", "is-active", "--quiet", unit]
                          ).returncode == 0


def escalation_tool():
    for tool in ("sudo", "pkexec"):
        if shutil.which(tool):
            return tool
    return None


def package_parent():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def root_command(*args):
    """Command line that runs `python -m onn_remote <args>` as root, keeping
    this checkout importable (sudo and pkexec both reset the environment)."""
    tool = escalation_tool()
    if tool is None:
        raise RuntimeError("neither sudo nor pkexec is available")
    return [tool, "env", f"PYTHONPATH={package_parent()}", sys.executable,
            "-m", "onn_remote", *args]


def run_as_root(*args):
    """Run an onn-remote subcommand as root; returns the exit code."""
    if os.geteuid() == 0:
        from .cli import main
        try:
            main(list(args))
            return 0
        except SystemExit as e:
            return int(e.code or 0)
    return subprocess.run(root_command(*args)).returncode


def exec_as_root(*args):
    os.execvp(root_command(*args)[0], root_command(*args))
