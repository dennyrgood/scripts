# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A flat grab-bag of standalone shell/PowerShell/Python scripts and a few multi-file tool subdirectories for managing a personal fleet of machines (Mac, Windows, Ubuntu) — fleet status monitoring, ComfyUI model/node management, Ollama helpers, git tooling, backups, and a Flask backend migration. There is no top-level build system, package manager, or test suite (no root `package.json`, `requirements.txt`, `pyproject.toml`, or `Makefile`). Most things are invoked as standalone executables (`./script-name`) or sourced shell functions.

## Fleet machine aliases

The user refers to fleet machines by short alias in conversation — recognize these (fuller table + snapshot scripts in `fleet-configs/README_GET_CONFIG.md`):

| Alias | Host/Tailscale name | DNS name | scripts subdir | OS |
|---|---|---|---|---|
| amsdt | amsterdamdesktop | `amsdt.ldmathes.cc` | `AmsterdamDesktop/` | Windows |
| cwh | chatworkhorse | `cwh.ldmathes.cc` | `ChatWorkHorse/` | Windows |
| cwhu | chatworkhorseunix | `cwhu.ldmathes.cc` | `ChatWorkhorseUnix/` | Ubuntu — VirtualBox VM on the ChatWorkHorse Windows host, not bare metal |
| fd | fleetdev | `fd.ldmathes.cc` | `FleetDev/` | macOS |
| ib | imagebeast | `ib.ldmathes.cc` | `ImageBeast/` | Windows |
| ljm-play | LJM-PLAY | — (no Tailscale; use `ssh ljm-play`) | `LJM/` | Windows — Laura's PC, LAN 192.168.178.121, user `laura`; SSH since 2027-01-02, home network only, PowerShell shell; OneDrive at `D:\OneDrive`; UPS 3 client (`FleetDev/nut/`) |
| ljm-work | LJM-WORK | — (no Tailscale; use `ssh ljm-work`) | `LJM/` | Windows — Laura's PC, LAN 192.168.178.40, user `laura`; SSH as on ljm-play; OneDrive at `C:\Users\laura\OneDrive`; UPS 3 client (`FleetDev/nut/`) |
| mb | denniss-macbook-air | `mb.ldmathes.cc` | `DennissMacBookAir/` | macOS — main workstation |
| mb2 | denniss-2nd-macbook-air | `mb2.ldmathes.cc` | `Denniss2ndMacBookAir/` | macOS |
| mgc | macminigc | `mgc.ldmathes.cc` | `MacMiniGC/` | macOS — Mac mini M1 (2020), s3g's replacement (added 2026-11-18): Plex `GC_Plex_Mini` + off-site immich-restic copy (Receive Only from wbu) on the 24 TB `GC_Media`; in Amsterdam until deployed to Gran Canaria Jan 2027; Tailscale 100.81.140.63, LAN 192.168.178.212 |
| mmm | mathes-mac-mini | `mmm.ldmathes.cc` | `MathesMacMini/` | macOS |
| nas | fleetnas | — (no Tailscale; use `ssh fleetnas`) | `FleetNAS/` | Ubuntu |
| pi400 | spuiraspberry | `pi400.ldmathes.cc` | `SpuiRaspberry/` | Raspberry Pi OS 13 (trixie) 64-bit — Raspberry Pi 400, experimental box; boots from a USB SATA SSD, old buster SD card kept as fallback; located at the Amsterdam *satellite* site with mb2 (LAN 192.168.0.x), NOT the home network (192.168.178.x) — so its Kuma is the off-site observer that still alerts when the home site loses power/internet; LAN 192.168.0.26, Tailscale 100.90.82.78; user `dhm`; runs Uptime Kuma 2 in Docker on :3001 (monitors, alerts, maintenance windows and status pages all generated from `Status/config.py` by `Status/kuma_sync.sh`); Tailscale `--accept-routes` is on so it reaches FleetNAS via the workbenchunix subnet route |
| rws | remotews | `rws.ldmathes.cc` | `RemoteWS/` | Windows |
| s3g | surface3-gc | — (being replaced by mgc) | `Surface3GC/` | Windows |
| tb | travelbeast | `tb.ldmathes.cc` | `TravelBeast/` | Windows |
| wbu | workbenchunix | `wbu.ldmathes.cc` | `WorkBenchUnix/` | Ubuntu |
| 9046unix | 9046unix | `9046unix.ldmathes.cc` | `9046Unix/` | Ubuntu — old laptop, archive server with three 5 TB USB drives (00p/01p primary; 02s decommissioned 2026-11-12: unmounted, fstab line commented out, nothing references it, safe to power off any time; still physically attached until ~2026-12-25, then goes to a Win11 box), separate site, Wi-Fi only; notes in `fleet-configs/9046unix/README.md` |

