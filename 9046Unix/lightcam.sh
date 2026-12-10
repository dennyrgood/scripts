#!/usr/bin/env bash
# 2026-11-07 18:45 UTC - light-triggered snapshot + clip, alert via ntfy (9046unix)

CAM=/dev/v4l/by-id/usb-Vimicro_corp._Lenovo_EasyCamera-video-index0   # built-in camera
OUT=/mnt/data/cam
ON="${ON:-60}"          # brightness (YAVG) at or above this = light on
OFF="${OFF:-45}"        # below this = dark again, re-arm
BRIGHT="${BRIGHT:-100}" # below this the scene counts as dim -> use enhanced capture
CHECK="${CHECK:-15}"    # seconds between checks
CLIP="${CLIP:-10}"      # clip length in seconds
REPEAT="${REPEAT:-60}"  # while light stays on: save a fresh snapshot this often (seconds)
STEP="${STEP:-5}"       # log a "level" line whenever YAVG moves this much from the last logged value
TO="${TO:-dennyrgood@yahoo.com}"  # the light-period report is mailed here (msmtp; /etc/msmtprc must be readable by dhm)

yavg(){ ffmpeg -nostdin -hide_banner -loglevel error -f v4l2 -i "$CAM" -ss 2 -frames:v 1 \
          -vf "signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-" -f null - 2>/dev/null \
        | grep -o 'YAVG=[0-9.]*' | tail -1 | cut -d= -f2 | cut -d. -f1; }
sense_mode(){ v4l2-ctl -d "$CAM" -c brightness=0 2>/dev/null; }
snap(){ if [ "$1" = dim ]; then
          v4l2-ctl -d "$CAM" -c brightness=10 2>/dev/null
          ffmpeg -nostdin -hide_banner -loglevel error -f v4l2 -i "$CAM" -ss 3 -t 1 \
                 -vf "tmix=frames=20,eq=contrast=1.4:gamma=1.3" -update 1 -y "$2"
        else
          ffmpeg -nostdin -hide_banner -loglevel error -f v4l2 -i "$CAM" -ss 2 -frames:v 1 -y "$2"
        fi; sense_mode; }
clip(){ if [ "$1" = dim ]; then
          v4l2-ctl -d "$CAM" -c brightness=10 2>/dev/null
          ffmpeg -nostdin -hide_banner -loglevel error -f v4l2 -i "$CAM" -ss 2 -t "$CLIP" \
                 -vf "hqdn3d=4:3:6:4,eq=contrast=1.4:gamma=1.3" \
                 -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -y "$2"
        else
          ffmpeg -nostdin -hide_banner -loglevel error -f v4l2 -i "$CAM" -t "$CLIP" \
                 -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -y "$2"
        fi; sense_mode; }
mode_for(){ if [ "$1" -lt "$BRIGHT" ]; then echo dim; else echo bright; fi; }

# --- per-period report: consecutive readings in the same band form one stage ---
# bands (guesses, to be confirmed by the level lines): <OFF dark, <ON low, <BRIGHT one light, else both lights
stage_of(){ if [ "$1" -lt "$OFF" ]; then echo "dark"; elif [ "$1" -lt "$ON" ]; then echo "low"
            elif [ "$1" -lt "$BRIGHT" ]; then echo "one light"; else echo "both lights"; fi; }
dur(){ printf '%dm %02ds' $(($1 / 60)) $(($1 % 60)); }
seg_start(){ seg=$(stage_of "$1"); seg_t=$2; seg_lo=$1; seg_hi=$1; }
seg_add(){ [ "$1" -lt "$seg_lo" ] && seg_lo=$1; [ "$1" -gt "$seg_hi" ] && seg_hi=$1; }
seg_flush(){   # $1 = when the stage ended (epoch)
  lvl=$seg_lo; [ "$seg_lo" != "$seg_hi" ] && lvl="$seg_lo-$seg_hi"
  rep+="$(date -d @"$seg_t" +%T)  $(printf '%-8s %-12s' "$lvl" "$seg") $(dur $(($1 - seg_t)))"$'\n'; }

