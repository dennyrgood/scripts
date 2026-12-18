# Immich tagger (prototype)

Replacement for the Google Photos tagger (`google-photos/Inject`, frozen). Our own window shows an
Immich photo plus a description box you fill with single keystrokes.

**Status: read-only.** Only GET requests; saving to Immich is OFF. Drafts live in memory, and the
ones that differ from Immich are printed when you close the window.

## Files

| File | What |
|---|---|
| `immich_viewer.py` | The viewer / tagger window. |
| `immich_poc.py` | Earlier read-only proof of concept (connection, recent photos, people, one asset's description). |
| `keystroke_handler.py`, `names.json` | Key map, copied unchanged from the old tagger so the google-photos repo can be deleted. Edit `names.json` here to change keys. |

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

- `--start DATE` opens the oldest photo on/after that date (omit: newest photo). The date box in
  the window jumps elsewhere.
- Left / Right move through the library in date order. Right = older by default; `--right-newer` flips it.
- `--albums` also auto-adds album names (off by default: albums are shown only).
- `--selftest` runs a no-window check of the timeline, key map and name logic.

## Keys

`Ctrl+letter` appends that name, `Ctrl+Shift+letter` appends and goes to the next photo. `1`..`0` append a
group, shifted `1`..`0` append and advance. `Tab` appends "Dennis " and advances. `=` clears the box.
`-` moves the cursor to the end. Everything else (BackSpace, Delete, letters) is normal typing.
The exact mapping is whatever `names.json` says.

## Colours in the box

- grey: already in Immich
- blue: auto-added on arrival from Immich's recognised people (through `special_cases`)
- green: added by you (typed or by name key)

## Not built yet

- Saving (PUT `/api/assets/{id}`). Needs a go-ahead and a one-photo write test first; the key
  needs only `asset.read` + `asset.update`, so a narrower key than `all` should replace `tools.key`.
- Prefetching the next photo (each photo costs three GETs on arrival).

## TODO: deploy to mb and mb2

Checked 2026-12-18: both have `/usr/local/bin/python3.13` with Tk 8.6 and `~/repos/scripts`, but
neither has `~/.config/immich/`, `Immich/venv/`, or (until committed + pulled) this folder.

1. Commit + push from fd, then pull on mb and mb2 (use the fleet git routine).
2. Create `~/.config/immich/` (mode 700) and copy `tools.key` into it (mode 600). Never paste the key into chat or git.
3. Run the three Set up commands above.
4. Confirm `venv/bin/python immich_viewer.py --selftest` prints the timeline lines.
