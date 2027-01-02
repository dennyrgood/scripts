"""
config.py — Fleet Checker Configuration
All machines, services, ports, check types, and public endpoints defined here.
No code changes needed to add/remove machines or services — edit this file only.
"""
# Last updated: 2026-06-16 19:59 UTC
# Updated: 2026-06-28 UTC — add IMMICH_CONFIG; add WorkBenchUnix and ChatWorkhorseUnix to FLEET
# Updated: 2026-08-11 UTC — add FleetNAS (LAN-only, not Tailscale — see its FLEET entry's comment)
# Updated: 2026-08-13 UTC — Phase 1 (alert-log noise-reduction project): add TIMEOUT_SYNCTHING_MS,
#   FAIL_STREAK_THRESHOLD, PORTABLE_GRACE_SECONDS/PORTABLE_HOSTS, FLAP_* thresholds,
#   SCHEDULED_BLIP_WINDOWS. Consumed by reporters/transitions_reporter.py and engine.py.
# Updated: 2026-11-14 UTC — add pi400 (spuiraspberry) to FLEET + REMOTE_LINK_HOSTS; HOST_TIMEZONES;
#   blip-window local_start/local_end.
# Updated: 2026-11-18 UTC — 9046unix: add Uptime Kuma :3001 service (second off-site Kuma);
#   pi400: add Heartbeat (heartbeat writer + fleet_metrics_server now on it).
# Updated: 2026-11-18 UTC — add MacMiniGC (macminigc), s3g's replacement: FLEET entry (Plex, Syncthing,
#   Heartbeat), PLEX_CONFIG, SYNCTHING_CONFIG (api_key filled in by hand on mgc).
# Updated: 2026-08-13 UTC — moved surface3-gc into REMOTE_LINK_HOSTS (stationary Plex
#   server at a remote site, not a sleeping laptop) and added remotews to the same set
#   for the same reason.
# Updated: 2026-12-29 UTC — FleetDev: add its web apps (5045, 5047, 5048, 5035, 5030).
# Updated: 2027-01-02 UTC — add OFFLINE_DIR (machines marked offline on purpose).

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Output paths / metrics transport
# ---------------------------------------------------------------------------

# Which machine is running this checker instance
CHECKER_HOST = os.environ.get("FLEET_CHECKER_HOST") or os.environ.get("COMPUTERNAME", "unknown").lower()

# Per-machine self-reported metrics (heartbeat / machine_info / history) are written
# locally on each machine and served over Tailscale by fleet_metrics_server.py. The
# checker pulls them via HTTP on this port — no OneDrive, no file sync.
METRICS_PORT = int(os.environ.get("FLEET_METRICS_PORT", "9100"))

STATUS_DIR = Path("c:/fleet_monitor") / CHECKER_HOST
MASTER_STATUS_FILE = STATUS_DIR / "server_status_all.json"

# A file here named after a machine's tailscale_name means "offline on purpose": while that
# machine is down it shows dimmed, is left out of the counts and logs no transitions.
# Read every poll, so no restart is needed. Set on both checkers by scripts/fleet-status.
OFFLINE_DIR = STATUS_DIR / "offline"



# ---------------------------------------------------------------------------
# Polling / timeout settings
# ---------------------------------------------------------------------------

POLL_INTERVAL_SECONDS = 30
TIMEOUT_TCP_MS = 5000         # Layer 1 host reachability
TIMEOUT_HTTP_MS = 7000        # Layer 2 Tailscale service checks (default, all check_types)
TIMEOUT_PUBLIC_MS = 5000      # Layer 3 public endpoint checks

# Per-check_type override of TIMEOUT_HTTP_MS. Syncthing runs 4 sequential HTTP
# calls (ping/version/connections/per-folder db status) and 7s was firing on
# legitimate load (large transfers), not failure — see surface3-gc 2026-08-09,
# 68GB in flight. Split out rather than raising TIMEOUT_HTTP_MS globally, since
# other check_types haven't shown this problem.
TIMEOUT_SYNCTHING_MS = 20000

