# Session Inventory

Find any past Claude session of the fleet by what it did, tick it, and reopen it.
http://fd.ldmathes.cc:5048 (FleetDev, LaunchAgent `com.dennis.session-inventory`, Tailscale only, no login).

Built 2026-12-29 on top of the September session finder (`find-sessions`, `sessions-search`, `resume-session`), which still works from the
command line.

## What it does

- **Search** covers titles, activities, summaries, keywords, folders, machine names and everything that was said. All words must match; `"exact words"`
  in quotes; machine aliases work (`favicon fd`). The search is in the address, so it can be bookmarked.
- **Type** (can reopen, history only, web chats) and **machine** are tick rows. The coloured numbers on a machine count its sessions of each ticked type, and the type
  counts follow the ticked machines. The machine buttons show what ran on a machine *or is about it*
  (named in the title, summary, keywords or activities, or in at least three prompts); the menu at the end of the row switches to "ran on it" only.
- **From / to** take a year, a month or a day: `2016`, `4/2015`, `4/21/2015` (month first), `2015-04-21`, `April 2015`.
- The top stays in view while the list scrolls; in a small window only the button row does. Reopening more than 5 at once asks first.
- Cards say on how many days a session was used: a resumed session stays one session, however often it is picked up again.
- **Two views**: sessions as cards, or one dated list of every activity.
- **Reopen**: in a browser on FleetDev, "Reopen in Terminal" opens a window per ticked session. Anywhere else, "Copy cmd" gives
  `ssh -t fleetdev repos/scripts/resume-session <id>`, which goes on to the machine the session belongs to.
- **Copy for Claude** copies a line naming each session (id, title, machine, date) and the full ssh command to look inside, to paste into a Claude session on
  any machine that can log in to FleetDev.
- **Ask Claude about these** starts a new Claude session that can look inside the ticked ones (uses quota).
- **Add web export**: pick the zip files from claude.ai (Settings, Privacy, Export data). `conversations-000.zip` is the one that matters.
  Only new and changed chats are read. Nothing is taken from Downloads by itself.
- Refreshes itself every night at 04:20, or with "Refresh now".

## Three kinds of entries

| | |
|---|---|
| Can reopen | the transcript exists; if Claude Code deleted it on its own machine, `resume-session` puts the copy back first |
| History only | the transcript is gone. Rebuilt from the typed prompts (`~/.claude/history.jsonl`, back to April 2026) and the change audits in `fleet-configs`. Claude's replies are lost, so "done" there is less certain |
| Web chats | from the claude.ai export; open in the browser |

## Why sessions used to disappear

Claude Code deletes transcripts after `cleanupPeriodDays` (default 30). On 2026-12-29 it was set to 3650 in `~/.claude/settings.json` on every
machine with Claude Code. **A new machine needs the same line.** `find-sessions` also keeps its own copy of every transcript and never deletes one.
Auto-compaction is not a problem: the earlier messages stay in the transcript.

## Backup

Every night at 05:45 `FleetDev/claude-sessions-copy-to-nas.sh` copies `~/claude-sessions` to FleetNAS `misc/claude-sessions` and
checks it; the 07:00 FleetDev mail reports the copy and the 04:20 refresh. Nothing is ever deleted there. To restore, copy the folder back and
run `find-sessions --no-launch`.

## How it is filled

`find-sessions` copies transcripts and prompt histories from every machine in the ssh aliases (`shell/zshrc.common`) to `~/claude-sessions` on
FleetDev; `claude_sessions_index.py`, `claude_web_index.py` and `claude_history_index.py` summarize what is new or changed with gemma4 on ImageBeast (no
Claude quota). If ImageBeast is off, new sessions are listed without a summary and done on the next run.
`~/claude-sessions` holds whole conversations: keep it out of git.

FleetDev's health monitor watches the page. After a code change: `launchctl kickstart -k gui/501/com.dennis.session-inventory`. A change to `inventory.html` alone needs no restart.
Logs: `~/Library/Logs/session_inventory.log`, `~/claude-sessions/refresh.log`.
