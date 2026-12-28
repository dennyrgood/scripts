# esp-functionkeys

Touchscreen macro pad on a Waveshare ESP32-S3-Touch-LCD-7 (800x480).
Tapping a cell sends a real USB HID keystroke to the Mac. It replaces
and augments the user's physical Surface Dial + extended-F-key setup.

## The F-key layout (redone 2026-11-24)
F-keys are split by where they live. Hammerspoon (~/.hammerspoon/init.lua,
`fkeyMap`) and Rectangle Pro do the actions; this firmware only sends keys.
- F1-F7  = THIS PAD, layout 0. FKEY_CODES[0][] is F1..F7.
- F8-F12 = laptop keyboard. F8 Firefox, F12 = pat/ug/live/email. F9/F10/F11
  = left half / maximize / right half (Hammerspoon rectFwd -> ctrl+opt+
  Left/Return/Right); pad layout 1 sends these three too. Jump moved off F10:
  it is Ctrl+F7 (cycle) and Ctrl+Shift+F7 (list).
- F13-F19 = extended keyboard (window management in Rectangle Pro, see
  "Rectangle Pro and F13-F19" below) AND pad layout 1: medium-hold the
  top-left cell to switch the pad to a second layout that sends F13-F19
  (FKEY_CODES[1][]) with its own icons and colors (blue F13-F15, teal
  F16-F19). See "Layouts and hold tiers".

Pad cells (Hammerspoon actions; blank = no label but still sends the key):
| Col | Plain | Shift | Ctrl | Ctrl+Shift |
|---|---|---|---|---|
| F1 | Area | Delay | | |
| F2 | Full | Scroll | | |
| F3 | Term (cyc) | new | | |
| F4 | iTerm (cyc) | new iTerm | | |
| F5 | Finder (cyc) | new | open iTerm @folder | |
| F6 | Max (toggle) | Min | Restore (un-minimize) | |
| F7 | Move | Tear | Jump | Jump (list) |

Pad layout 1 (F13-F19) is drawn as ICONS, not words (2026-12-01). Cells
are arranged by where the window lands, not by F-key order, so each cell
names its own keystroke (ICONS[row][col] in the .ino). Screen positions:
| | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|
| 1 | Snap TL (^Sh F16) | 1/4 TL (F16) | Left half (F9) | Maximize (F10) | Right half (F11) | 1/4 TR (F17) | Snap TR (^Sh F17) |
| 2 | 8th TL (^F16) | 6th TL (^F13) | 8th TCL (^F17) | 6th TC (^F14) | 8th TCR (^F18) | 6th TR (^F15) | 8th TR (^F19) |
| 3 | 8th BL (Sh F16) | 6th BL (Sh F13) | 8th BCL (Sh F17) | 6th BC (Sh F14) | 8th BCR (Sh F18) | 6th BR (Sh F15) | 8th BR (Sh F19) |
| 4 | Snap BL (^Sh F18) | 1/4 BL (F18) | 1/3 (F13) | 2/3 (F14) | 3/3 (F15) | 1/4 BR (F19) | Snap BR (^Sh F19) |
Icons: TILE = grid lines with the target tile filled; SNAP = no grid
lines, a solid block against the edge or corner. Both are drawn as
rectangles by icon_draw_cb() (no images or fonts). Colors follow the
F-key (blue F9-F11 and F13-F15, teal F16-F19), and the corner tag stays.
Move Left/Up/Right (^Sh F13-F15) are no longer on the pad; Rectangle Pro
still has them for the extended keyboard.
(Plain F9-F11 and F13-F19 go through Hammerspoon's rectFwd ->
ctrl+opt+Left/Return/Right, D/F/G, U/I/J/K.)

## Option swap (Hammerspoon, 2026-11-24)
Holding the Mac keyboard's Option key swaps the two ranges for any key
source (the ESP cannot see the Mac's Option state, so this lives in
~/.hammerspoon/init.lua, "OPTION SWAP" block): Opt+F1-F7 acts like
F13-F19, Opt+F13-F19 acts like F1-F7. Not swapped: F8-F12. Opt+F1-F7 plain
runs the ctrl+opt forward; with Shift/Ctrl/Ctrl+Shift it posts a synthetic
F13-F19 with that modifier for Rectangle Pro. Checked no conflict: no
enabled macOS symbolic hotkey and no Rectangle Pro shortcut uses Option on
these keys.

