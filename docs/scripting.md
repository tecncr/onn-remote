# Scripting and headless use

Run `onn-remote` with a named pipe to drive the box from scripts, other
programs or another machine over SSH:

```sh
onn-remote --headless --fifo /tmp/onn.fifo
```

`--fifo` also works together with the TUI.

Write one command per line to the pipe:

| Command | Effect |
|---|---|
| `home` | press a button (names in [keymap.md](keymap.md)) |
| `down*3` | press it 3 times |
| `long:home` | long-press (900 ms) |
| `down*2 right ok` | several buttons on one line, in order |
| `type:hunter2` | type text into the focused field |

Examples:

```sh
echo home > /tmp/onn.fifo
echo 'down*2 right ok' > /tmp/onn.fifo
echo 'type:My Wi-Fi Password!' > /tmp/onn.fifo
echo ok > /tmp/onn.fifo
```

With `--headless`, the log goes to stdout with timestamps, which makes it
easy to watch from a terminal multiplexer or systemd:

```
17:25:55  Remote registered with BlueZ
17:25:55  Advertising as 'Onn-Remote'
17:31:02  Connected: GoogleTV3841
17:31:02  Accepted pairing request
17:31:03  Paired; marking the box as trusted
17:31:04  Box subscribed to keyboard reports: keys are live
```

## Running it as a user service

The box reconnects when the remote advertises, so you can keep `onn-remote`
running in the background:

```ini
# ~/.config/systemd/user/onn-remote.service
[Unit]
Description=onn-remote Bluetooth LE remote

[Service]
ExecStart=%h/.local/bin/onn-remote --headless --fifo %t/onn-remote.fifo
Restart=on-failure

[Install]
WantedBy=default.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now onn-remote
echo home > "$XDG_RUNTIME_DIR/onn-remote.fifo"
```

LE-only mode still has to be on: `onn-remote le-mode on --persist` keeps it
across reboots.