sense_mode
armed=1; last=0; logged=0
echo "$(date '+%F %T') lightcam started: ON=$ON OFF=$OFF BRIGHT=$BRIGHT CHECK=${CHECK}s CLIP=${CLIP}s REPEAT=${REPEAT}s STEP=$STEP"
while true; do
  y=$(yavg); y=${y:-0}
  now=$(date +%s)
  # A: log every real change in brightness, light on or off
  dy=$((y - logged)); [ "$dy" -lt 0 ] && dy=$((-dy))
  if [ "$dy" -ge "$STEP" ]; then
    echo "$(date '+%F %T') level yavg=$y (was $logged) $(stage_of "$y")"
    logged=$y
  fi
  if [ "$armed" = 1 ] && [ "$y" -ge "$ON" ]; then
    # light just came on: full set (snapshot + clip)
    on_t=$now; rep=""; seg_start "$y" "$now"
    mode=$(mode_for "$y"); ts=$(date +%Y-%m-%d_%H%M%S); d="$OUT/$(date +%F)"; mkdir -p "$d"
    snap "$mode" "$d/$ts.jpg"
    clip "$mode" "$d/$ts.mp4"
    echo "$(date '+%F %T') LIGHT ON yavg=$y mode=$mode -> snap + clip saved $ts"
    armed=0; last=$now
  elif [ "$armed" = 0 ] && [ "$y" -lt "$OFF" ]; then
    echo "$(date '+%F %T') dark again yavg=$y -> re-armed"
    seg_flush "$now"
    head="light $(date -d @"$on_t" +%T) -> $(date -d @"$now" +%T), $(dur $((now - on_t)))"
    echo "$(date '+%F %T') report: $head"
    while IFS= read -r line; do echo "$(date '+%F %T') report:   $line"; done <<< "${rep%$'\n'}"
    # same report by mail, in the background so a slow/failed send never delays the camera
    { printf 'Subject: [9046unix] Room cam: %s %s\n\n%s\n\n%s(9046unix time)\n' \
        "$(date -d @"$on_t" +%F)" "$head" "$head" "$rep"
    } | msmtp "$TO" || echo "$(date '+%F %T') report mail FAILED (see /var/log/msmtp.log)" &
    armed=1
  else
    if [ "$armed" = 0 ]; then
      if [ "$(stage_of "$y")" = "$seg" ]; then seg_add "$y"; else seg_flush "$now"; seg_start "$y" "$now"; fi
    fi
    if [ "$armed" = 0 ] && [ $((now - last)) -ge "$REPEAT" ]; then
      # light still on: one fresh snapshot
      mode=$(mode_for "$y"); ts=$(date +%Y-%m-%d_%H%M%S); d="$OUT/$(date +%F)"; mkdir -p "$d"
      snap "$mode" "$d/$ts.jpg"
      echo "$(date '+%F %T') still on yavg=$y -> snapshot saved $ts"
      last=$now
    fi
  fi
  sleep "$CHECK"
done
# 2026-11-07 19:05 UTC - dim scenes now use enhanced capture (brightness 10 + frame averaging + contrast) and a built-in clip; normal captures when bright; reset sensing brightness afterwards
# 2026-11-07 19:20 UTC - dropped Logitech (built-in only); added a snapshot every REPEAT seconds while the light stays on (low priority); simplified file names
# 2026-11-09 03:02 UTC - removed ntfy (TOPIC/NTFY/send/curl; fd pulls the files and alerts instead); -nostdin on every ffmpeg call for systemd; same capture logic and file names
# 2026-11-09 03:55 UTC - moved into the scripts repo (9046Unix/lightcam.sh); lightcam.service runs it from there
# 2026-12-10 07:23 UTC - CHECK default 60 -> 15; new "level" lines whenever YAVG moves by STEP (5); after each light period a "report:" block in the journal (on/off times, then each stage: start, level, band, duration); capture logic and file names unchanged ; the report is also mailed to TO via msmtp (background)