# ---------------------------------------------------------------------------
# Transitions-log tuning (alert-log noise-reduction project, 2026-08-13)
# ---------------------------------------------------------------------------
FAIL_STREAK_THRESHOLD = 2          # consecutive raw "down" observations required before declaring down; 1 "up" clears immediately (asymmetric)
PORTABLE_GRACE_SECONDS = 30 * 60   # portables (laptops that sleep) don't get a host down/up transition unless the outage outlasts this
REMOTE_LINK_GRACE_SECONDS = 5 * 60 # stationary but remote-sited hosts on a flaky/relayed link — shorter grace than a sleeping laptop
FLAP_THRESHOLD = 6                 # transitions within FLAP_WINDOW_MINUTES that collapse into one "chatter" line
FLAP_WINDOW_MINUTES = 60
FLAP_STABLE_MINUTES = 30           # must hold steady this long before flap suppression lifts

# Portables are expected to sleep/roam — see PORTABLE_GRACE_SECONDS above.
PORTABLE_HOSTS = {
    "denniss-macbook-air", "denniss-2nd-macbook-air", "travelbeast",
}

# Stationary but at a remote site on a Tailscale-relayed link, not a sleeping device —
# both are Plex servers, confirmed 2026-08-13 (surface3-gc was mis-lumped in with the
# portables initially; remotews added same day for the same reason). Gets a shorter
# grace period than PORTABLE_HOSTS, not the sleep rationale. Adjust
# REMOTE_LINK_GRACE_SECONDS above if 5 min proves wrong either way.
REMOTE_LINK_HOSTS = {
    "surface3-gc", "remotews",
    # macminigc (added 2027-01-02): moving from Amsterdam to the Gran Canaria site.
    "macminigc",
    # 9046unix (added 2026-11-08): archive server at a separate site (LAN 192.168.1.x,
    # not the home 192.168.178.x), Wi-Fi only -- same short-grace treatment.
    "9046unix",
    # spuiraspberry / pi400 (added 2026-11-14): Amsterdam satellite site (with mb2,
    # LAN 192.168.0.x), Wi-Fi -- same short-grace treatment.
    "spuiraspberry",
}

# Servers (everything else in FLEET, incl. the two sets above by exception) stay
# strict: any down/up transition emits immediately, no held grace period.

# Local timezone of each host's own clock (crontab / Task Scheduler times are in this).
# Main machines are on Amsterdam time; exceptions listed. Used by kuma_sync.py so a
# SCHEDULED_BLIP_WINDOWS entry with local_start/local_end follows that host's DST.
# (Added 2026-11-14.)
DEFAULT_HOST_TZ = "Europe/Amsterdam"
HOST_TIMEZONES = {
    "surface3-gc": "Europe/London",     # GC site
    "macminigc":   "Europe/London",     # GC site (moved from Amsterdam, January 2027)
    "remotews":    "America/New_York",  # Philly
    "9046unix":    "America/New_York",  # PA archive site
}

# Scheduled, expected blips: the down/up transition inside the window is suppressed,
# but if the expected blip does NOT happen at all that day, that silence is the anomaly
# and gets its own alert line. chatworkhorseunix Immich goes "connection refused" for
# ~2 min around 02:00 UTC nightly (4am CEST warm-sync) — confirmed expected; absent on
# 2026-08-08 and 2026-08-10 with no way to notice under the old logging.
SCHEDULED_BLIP_WINDOWS = [
    {
        "host": "chatworkhorseunix", "service": "Immich",
        "start_utc": "01:55", "end_utc": "02:10",
        "label": "nightly warm-sync (4am CEST)",
        # Same window in the host's local time (cwhu crontab: `0 4 * * *`; tz comes
        # from HOST_TIMEZONES, or add "tz": here to override). Both
        # transitions_reporter.py and kuma_sync.py prefer these, so the window
        # follows DST (in CET the blip lands at ~03:00 UTC, not 02:00 -- fixed
        # 2026-11-14). start_utc/end_utc are now only the fallback, used if the
        # tz can't be loaded (Windows Python without `pip install tzdata`).
        "local_start": "03:55", "local_end": "04:10",
    },
]

