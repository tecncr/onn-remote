# Key map

Every button, its keyboard shortcut in the TUI, its name in
[scripting](scripting.md) commands, the HID usage it sends and the Android key
it normally produces.

| Button | TUI keys | Command | HID usage | Android key |
|---|---|---|---|---|
| Up | ↑ | `up` | Keyboard `0x52` (Up Arrow)¹ | `DPAD_UP` |
| Down | ↓ | `down` | Keyboard `0x51` (Down Arrow)¹ | `DPAD_DOWN` |
| Left | ← | `left` | Keyboard `0x50` (Left Arrow)¹ | `DPAD_LEFT` |
| Right | → | `right` | Keyboard `0x4F` (Right Arrow)¹ | `DPAD_RIGHT` |
| OK | Enter, `o` | `ok` | Keyboard `0x28` (Enter)¹ | `ENTER` (acts as select) |
| Back | Esc, Backspace, `b` | `back` | Consumer `0x0224` (AC Back) | `BACK` |
| Home | Home, `h` | `home` | Consumer `0x0223` (AC Home) | `HOME` |
| Menu | `u` | `menu` | Consumer `0x0040` (Menu) | `MENU` |
| Power | `p` | `power` | Consumer `0x0030` (Power) | `POWER` |
| Assistant | `a` | `assistant` | Consumer `0x0221` (AC Search) | `SEARCH` (Assistant) |
| Volume + | `+`, `=` | `volup` | Consumer `0x00E9` | `VOLUME_UP` |
| Volume − | `-`, `_` | `voldown` | Consumer `0x00EA` | `VOLUME_DOWN` |
| Mute | `m` | `mute` | Consumer `0x00E2` | `VOLUME_MUTE` |
| Channel + | PgUp | `chup` | Consumer `0x009C` | `CHANNEL_UP` |
| Channel − | PgDn | `chdown` | Consumer `0x009D` | `CHANNEL_DOWN` |
| Guide | `g` | `guide` | Consumer `0x008D` (Program Guide) | `GUIDE` |
| Play/Pause | Space | `playpause` | Consumer `0x00CD` | `MEDIA_PLAY_PAUSE` |
| Rewind | `,` | `rewind` | Consumer `0x00B4` | `MEDIA_REWIND` |
| Fast-forward | `.` | `ffwd` | Consumer `0x00B3` | `MEDIA_FAST_FORWARD` |
| Previous | `[` | `prev` | Consumer `0x00B6` | `MEDIA_PREVIOUS` |
| Next | `]` | `next` | Consumer `0x00B5` | `MEDIA_NEXT` |
| Stop | `x` | `stop` | Consumer `0x00B7` | `MEDIA_STOP` |

¹ With `--dpad consumer`, the D-pad and OK use the codes the real onn remote
sends instead: Consumer `0x0042`/`0x0043`/`0x0044`/`0x0045` (Menu
Up/Down/Left/Right) and `0x0041` (Menu Pick).

The volume and power keys may control the TV itself over HDMI-CEC, depending
on the box's settings.

## Long press

Right-click a button in the TUI, or press `L` and then the key. The press is
held for 900 ms. Useful combinations:

- long **Home**: the dashboard / quick settings panel (Google TV)
- long **OK**: context menu on an app or tile
- long **Back** / long **Power**: box-specific

## Typing

`t` opens a one-line prompt. Enter sends the whole string, typed with a US
layout. `i` switches to *live typing*: every key goes to the TV, including
arrows, Enter, Backspace, Tab, Delete and PgUp/PgDn, until you press Esc.
Characters outside printable ASCII are skipped.
