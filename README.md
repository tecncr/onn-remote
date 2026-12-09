# onn-remote

Lost the remote for your **onn 4K / Google TV / Android TV box**? Use your
Linux laptop as the remote instead.

`onn-remote` makes a computer with Bluetooth look like a Bluetooth LE remote
(HID over GATT, the same protocol real remotes use). It's enough to get through
the box's **"Pair your remote"** setup screen and to use the box day to day
until a replacement arrives, or for good.

```
 onn-remote · Bluetooth LE remote for Android TV boxes
 ╭──────────── Onn-Remote ────────────╮  STATUS
 │                                 ●  │  Bluetooth  LE-only ✓  8C:C8:4B:xx:xx:xx (public)
 │  Power                  Assistant  │  Advertise  paused while connected
 │                                    │  TV box     GoogleTV3841
 │                 ▲                  │              connected  paired  keys live
 │         ◀       OK       ▶         │
 │                 ▼                  │  KEYS
 │                                    │      ↑↓←→ D-pad           Enter OK
 │  Back          Home          Menu  │     Esc ⌫ Back           h Home Home
 │                                    │       + - Volume              m Mute
 │  Vol +         Mute          Ch +  │     Space Play/Pause        , . Rew / FFwd
 │  Vol -         Guide         Ch -  │       [ ] Prev / Next         x Stop
 │                                    │   PgUp/Dn Channel             g Guide
 │  |◀◀     ◀◀     ▶‖     ▶▶     ▶▶|  │         u Menu                a Assistant
 │                                    │         p Power               L Long-press next
 │               ■ Stop               │         t Send text           i Live typing
 ╰────────────────────────────────────╯     click Press         r-click Long-press
 REMOTE  t text · i live typing · L long-press · ? help · q quit
```

## Features

- **Pairs from the setup wizard's "Pair your remote" screen.** No ADB, no
  phone, no root on the box.
- **Every button on the remote**: D-pad, OK, Back, Home, Menu, Power,
  Assistant, volume and mute, channel up and down, guide, and the media keys.
  Long-press works too (Home, OK, …).
- **Typing**: send a whole string (handy for Wi-Fi passwords) or switch to
  live-typing mode, where every key goes straight to the TV.
- **A TUI with a clickable remote**: left-click a button to press it,
  right-click to long-press it. It shows connection and pairing state and a log.
- **Scriptable**: a headless mode with named-pipe control
  ([docs/scripting.md](docs/scripting.md)).
- **No dependencies** beyond the Python D-Bus/GObject bindings your
  distribution already ships. Nothing to compile, no custom kernel modules.

## Requirements

- Linux with **BlueZ 5.56+** (`bluetoothd`) and **systemd**.
- A Bluetooth adapter that supports **Bluetooth Low Energy** (almost any built-in
  laptop adapter from the last ten years).
- Python 3.9+ with the system packages for D-Bus and GObject:

  | Distribution | Command |
  |---|---|
  | Fedora | `sudo dnf install python3-dbus python3-gobject` |
  | Debian / Ubuntu | `sudo apt install python3-dbus python3-gi` |
  | Arch | `sudo pacman -S python-dbus python-gobject` |