DNS names are Cloudflare records, DNS only (not proxied), pointing at the Tailscale IPs, so they only connect from the tailnet. They add no HTTPS: type `http://` and the port unless the service has its own certificate. If a machine is removed from Tailscale and re-added, its IP changes and its record must be updated by hand. Other names:
- GL.iNet KVMs (`https://`): `gl-mmm.ldmathes.cc`, `gl-mgc.ldmathes.cc`, `gl-fd.ldmathes.cc`, `gl-4port.ldmathes.cc` (Tailscale names `glkvm-mmm`, `glkvm-mgc`, `glkvm-fd`, `glkvm-4p`).
- Services: `immich.ldmathes.cc` is a CNAME to wbu, `immich-bkp.ldmathes.cc` a CNAME to cwhu (both `http://`, port 2283).

## Flask backend migration (in progress)

`Flask/` is the **canonical** location for backend code consolidated out of several previously-separate app repos. Those repos (`excel-web-interface`, `movies-shows-editor`, `weather-dashboard`) **no longer exist** under `/Users/dennishmathes/repos/` — on 2026-07-06 their frontends were folded into `dennyrgood.github.io` as subdirectories (commit `f3da870` there):

| App | Backend (here) | Frontend (in `../dennyrgood.github.io/`) |
|---|---|---|
| Movies/Shows Excel editor | `Flask/movies_shows/excel-web-interface/excel_backend.py`, `Flask/movies_shows/MoviesShowsFullEdit/excel_backend_full_edit.py` | `excel/` (was `excel-web-interface`) and `excel_edit/` (was `movies-shows-editor`) |
| Weather dashboard | `Flask/weather/weather-dashboard/weather_backend.py` | `weather/` (was `weather-dashboard`) |

History:
- Frontend HTML/JS/CSS for these apps used to live alongside the backend in this repo's `Flask/` dir but was **removed** (commit `f903ec3`, "Remove front-end files from Flask dir; served from GitHub Pages") — frontends are served via GitHub Pages, now from `dennyrgood.github.io` (`ldmathes.cc/weather`, `/excel`, `/excel_edit`).
- The old app repos previously had their own `Scripts/`/`OLD/` backend dirs, since removed ("backends moved to scripts repo") — the backend Python lives only under `Flask/` here.
- So: **`Flask/` = canonical backend**, **`dennyrgood.github.io` subdirs = canonical frontend**. `Flask/movies_shows/` and `Flask/weather/` still contain some static assets (xlsx/csv data files, leftover HTML) left over from when frontend files were copied in before being removed again — treat the HTML under `Flask/weather/weather-dashboard/` as stale relative to `dennyrgood.github.io/weather/`.
- No `requirements.txt`/`pyproject.toml` exists for the Flask apps; dependencies (Flask, flask_cors, openpyxl, requests) must be installed manually. There is no run script committed — the backends are Flask apps meant to be run directly (`python3 weather_backend.py`, `python3 excel_backend.py`) or via whatever process manager is configured on the host (see `Status/` fleet docs, host `amsterdamdesktop` is described as "Flask/API Primary").
- `excel_backend.py` hardcodes a Windows path to the target `.xlsx` (`D:\OneDrive\...\Movies Shows - to add.xlsx`), so it's expected to run on a specific Windows host, not portably.

## Other notable subdirectories

