# NEW PROJECT — 13.3" Spectra 6 color e-ink photo frame

Status: **hardware in hand.** 13.3" Spectra 6 E-Ink panel (SKU
100088646) + XIAO ePaper Display Board EE02 driver (SKU 100067144) as
part of "XIAO ePaper DIY Kit EE02 for 13.3" Spectra 6 E-Ink" (SKU
E26010501, $163.90). Plus **one spare standalone EE02 board** (SKU
100067144, $14.90, bought by accident, kept as a spare — not a second
photo frame, no second panel was bought).

## Bring-up: panel works (2026-12-08)

- Test sketch: `spectra6_test/` (Seeed_GFX, `BOARD_SCREEN_COMBO 510`,
  `USE_XIAO_EPAPER_DISPLAY_BOARD_EE02`, XIAO_ESP32S3_Plus, `PSRAM=opi`).
- Kit board MAC `7c:0c:5f:49:bc:94`. Factory firmware:
  `esp-backups/ee02-7c0c5f49bc94-factory-2026-12-08.bin` (gitignored).
- Ribbon: attach as shown on
  https://wiki.seeedstudio.com/getting_started_with_ee02/ . With it wrong,
  the screen stayed blank or the board did not power up.
- A full refresh took 30 s. About 2.4 s means the panel is not responding:
  the library still reports "done".
- LED blinking = no battery connected (normal on USB).
- The Wi-Fi antenna is not fitted out of the box (without it: -87 dBm and no
  join). Frame firmware first fetched and drew over Wi-Fi 2026-12-08.
- **Extension (joiner + flat cable) works** once seated correctly. Photo of
  a working layout: https://www.cnx-software.com/wp-content/uploads/2026/02/E-Ink-Display-IKEA-Connect-the-60-pin-FFC-cable-frame.webp
  The kit reportedly has two joiners and two cables.
- Photo test: `spectra6_photo/` (`convert.py PHOTO [--rotate 90|270]`, then
  flash the sketch). Ink RGB values are borrowed, not calibrated here.
- Open: USB link to FleetDev dropped in and out on 2026-12-08.
- **Frame software built** (USB powered): `spectra6_frame/` +
  `wall-image/README.md`. This replaces the "reuse photo_producer.py" plan
  below. EE02 pins (schematic): keys GPIO2/3/5, BAT_ADC 1, ADC_EN 6, panel
  power 43.
- Keys since 2026-12-08 (KEY1 tab on the frame broke off): KEY1 hold, KEY2 next,
  KEY3 previous.
- Checked 2026-12-08: hourly changes ran overnight with none missed; all three
  keys reach the server.
- **Outpainting to 4:3** is part of the sync (`wall-image/frame13_outpaint.py`,
  ImageBeast; folders and mail are described in `wall-image/README.md`). First
  run: 17 passed, 1 held in `~/spectra6-frame/review/` (LEGO patisserie). The
  check also passed one flawed picture (boys with chickens: white print border
  in the middle). `~/spectra6-frame/outpainted/` and `trial-klein/` are unused
  test leftovers; ask before deleting.

## Open (2026-12-08)

- **Battery:** deep sleep is in `spectra6_frame/` and flashed 2026-12-08 (pin
  release as in `trmnl_hosts` commit 975762c, plus `TFT_CS1`). Drain on the
  EE02 is **not yet measured**: needs a battery. Method: start on battery
  alone, read `&mv=` in `~/Library/Logs/wall_server.log`, ignore the first
  interval, no RESET during the run, compare mV not percent. Change interval
  (`FRAME13_PERIOD_S`, 1 h) and battery size still to choose.
- **Battery socket:** Seeed's EE02 wiki says "JST 2.0mm 2-pin". The TRMNL
  kit's battery plug is much bigger than this socket (user, 2026-12-08), so
  that battery can't be borrowed. Measure the socket (2.0 mm pin spacing
  expected) and check polarity before ordering. No EE02 battery in hand.
- **Colour:** brightness compared on the panel 2026-12-08 (four versions); the
  existing settings looked richest and are kept. Ink RGB values are still
  borrowed. Test sheets named `_*.bin` in `frames/` survive the sync.
- **Case:** fit of the EE02 board and battery not yet verified.

## Decision history, briefly (don't re-litigate)

Earlier considered a cheaper 7.3" Spectra 6 (B1) + EE04 as the budget DIY
pick, and the assembled reTerminal E1002 as a no-build alternative —
**both were dropped in favor of this 13.3" large-format build.** Also
confirmed: Seeed's own EE04 does **not** drive the 13.3" panel — EE02 is
the dedicated driver for 13.3" specifically (EE04 is for 24-pin/50-pin
general panels including the 7.3"). You have the correct part.

