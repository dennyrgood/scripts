# wall-image: hostsheet, the TRMNL 7.5" e-ink host sheet

## Using the hostsheet

**Reading it**

- Disk columns are the disk's size and percent **used**.
- White-on-black cell: a disk over 90% used, an IP that disagrees with the
  spreadsheet (the observed one is named at the bottom), or figures more than
  24 hours old (`2d old`).
- `NEW, not in spreadsheet:` at the bottom: a Tailscale machine to add.
- Rows shrink as hosts are added; about 21 fit. Past that, `TABLE TOO LONG`
  says how many spreadsheet rows are missing.
- LAN IPs are only checked for home-network machines.
- `CHARGE BATTERY`: 20% or less. `NO CONTACT`: FleetDev did not answer.
- `as of`: when FleetDev drew the table.

**Updating it**

- It updates itself at 08:00.
- For a fresh one now: run `kick.hostsheet` on FleetDev, then press **RESET**
  on the panel. RESET alone gets a table at most about 15 minutes old.
- With the switch off the picture stays. Switch on to update. Left off for
  over 50 hours, FleetDev's health monitor emails that it has not checked in.

**Changing what it shows**

- Hosts and IPs: edit the fleet spreadsheet (see below).
- Hide a machine, or pick its disks: `HIDE` and `DISKS` in
  `epaper_hosts_render.py`.
- Wake time: `EPAPER_WAKE_HOUR` in `wall_server.py`, then restart
  `com.dennis.wall-server`.
- None of these need the board on USB.

**Battery and code**

- Charge over USB with the switch on.
- Changing the board's code needs USB: press **RESET**, upload within 20
  seconds. Build command and fallback: `README_REBUILD.md`.

## How it works

FleetDev draws the picture; the board (`esp-firmware/trmnl_hosts/`) only
displays it. Rebuild steps: `README_REBUILD.md`.

Two LaunchAgents: `com.dennis.wall-server` (`wall_server.py`, port 8099) and
`com.dennis.wall-epaper-hosts` (`epaper_hosts.sh`).

Firmware: `esp-firmware/trmnl_hosts/`.

- Rows come from `fleet-configs/Fleet/Fleet - SSH Tailscale Fleet Configs Dir
  Naming.xlsx` (first sheet), the only file to maintain. Saving it redraws
  within seconds; an edit made on another box arrives when FleetDev pulls
  `fleet-configs`. Hidden hosts and disk picks are constants in the renderer.
- `epaper_hosts.sh` -- LaunchAgent `com.dennis.wall-epaper-hosts`; every
  15 min fetches `tailscale status` and each box's `:9100` machine_info,
  then runs `epaper_hosts_render.py`. `./epaper_hosts.sh --once` redraws now.
- `wall_server.py` serves `/epaper/frame.hash` (CRC32) and `/epaper/frame.bin`.
- Preview: `inbox/epaper/hosts.png`.
- `kick.hostsheet` (repo root, on FleetDev) redraws now; then press RESET.
- IPs for LAN come from the spreadsheet only; free space is live.

The board runs on its battery: it wakes at 08:00 (`EPAPER_WAKE_HOUR` in
`wall_server.py`, sent as `X-Sleep-Seconds`), draws, and deep sleeps. RESET
fetches at once. If the data loop stops for 45 minutes the server answers 503;
after three hourly retries fail, the board shows a NO CONTACT banner over its
last table.

Each check-in reports the battery to `inbox/epaper/board.json` (history in
`battery.log`). The FleetDev health monitor alerts at 20% or after 50 hours
without a check-in, and the nightly summary lists the level.

## The macOS Local Network / launchd quirk (important — don't "simplify" this)

Confirmed 2026-09-22, cost significant debugging time: a `launchd`-spawned
process's outbound connection to a LAN address (this Mac's own local
network, e.g. `192.168.178.158`) can fail with `EHOSTUNREACH`
("No route to host") **even though the kernel routing table has exactly
one valid route and the identical code works fine run interactively from
Terminal.** Ruled out: routing table (only one default route, via the
correct interface), Tailscale (identical failure with `tailscale down`).