## Layouts and hold tiers (updated 2026-12-03)
Three layouts: 0 = F1-F7 text, 1 = F13-F19 icons, 2 = combined (COMBO_LAYOUT).
Layout 2 shows layout 1's icons and colors with layout 0's label under them
(by screen position), no F-key tags. Short press sends layout 0's keystroke
for that position; press >= LONG_PRESS_MS (500 ms) and release sends layout
1's. So its label and icon in one cell are unrelated actions.
Top-left cell (THEME_TOGGLE_ROW/COL), by hold time, in every layout:
- under LAYOUT_TOGGLE_MS (1500 ms): sends its keystroke (layout 2: short or long).
- 1500 ms up to THEME_TOGGLE_MS (3000 ms): next layout 0 -> 1 -> 2 -> 0.
- 3000 ms or more: next theme + reboot.
Border while held: white = long press, yellow = layout, red = theme. The
layout switch rebuilds the screen via lv_async_call (never from inside the
touch callback, since lv_obj_clean() deletes the cell that is handling the
event). The layout is kept in NVS key "layout" ONLY across the theme-change
reboot; any other boot, including moving the cable, starts in layout 2
(combined, the default).
Key/color tables (FKEYS, FKEY_CODES, COL_FILL_HEX, COL_DARK_TEXT) are indexed
by key set (KEY_SETS = 2), not by layout. GRID is the text, ICONS the icons.

## Ninths and the top-row middle cells (2026-12-11)
- F9/F10/F11 are the ninths in Rectangle Pro: column = F9/F10/F11, row =
  Ctrl (top), Shift (middle), plain (bottom). Hammerspoon must NOT bind them.
- Left half / maximize / right half are sent by the pad directly as
  Ctrl+Option+Left/Return/Right (layout 1 cells, and the combined layout's
  top-row cells 3 and 5). This replaces the F9-F11 mentions above.
- Combined layout, top row: cell 3 = left half, cell 5 = right half (any
  press length), cell 4 = ninths pop-up (3x3 icons; tap sends and closes,
  hold LONG_PRESS_MS or more cancels). No long press on these three. Their
  icons fill the cell to show they act on a plain press.

## What the grid means
- Layout 0: column = F-key (F1..F7); row = modifier layer, top to bottom:
  Ctrl+Shift, Ctrl, Shift, Plain (ROW_CTRL[] / ROW_SHIFT[]).
- Layout 1: position does NOT define the keystroke; each ICONS entry gives
  its modifier row and F-key column (see the layout 1 table above).
- Every cell is exactly one keystroke: the row's modifiers + the
  column's F-key. Blank cells (line_count 0) are unlabeled (same full
  color, not dimmed) but STILL send their keystroke, so bindings can be added in Hammerspoon
  without touching the firmware.
- The grid mirrors the user's Hammerspoon bindings (fkeyMap in
  ~/.hammerspoon/init.lua, built from the posCtrlShift / posCtrl /
  posShift / posPlain action tables).
  The action words are short labels for what Hammerspoon does on that
  key. To know what a label really does, read ~/.hammerspoon/init.lua.
  As of 2026-11-19 it no longer contains secrets: typeSecret() reads
  them from the macOS Keychain at keypress (service "hs-<name>").
  Older init.lua-* / init.lua.bak* backups may still hold real secrets,
  so don't read those.
