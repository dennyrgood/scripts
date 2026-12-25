#!/bin/bash
# snapshot-fleet.sh
# Created: 2026-12-25 - run every box's fleet-configs snapshot from FleetDev,
# show what changed, and commit/push only after you answer y.
#
# Usage:  ./snapshot-fleet.sh [--no-commit] [alias ...]
#   no aliases = every box.  --no-commit = stop after the review.
#
# Sudo boxes run first, so you can type the passwords and then walk away.
# It does not discover NEW things to capture; that still needs a survey.

set -u

cat <<'NOTE'
************************************************************************
  NOTE: this script only captures what it already knows about.
  New service, new config file or new box? It will NOT find it.
  Run a Claude session to check and modify me.
************************************************************************
NOTE

TODAY=$(date +%F)
LOGS=$(mktemp -d "${TMPDIR:-/tmp}/snapshot-fleet.XXXXXX")

# alias : ssh host : kind (local/sudo/pi/auto/win) : snapshot script
BOXES=(
    "wbu:workbenchunix:sudo:WorkBenchUnix/wbu-snapshot-fleet-configs.sh"
    "cwhu:chatworkhorseunix:sudo:ChatWorkhorseUnix/cwhu-snapshot-fleet-configs.sh"
    "nas:fleetnas:sudo:FleetNAS/fleetnas-snapshot-fleet-configs.sh"
    "mmm:mathes-mac-mini:sudo:MathesMacMini/mathes-mac-mini-snapshot-fleet-configs.sh"
    "fd:fleetdev:local:FleetDev/fleetdev-snapshot-fleet-configs.sh"
    "pi400:spuiraspberry:pi:SpuiRaspberry/pi400-snapshot-fleet-configs.sh"
    "9046unix:9046unix:auto:9046Unix/9046unix-snapshot-fleet-configs.sh"
    "mb:mb:auto:DennissMacBookAir/denniss-macbook-air-snapshot-fleet-configs.sh"
    "mb2:denniss-2nd-macbook-air:auto:Denniss2ndMacBookAir/denniss-2nd-macbook-air-snapshot-fleet-configs.sh"
    "mgc:mgc:auto:MacMiniGC/mgc-snapshot-fleet-configs.sh"
    "amsdt:amsterdamdesktop:win:AmsterdamDesktop/amsterdamdesktop-snapshot-fleet-configs.ps1"
    "cwh:chatworkhorse:win:ChatWorkHorse/chatworkhorse-snapshot-fleet-configs.ps1"
    "ib:imagebeast:win:ImageBeast/imagebeast-snapshot-fleet-configs.ps1"
    "tb:travelbeast:win:TravelBeast/travelbeast-snapshot-fleet-configs.ps1"
    "s3g:surface3-gc:win:Surface3GC/surface3-gc-snapshot-fleet-configs.ps1"
    "rws:remotews:win:RemoteWS/remotews-snapshot-fleet-configs.ps1"
)

COMMIT=1
WANT=""
for a in "$@"; do
    case "$a" in
        --no-commit) COMMIT=0 ;;
        -*) echo "usage: $0 [--no-commit] [alias ...]" >&2; exit 2 ;;
        *)  printf '%s\n' "${BOXES[@]}" | grep -q "^$a:" || { echo "unknown box: $a" >&2; exit 2; }
            WANT="$WANT $a " ;;
    esac
done

fields() { IFS=: read -r NAME HOST KIND SCRIPT <<< "$1"; }

repo_root() {  # where the repos live on the current box
    case "$KIND:$NAME" in
        win:amsdt) echo "D:/repos" ;;
        win:*)     echo "C:/repos" ;;
        *)         echo '~/repos' ;;
    esac
}

on_box() {  # run a command on the current box, not interactive
    if [ "$KIND" = local ]; then
        bash -c "$1" < /dev/null
    else
        ssh -o LogLevel=ERROR -o BatchMode=yes -o ConnectTimeout=10 "$HOST" "$1" < /dev/null
    fi
}

fc_status() {  # uncommitted files in the box's fleet-configs, minus line-ending-only ones
    local repo st raw real line f
    repo="$(repo_root)/fleet-configs"
    st=$(on_box "git -C $repo status --porcelain -uall" 2>/dev/null | tr -d '\r')
    # git lists no diff for a file that differs only in line endings (tb, 2026-12-25).
    # If the diff itself fails, hide nothing.
    if ! raw=$(on_box "git -C $repo -c core.quotepath=off diff --numstat" 2>/dev/null); then
        printf '%s' "$st"
        return
    fi
    real=$(printf '%s\n' "$raw" | tr -d '\r' | cut -f3-)
    printf '%s\n' "$st" | while IFS= read -r line; do
        [ -z "$line" ] && continue
        if [ "${line:0:2}" = " M" ]; then
            f=${line:3}; f=${f#\"}; f=${f%\"}
            printf '%s\n' "$real" | grep -qxF -- "$f" || continue
        fi
        printf '%s\n' "$line"
    done
}

snapshot() {  # pull, run the snapshot; returns 0 only if it reached the end
    local root log="$LOGS/$NAME.log"
    root=$(repo_root)
    echo; echo "=== $NAME ($HOST)"

    if [ "$KIND" = pi ]; then
        # No fleet-configs checkout there: snapshot into ~/snap and copy it back here.
        on_box "git -C ~/repos/scripts pull -q --ff-only" || { echo "  pull failed or unreachable"; return 1; }
        ssh -o LogLevel=ERROR -t "$HOST" "DEST=~/snap bash ~/repos/scripts/$SCRIPT" 2>&1 | tee "$log"
        grep -q "Snapshot complete" "$log" || return 1
        scp -o LogLevel=ERROR -q -r "$HOST:snap/." "$HOME/repos/fleet-configs/SpuiRaspberry/" || return 1
        return 0
    fi

    on_box "git -C $root/scripts pull -q --ff-only" || { echo "  scripts pull failed or unreachable"; return 1; }
    on_box "git -C $root/fleet-configs pull -q --ff-only" || { echo "  fleet-configs pull failed"; return 1; }
    local before
    before=$(fc_status)
    if [ -n "$before" ]; then
        echo "  WARNING: fleet-configs already had uncommitted files before this run:"
        printf '%s\n' "$before" | sed 's/^/    /'
    fi

    case "$KIND" in
        sudo)  ssh -o LogLevel=ERROR -t "$HOST" "bash ~/repos/scripts/$SCRIPT" 2>&1 | tee "$log" ;;
        local) bash "$HOME/repos/scripts/$SCRIPT" 2>&1 | tee "$log" ;;
        auto)  on_box "bash ~/repos/scripts/$SCRIPT" > "$log" 2>&1 ;;
        win)   on_box "powershell -NoProfile -File $root/scripts/$SCRIPT" 2>&1 | tr -d '\r' > "$log" ;;
    esac
    grep -q "Snapshot complete" "$log"
}