The actual mechanism: macOS's Local Network permission for a `launchd` job
is gated on the **immediate parent** of whatever process actually opens
the socket — not the top-level `launchd`-spawned process, and not the
`ProgramArguments[0]` binary's own trustworthiness in isolation:
- `curl` (Apple-signed) succeeds when its **direct** parent is `bash`
  (also Apple-signed, and the direct `launchd` child).
- `curl` FAILS when its direct parent is an unsigned Homebrew `python3` —
  even when that `python3` was itself spawned by a trusted `bash` further
  up the chain. The trust doesn't inherit past one hop.
- Using `exec` inside the bash wrapper doesn't help — `exec` replaces the
  process image, so the "process" becomes `python3` again and loses
  whatever protection the bash identity provided.

**The fix:** only `epaper_hosts.sh` (a bash script, `curl`'s direct parent)
touches the network; `epaper_hosts_render.py` only reads local files. Do not
"simplify" this into one Python script that fetches directly: it will fail
under `launchd` while working when you run it yourself in Terminal.

## Retired: the ESP32 wall panel

The fleet grid and photo frame for the 7" LCD board were retired 2026-12-02.
Their scripts, plists and README are in `archive/`; the firmware is still in
`esp-firmware/fleet_wall_image/`. `wall_server.py` still has their routes,
which now serve nothing current.

## Git panel (added 2026-12-08)

The second TRMNL 7.5" kit, on a USB charger (no battery), showing
`fleet-git-check` as one row per host and one column per repo. A black cell
needs attention; the number is commits (`PULL`, `PUSH`) or changed items
(`DIRTY`). `+` means there is more than one problem in that cell.

- **KEY1** runs `fleet-git-pull` (fast-forward only, dirty repos skipped).
- **KEY2** checks now. Keys are not read while the screen is flashing.
- Checks every 15 min; redraws on a change, and otherwise about every 50 min to
  move the `checked` time. A `checked` time over an hour old means something is
  wrong. A new repo needs a column in
  `gitpanel_render.py` (`REPOS`); until then it is named at the bottom.
- `gitpanel.sh` (LaunchAgent `com.dennis.gitpanel`) does the work;
  `wall_server.py` serves `/git/frame.*` and turns `POST /git/pull` and
  `/git/check` into request files. No password: anyone on the home network can
  send them.
- Firmware: `esp-firmware/trmnl_gitpanel/` (copy `secrets.h.example` to
  `secrets.h`; build line is in the sketch). Always awake, so it can be
  flashed over USB at any time.

## 13.3" colour photo frame (added 2026-12-08)

Firmware: `esp-firmware/spectra6_frame/` (deep sleeps between
changes; keys wake it).

- `frame13_sync.py` -- LaunchAgent `com.dennis.wall-frame13-sync`, every
  15 min: mirrors OneDrive `.../0ComfyUI/SkyFolio/Generated` into
  `~/spectra6-frame/originals` (source is only read; photos removed there are
  removed locally too), converts to `~/spectra6-frame/frames/`. Rotation
  and saturation are `SETTINGS` in the script. Photos within 3% of 4:3 are
  cropped to fill the panel.
  Log: `~/Library/Logs/wall_frame13_sync.log`.
- `frame13_battery.py` -- LaunchAgent `com.dennis.wall-frame13-battery`, daily
  08:00: mails the battery level estimated from `~/spectra6-frame/battery.log`
  (written by `wall_server.py` at each board check-in). `--print` shows it
  without sending. Set `WARN_ONLY = True` to mail only at 15% or lower.
  `--status` feeds the FleetDev health monitor (alerts at 15% or lower, or no
  check-in for 13 h) and nightly summary. The daily mail is temporary: unload it
  once the battery has been watched for a few days.
- `frame13_outpaint.py` (called by the sync) -- other photos are outpainted
  to 4:3 on ImageBeast with the Flux 2 Klein flow from
  `01 Laura - Outpaint.json`, then checked by `gemma4:31b-it-qat` in
  ImageBeast's Ollama. Runs only if ImageBeast answers and ComfyUI's queue is
  empty; otherwise the photo shows with bars until a later run. A failed check
  gets one more attempt. In `~/spectra6-frame/`:
  - `ready/` -- accepted versions, shown instead of the original. Delete one
    to have it redone, or replace it with your own fix.
  - `review/` -- failed twice. Move to `ready/` to use it anyway, or delete it
    to try again.
  - A before/after mail goes out through `msmtp` (iCloud, copied to Yahoo)
    after any run that processed, added or removed photos; unsent mail waits in `outbox/`.
  - The check is only a filter: it has passed flawed pictures and rejected a
    good one.
- `wall_server.py` serves `/frame13/frame.hash?go=auto|next|prev|hold` and
  `/frame13/frame.bin`; order and hold are in `~/spectra6-frame/state.json`.
  How often the picture changes is `FRAME13_PERIOD_S` there (1 hour).
- A newly added photo is shown next (KEY2, or the next hourly change). A
  replacement under the same name keeps its place in the rotation.
- Redraw now: press RESET on the board.
- From FleetDev: `kick.frame` collects new photos; `-1` hold/resume, `-2`
  previous, `-3` next (shown after RESET or at the next hourly change).
  Also `-hold`, `-resume`, `-next`, `-prev`, and `-list` to see the queue.

The frame does not change between midnight and 08:00 (`FRAME13_QUIET_HOURS` in
`wall_server.py`): the last check-in before midnight puts the next one off until
08:00. Keys and RESET still work.

### Libraries

`kick.frame -lib 0` shows the OneDrive folder (above), `-lib 1` the Immich
favorites; `-lib` alone says which. Each keeps its own queue and position, and
`-next`, `-prev`, `-hold`, `-list` act on the one showing. A switch appears at
the board's next check-in or after RESET.

Library1 is filled hourly by `frame13_immich.py` (LaunchAgent
`com.dennis.wall-frame13-immich`) into `~/spectra6-frame/lib1/`: portraits
paired side by side, landscapes cropped around faces, no outpainting. It needs
an Immich API key (`asset.read`, `asset.view`) in
`~/.config/frame13/immich.key`. Log: `~/Library/Logs/wall_frame13_immich.log`.

### Restoring old photos (added 2026-12-14)

`frame13_restore.py` (LaunchAgent `com.dennis.wall-frame13-restore`, 02:30, or
`kick.restore`) restores Library1 favorites dated before 2005 on ImageBeast
(Ideogram 4.6 image edit, prompt "restore image"), has Ollama mark suspect ones
and mails before and after. Nothing is used until you say so:

1. In `~/spectra6-frame/lib1/restore-review/` delete the ones you don't want.
2. `kick.restore apply` says what would change; `kick.restore apply --go` does it.

A file still there replaces the original (the unrestored one is kept in
`originals-unrestored/`); a deleted one stays, or goes back to, unrestored.
`lib1/restore.json` records what was done; delete a photo's entry under
`photos` to redo it. Log: `~/Library/Logs/wall_frame13_restore.log`.
A longer prompt ("..., keep facial features the same") invented a person and
added colour, so don't add to it. Blurry faces still get redrawn.

A fix made by hand in ComfyUI: drop the PNG as saved (or any image with the
photo's id in its name) into `~/spectra6-frame/lib1/my-fixes/`. The hourly sync
reads which photo it came from, backs that up, uses yours and moves the file to
`my-fixes/done/`. A file it can't use stays put and is mailed about once. Works for any photo in the library; waits while a restore runs.