# ------ Plex Configuration ------
PLEX_CONFIG = {
    "surface3-gc": {
        "plex_url": "http://surface3-gc:32400",
        "plex_token": "xqetuxscJvEVVUdNE6-v",
    },
    "mathes-mac-mini": {
        "plex_url": "http://mathes-mac-mini:32400",
        "plex_token": "xqetuxscJvEVVUdNE6-v",
    },
        "denniss-2nd-macbook-air": {
        "plex_url": "http://denniss-2nd-macbook-air:32400",
        "plex_token": "xqetuxscJvEVVUdNE6-v",
    },
    "remotews": {
        "plex_url": "http://remotews:32400",
        "plex_token": "xqetuxscJvEVVUdNE6-v",
    },
    "macminigc": {
        "plex_url": "http://macminigc:32400",
        "plex_token": "xqetuxscJvEVVUdNE6-v",
    },
    "chatworkhorse": None,
    "travelbeast": None,
    "amsterdamdesktop": None,
    "denniss-macbook-air": None,
    "imagebeast": None,
}

SYNCTHING_CONFIG = {
    "surface3-gc": {
        "syncthing_url": "http://surface3-gc:8384",
        "api_key": "NXiQUQ2MnrHfZwrALKxECfrHrmwWfLqi",
    },
    "mathes-mac-mini": {
        "syncthing_url": "http://mathes-mac-mini:8384",
        "api_key": "rPDLKezk4ppcf6sYDwdmLwtv3jx3ZUvg",
    },
        "denniss-2nd-macbook-air": {
        "syncthing_url": "http://denniss-2nd-macbook-air:8384",
        "api_key": "YXrcyDGXJe9hhgUacuPZuwcWJUREc49S",
    },
    "remotews": {
        "syncthing_url": "http://remotews:8384",
        "api_key": "HuYQZgkKm6ZtnWaHvfKepncUkNwgogsE"
    },
    "macminigc": {
        "syncthing_url": "http://macminigc:8384",
        "api_key": "WsW5WPZLzbXketiqHuAYqaW4Uf5nV7Ky",
    },
    "workbenchunix": {
        "syncthing_url": "https://workbenchunix:8384",
        "api_key": "7MaKys5nbknG2z2TdZ6wsjnU39ZgLaMy",  # TODO: paste wbu's Syncthing API key here before restarting the checkers; blank shows "down"
    },
}



# ---------------------------------------------------------------------------
# Fleet definition
# ---------------------------------------------------------------------------
# check_types controls which checker modules run for each service:
#   "tcp"       — TCP connect only (no HTTP)
#   "ollama"    — Ollama API (/api/tags + /api/ps)
#   "comfyui"   — ComfyUI API (/system_stats + /queue)
#   "openwebui" — OpenWebUI health (/health)
#   "flask"     — Flask alive (GET /)
#   "http_heartbeat" — writer-liveness check over Tailscale HTTP (requires check_params: {target_host})
#
# priority: service display priority
#   "P"  — primary service for this host; featured on tile with full metrics
#   "S"  — secondary; shown as status dot on tile, full detail in drill-down
#
# probe_port: port used for Layer 1 TCP host reachability check.
#             Pick the most reliably open port on that machine.
#             Port 22 (SSH) is NOT used — most machines are Windows without SSH.
#
# public_url: present = Layer 3 check runs; null = Tailscale only
# check_params: optional dict of extra arguments for checker modules

