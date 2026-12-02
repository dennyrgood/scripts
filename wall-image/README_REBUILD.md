# Rebuilding the wall displays on FleetDev

Written 2026-12-02. These steps have not been run on a freshly built Mac.
How the pipeline works: `README.md` in this folder.

## Host side (FleetDev)

Before running `install.sh`:

1. Check out `scripts` and `fleet-configs` under `~/repos/`. The e-ink table
   is drawn from `fleet-configs/Fleet - SSH Tailscale Fleet Configs Dir
   Naming.xlsx`.
2. Create the Python environment (it is not in git):

       cd ~/repos/scripts/wall-image
       python3 -m venv venv
       ./venv/bin/pip install pillow

3. Let OneDrive sync the photo folder. Its path is an argument in
   `launchagents/com.dennis.wall-photo-producer.plist`.
4. Install and sign in to Tailscale (the e-ink loop runs `tailscale status`).
5. Give FleetDev the address `192.168.178.229`, or change `IMAGE_API_HOST`
   on the boards and reflash them.

Then:

    cd ~/repos/scripts/launchagents
    ./install.sh

This installs all of FleetDev's agents, not only the `wall-*` ones.

Check:

    launchctl list | grep wall
    curl -s http://192.168.178.229:8099/epaper/frame.hash

The hash can take a minute to appear. Log:
`~/Library/Logs/wall_epaper_hosts.log`. Preview of the e-ink screen:
`wall-image/inbox/epaper/hosts.png`.

## TRMNL 7.5" board (only if reflashing)

A board that is already flashed needs only power and Wi-Fi.

1. Install `arduino-cli` and the `esp32:esp32` core (3.3.11 was used).
2. Install the display library (commit `0dfdd71` was used):

       git clone https://github.com/Seeed-Studio/Seeed_GFX \
         ~/Documents/Arduino/libraries/Seeed_GFX

3. In `esp-firmware/trmnl_hosts/`, copy `secrets.h.example` to `secrets.h`
   and fill in the Wi-Fi name and password. `secrets.h` is not in git.
4. From that folder, with the board on USB and switched on:

       arduino-cli board list
       arduino-cli compile -u -p <port> \
         -b esp32:esp32:XIAO_ESP32S3_Plus:PSRAM=opi .

   `PSRAM=opi` is required. Without it the board reboots in a loop.

If upload says `No serial data received`: hold the tiny **B** button on the
XIAO module, press **RESET**, release **B**, and upload again. If the screen
does not change afterwards, press **RESET** once.

## Not in git

- The factory firmware backup of the flashed TRMNL board,
  `esp-firmware/esp-backups/trmnl75-*.bin`, exists only on FleetDev. Copy it
  somewhere else if you want to be able to restore it after losing the Mac.
