# Immich tagger (prototype)

Replacement for the Google Photos tagger (`google-photos/Inject`, frozen). Our own window shows an
Immich photo plus a description box you fill with single keystrokes.

**Saves by default.** The viewer writes the description (`PUT /api/assets/{id}`, nothing else) when you leave a
photo, only if it changed. With `--no-save` it makes only GET requests; drafts live in memory and the
ones that differ from Immich are printed when you close the window. Every save is also
logged (old -> new) to `~/.local/share/immich-tagger/save-log.jsonl`, outside the repo, as the only undo trail.
Immich stores the description in `exifInfo.description` (verified on v2.7.5 with a write test).

## Files

| File | What |
|---|---|
| `immich_viewer.py` | The viewer / tagger window. |
| `immich_poc.py` | Earlier read-only proof of concept (connection, recent photos, people, one asset's description). |
| `people.json` | The names: priority order (the autocomplete order) and the Immich-name -> description-name map. The one file to edit. (Its `labels` block only served the abandoned pad, see "Path not taken".) |
| `immich_undo.py` | Undo saved descriptions from the save log. Dry run by default; `--last N` / `--id ID`, then `--apply`. Skips a photo whose description changed since the save (`--force` overrides). Without arguments it lists what can be undone. |
| `immich_fix_names.py` | Rewrites old name spellings in existing descriptions to match Immich's person names (see "Name cleanup"). Dry run by default. |
| `make_pad.py`, `tagger_pad.h`, `tagger-pad-mockup.png` | Path not taken: a function-key pad layout (see below). Unused; kept for reference. |

## Set up on a Mac (already done on fd, mb and mb2; see "Deploying to another Mac")

Needs a Python with Tk. The Homebrew Pythons have none; `/usr/local/bin/python3.13` (python.org) does.

    cd ~/repos/scripts/Immich
    /usr/local/bin/python3.13 -m venv venv
    venv/bin/pip install requests pillow

Key: put an Immich API key (name `fleet.key`, permission `all`) in `~/.config/immich/tools.key`
with mode 600. Do NOT use `fleet.key` / `frame13/immich.key`: those are the read-only monitoring key.
The server is `http://workbenchunix:2283` (`BASE` in the script; needs Tailscale up).

## Run

    venv/bin/python immich_viewer.py --start 2026-12-07

Options (`venv/bin/python immich_viewer.py -h` prints the same):

| Option | Effect |
|---|---|
| `-h` | Show the help and exit. |
| `--start DATE` | Open on the **newest** photo ON that date (`YYYY-MM-DD`), so Return (older) walks the whole day. If nothing was taken that day: the oldest photo after it. Ignores the saved position. The date box in the window jumps elsewhere. |
| `--newest` | Ignore the saved position and start on the newest photo in the library. |
| `--no-save` | Read-only: write nothing to Immich. Default is to save the description when you leave a photo, only if the text changed. (`--save` is still accepted and does nothing.) |
| `--albums` | Also auto-add album names into the description. Off by default: albums are only displayed. |
| `--next-newer` | Return goes to the newer photo. Default is older. |
| `--selftest` | No-window check of `people.json`, the autocomplete, the timeline and the resume logic. Writes nothing. |
| `--autoquit N` | Close the window after N seconds (for testing). |

With none of them it reopens on the last photo shown. The usual tagging command is
`tag.immich` (a launcher in the repo root, so it runs from any directory); add `--start DATE` only to jump to a date.

- With no `--start` it **reopens on the last photo it showed**, remembered in
  `~/.local/share/immich-tagger/position.json` (outside the repo). Every move is also pushed in the background to the same file
  on wbu, and a launch reads wbu's copy first, so all machines resume in the same place (wbu unreachable: the local file is used).
  First run, or `--newest`: the newest photo.
- Return = next photo (older by default; `--next-newer` flips it), Shift+Return = previous. The `<` `>` buttons do the same.
- Saving is on unless you pass `--no-save` (banner turns green; the status shows how many were saved). Be aware: names
  auto-added on arrival (blue) are saved when you leave the photo, so just pressing Return through photos writes
  the recognised people into their descriptions, as the old Google tagger did. A name you delete on purpose is
  re-added if you revisit the photo (Immich still recognises that person).
- **Undo:** `Esc` in the viewer undoes the last save made this session: it restores that photo's old
  description, goes back to that photo, and turns auto-add off for it (so the names you just undid are not
  re-added). For older saves use `immich_undo.py` (below).
- **Same position on every machine:** the position is a photo id and date, so it is portable. Each move is
  pushed to wbu (`workbenchunix`, over ssh) and each launch reads it from there, so fd / mb / mb2 stay in step
  with nothing to run. Needs passwordless ssh to wbu from each machine; without it the local file is used.

## Typing and names

Every key types normally, digits and punctuation included; arrow keys move the cursor. To add a name,
type its first letters: the rest of the name appears in grey right after the cursor, with a hint line under
the box (first match in `people.json` order, so `S` = Steph, `Sa` = Sarah). **Tab** accepts it and stays; **Return** accepts it and goes to the next photo (with no
suggestion showing, Return just advances). Names already in the box are not offered again. The name
buttons under the box add a name too.

## Colours in the box

- grey: already in Immich
- blue: auto-added on arrival from Immich's recognised people (through `special_cases`)
- green: added by you (typed or by name key)

## Name cleanup (`immich_fix_names.py`)

Policy: **Immich's person name is the name written in the description** (no aliases; the only special cases are
`Dennis/Dad/Pappy` -> Dennis and `Stephanie` -> Steph in `people.json`). The descriptions are the source of truth.
This tool brings old descriptions in line after a person is renamed in Immich.

    venv/bin/python immich_fix_names.py              # dry run: counts + before/after samples, writes nothing
    venv/bin/python immich_fix_names.py --apply      # write

