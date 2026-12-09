# How it works

## The short version

A Google TV remote is a **Bluetooth LE HID device**. It advertises the HID
service, the box connects to it as a GATT client, bonds, reads its HID report
map, subscribes to its input reports and turns each report into an Android key
event. This is the *HID over GATT Profile* (HOGP).

`onn-remote` implements the device side of HOGP on top of BlueZ:

```
 ┌───────────────────────── your computer ──────────────────────────┐
 │  onn-remote (Python)                                             │
 │   ├─ GATT application  ──RegisterApplication──┐                  │
 │   ├─ LE advertisement  ──RegisterAdvertisement┤   bluetoothd     │
 │   └─ pairing agent     ──RegisterAgent────────┘   (BlueZ, D-Bus) │
 │                                                        │         │
 │                                              kernel / adapter    │
 └────────────────────────────────────────────────────────┼─────────┘
                                                 BLE      │
                                                          ▼
                                 TV box: Android HOGP host → uhid →
                                 hid-input → KEYCODE_DPAD_UP, HOME, ...
```

## GATT table

| Service | Characteristic | Properties | Value |
|---|---|---|---|
| Device Information `0x180A` | Manufacturer Name `0x2A29` | read | `onn` |
| | PnP ID `0x2A50` | read | SIG source, vendor `0x0957`, product `0x0005`, version `0x0001` |
| Battery `0x180F` | Battery Level `0x2A19` | read, notify | 100 % |
| HID `0x1812` | HID Information `0x2A4A` | read | bcdHID 1.11, country 0, flags `0x02` |
| | Report Map `0x2A4B` | encrypted read | see below |
| | HID Control Point `0x2A4C` | write w/o response | |
| | Protocol Mode `0x2A4E` | read, write w/o response | report protocol |
| | Report `0x2A4D` (ID 1, input) | encrypted read, notify | keyboard, 8 bytes |
| | Report `0x2A4D` (ID 2, input) | encrypted read, notify | consumer control, 2 bytes |

The vendor and product IDs are the ones the real onn remote reports
(`hid-generic 0005:0957:0005` in a Linux kernel log, per
[onn-remote-linux](https://github.com/FloMaetschke/onn-remote-linux)).

The report map and HID reads need encryption, so the box has to bond before it
can use the remote. Android does that on its own.

## Report map

Two top-level collections:

1. **Keyboard** (report ID 1): modifier byte, reserved byte, six key slots.
   Used for the D-pad (arrow keys), OK (Enter) and typing text (US layout).
2. **Consumer control** (report ID 2): one 16-bit usage from the Consumer page.
   Used for Home (`0x0223`), Back (`0x0224`), volume, media keys, etc.

A press sends the report with the usage set, then an all-zero report about
20 ms later. A long press holds the first report for 900 ms.

Android runs incoming HID reports through the Linux `hid-input` driver
(via `uhid`) and maps the resulting evdev codes with `Generic.kl`. For example,
consumer `0x0223` (AC Home) becomes `KEY_HOMEPAGE` and then `KEYCODE_HOME`.
[keymap.md](keymap.md) lists every button.

## Advertising

| Field | Value |
|---|---|
| Flags | LE General Discoverable, **BR/EDR Not Supported** |
| Service UUIDs | HID `0x1812`, Battery `0x180F` |
| Appearance | `0x03C1` (keyboard) |
| Local name (scan response) | `Onn-Remote` |
| Interval | 30–50 ms (fast, so the box finds it quickly) |
| Address | resolvable private address (bluetoothd privacy mode) |

## Pairing

The box starts pairing as soon as it connects. `onn-remote` registers a BlueZ
agent with `NoInputNoOutput` capability by default, so pairing uses *Just
Works*. If a box insists on a passkey, run with `--io-cap KeyboardOnly` and
type the code the TV shows. After bonding, the box is marked *trusted* so it
can reconnect without asking.

## Why LE-only mode with privacy

Finding this took a few failed attempts, all visible in `btmon` captures. It's
written down here so nobody has to repeat them.

1. **Default dual-mode adapter.** The box discovered `Onn-Remote` and then
   connected over **BR/EDR** (`BREDR.Connected: yes` in `bluetoothctl info`).
   The advertisement didn't say "BR/EDR Not Supported", the address was the
   adapter's public address, and the box already knew that address as a
   classic device. So Android picked classic HID, found nothing, and showed
   *"Something went wrong"*.
2. **Disabling BR/EDR at runtime (`btmgmt bredr off`).** The flags were right
   now, but the box had cached the public address as a dual-mode device. It
   kept paging it over classic Bluetooth and never made an LE connection.
3. **Static random address set with `btmgmt static-addr`.** The box finally
   connected over LE and bonded. But bluetoothd had been started with the
   public address and didn't know about the change, so its ATT server never
   answered the box's first GATT request (*Read By Type: Server Supported
   Features*). The kernel dropped the idle link a few seconds later.
4. **`ControllerMode = le` + `Privacy = device` in bluetoothd's config.** BR/EDR
   is off, the advertisement carries "BR/EDR Not Supported", and bluetoothd
   advertises from a resolvable private address it manages itself. The box sees
   a fresh LE-only device, and bluetoothd's ATT server stays bound to the
   identity address the kernel uses for the connection, so GATT works.

5. **bluetoothd crashing on connect.** With LE working, bluetoothd 5.88 died
   with SIGFPE in `read_by_type_cb` as soon as the box connected. bluetoothd
   also acts as a GATT *client* and discovers the box's own services, and a
   reply from the box makes it divide by zero. A remote only needs the GATT
   server, so `[GATT] Client = false` avoids the crash.
6. **Keys "live" but nothing happens.** The box subscribed, and the reports
   went out, but the TV ignored them: the report map is longer than one ATT
   packet, the box reads it with *Read Blob* at increasing offsets, and the
   first version of `onn-remote` ignored BlueZ's `offset` read option. The box
   got the first 22 bytes over and over. Android caches the report map per
   bonded device, so fixing the code wasn't enough. The box had to pair again
   as a new device (see [troubleshooting](troubleshooting.md)).

7. **Re-pairing refused.** Putting an already-paired box in pairing mode makes
   it pair again over LE Secure Connections. BlueZ's default
   `JustWorksRepairing = never` rejects that without asking the agent
   (*Numeric comparison failed*), and the box loops on *"Something went
   wrong"*. LE-only mode sets it to `always`.

`onn-remote le-mode on` applies options 4, 5 and 7. It also clears any static address
left over from a manual attempt like option 3, because that address would
bring back the GATT problem.

## What `le-mode on` changes on your system

- Writes `/etc/bluetooth/main-le.conf`: a copy of `/etc/bluetooth/main.conf`
  with `ControllerMode = le`, `Privacy = device`,
  `JustWorksRepairing = always` and, in `[GATT]`, `Client = false`. The file has to live in
  `/etc/bluetooth`, because SELinux stops bluetoothd from reading a config
  elsewhere.
- Writes the drop-in `/run/systemd/system/bluetooth.service.d/onn-remote-le.conf`
  (or the same path under `/etc` with `--persist`). It points bluetoothd's
  `ExecStart` at that file and powers the adapter off before bluetoothd
  starts (`ExecStartPre=-btmgmt power off`). Privacy can only be enabled while
  the adapter is off, and after a crash it stays powered.
- Runs `systemctl daemon-reload` and restarts `bluetooth.service`.

`le-mode off` removes both files and restarts bluetoothd. Your `main.conf` is
never modified.
