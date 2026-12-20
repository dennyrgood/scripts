#!/bin/bash
# Start a Claude session for the next trip maps, with the starter prompt loaded.
cd "$(dirname "$0")" || exit 1
exec claude "$(cat next_trips_prompt.md)"
