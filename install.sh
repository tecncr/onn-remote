#!/bin/sh
# onn-remote installer: checks the system packages it needs, then adds an
# `onn-remote` command (~/.local/bin) and an app-menu entry that run this
# checkout. Nothing is installed with pip.
#
#   ./install.sh             install
#   ./install.sh --uninstall remove the command and menu entry
set -eu

REPO_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
LAUNCHER="$BIN_DIR/onn-remote"
DESKTOP="$APP_DIR/onn-remote.desktop"

say() { printf '%s\n' "$*"; }
ask() {
    printf '%s [Y/n] ' "$1"
    read -r answer || answer=""
    case "$answer" in [Nn]*) return 1 ;; *) return 0 ;; esac
}

if [ "${1:-}" = "--uninstall" ]; then
    rm -f "$LAUNCHER" "$DESKTOP"
    say "Removed $LAUNCHER and $DESKTOP."
    say "If Bluetooth is still in LE-only mode: python3 -m onn_remote le-mode off"
    exit 0
fi

command -v python3 >/dev/null 2>&1 || { say "python3 is required."; exit 1; }

if ! python3 -c 'import dbus, gi; from gi.repository import GLib' 2>/dev/null; then
    if command -v dnf >/dev/null 2>&1; then
        cmd="sudo dnf install -y python3-dbus python3-gobject bluez"
    elif command -v apt-get >/dev/null 2>&1; then
        cmd="sudo apt-get install -y python3-dbus python3-gi bluez"
    elif command -v pacman >/dev/null 2>&1; then
        cmd="sudo pacman -S --needed python-dbus python-gobject bluez bluez-utils"
    elif command -v zypper >/dev/null 2>&1; then
        cmd="sudo zypper install -y python3-dbus-python python3-gobject bluez"
    else
        say "Please install dbus-python and PyGObject for python3 with your"
        say "package manager, then run this script again."
        exit 1
    fi
    say "onn-remote needs the Python D-Bus and GObject bindings:"
    say "  $cmd"
    if ask "Install them now?"; then
        $cmd
    else
        exit 1
    fi
fi

mkdir -p "$BIN_DIR" "$APP_DIR"
cat > "$LAUNCHER" <<EOF
#!/bin/sh
# Installed by onn-remote/install.sh
PYTHONPATH="$REPO_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m onn_remote "\$@"
EOF
chmod +x "$LAUNCHER"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=onn remote
GenericName=TV remote
Comment=Use this computer as a Bluetooth remote for an onn / Google TV box
Exec=$LAUNCHER
Icon=input-keyboard
Terminal=true
Categories=Utility;
Keywords=remote;tv;bluetooth;android;google;onn;
EOF
command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true

say "Installed: $LAUNCHER"
say "App menu:  \"onn remote\""
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) say "Note: $BIN_DIR is not in your PATH; add it, or run $LAUNCHER directly." ;;
esac
say ""
"$LAUNCHER" doctor || true
say ""
say "Start it with: onn-remote"
