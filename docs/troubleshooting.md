# Troubleshooting

Start with:

```sh
onn-remote doctor
```

It checks Python modules, BlueZ, the adapter, rfkill blocks, LE-only mode and
whether another copy is running, and prints a fix for each problem.
`onn-remote status` shows the adapter and paired devices.

Many problems sort themselves out: `onn-remote` turns the adapter back on,
lifts rfkill soft blocks, waits for an unplugged adapter to come back,
survives bluetoothd restarts and starts advertising again after the box
disconnects.

## The box never finds "Onn-Remote"

- Check that the TUI says **Advertise ● as 'Onn-Remote'**. If it says
  *not advertising*, look at the log panel for the reason.
- Put the box in search mode: on the setup screen it searches on its own,
  and otherwise you can hold its pairing button for 5–10 seconds (onn 4K: a
  small button near the status light). In settings, use *Remotes &
  Accessories → Pair accessory*.
- Move the computer within a couple of metres of the box.
- Make sure nothing else is using the adapter for advertising (another
  instance of `onn-remote`, for example).

## "Something went wrong" right after selecting it

Almost always one of these:

1. **LE-only mode is off.** Run `onn-remote le-mode on` and try again. With
   classic Bluetooth enabled, the box tries a BR/EDR connection that can't work.
2. **The box remembers a failed attempt.** In LE-only mode the computer uses a
   new private address, so the box should list it as a new device. If you have
   a way to navigate the box (a USB keyboard, HDMI-CEC through the TV remote,
   or a phone app after setup), remove old *Onn-Remote* entries under *Remotes
   & Accessories*.
3. **Old pairing data on the computer.** Remove the box with
   `bluetoothctl remove <address>` (`onn-remote status` lists it), then pair
   again.

## It pairs, but keys don't do anything

- Wait for **keys live** in the status panel. That means the box has subscribed
  to the input reports. It usually takes a second or two after pairing.
- If the status stays at *waiting for box*, capture what happens (see below).
  The most likely cause is bluetoothd not answering GATT requests, which
  happens when the adapter address was changed by hand (`btmgmt static-addr`)
  while bluetoothd was running. Run `onn-remote le-mode off` and then
  `onn-remote le-mode on` to reset it.
- Some apps ignore keyboard arrows. Try `--dpad consumer`, which sends the
  D-pad as the same consumer-page codes the real remote uses.

## Keys don't work, or stopped working after an upgrade

The box caches what it learned about the remote (such as its HID report map)
when it pairs. To start over:

```sh
onn-remote reset
```

It forgets the boxes this computer paired with (and any other paired devices
you pick), then gives the computer a new Bluetooth identity, so the box treats
it as a brand-new remote. Then run `onn-remote`, put the box in pairing mode
(hold its pairing button) and select the newest *Onn-Remote*.

## The box loops on "Something went wrong" when pairing again

When a box that's already paired is put in pairing mode, it pairs again. BlueZ
refuses that by default (`JustWorksRepairing = never`) and the box keeps
retrying. LE-only mode sets `JustWorksRepairing = always`. If you set it up
with an older version, `onn-remote` offers to refresh it at startup, or run
`onn-remote le-mode on`.

## bluetoothd crashes when the box connects

`journalctl -u bluetooth` shows `code=dumped, status=8/FPE` and
`coredumpctl info` points at `read_by_type_cb`. This is a BlueZ bug triggered
while bluetoothd reads the box's own GATT services. `onn-remote le-mode on`
disables bluetoothd's GATT client (`[GATT] Client = false`), which avoids it.
If you set up LE mode with an older version, run `onn-remote le-mode on`
again to refresh the config.

## A box asks for a PIN / passkey

Start with `--io-cap KeyboardOnly`. When the TV shows a 6-digit code, the TUI
asks for it on the bottom line.

## My headphones stopped working

That's LE-only mode. Run:

```sh
onn-remote le-mode off
```

A reboot also restores normal mode, unless you used `--persist`.

## Capturing Bluetooth traffic

`btmon` records everything bluetoothd and the adapter do. It's the quickest way
to see where pairing fails:

```sh
sudo btmon -w ~/onn-remote.btsnoop     # Ctrl-C to stop
btmon -r ~/onn-remote.btsnoop | less   # read it back (no sudo needed)
```

Things to look for:

| You see | Meaning |
|---|---|
| no `LE Enhanced Connection Complete` | the box never connected over LE (LE-only off, or it's paging over BR/EDR) |
| `SMP: Pairing Request` and key distribution | pairing works |
| an `ATT: ... Request` from the box with no response | bluetoothd isn't serving GATT on that address (see above) |
| `ATT: Write Request` to a CCC descriptor (`0x0001`) | the box subscribed: keys should work |
| `Disconnect ... Remote User Terminated` right after pairing | the box gave up; the request just before it is the clue |

Include a capture when you open an issue. It contains pairing keys for that
one box, so remove the box afterwards if you're worried about that.