- `Status/` — Fleet Status Checker system: `checker.py` polls remote hosts, `fleet_api.py` (Flask) serves the JSON, static dashboards display it. Runs redundantly on two Windows machines (AmsterdamDesktop, ChatWorkhorse) writing to separate OneDrive-synced status files. See `Status/readme.md` for the full host table and architecture diagram. As of 2026-07-21, the OneDrive-as-transport design was retired in favor of each box running `fleet_metrics_server.py` (stdlib-only Python `http.server`, port 9100) to serve its own local heartbeat/metrics/machine-info files, with the checker pulling them over Tailscale HTTP instead of reading synced files — see `Status/README_MOVE_AWAY_ONEDRIVE.md` for the full before/after architecture and deployment notes (per-OS writer mechanism, gotchas found rolling it out to each box).
- `wall-image/` — host side of the TRMNL 7.5" e-ink host sheet (`esp-firmware/trmnl_hosts/`): FleetDev draws it with Pillow from the fleet spreadsheet in `fleet-configs`, two LaunchAgents (`com.dennis.wall-server`, `-epaper-hosts`). The older ESP32 LCD wall panel was retired 2026-12-02 (`wall-image/archive/`). See `wall-image/README.md` — it also records a macOS Local Network/launchd quirk that silently breaks outbound LAN calls from a `launchd`-spawned Python process, which is why a bash script does the fetching.
- `fleet-configs` (sibling private repo, one level up) — per-machine config snapshots (Task Scheduler XML, crontabs, launchagents, env files, etc.) for every box in the fleet, used to rebuild a machine's scheduled tasks/services from scratch if needed. Each box has a `*-snapshot-fleet-configs.ps1`/`.sh` script (this repo, under `scripts/<Machine>/`) that dumps its current state into that repo. As of 2026-07-27, all fleet boxes including surface3-gc, remotews, and mathes-mac-mini have a local git checkout — the old OneDrive-staging workaround (`OneDrive\ForFleetConfigs\<box>\` + `scripts/collect-fleet-configs-from-onedrive.sh`) is retired. See `HOWTO_TWEAK_FLEET_TASKS.md` (repo root) for the day-to-day workflow after changing a scheduled task, and `fleet-configs/README_GET_CONFIG.md` for the per-machine snapshot/collect table. Never commit/push in `fleet-configs` without asking first — snapshot output should be reviewed (`git status`, delete stale XML from renamed/removed tasks) before committing. Snapshot-script gotchas: they identify the writer/metrics-server Task Scheduler tasks by the **action** they run (`fleet_metrics_server.py` / the writer script), not by task name, so task names have drifted (Matrix/Metrix/Metrics) across boxes with no functional impact; `$ErrorActionPreference = "Stop"` is deliberately **not** set, so one bad or access-denied task export just logs a warning instead of aborting the whole run; and the root crontab on `ChatWorkhorseUnix`/`WorkBenchUnix` needs local `sudo` to refresh — it can't be captured over a non-interactive SSH session (no password prompt reaches you), so run the snapshot locally on the box for a fresh `crontab-l-root.txt`.
- `session_inventory/` — Session Inventory (fd:5048): page to search every past Claude session of the fleet, tick and reopen it. Sits on the root-level session finder (`find-sessions`, `resume-session`, `sessions-*`, `claude_*_index.py`); data in `~/claude-sessions` on FleetDev, never in git. See `session_inventory/README.md`.
- `comfyui/` — Scripts for managing a multi-machine ComfyUI setup (IMAGEBEAST, CHATWORKHORSE, TRAVELBEAST). Workflow per `comfyui/readme.MD`: run `Run-FleetScan-[MACHINE].bat` on each Windows box, then `comfy_fleet.sh` on Mac to produce `fleet-output/fleet_report_*.html`. Uses OneDrive-junctioned `Models_bare` folders to share models between Chat/Travel machines.
- `dms_util/` — Python modules (`dms_*.py`) implementing a personal file-management/dedup tool (scan, categorize, summarize, cleanup, render); has `__init__.py`/`__pycache__` (built with Python 3.13) but no packaging metadata — imported/run in place, invoked via the top-level `dms` script.
- `tasks/` — Google Tasks export scripts (`export_tasks.py`, `gemini-code-export-tasks.py`) with their own `venv/`; run via `run.sh` / `run-g.sh`.
- `ChatWorkhorseUnix/` and `WorkBenchUnix/` — host-specific shell scripts (backup, sync, snapshot, health-monitor) for two specific fleet machines; not portable elsewhere.
- `SRC/` — git helper shell functions (`git_helper_scripts.sh`) with a companion guide (`git_helper_scripts.sh`, `git_helpers_guide.md`); the top-level `git-tools`, `git-undo` scripts are the user-facing entry points.
- `MyEverything/` — has its own `build/`/`dist/` output (via `Setup_py2app.py` at repo root, a py2app packaging script), i.e. a packaged Mac app, not a script.
- `tmdb_explorer/` — a single-file Flask app (`tmdb_explorer.py` + inline-JS SPA `tmdb_explorer.html`) that proxies TMDB; runs under launchd (`com.dennis.tmdb-explorer`, port 5035) independently on `fd` and `mmm`. It was decommissioned on `mb` on 2026-12-25, along with mb's search-*/travel-http/comfy-fleet-http agents; the plists are parked in `~/Library/LaunchAgents-disabled/`. It's covered by the missing/down checks in `fleetdev-health-monitor.sh` and `mathes-mac-mini-health-monitor.sh`. Alongside it, `enrich_xlsx.py` is a standalone CLI (`enrich_xlsx INPUT.xlsx [OUTPUT.xlsx]`) that enriches an .xlsx of movie/TV titles with TMDB columns. It matches each row by the themoviedb.org/imdb.com link already in the sheet (no fuzzy matching), and edits the .xlsx surgically at the XML/zip level — NOT via openpyxl, so external-workbook VLOOKUPs, hyperlinks, and named views survive. The TMDB fields written and the formula columns blanked are the `COLUMNS`/`CLEAR_COLS` constants near the top; reads the key from `~/.config/search_shows/keys.json`, fetches live (no cache).