- The rules are the `RULES` and `SHORT_RULES` lists in the file, plus a few date-dependent ones in `rewrite()`
  (e.g. bare `Tim` is "Tim R" before 2010 and "Tim McCausland" after; `Ben`, `Amy`, `Michael` and `Robbie` also
  depend on the date). Most rules are whole-word and case-sensitive; a few are case-insensitive.
- Order of work: rename the person in Immich, add or adjust a rule, **dry run and read the samples**, then `--apply`,
  then a second dry run, which should say "0 would change".
- `--apply` re-checks each photo's live description first and skips it if it changed since the scan. Every write goes
  to the same save log as the viewer, so `immich_undo.py` can undo it. `--samples N` sets how many samples print.
- Names that Immich lacks are not touched, and neither are names you chose to leave alone (e.g. `Billy Keefer`).
- The monthly export (`WorkBenchUnix/export_archive.py`) also reads names from descriptions: it makes
  `People/<name>/` folders from the named Immich people plus `people.json`, so keep those two lists current.

## Person albums (`WorkBenchUnix/person_albums.py`, nightly on wbu)

One Immich album per person, named **`People - <name>`** (Immich's name, so Steph's photos go in
`People - Stephanie`). A photo belongs if Immich recognised the person **or** the description names them.
The person list and that rule are imported from `export_archive.py`, so the albums match the export's
`People/` folders. `people.json` is read at run time.

- **Kept in sync.** It creates a missing album, adds photos that belong and removes photos that no longer belong
  (untagged, name taken out of the description, archived, or added by hand). Removing a photo from an album never
  deletes the photo. It never deletes, renames or edits an album, and never touches an album that doesn't start with
  `People - `. If a person is renamed in Immich, a new album appears and the old one is left as it was and reported as
  `orphan`: delete it by hand.
- **Prune guard:** if one night would remove more than 20% of an album (and over 25 photos), that album's removals
  are skipped and reported as an error. If they're real, run it once by hand with `--force-prune`. `--no-prune`
  adds only.
- Timeline photos only, so archiving a photo takes it out of its person albums (the export does include archived ones).
- `./person_albums.py --dry-run [--only-person NAME]` prints per-person counts and writes nothing.
- **Email** (msmtp, same as `rebuild_exports.sh`) after a nightly run that created, added or removed anything, or
  failed (crash included). A night with nothing to do sends no mail. Dry runs never mail; `--no-mail` turns it off.
- Log: `~/.cache/immich-person-albums/person_albums.log` (cron 23:30). New albums are shared with family by
  `Immich/share_albums.py` at 03:30.

## Not built yet

- A narrower API key: `tools.key` is permission `all`; the viewer needs only reads plus `asset.update`.
- Prefetching the next photo (each photo costs three GETs on arrival).

## Deploying to another Mac

Deployed to mb and mb2 on 2026-12-18. Two cases:

- **Code-only update** (new `people.json`, viewer, scripts) on a Mac that is already set up: commit + push from fd,
  then run `fleet-git-pull`, or `ssh <host> 'cd ~/repos/scripts && git pull --ff-only'`. Nothing else is needed.
- **New Mac, rotated key, or Python change:** the Mac needs `/usr/local/bin/python3.13` with Tk and
  `~/repos/scripts`. From fd, after committing + pushing:

      Immich/deploy.sh <ssh-host> [<ssh-host> ...]

  It pulls the repo, copies `~/.config/immich/tools.key` (mode 600, never printed), builds `venv/`
  and runs `--selftest`. It runs every step each time, so do not use it for a plain code update.

## Path not taken: the ESP32 function-key pad

The idea was a new "tagger" layout (layout 3) on the esp-functionkeys touchscreen pad: one cell per name that
types the name as text (hold = type it and press Return), plus prev / next / Undo (Esc) / Clear cells.
`make_pad.py` generated a C table (`tagger_pad.h`) and a mock-up (`tagger-pad-mockup.png`) from `people.json`;
nothing under `esp-firmware/` was ever changed and the firmware was never flashed. Dropped 2026-12-18: with
prefix autocomplete and Return-to-advance, keyboard-only is fast enough, and a static pad would need a
reflash for every names change. If it is ever revived: `venv/bin/python make_pad.py`, then hand
`tagger_pad.h` to the esp-functionkeys sketch (its CLAUDE.md describes the layouts and flashing).