FLEET = [
    {
        "display_name": "ImageBeast",
        "tailscale_name": "imagebeast",
        "tailscale_ip": "100.107.247.38",
        "primary_role": "ComfyUI Primary",
        "probe_port": 22,
        "services": [
            {
                "name": "ComfyUI",
                "port": 8188,
                "priority": "P",
                "check_type": "comfyui",
                "public_url": "https://image.ldmathes.cc",
            },
            {
                "name": "Ollama",
                "port": 11434,
                "priority": "P",
                "check_type": "ollama",
                "public_url": None,
            },    
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "imagebeast"},
            },
        ],
    },
    {
        "display_name": "ChatWorkhorse",
        "tailscale_name": "chatworkhorse",
        "tailscale_ip": "100.110.253.46",
        "primary_role": "Ollama Primary",
        "probe_port": 22,
        "services": [
            {
                "name": "Ollama",
                "port": 11434,
                "priority": "P",
                "check_type": "ollama",
                "public_url": None,
            },
            {
                "name": "OpenWebUI",
                "port": 8080,
                "priority": "S",
                "check_type": "openwebui",
                "public_url": "https://talk.ldmathes.cc",
            },
            {
                "name": "ComfyUI",
                "port": 8188,
                "priority": "P",
                "check_type": "comfyui",
                "public_url": "https://clips.ldmathes.cc",
            },
            {
                "name": "Fleet API",
                "port": 5010,
                "priority": "S",
                "check_type": "flask",
                "public_url": "https://fleet-bkp.ldmathes.cc",
            },
            {
                "name": "Amsterdam Desktop Heartbeat Check",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "S",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "amsterdamdesktop"}
            },
        ],
    },
    {
        "display_name": "TravelBeast",
        "tailscale_name": "travelbeast",
        "tailscale_ip": "100.73.82.42",
        "primary_role": "Mobile/Travel",
        "probe_port": 22,
        "services": [
            {
                "name": "ComfyUI",
                "port": 8188,
                "priority": "P",
                "check_type": "comfyui",
                "public_url": None,
            },
            {
                "name": "Ollama",
                "port": 11434,
                "priority": "P",
                "check_type": "ollama",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "travelbeast"},
            },
        ],
    },
    {
        "display_name": "Amsterdam",
        "tailscale_name": "amsterdamdesktop",
        "tailscale_ip": "100.125.37.114",
        "primary_role": "Flask / OpenWebUI Primary",
        "probe_port": 22,
        "services": [
            {
                "name": "OpenWebUI",
                "port": 8080,
                "priority": "P",
                "check_type": "openwebui",
                "public_url": "https://chat.ldmathes.cc",
            },
            {
                "name": "Flask/API",
                "port": 5000,
                "priority": "S",
                "check_type": "flask",
                "public_url": "https://api.ldmathes.cc",
            },
            {
                "name": "Flask/API-Edit",
                "port": 5001,
                "priority": "S",
                "check_type": "flask",
                "public_url": "https://api-edit.ldmathes.cc",
            },
            {
                "name": "Flask/Weather",
                "port": 5005,
                "priority": "P",
                "check_type": "flask",
                "public_url": "https://weatherproxy.ldmathes.cc",
            },
            {
                "name": "Fleet API",
                "port": 5010,
                "priority": "P",
                "check_type": "flask",
                "public_url": "https://fleet.ldmathes.cc",
            },
            {
                "name": "ChatWorkhorse Heartbeat Check",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "S",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "chatworkhorse"}
            },
        ],
    },
    {
        "display_name": "MacBook Air Prime",
        "tailscale_name": "denniss-macbook-air",
        "tailscale_ip": "100.72.187.19",
        "primary_role": "LaptopDev",
        "probe_port": 22,
        "services": [
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "denniss-macbook-air"},
            },
        ],
    },
    {
        "display_name": "Plex Server GC",
        "tailscale_name": "surface3-gc",
        "tailscale_ip": "100.72.84.84",
        "primary_role": "Plex Server",
        "probe_port": 22,
        "services": [
            {
                "name": "Plex",
                "port": 32400,
                "priority": "P",
                "check_type": "plex",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "surface3-gc"},
            },
        ],
    },
    {
        # Added 2026-11-18. Mac mini M1, s3g's replacement: Plex GC_Plex_Mini + off-site
        # immich-restic copy on the 24 TB GC_Media. On the Amsterdam home LAN until it's
        # deployed to GC in January 2027 -- then add it to REMOTE_LINK_HOSTS and
        # HOST_TIMEZONES (Europe/London) like surface3-gc. Heartbeat files are written as
        # heartbeat_MacMiniGC.*, but APFS is case-insensitive, so "macminigc" resolves (tested).
        "display_name": "Plex Server GC Mini",
        "tailscale_name": "macminigc",
        "tailscale_ip": "100.81.140.63",
        "primary_role": "Plex Server",
        "probe_port": 22,
        "services": [
            {
                "name": "Plex",
                "port": 32400,
                "priority": "P",
                "check_type": "plex",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "macminigc"},
            },
        ],
    },
    {
        "display_name": "Plex Server AMS",
        "tailscale_name": "mathes-mac-mini",
        "tailscale_ip": "100.99.23.121",  # was 100.108.12.39 (stale; corrected 2026-11-14)
        "primary_role": "Plex Server",
        "probe_port": 22,
        "services": [
            {
                "name": "Plex",
                "port": 32400,
                "priority": "P",
                "check_type": "plex",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "mathes-mac-mini"},
            },
        ],
    },
    {
        "display_name": "MacBook Air 2",
        "tailscale_name": "denniss-2nd-macbook-air",
        "tailscale_ip": "100.92.24.75",
        "primary_role": "Plex / Ollama",
        "probe_port": 22,
        "services": [
            {
                "name": "Ollama",
                "port": 11434,
                "priority": "P",
                "check_type": "ollama",
                "public_url": None,
            },
            {
                "name": "Plex",
                "port": 32400,
                "priority": "P",
                "check_type": "plex",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "denniss-2nd-macbook-air"},
            },
        ],
},
    {
        "display_name": "Plex Server Bekah",
        "tailscale_name": "remotews",
        "tailscale_ip": "100.69.183.71",
        "primary_role": "Plex Server",
        "probe_port": 22,
        "services": [
            {
                "name": "Plex",
                "port": 32400,
                "priority": "P",
                "check_type": "plex",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "remotews"},
            },
        ],
    },
    {
        # New box added 2026-09-18 (per user: same as mb/denniss-macbook-air, except
        # this one does not run Ollama).
        "display_name": "FleetDev",
        "tailscale_name": "fleetdev",
        "tailscale_ip": "100.76.238.48",
        "primary_role": "Dev",
        "probe_port": 22,
        "services": [
            {
                # upsd for UPS #3 (ups3), added 2026-11-30. If it dies, ljm-play and
                # ljm-work silently lose shutdown coverage (see FleetDev/nut/).
                "name": "NUT (ups3)",
                "port": 3493,
                "priority": "S",
                "check_type": "tcp",
                "public_url": None,
            },
            # FleetDev's web apps, added 2026-12-29. "flask" here just means "GET / answers".
            # FleetDev/fleetdev-health-monitor.sh watches them from the inside; these checks
            # come from other machines. Left out on purpose: comfy-fleet-http (5050, known to
            # hang, that script restarts it) and money-web (5040, listens on localhost only).
            {
                "name": "Photo Search",
                "port": 5045,
                "priority": "S",
                "check_type": "flask",
                "public_url": None,
            },
            {
                "name": "Image Maint",
                "port": 5047,
                "priority": "S",
                "check_type": "flask",
                "public_url": None,
            },
            {
                "name": "Session Inventory",
                "port": 5048,
                "priority": "S",
                "check_type": "flask",
                "public_url": None,
            },
            {
                "name": "TMDB Explorer",
                "port": 5035,
                "priority": "S",
                "check_type": "flask",
                "public_url": None,
            },
            {
                "name": "Travel",
                "port": 5030,
                "priority": "S",
                "check_type": "flask",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "fleetdev"},
            },
        ],
    },
    {
        "display_name": "WorkBenchUnix",
        "tailscale_name": "workbenchunix",
        "tailscale_ip": "100.105.10.123",
        "primary_role": "Immich",
        "probe_port": 22,
        "services": [
            {
                "name": "Immich",
                "port": 2283,
                "priority": "P",
                "check_type": "immich",
                "public_url": None,
            },
            {
                "name": "Syncthing",
                "port": 8384,
                "priority": "P",
                "check_type": "syncthing",
                "public_url": None,
            },
            {
                # upsd for UPS #2 (ups2). Closes the monitoring gap noted in "UPS and NUT
                # Setup Guide - Amsterdam v7" Section 8: if upsd dies, ImageBeast/ChatWorkhorse
                # get no signal and just silently lose shutdown coverage. Port-only, not the
                # host ping — WBU itself staying up doesn't mean upsd is still running.
                "name": "NUT (ups2)",
                "port": 3493,
                "priority": "S",
                "check_type": "tcp",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "workbenchunix"},
            },
        ],
    },
    {
        "display_name": "ChatWorkhorseUnix",
        "tailscale_name": "chatworkhorseunix",
        "tailscale_ip": "100.118.51.113",
        "primary_role": "Immich",
        "probe_port": 22,
        "services": [
            {
                "name": "Immich",
                "port": 2283,
                "priority": "P",
                "check_type": "immich",
                "public_url": None,
            },
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "chatworkhorseunix"},
            },
        ],
    },
    {
        # Added 2026-11-08. Old laptop, Ubuntu 24.04, three 5 TB USB archive drives
        # (00p/01p primary; 02s decommissioned 2026-11-12, so two in use). Heartbeat is
        # the writer-liveness check; since 2026-11-18 it also runs Uptime Kuma (:3001); machine_info (with
        # the archive disks) is pulled from :9100 like every other host. Drive-level
        # health is local: scripts/9046Unix/9046unix-health-monitor.sh.
        "display_name": "9046unix",
        "tailscale_name": "9046unix",
        "tailscale_ip": "100.84.102.14",
        "primary_role": "Archive Storage",
        "probe_port": 22,
        "services": [
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "9046unix"},
            },
            {
                # Added 2026-11-18: second off-site Uptime Kuma 2 (Docker), mirror of
                # pi400's. Listed so pi400's Kuma and the Windows checkers watch it.
                "name": "Uptime Kuma",
                "port": 3001,
                "priority": "P",
                "check_type": "tcp",
                "public_url": None,
            },
        ],
    },
    {
        # Added 2026-11-14. Raspberry Pi 400 at the Amsterdam *satellite* site (with mb2,
        # LAN 192.168.0.x), not the home network. Runs Uptime Kuma 2 (Docker, :3001),
        # which monitors this whole FLEET from off-site (built by kuma_sync.py). Listed
        # here so the Windows checkers watch the watcher: the Pi + Kuma being down would
        # otherwise just look like silence. Since 2026-11-18 it runs the heartbeat writer +
        # fleet_metrics_server (:9100) too (Status/linux_metrics_setup.sh spuiraspberry).
        "display_name": "pi400",
        "tailscale_name": "spuiraspberry",
        "tailscale_ip": "100.90.82.78",
        "primary_role": "Uptime Kuma (off-site)",
        "probe_port": 22,
        "services": [
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "spuiraspberry"},
            },
            {
                "name": "Uptime Kuma",
                "port": 3001,
                "priority": "P",
                "check_type": "tcp",
                "public_url": None,
            },
        ],
    },
    {
        # FleetNAS is NOT on Tailscale — it's a UGREEN NAS reachable only on
        # the home LAN. There's no separate "host" field in this schema, so
        # its LAN IP is used directly as tailscale_name (a misnomer here;
        # engine.py just uses this field as the literal string it connects
        # with). This works as long as the checker (AmsterdamDesktop) is on
        # the same LAN/subnet as 192.168.178.123 — true today, revisit if
        # the checker ever moves off that network.
        # The Heartbeat service's target_host below MUST match FleetNAS/
        # run_heartbeat_nas.sh's HOST exactly (both filename and URL host
        # for http_heartbeat_checker) — see that script's header comment.
        "display_name": "FleetNAS",
        "tailscale_name": "192.168.178.123",
        "tailscale_ip": "192.168.178.123",
        "primary_role": "NAS / Storage",
        "probe_port": 22,
        "services": [
            {
                "name": "Heartbeat",
                "port": 0,  # Not applicable for heartbeat check
                "priority": "P",
                "check_type": "http_heartbeat",
                "public_url": None,
                "check_params": {"target_host": "192.168.178.123"},
            },
            {
                # upsd for UPS #1 (ups0). Same rationale as WorkBenchUnix's NUT check —
                # the NAS staying reachable doesn't guarantee upsd on it is still running.
                "name": "NUT (ups0)",
                "port": 3493,
                "priority": "S",
                "check_type": "tcp",
                "public_url": None,
            },
        ],
    },
]