- Column colors (layout 0, changed 2026-12-01 to match layout 1's family):
  teal F1-F2 (capture), blue F3-F5 (apps), teal F6-F7 (window). They do
  NOT necessarily match the old printed key strip.

## Rectangle Pro and F13-F19 (extended keyboard)
Hammerspoon forwards ONLY plain F13-F19 (the `rectFwd` table):
F13/F14/F15 -> ctrl+opt+D/F/G (thirds), F16-F19 -> ctrl+opt+U/I/J/K
(quarters TL/TR/BL/BR). Shift / Ctrl / Ctrl+Shift F13-F19 are recorded
directly in Rectangle Pro and Hammerspoon must NOT bind them (a Hammerspoon
hotkey swallows the key before Rectangle sees it):
- Shift: bottom sixths (F13-F15), bottom eighths (F16-F19)
- Ctrl: top sixths (F13-F15), top eighths (F16-F19)
- Ctrl+Shift: Snap Left/Up/Right on F13/F14/F15; Snap TL/TR/BL/BR on F16-F19
Backup of the working config: ~/Documents/RectangleProConfigFinal.json
(RectangleProConfigOrig.json = before the hand edit).

### Making Rectangle Pro use Ctrl+F14 / Ctrl+F15 (manual JSON edit)
Rectangle Pro's GUI shortcut recorder refuses F14 and F15 (with some
modifier combos, e.g. plain Ctrl), even though the keys reach apps fine
(verified with an hs.eventtap logger: `f14(107) ctrl+fn`). The macOS
brightness shortcuts (symbolichotkeys ids 53/54 on keycodes 107/113) are
already disabled here, so that is not the cause -- it is the recorder.
Workaround, confirmed working 2026-11-24:
1. In Rectangle Pro, assign any combo it accepts (e.g. Ctrl+Shift+F13) to
   the action, then Settings > General > Export Config.
2. Edit the JSON under "shortcuts": set that action's "keyCode" and
   "modifierFlags". Names seen in the export: topCenterSixth, topRightSixth,
   moveLeft/moveUp/moveRight, snapTopLeft/TopRight/BottomLeft/BottomRight.
3. Import Config. Check for duplicate (keyCode, modifierFlags) pairs after.
keyCodes: F13=105 F14=107 F15=113 F16=106 F17=64 F18=79 F19=80.
modifierFlags: Shift=131072, Ctrl=262144, Ctrl+Shift=393216.
Diff two exports with sorted keys: `diff -u <(python3 -m json.tool
--sort-keys A.json) <(python3 -m json.tool --sort-keys B.json)`.

## Where things live (esp-functionkeys.ino)
- ICONS[row][col]: layout 1, TILE(key_row, key_col, cols, rows, c, r) or
  SNAP(key_row, key_col, h, v). Icon size: ICON_W/ICON_H/SNAP_W/SNAP_H.
- GRID[row][col] (layout 0): CellSpec {lines[2], line_count, cyc}.
  - lines: up to 2 lines of label text.
  - cyc: display-only. Shows a small "(cyc)" tag under the label.
    It does not change the keystroke. Set on Term, Firefox, Jump,
    Finder (and means "cycles" in the user's Hammerspoon setup).
- COL_FILL_HEX[layout][] / COL_DARK_TEXT[layout][]: per-column fill color and whether
  text is black (true) or white (false). Change these to recolor.
- MOD_TAG[]: small modifier text in each cell's corner ("^Sh", "^",
  "Sh"). Text, not symbols: LV_SYMBOL_UP and "^" looked identical.
- Cell layout: label top-left (Montserrat 20), F-key + modifier tag
  bottom-right (Montserrat 14). Empty cells use the same column color
  as labeled ones (no dimming). Pressed state = lighter fill + white border + glow.
- send_keystroke(): the HID call, fires on release only.
- Four themes, cycled in order: THEME_COLOR (default, per-column
  colors) -> THEME_CLASSIC (dark blue, cyan outline) -> THEME_AMBER ->
  THEME_GREEN (1970s/80s monochrome CRT looks) -> back to
  THEME_COLOR. The 3 monochrome themes' colors live in
  MONO_PALETTES[] (indexed by the Theme enum); THEME_COLOR keeps
  using COL_FILL_HEX[]/COL_DARK_TEXT[] instead. The current theme is
  saved in flash (NVS namespace "fkeys", key "theme", a uint8) and
  read in setup(). Hold the top-left cell (Ctrl+Shift F1 / F13,
  THEME_TOGGLE_ROW/COL) for THEME_TOGGLE_MS (3s), then release: it
  advances to the next theme and reboots into it, sending NO
  keystroke. A normal tap on that cell still sends its keystroke.
  Any new per-cell color must be handled for both THEME_COLOR and the
  monochrome branch (build_ui() and cell_event_cb() branch on
  g_theme). To add a 5th theme: add it to the Theme enum before
  THEME_COUNT and add its row to MONO_PALETTES[].