## Immich library: where the pictures came from

Check which source a photo came from before trusting its date, caption or camera data.

- **Foundation: Google Takeout, imported June 2026.** This was the Google Photos library: earlier iPhone photos, older digital camera photos, and scans of paper prints. The import mixed up some scans with the same filename (`imgNNN.jpg`), giving them another photo's date and caption. Many were repaired in December 2026, but a scan's caption may still not match its picture.
- **Scans of paper prints (inside the Takeout).** The date was set at scan time to approximate when the photo was taken, and some metadata was edited later. Treat scan dates as estimates: often only the year or month is meaningful, and the time of day is not. Judge by the picture, related photos and the album, not by EXIF alone. A date corrected by hand in Immich beats the date in the file.
- **iPhone: most recent photos.** This is the only source that uploads automatically. Dates and GPS are generally reliable.
- **Insta360 X5: some recent photos and videos, 2025 onward.** Exported through Insta360 Studio as 360s or flat pictures, then imported by hand, so a recent trip may be missing its X5 shots. The camera clock was often on the wrong time zone, and flat PNG exports may have a date only in the filename. Compare with iPhone photos of the same event before trusting the time.
- **AI-created or AI-altered pictures.** These are marked by album: `Restored w AI` (a real photo, repaired) and `Created w AI` (drawings and invented scenes). Newer ones also carry that label in the filename and description. Do not use them as evidence of what happened or when, and never treat one as a duplicate of its original: keep both. When adding one, put it in the right album.

## Git sync scripts (`sync-this` / `sync-all`, + PowerShell twins)

Top-level scripts that commit + `pull --rebase` + push, in two parallel sets:

- **Mac/Ubuntu:** `sync-this` (current repo) and `sync-all` (every repo under `$HOME/repos`, `.git` up to 3 levels deep, skipping `.bkup`/`.bak`/`_backup`/`_bak` dirs). `sync-ck` is a read-only status peek.
- **Win11:** `sync-this.ps1` / `sync-all.ps1` — added 2026-07-15 as PowerShell equivalents of the two bash scripts, replacing the deleted `git-sync.bat` (which hardcoded `main`, had no commit message, and had no multi-repo analog).

Behavior shared by all four: they act on the **current branch** (not a hardcoded `main`), take the commit message as the first positional arg and prompt only if it's omitted, push with `-u` so new branches work, and abort the transaction rather than pushing if the commit or pull fails. `sync-all`/`sync-all.ps1` also skip repos that are clean *and* up-to-date unless passed `--all`/`-All`, and support `--dry-run`/`-DryRun`.

Bash-pair mechanics (confirmed by reading `sync-this` 2026-07-23), useful when scripting a commit through it:
- It stages with **`git add -A`**, so *everything* untracked/modified/deleted in the repo is swept into the commit — a stray `.bak`, scratch, or editor temp file gets committed unless it's `.gitignore`d. Check `git status` first if you're not sure what's dirty. (This is why the `WorkBenchUnix/*.bak.YYYY-MM-DD` backups end up tracked.)
- The message arg goes straight to **`git commit -m "$1"`**, so it may be **multi-line**: a subject line, a blank line, then a body and trailers (e.g. `Co-Authored-By:`) all fit inside the single quoted argument.
- After committing it runs **`git pull --rebase`** (not merge) before pushing, then reprints status + the last 5 commits so you can confirm the new commit landed. The pre-sync banner shows ahead/behind counts.
- Commits from `WorkBenchUnix` use git's **auto-detected identity** (`Dennis <dhm@workbenchunix.tailb73767.ts.net>`) unless `user.name`/`user.email` are set globally on that box — harmless, but it's why author identity varies across the fleet.

`sync-this`/`sync-this.ps1` resolve the repo from the **current working directory** — the script itself can live anywhere on PATH; you just have to be `cd`'d inside the target repo. `sync-all*` never uses cwd.

