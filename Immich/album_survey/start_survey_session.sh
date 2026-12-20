#!/bin/bash
# Start a Claude session to inventory Immich albums and find candidate new albums.
cd "$(dirname "$0")" || exit 1
exec claude "$(cat survey_prompt.md)"