## Common tasks (how requests usually go)
Every change follows: edit .ino -> compile-check -> flash -> user
looks at the panel (often sends a photo) -> adjust -> repeat.
- Recolor a column: edit that column's entry in COL_FILL_HEX[] and
  set COL_DARK_TEXT[] (true = black text, false = white). Hex codes
  from the user are used as given, e.g. "#22c55e" -> 0x22C55E. If a
  color looks off, adjust and reflash rather than debating it.
- Move a layout 1 icon: move its whole TILE/SNAP entry in ICONS; the
  keystroke travels with it.
- Change a label (layout 0): edit the string in GRID[row][col]. Keep it short.
  Use 2 lines only where line_count is 2 (see "open"/"Iterm").
- Add or remove the "(cyc)" tag: flip that cell's cyc flag.
- Move or restyle text (alignment, font, corner tags): the cell is
  built in build_ui(). Label position is lv_obj_align on `content`.
- Change what a key ACTUALLY does: NOT done here. This firmware only
  sends F-key + the row's modifiers. The action happens in the user's
  Hammerspoon config. To change behavior, change the label to match
  the Hammerspoon binding, or tell the user Hammerspoon must change.
- Change which keystroke a cell sends: layout 0, only by moving it to a
  different row/column; layout 1, edit key_row/key_col in its ICONS entry.
- Add rows/columns: change N_ROWS / N_COLS and every per-row/per-col
  array (FKEYS, FKEY_CODES, ROW_CTRL, ROW_SHIFT, MOD_TAG, GRID,
  COL_FILL_HEX, COL_DARK_TEXT). The compiler won't catch a short array.
  The key tables (FKEYS, FKEY_CODES, COL_*) are sized N_KEYS: the column
  keys plus K_F9..K_F11, which only layout 1 icons use.
- Flash: see Flashing below. After flashing the user moves the cable
  to the USB port to test keystrokes; moving it power-cycles the
  board, which is normal.
- Testing HID: the user taps a cell and watches the Mac. Claude
  can't observe keystrokes, so ask what happened if it matters.

## Working style
- Small visual tweaks are the norm: colors, labels, mappings.
- Do not commit or push unless the user says "commit" or "push".
- Never ask the user whether they want to stop. Just do the next thing.
- The user picks colors by eye on the real panel, which renders more
  yellow than a monitor. Expect several rounds; reflash each time.
- Hammerspoon's init.lua no longer holds secrets (they are in the
  Keychain), but older backups might. Never print, quote or copy a
  secret anywhere. Labels stay as the short names already used
  (pat, ug, live, email).
