#!/bin/bash
# Move the SMB share "PlexServer" from MacMiniExt4g to Expansion.
set -e
sudo sharing -r "PlexServer"
sudo sharing -r "plexServer-1"
sudo sharing -a /Volumes/Expansion/PlexServer -S PlexServer -s 001 -g 001
sharing -l | grep -B1 -A8 "PlexServer"
