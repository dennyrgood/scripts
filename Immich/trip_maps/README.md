# Trip maps from Immich

Scripts used (Dec 2026) to build an illustrated map and a clickable photo page for the Japan trips
(album "2018 01 Japan Trip", album "2019 02 Trip to Japan"). Copied as they ran, so they are
quick, one-off and hard-coded (trip dates, year, file names); see Cautions. Nothing here writes to Immich.

Needs: Tailscale on, API key in ~/.config/immich/tools.key (never printed), the Immich venv (Pillow, requests).
Outputs go to ~/Downloads. Run from this folder.

## Pipeline
1. Map PNG + data_YEAR.json: japan_map4.py (2018 map v4) / japan_map6.py YEAR START END
   (2019: JP_W=2400 JP_FS=1.3 JP_MINLAB=1 japan_map6.py 2019 2019-02-15 2019-04-15).
   Needs geo/japan.geojson (13 MB, not copied): public file dataofjapan/land japan.geojson.
2. Interactive page: japan_html8.py 2018 / japan_html6c.py 2019. Embeds the map and thumbnails,
   each thumbnail links to http://workbenchunix:2283/photos/<id>. Self-contained file, no PNG needed.
3. Review page: review2.py (Japan-GPS not in album / album not on page / album days outside window).
   albchk.py YEAR = read-only comparison of an album against the page.
nogps.py and offset19.py are the data fetchers the builders exec; they hold the window dates.

## Lessons
- Check for an existing trip album first: it defines the trip and its dates.
- Sony camera files have no GPS and wrong clocks. 2018 DSC-HX80: stored time + 12 h fits.
  2019 RX100M6: JPG and RAW of a pair are stored 10 h apart; use RAW as stored, JPG +10 h.
  A single global shift fitted on GPS density was spurious in 2019: check per day.
- Place no-GPS photos at the nearest geotagged place in time; manual overrides (train photos, by day) are hard-coded (MAN dict in japan_html8.py).
- Date labels: consecutive days = range ("Feb 4 - 10"), separate days with " & ".

## Cautions
- Hard-coded dates/years; the builders read files made by earlier steps (data_YEAR.json, map PNGs).
- Version names (v4/v6/v7) are from iteration; newest outputs: 2018 interactive v7, 2019 v4.
