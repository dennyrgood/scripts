#!/bin/bash
# Install the mgc load watchdog. Run on mgc: sudo bash install-load-watchdog.sh
set -e
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
dir=$(cd "$(dirname "$0")" && pwd)
label=com.dennis.mgc-load-watchdog
plist=/Library/LaunchDaemons/$label.plist
bin=/usr/local/sbin/mgc-load-watchdog.sh

mkdir -p /usr/local/sbin
install -o root -g wheel -m 755 "$dir/mgc-load-watchdog.sh" "$bin"

cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$bin</string></array>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
EOF
chown root:wheel "$plist"; chmod 644 "$plist"

launchctl bootout system/$label 2>/dev/null || true
launchctl bootstrap system "$plist"

echo "Installed. Sending a test email..."
"$bin" --test-mail
launchctl print system/$label | grep -E 'state|run interval|last exit'
