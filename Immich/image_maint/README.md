# Image Maint

Search the Immich library, tick photos on one flat contact sheet, and act on the ticked ones.
http://fd.ldmathes.cc:5047 (FleetDev, LaunchAgent `com.dennis.image-maint`, Tailscale only). Log in with the Immich
account that owns the library; the password is only passed to Immich to check it, never stored. A login lasts 90 days.

Built 2026-12-28. It replaced `album_survey/album_builder.py` (5046), retired the same day with its code kept; `photo_search.py`
(5045) stays long term as the power-user search, for sweeps with many either/or terms.

## What it does

1. **Search**: five boxes, each works alone (type, Enter), together they must all match:
   - **Date**: `4/1/1961`, `10/1970` for the whole month, `1970`, `1960s`, `10/1970 - 2/1971`; ◀ ▶ step. A digit typed
     anywhere on the page goes here.
   - **Person**: Immich's faces and the "People - NAME" albums as one. Checked 2026-12-28: the albums hold all but 4 of the
     recognized faces, plus 3,633 photos face recognition missed; only the four "- hide" people have no album.
   - **Description or file name**, **Text in the picture**, **Looks like**: ` | ` between several means any of them.
     A tick box under Date shows only photos not in an album yet (catch-all albums don't count); a photo leaves that view as
     soon as it is filed. A tick box under Description finds photos with no description at all.

   Under **Advanced**: without a person, in / not in an album, in no album, place, camera, kind, favorites. A line under the
   boxes names every advanced filter that is on. The search is in the address, so it can be bookmarked.
2. **Contact sheet**: click ticks, shift-click a range, double-click opens the photo in Immich, "Set date" on a day's heading, ⤢ large view (arrows, space ticks), + adds one photo to an album.
   Ticks stay across searches; the bar says how many are not on the page.
   "Album panel" keeps the album list open at the side: a click on an album files the ticked photos there.
3. **Changes**: add to or take out of an album, new album, set date (clock time and time zone stay), description, trash.
   To change one description, click it on its card: Enter saves, Escape cancels, Tab takes the suggested name; ticks stay.
   The x on a card hides it from the page and unticks it; the photo is not touched. A list remembers what is hidden (in this browser).
   Each is read back from Immich. "Changes and undo" can put any of them back; photos changed again since are left alone.
   Trash is Immich's own trash (30 days). Nothing here can delete for good.
4. **More like these**: tick up to 25 good examples; the filters in the form still apply.
5. **Lists**: photos picked by Claude, opened with the same buttons. "Save as list" goes the other way.

## Handing over a list (Claude sessions: use this instead of building a new tick page)

    image_maint/maint_list.py list.json        # on FleetDev; prints the link
    ssh dennishmathes@fleetdev repos/scripts/Immich/image_maint/maint_list.py - < list.json

`maint_list.py --help` shows the format: title, note, album to suggest, groups, a note per photo, pre-ticked or not.
A note may have several lines; "Label: text" becomes a labelled row on the card (a label with "faces" in it gets the face colour).
Lists saved from the page are `~/.local/share/immich-maint/lists/<name>.json`.

## Limits

- "Looks like" and "more like these" return at most 1,000 photos, Immich's limit, and always return something: they rank, they
  don't decide. Other searches stop at 20,000.
- Moving many photos to the trash means a large purge 30 days later; see the cleanup acknowledgement for the wbu backups.

## Files

`immich_api.py` every call to Immich (start here after an Immich upgrade) · `maint.py` search, changes, undo, lists ·
`maint_server.py` web server and login · `maint.html` the page · `maint_list.py` hand over a list.
Data on FleetDev in `~/.local/share/immich-maint/`: `changes.jsonl` (the undo log, keep it), `lists/`, `sessions.json`.
After a code change: `git pull` on fd, then `launchctl kickstart -k gui/501/com.dennis.image-maint`. A change to `maint.html`
alone needs no restart.

Tests: `./test_immich.sh` on wbu runs every change and undo against a throwaway, empty Immich (about 30 seconds), never the
real one. Before an Immich upgrade: `VERSION=v4.0.1 ./test_immich.sh`. Only tested on 3.4.3 so far. Similar-picture search
isn't covered there (no machine learning in the throwaway).