problems() {  # warning lines in a box's log, minus ssh's post-quantum banner
    grep -iE 'warning:|note:|not captured|cannot |denied|FullyQualifiedErrorId|fatal:|error' "$LOGS/$1.log" |
        grep -viE 'post-quantum|decrypt later|may need to be upgraded' | cut -c1-200
}

# pi400's files land in this machine's checkout, so it is reviewed and committed as fd.
DONE=()
FAILED=""
for box in "${BOXES[@]}"; do
    fields "$box"
    [ -n "$WANT" ] && [[ "$WANT" != *" $NAME "* ]] && continue
    if snapshot; then
        DONE+=("$box")
        problems "$NAME" | sed 's/^/  ! /'
    else
        echo "  FAILED - nothing from $NAME will be committed. Log: $LOGS/$NAME.log"
        [ -f "$LOGS/$NAME.log" ] && tail -5 "$LOGS/$NAME.log" | sed 's/^/    /'
        FAILED="$FAILED $NAME"
    fi
done

# pi400 alone still needs the local checkout reviewed.
if printf '%s\n' ${DONE[@]+"${DONE[@]}"} | grep -q '^pi400:' &&
   ! printf '%s\n' "${DONE[@]}" | grep -q '^fd:'; then
    DONE+=("fd:fleetdev:local:")
fi

echo; echo "================ REVIEW ================"
CHANGED=()
for box in ${DONE[@]+"${DONE[@]}"}; do
    fields "$box"
    [ "$KIND" = pi ] && continue
    st=$(fc_status)
    if [ -z "$st" ]; then echo "$NAME: no changes"; continue; fi
    CHANGED+=("$box")
    echo "$NAME:"
    printf '%s\n' "$st" | sed 's/^/    /'
    # Guards against a script sweeping up the wrong files (happened 2026-12-25).
    if printf '%s\n' "$st" | grep -qiE '\.key$|\.pem$|\.claude\.json|_history|viminfo|\.exe$|\.zip$' ||
       [ "$(printf '%s\n' "$st" | grep -c '^??')" -gt 25 ]; then
        echo "  !!! SUSPICIOUS FILES ABOVE - look before committing"
    fi
done
[ -n "$FAILED" ] && { echo; echo "FAILED:$FAILED"; }
echo "Logs: $LOGS"

[ ${#CHANGED[@]} -eq 0 ] && exit 0
if [ $COMMIT -eq 0 ]; then echo "--no-commit: left uncommitted."; exit 0; fi

while true; do
    echo
    read -r -p "Commit and push all of the above? [y / N / d = show diffs] " ans || exit 0
    case "$ans" in
        y|Y) break ;;
        d|D) for box in "${CHANGED[@]}"; do
                 fields "$box"
                 echo; echo "=== $NAME (changes to existing files; new files are listed above)"
                 on_box "git -C $(repo_root)/fleet-configs --no-pager diff" 2>/dev/null | tr -d '\r'
             done ;;
        *)   echo "Left uncommitted."; exit 0 ;;
    esac
done

BAD=""
for box in "${CHANGED[@]}"; do
    fields "$box"
    msg="$NAME: fleet snapshot $TODAY"
    root=$(repo_root)
    if [ "$KIND" = win ]; then
        ps="\$ProgressPreference='SilentlyContinue'; Set-Location $root/fleet-configs; & $root/scripts/sync-this.ps1 '$msg'"
        on_box "powershell -NoProfile -EncodedCommand $(printf '%s' "$ps" | iconv -t UTF-16LE | base64 | tr -d '\n')" \
            > "$LOGS/$NAME.commit.log" 2>&1
    else
        on_box "cd $root/fleet-configs && $root/scripts/sync-this '$msg'" > "$LOGS/$NAME.commit.log" 2>&1
    fi
    # Judge by the repo, not the exit code: clean and level with origin.
    state=$(on_box "git -C $root/fleet-configs status -sb" 2>/dev/null | tr -d '\r')
    if [ "$state" = "## main...origin/main" ]; then
        echo "pushed: $NAME"
    else
        echo "FAILED to push: $NAME (see $LOGS/$NAME.commit.log)"
        BAD="$BAD $NAME"
    fi
done

git -C "$HOME/repos/fleet-configs" pull -q --ff-only || echo "local fleet-configs pull failed"
[ -z "$BAD" ] || exit 1
