# Immich tagger (prototype)

Replacement for the Google Photos tagger (`google-photos/Inject`, frozen). Our own window shows an
Immich photo plus a description box you fill with single keystrokes.

**Read-only by default.** Without `--save` the viewer makes only GET requests; drafts live in memory and the
ones that differ from Immich are printed when you close the window. With `--save` it writes the description
(`PUT /api/assets/{id}`, nothing else) when you leave a photo, only if it changed. Every save is also
logged (old -> new) to `~/.local/share/immich-tagger/save-log.jsonl`, outside the repo, as the only undo trail.
Immich stores the description in `exifInfo.description` (verified on v2.7.5 with a write test).

## Files

| File | What |
|---|---|
| `immich_viewer.py` | The viewer / tagger window. |
| `immich_poc.py` | Earlier read-only proof of concept (connection, recent photos, people, one asset's description). |
| `people.json` | The names: priority order (autocomplete order AND pad cell order), pad labels, and Immich-name -> description-name map. The one file to edit. |
| `immich_undo.py` | Undo saved descriptions from the save log. Dry run by default; `--last N` / `--id ID`, then `--apply`. Skips a photo whose description changed since the save (`--force` overrides). Without arguments it lists what can be undone. |
| `make_pad.py` | Generates `tagger_pad.h` (C table for the function-key pad firmware) and `tagger-pad-mockup.png` from `people.json`. Pad changes = edit `people.json`, run this, hand the header to the firmware, reflash. |

## Set up on a Mac (mb / mb2 still TODO, see below)

Needs a Python with Tk. The Homebrew Pythons have none; `/usr/local/bin/python3.13` (python.org) does.

    cd ~/repos/scripts/Immich
    /usr/local/bin/python3.13 -m venv venv
    venv/bin/pip install requests pillow

Key: put an Immich API key (name `fleet.key`, permission `all`) in `~/.config/immich/tools.key`
with mode 600. Do NOT use `fleet.key` / `frame13/immich.key`: those are the read-only monitoring key.
The server is `http://workbenchunix:2283` (`BASE` in the script; needs Tailscale up).

## Run

    venv/bin/python immich_viewer.py --start 2026-12-07

- `--start DATE` opens the oldest photo on/after that date. The date box in the window jumps elsewhere.
- With no `--start` it **reopens on the last photo it showed**, remembered per machine in
  `~/.local/share/immich-tagger/position.json` (outside the repo). First run, or `--newest`: the newest photo.
- Return = next photo (older by default; `--next-newer` flips it), Shift+Return = previous. The `<` `>` buttons do the same.
- `--save` turns saving on (banner turns green; the status shows how many were saved). Be aware: names
  auto-added on arrival (blue) are saved when you leave the photo, so just pressing Return through photos writes
  the recognised people into their descriptions, as the old Google tagger did. A name you delete on purpose is
  re-added if you revisit the photo (Immich still recognises that person).
- **Undo:** `Esc` in the viewer undoes the last save made this session: it restores that photo's old
  description, goes back to that photo, and turns auto-add off for it (so the names you just undid are not
  re-added). For older saves use `immich_undo.py` (below).
- `--albums` also auto-adds album names (off by default: albums are shown only).
- `--selftest` runs a no-window check of `people.json`, the autocomplete and the timeline.

## Typing and names

Every key types normally, digits and punctuation included; arrow keys move the cursor. To add a name,
type its first letters: the rest of the name appears in grey right after the cursor, with a hint line under
the box (first match in `people.json` order, so `S` = Steph, `Sa` = Sarah). **Tab** accepts it and stays; **Return** accepts it and goes to the next photo (with no
suggestion showing, Return just advances). Names already in the box are not offered again. The name
buttons under the box add a name too. The function-key pad types names as text, so no key map is shared.

## Colours in the box

- grey: already in Immich
- blue: auto-added on arrival from Immich's recognised people (through `special_cases`)
- green: added by you (typed or by name key)

## Not built yet

- The pad firmware side (layout 3 using `tagger_pad.h`) - to be done in the esp-functionkeys session.
- A narrower API key: `tools.key` is permission `all`; the viewer needs only reads plus `asset.update`.
- Prefetching the next photo (each photo costs three GETs on arrival).

## Deploying to another Mac

Deployed to mb and mb2 on 2026-12-18. For any other Mac (needs `/usr/local/bin/python3.13` with Tk,
and `~/repos/scripts`), commit + push from fd, then from fd:

    Immich/deploy.sh <ssh-host> [<ssh-host> ...]

It pulls the repo, copies `~/.config/immich/tools.key` (mode 600, never printed), builds `venv/`
and runs `--selftest`.
