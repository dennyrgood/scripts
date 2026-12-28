#!/usr/bin/env bash
# flash-fkeys.sh -- compile and upload esp-functionkeys to ESP#1, ESP#2 or ESP#3
# (Waveshare ESP32-S3-Touch-LCD-7).
# Usage: ./flash-fkeys.sh [/dev/cu.usbmodemXXXX]
# With no argument it flashes whichever pad's UART1 port is plugged in.
# On any Mac but fd it first runs git pull and ./sync-from-fd.sh, so this is
# the only command needed there.
#
# Flashes ONLY through the UART1 connector (USB-serial chip, auto-reset
# works, no BOOT/RESET needed). The native USB connector is the keyboard
# port: it disappears/re-enumerates during a reset, so uploads there fail.
# Cycle: cable in UART1 -> flash -> move cable to USB to use it as a keyboard.
#
# FQBN includes USBMode=default (USB-OTG/TinyUSB) -- required for the HID
# keyboard to work at all; the board's other sketches (fleet_wall, esp-test)
# use the default Hardware-CDC-and-JTAG mode instead, so don't reuse this
# FQBN for those. CDCOnBoot=cdc keeps Serial console debugging working
# alongside HID as one composite USB device.
set -euo pipefail
cd "$(dirname "$0")"

if [ "$(hostname -s | tr '[:upper:]' '[:lower:]')" != fleetdev ]; then
  if [ -z "${FKEYS_PULLED:-}" ]; then
    git pull --ff-only || echo "WARNING: git pull failed; flashing the code already here."
    # Restart so a freshly pulled copy of this script is the one that runs.
    FKEYS_PULLED=1 exec bash "./$(basename "$0")" "$@"
  fi
  ./sync-from-fd.sh || echo "WARNING: sync from fd failed; using local libraries and core."
fi

UART1_PORT_ESP1=/dev/cu.usbmodem5B5E0656511  # ESP#1, flash here
UART1_PORT_ESP2=/dev/cu.usbmodem5B5E0664711  # ESP#2, flash here
UART1_PORT_ESP3=/dev/cu.usbmodem5C940062051  # ESP#3, flash here (its UART1/2 toggle must be on 1)
USB_PORT_ESP1=/dev/cu.usbmodem1CDBD443B9CC2  # ESP#1 keyboard mode, never flash here
USB_PORT_ESP2=/dev/cu.usbmodem1CDBD443C58C2  # ESP#2 keyboard mode, never flash here
USB_PORT_ESP3=/dev/cu.usbmodem14C19FC79F702  # ESP#3 keyboard mode, never flash here

PORT="${1:-}"
if [ -z "$PORT" ]; then
  FOUND=""
  N_FOUND=0
  for P in "$UART1_PORT_ESP1" "$UART1_PORT_ESP2" "$UART1_PORT_ESP3"; do
    if [ -e "$P" ]; then FOUND="$FOUND $P"; N_FOUND=$((N_FOUND + 1)); fi
  done
  if [ "$N_FOUND" -gt 1 ]; then
    echo "More than one pad is on UART1. Say which one:"
    [ -e "$UART1_PORT_ESP1" ] && echo "  ESP#1: $0 $UART1_PORT_ESP1"
    [ -e "$UART1_PORT_ESP2" ] && echo "  ESP#2: $0 $UART1_PORT_ESP2"
    [ -e "$UART1_PORT_ESP3" ] && echo "  ESP#3: $0 $UART1_PORT_ESP3"
    exit 1
  elif [ "$N_FOUND" -eq 1 ]; then
    PORT="${FOUND# }"
  else
    echo "No pad found on UART1. Move the cable to the UART1 connector."
    echo "Ports present now:"
    ls /dev/cu.usbmodem* 2>/dev/null || echo "  (none)"
    exit 1
  fi
fi

if [ "$PORT" = "$USB_PORT_ESP1" ] || [ "$PORT" = "$USB_PORT_ESP2" ] || [ "$PORT" = "$USB_PORT_ESP3" ]; then
  echo "Refusing: $PORT is the native USB (keyboard) connector."
  echo "Move the cable to UART1 and run again."
  exit 1
fi
if [ ! -e "$PORT" ]; then
  echo "Port not found: $PORT"
  echo "Cable must be in the UART1 connector. Ports present now:"
  ls /dev/cu.usbmodem* 2>/dev/null || echo "  (none)"
  exit 1
fi

echo "Flashing via UART1: $PORT"

if ! arduino-cli compile --upload -p "$PORT" \
  --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=opi,PartitionScheme=app3M_fat9M_16MB,USBMode=default,CDCOnBoot=cdc" \
  .; then
  echo "Flash failed. If it could not connect: hold BOOT, tap RESET,"
  echo "release BOOT, then run this again."
  exit 1
fi

echo "Done. Move the cable to the USB connector to use it as a keyboard."
