# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - Unreleased

### Added

- Bluetooth LE HID-over-GATT remote built on BlueZ's D-Bus API: keyboard and
  consumer-control reports, Device Information (onn remote PnP ID) and Battery
  services.
- Pairs from the Google TV setup wizard's "Pair your remote" screen.
- Every remote button (D-pad, OK, Back, Home, Menu, Power, Assistant,
  volume/mute, channel, guide, media keys), with long-press support.
- Text entry: send a whole string, or live-typing mode.
- Curses TUI with a clickable on-screen remote, status panel and log.
- `le-mode on|off [--persist]` to run bluetoothd LE-only with privacy and its
  GATT client disabled (works around a BlueZ 5.88 crash), through a systemd
  drop-in.
- `status` command, `--headless` mode and named-pipe (`--fifo`) scripting.
- `doctor` command: checks Python modules, systemd, bluetoothd, BlueZ version,
  rfkill, the adapter, LE-only mode and other running instances, with a fix
  for each problem.
- `reset` command: forgets paired boxes and regenerates the Bluetooth identity
  so a box pairs again from scratch.
- `install.sh`: installs the system packages it needs, an `onn-remote` command
  and an app-menu entry.
- Self-healing: turns the adapter back on, lifts rfkill soft blocks, waits for
  adapters to appear, survives bluetoothd restarts, re-adds dropped
  advertisements.
- LE-only mode allows Just Works re-pairing, detects configs from older
  versions and offers to refresh them, and falls back to `pkexec` without
  `sudo`.
- TUI: pairing instructions, warnings with what to do next, ASCII fallback for
  non-UTF-8 terminals, Ctrl-L redraw. Only one copy runs at a time, and on quit
  it offers to restore normal Bluetooth.