**Own firmware, not Seeed's SenseCraft HMI** (their no-code drag-and-drop
display designer) — already decided this round: SenseCraft is for
people without a rendering pipeline; you already have `photo_producer.py`
doing exactly the shuffle/rotate/letterbox job needed, with prev/
next/freeze control already built in via `inbox/photos/control.json`.
Adopting SenseCraft would be a downgrade in flexibility for no gain.

## Case: using GeorgeZhiXu/eink-photo-frame (found 2026-12-04)

https://github.com/GeorgeZhiXu/eink-photo-frame/tree/main

OpenSCAD source for a 13.3" Spectra 6 frame; local copy in
`~/Downloads/eink-photo-frame`, STLs in its `stl_out/`. Printing on the
Prusa XL. For the base print our local `base_stand_onepiece.scad` (full
width, nothing to glue), not the upstream base parts. Fit to the EE02 board and our battery is not yet
verified.

## Earlier search: no case found (superseded by the above)

Searched Printables, Thingiverse, Makerworld, GitHub, and Seeed's own
wiki/GitHub for an EE02 + 13.3" Spectra 6 specific enclosure. **Nothing
purpose-built was found.** Confirmed panel dimensions (Pakronics spec,
cross-checked across retailers):
- **208.8 x 284.7 x 0.85 mm**

The EE02 driver board's own mounting-hole pattern/dimensions were NOT
found in this search — check `wiki.seeedstudio.com/epaper_ee02/` (or
whatever the EE02-specific wiki page is; only the EE04 one was directly
confirmed as `wiki.seeedstudio.com/epaper_ee04/`) directly for a
dimensioned drawing, KiCad, or Gerber file before modeling a case from
scratch. Generic non-e-paper parametric picture-frame generators exist
on Makerworld (`models/1302211`) and Printables (`model/524813`) that
could be adapted using the dimensions above if nothing better turns up.

## Battery

**Measure the socket before ordering: see "Open" above.**

EE02 has a JST-PH 2.0mm battery connector + charging IC + power switch
(confirmed, same as EE04's spec sheet — both share this connector
standard). Already identified a known-good match: **EEMB 3.7V LiPo,
JST-PH 2.0mm**, either the 1100mAh (603449, ~€9.88, ~4-8 weeks runtime
for infrequent photo refreshes) or 2000mAh (103454, ~€29.99/pack,
~2-3+ months runtime) — pick based on how deep a case you're willing to
print/mount. Confirm polarity (red=+, black=-) against the EE02 board's
silkscreen before first connection, every time you wire a new battery to
a new board — don't assume from memory.

## Architecture: reuse `wall-image/`, don't rewrite

- **Host side**: `photo_producer.py` already does the shuffle/rotate/
  letterbox/control-file logic needed. The only new work is the output
  stage: replace RGB565 packing with a **Spectra 6 six-color palette
  quantization** pass (Pillow's `Image.quantize()` against a custom
  6-entry palette matching Spectra 6's actual colors — need the exact
  RGB values for Spectra 6's palette, not yet looked up this round,
  check E Ink's own Spectra 6 spec or Seeed's SDK/sample code before
  guessing).
- **Update cadence must drop drastically.** E-ink full refresh is slow
  (seconds) and visually flashes — this should be a periodic
  change (minutes to hours), not anything resembling the current
  LCD-tuned auto-advance timer. Adjust `photo_producer.py`'s `--seconds`
  default accordingly, or better, decouple "how often the rotation
  advances" from "how often a frame is re-sent to a battery-powered
  device" (deep-sleep-between-refreshes is likely wanted here given
  there's a battery in play — see below).
- **`wall_server.py`**: new channel, same dispatch pattern as
  `/fleet/*`/`/photos/*` already there.
- **Device firmware is new** — EE02-compatible e-ink driver library
  (GxEPD2-class, or whatever Seeed's own EE02 sample firmware uses —
  check their wiki/GitHub for a reference). Needs:
  - **Deep sleep between polls** if running on battery — the current
    `fleet_wall_image` firmware polls every 15s continuously, fine on
    mains power, but would drain a 1100-2000mAh battery in days. This is
    genuinely new logic, not present anywhere in the existing codebase,
    since no other device here runs on battery.
  - Same CRC32-transfer-check discipline as the other boards (see
    `fleet_wall_image/README.md`'s checksum section).
  - Button handling (EE02 has reset + 3 user buttons) for prev/next/
    freeze, POSTing to a `wall_server.py` endpoint the same way the
    current touch-tap zones dispatch (`/display/tap` equivalent, but
    button-id based instead of x/y coordinate based).

## Context this session already has, don't re-derive

- Don't confuse this with the TRMNL fleet-status project — see
  `TODO_NEW_trmnl_fleet_status.md` — different device, different
  color/panel tech, separate session.
- The spare EE02 board has no assigned purpose yet — it's a spare part,
  not a second project. Don't invent a second photo frame build around
  it unless a second 13.3" panel gets bought later.