Repo roots differ per platform, which is why `sync-all.ps1` doesn't just reuse `$HOME/repos`: on the Windows fleet repos live at `C:\repos` on every machine **except amsterdamdesktop, which uses `D:\repos`**. Rather than branching on hostname, `sync-all.ps1` probes `C:\repos` → `D:\repos` → `$HOME\repos` and takes the first that exists (override with `-RepoRoot`). If a box ever has both `C:\repos` and `D:\repos`, `C:` wins — revisit if that becomes true on amsdt.

The `.ps1` pair uses plain ASCII status glyphs instead of the bash scripts' `↑ ↓ ✓ 📂`, since the default `powershell.exe` console mangles them. They were written on a Mac with no `pwsh` available, so **they have never been executed or even syntax-checked** — first Windows run should be `.\sync-all.ps1 -DryRun`. Also note `.ps1` files need an execution-policy exception (`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`) and, to run by bare name from any dir, `.PS1` in `$env:PATHEXT` or a profile wrapper function.

## dms_util / `dms` Doc-index tool — only checks one level up for `.git`

`dms` (and the underlying `dms_util/dms_render.py`, `dms_scan.py`, etc.) manages a `Doc/` folder's `index.html` via `.dms_state.json`/`.dms_scan.json`. Its docstring says it "must be run from the ROOT of a repository," and `dms:283` enforces a version of that: `has_git = (cwd / ".git").exists() or (cwd.parent / ".git").exists()` — it accepts being run either at a repo root, or one level down inside `Doc/` itself, but goes no further than that. It does not walk upward to find a repo root the way `git rev-parse --show-toplevel` would.

This matters because three `Doc/` directories that `dms` previously managed as separate repo roots are no longer repo roots — they were folded into `dennyrgood.github.io` as subdirectories during the 2026-07-06 consolidation (see `dennyrgood.github.io`'s own CLAUDE.md):

- `dennyrgood.github.io/weather/Doc` (was `weather-dashboard/Doc`) — still works: `weather/`'s parent is `dennyrgood.github.io`, which has `.git`.
- `dennyrgood.github.io/excel_edit/Doc` (was `movies-shows-editor/Doc`) — still works, same reason.
- `dennyrgood.github.io/avp/gallery/Doc` (was `usdz-avp/Doc`) — **broken**: `avp/gallery`'s parent is `avp/`, which has no `.git` (it's two levels below the repo root). Running `dms` there errors with "DMS must be run from a git repository," even from inside `Doc/` itself.

Practical handling (confirmed 2026-07-06):
- `dennyrgood.github.io/Doc`, `standing-up-llm/Doc`, `google-photos/Doc`, `scripts/Doc` are true repo roots — `dms scan`/`dms auto` works normally there. As of this date each had a handful of new files not yet indexed; run `dms auto` in each when you want them caught up (low urgency, since new docs mostly go to Google Docs now).
- `dennyrgood.github.io/weather/Doc` and `.../excel_edit/Doc` also work fine as-is (one level below a repo root).
- `dennyrgood.github.io/avp/gallery/Doc` cannot be scanned/rendered by `dms` in its current location. It already has a manually-verified-current `index.html` (confirmed 2026-07-06, no new files added since the consolidation), so no action is needed unless new docs are ever dropped in there — if that happens, either run `dms` against a temporary copy one level shallower and copy the regenerated `index.html` back, or fix `dms:283` to walk upward through all ancestors instead of checking only one level.

## Commands

No lint/test/build commands exist anywhere in this repo — there is no test suite. The only "commands" are running the individual scripts/tools directly, e.g.:
- `./dms` — main entry point for the `dms_util` file-management tool.
- `comfyui/comfy_fleet.sh` — run ComfyUI fleet scan/report on Mac (after running the per-machine `.bat` scanners on Windows).
- `python3 Flask/weather/weather-dashboard/weather_backend.py` / `python3 Flask/movies_shows/excel-web-interface/excel_backend.py` — run the Flask backends directly (dependencies must be installed manually; no requirements file).
- `tasks/run.sh` / `tasks/run-g.sh` — run the Google Tasks export scripts (uses `tasks/venv`).
- `./sync-this "msg"` / `./sync-all "msg" [--dry-run|--all]` — git commit/pull/push for the current repo or every repo under `$HOME/repos` (Mac/Ubuntu). Windows equivalents: `.\sync-this.ps1 "msg"` / `.\sync-all.ps1 "msg" [-DryRun|-All|-RepoRoot <path>]`.