- Keep labels short. Long words like "Terminal" clip the cell border
  (that's why it is "Term").
- Fonts: only Montserrat 14 and 20 are enabled and used. Other sizes
  need lv_conf.h changes in ~/Documents/Arduino/libraries.
- After a change, compile-check before flashing.

## The two USB connectors (flash vs run) -- read this first
The board has two USB-C connectors and they do different jobs:
- UART1 = flashing. A USB-serial chip sits behind it, so uploads and
  auto-reset work. Port: /dev/cu.usbmodem5B5E0664711.
  The screen runs from here, but the Mac does NOT see a keyboard.
- USB = running as a keyboard. This is the ESP32-S3's native USB, the
  only connector where HID works. Port: /dev/cu.usbmodem1CDBD443C58C2.
  Do not try to flash from here; auto-reset is unreliable on it.
Cycle for every change:
  1. Cable in UART1 -> flash.
  2. Move cable to USB -> the board power-cycles (normal) and boots as
     a keyboard. Test taps.
  3. To change anything again, move the cable back to UART1 first.
The keyboard never works from UART1, even though the screen does.
If the screen works but the Mac gets no keystrokes, check the cable
is in USB, not UART1, before suspecting the firmware. (Native USB is
also shared with a CAN interface; the firmware sets EXIO5 low so USB
wins. Never remove that.)
Which port shows up in `ls /dev/cu.usbmodem*` tells you which
connector is currently in use.

## Flashing
- Board is "ESP#2" (UART1 port below). Check ports with: ls /dev/cu.usbmodem*
- Flash with the cable in the UART1 connector.
  Port: /dev/cu.usbmodem5B5E0664711
  Usually no button presses are needed (auto-reset works there). If a
  flash fails to connect, ask the user to hold BOOT, tap RESET.
- Then the user moves the cable to the USB connector to use it as a
  keyboard. Port there: /dev/cu.usbmodem1CDBD443C58C2
- Command (from this directory):
  arduino-cli compile --upload -p /dev/cu.usbmodem5B5E0664711 \
    --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB,USBMode=default,CDCOnBoot=cdc" .
  (./flash-fkeys.sh does the same for either pad: with no argument it
  picks whichever pad's UART1 port is plugged in, has no BOOT/RESET
  prompt, and refuses both boards' native USB ports.)
- ESP#1 (UART1 port /dev/cu.usbmodem5B5E0656511) is the former fleet wall
  board. Since 2026-12-01 it is a second function-key pad running this same
  firmware (wall and photo duties moved to new devices, so it is not expected
  to go back). Flash it with: ./flash-fkeys.sh
  Its native USB (keyboard) port is /dev/cu.usbmodem1CDBD443B9CC2 (confirmed
  2026-12-01 by unplugging it; the script refuses it).
  The old wall source is still in ../fleet_wall_image/ (it uses the default
  Hardware-CDC FQBN, not this one's USBMode=default).
- Do not edit esp_panel_board_custom_conf.h. It drives EXIO5 low to
  enable native USB. Without it the keyboard never enumerates.
- HID has only been tested for a short time. The physical keyboard
  stays the reliable primary; this is a convenience layer.

## ESP#3 (third pad, added 2026-12-28)
A third pad, same firmware and same FQBN as ESP#1/ESP#2. Hardware: Waveshare
"ESP32-S3-Touch-LCD-7-U" (bought on Amazon.nl), the external-antenna variant of
the same 800x480 board. No code changes were needed. The antenna is not used
(the pad runs over USB).
- UART1 port (flash here): /dev/cu.usbmodem5C940062051. It shows up as "USB
  Single Serial" (WCH CH343), the same bridge as the other pads.
- Native USB (keyboard) port: /dev/cu.usbmodem14C19FC79F702, enumerating as
  "ESP32S3_DEV". ./flash-fkeys.sh knows both ports and refuses the native one.
- Flash it with: ./flash-fkeys.sh (or pass the UART1 port above). If more than
  one pad is on UART1 the script asks which.
- UART1/2 toggle: the board has a UART1/2 toggle. With it on 2, the UART1
  connector enumerated fine but the flash failed every time with "Failed to
  connect to ESP32-S3: No serial data received" (and the port gave no output at
  all), even with BOOT+RESET. It flashed once the toggle was on 1. If a flash
  won't connect, check that toggle first (the user reported this; not
  checked against Waveshare's docs). I don't know whether the position matters for
  keyboard mode.
- A loose connector looks the same as a dead board: the first native-USB check
  showed no device at all until the cable was reseated. Reseat before suspecting
  the board.

## Flashing from mb2 (set up 2026-12-03)
fd (FleetDev) is the master copy where the firmware is developed. mb2
(denniss-2nd-macbook-air) can also build and flash the pads: it has
arduino-cli (Homebrew), core esp32:esp32@3.3.11 (same as fd), and a copy of
fd's ~/Documents/Arduino/libraries (same pinned versions plus the custom
lv_conf.h).
Workflow: edit on fd, commit and push; on mb2 run ./flash-fkeys.sh. It does
git pull and ./sync-from-fd.sh itself before flashing.
Git carries only this sketch folder. These do NOT come across with a pull:
- Libraries and lv_conf.h (~/Documents/Arduino/libraries).
- The ESP32 core version.
./sync-from-fd.sh handles both: it mirrors fd's libraries folder (rsync
--delete, so a library only on mb2 is removed) and installs fd's core
version if they differ. --check reports only. Needs ssh to fleetdev.
Not covered by the script:
- Hammerspoon ~/.hammerspoon/init.lua (the key-to-action mapping).
If a change builds on fd but not on mb2, check those first.
To keep both pads the same, run ./flash-fkeys.sh for each one with that
pad's cable in UART1.