- `sudo` rights, once per session, to switch bluetoothd to LE-only mode
  ([why](#why-le-only-mode)).

## Install

The easy way:

```sh
git clone https://github.com/tecncr/onn-remote.git
cd onn-remote
./install.sh
```

`install.sh` checks for the Python D-Bus/GObject packages (and offers to
install them with your package manager), adds an `onn-remote` command to
`~/.local/bin`, puts an **onn remote** entry in your app menu, and runs
`onn-remote doctor` to check that everything is in place.
`./install.sh --uninstall` removes the command and the menu entry.

You can also run it straight from the clone, with no install step:

```sh
python3 -m onn_remote
```

Or install the `onn-remote` command with [pipx](https://pipx.pypa.io/). It has
to see the system D-Bus/GObject packages:

```sh
pipx install --system-site-packages git+https://github.com/tecncr/onn-remote.git
onn-remote
```

## Quick start: pairing from the setup screen

1. Turn on the TV box. After a factory reset it stops at **"Pair your remote"**.
2. On the computer, run `onn-remote` (or `python3 -m onn_remote`, or **onn
   remote** from the app menu). If something is off, `onn-remote doctor`
   says what and how to fix it.
3. When it asks to switch bluetoothd to **LE-only mode**, answer `Y`. This
   needs your sudo password and lasts until you reboot or run
   `onn-remote le-mode off`.
4. The TUI shows **Advertise ● as 'Onn-Remote'**. If the box isn't already
   searching, press and hold the **pairing button on the box** (a small button
   near the status light on the onn 4K) for 5–10 seconds.
5. The box finds **Onn-Remote** and pairs on its own. Once the status panel
   shows **keys live**, press keys in the terminal to control the TV.

Later the box reconnects on its own whenever `onn-remote` is running, as long as
LE-only mode is on. `onn-remote` also recovers by itself if Bluetooth is turned
off or blocked, the adapter is unplugged and plugged back in, or bluetoothd
restarts.

## Usage

```
onn-remote                  start the remote (TUI)
onn-remote doctor           check that everything needed is in place
onn-remote reset            forget paired boxes and pair again from scratch
onn-remote le-mode on       switch bluetoothd to LE-only (until reboot)
onn-remote le-mode on --persist   ...and keep it across reboots
onn-remote le-mode off      restore normal Bluetooth (headphones, etc.)
onn-remote status           show LE mode, adapter and paired devices
onn-remote --version
```

Useful options:

| Option | Meaning |
|---|---|
| `--name NAME` | Advertised name (default `Onn-Remote`, the real remote's name) |
| `--dpad consumer` | Send D-pad/OK as the consumer codes the real onn remote uses, instead of keyboard arrows + Enter |
| `--io-cap KeyboardOnly` | For boxes that show a 6-digit code: you type it in the TUI |
| `--adapter hci1` | Use a specific Bluetooth adapter |
| `--headless --fifo PATH` | No TUI; control it through a named pipe |

The full button reference, with the HID codes behind each one, is in
[docs/keymap.md](docs/keymap.md).

### Keyboard shortcuts (TUI)

| Key | Button | Key | Button |
|---|---|---|---|
| ↑ ↓ ← → | D-pad | Enter / `o` | OK |
| Esc / Backspace / `b` | Back | Home / `h` | Home |
| `+` / `-` | Volume | `m` | Mute |
| Space | Play/Pause | `,` / `.` | Rewind / Fast-forward |
| `[` / `]` | Previous / Next | `x` | Stop |
| PgUp / PgDn | Channel | `g` | Guide |
| `u` | Menu | `a` | Assistant |
| `p` | Power | `L` | Long-press the next button |
| `t` | Type a line of text | `i` | Live typing (Esc to leave) |
| `?` | Toggle help | `q` | Quit |
| Ctrl-L | Redraw the screen | | |

## Why LE-only mode?

Most laptop adapters support both classic Bluetooth (BR/EDR) and Bluetooth LE.
When the box finds a remote that also supports classic Bluetooth at the same
address, Android tries to connect over classic Bluetooth. No remote is listening
there, so the box shows **"Something went wrong"** and keeps retrying.

`onn-remote le-mode on` starts bluetoothd with `ControllerMode = le`,
`Privacy = device`, `JustWorksRepairing = always` and `[GATT] Client = false`,
through a systemd drop-in plus a copy of `main.conf`. It doesn't edit your
`main.conf`. The re-pairing setting lets a box that's already paired pair
again (BlueZ refuses by default). The GATT setting keeps bluetoothd from
reading the box's own services, which crashes BlueZ 5.88 with this box. The computer then advertises as an LE-only device
from a private random address, which is how real remotes behave. While it's on,
classic devices such as headphones can't connect. `onn-remote le-mode off` (or
a reboot, unless you used `--persist`) puts everything back.

[docs/how-it-works.md](docs/how-it-works.md) has the details.

## Troubleshooting

Short version: run **`onn-remote doctor`** first.

- **The box never finds "Onn-Remote"**: check that `onn-remote status` says
  `LE-only mode: on`, hold the box's pairing button again, and move the laptop
  closer.
- **"Something went wrong" right after selecting it**: LE-only mode is off, or
  the box remembers an earlier failed attempt. See
  [docs/troubleshooting.md](docs/troubleshooting.md).
- **It pairs, but keys do nothing**: wait for **keys live** in the status panel.
  If it doesn't appear (the TUI warns after 20 seconds), quit and run
  **`onn-remote reset`**, then pair again. The troubleshooting guide also
  covers capturing Bluetooth traffic with `btmon`.

## Compatibility

| Box | Status |
|---|---|
| onn 4K Streaming Box (2023, Google TV) | ✅ Pairs from the setup screen; key presses verified |
| Other Google TV / Android TV boxes | Should work; they use the same Android HOGP stack. Reports welcome |

Tested hosts: Fedora 45 with BlueZ 5.88 and a Realtek adapter.
[Open an issue](https://github.com/tecncr/onn-remote/issues) to report another
box, distribution or adapter, working or not.

## Development

```sh
python3 -m unittest -v        # unit tests (no Bluetooth needed)
python3 -m onn_remote --help
```

The code is split into small modules:

| Module | Contents |
|---|---|
| `onn_remote/hid.py` | Report descriptor, buttons, text typing (pure Python) |
| `onn_remote/gatt.py` | BlueZ D-Bus objects: GATT services, advertisement, pairing agent |
| `onn_remote/controller.py` | Registration with BlueZ, connection tracking, key sending |
| `onn_remote/lemode.py` | bluetoothd LE-only switch and identity reset |
| `onn_remote/doctor.py` | `onn-remote doctor` checks |
| `onn_remote/system.py` | rfkill, BlueZ version, sudo/pkexec |
| `onn_remote/state.py` | single-instance lock, remembered boxes |
| `onn_remote/tui.py` | Curses interface |
| `onn_remote/fifo.py` | Named-pipe control |

## Acknowledgments

- [FloMaetschke/onn-remote-linux](https://github.com/FloMaetschke/onn-remote-linux):
  documented the real onn remote's advertised name, HID vendor/product IDs,
  services and key codes from the other side (pairing the physical remote
  with Linux). That made it possible to imitate the remote closely.
- [BlueZ](http://www.bluez.org/): its D-Bus GATT server, advertising and agent
  APIs, plus the `example-gatt-server` and `example-advertisement` scripts
  this project's structure follows. `btmon` made the debugging possible.
- The Bluetooth SIG's *HID over GATT Profile* and the USB-IF *HID Usage Tables*.
- [Claude Code](https://claude.com/claude-code), which co-wrote this from a
  late-night "can my laptop be the remote?" session.

## Disclaimer

This is an independent project. It is not affiliated with, endorsed by, or
sponsored by Walmart (onn.), Google or the Bluetooth SIG. "onn", "Google TV"
and "Android TV" are trademarks of their owners and are used here only to
describe compatibility. The advertised name `Onn-Remote` is only for
interoperability with the box's pairing screen. Change it with `--name`.

## License

[MIT](LICENSE) © 2026 Nicolas Castillo
