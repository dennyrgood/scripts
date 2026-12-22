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

## 2026 10 cruise + US trip (Dec 2026): what was new
Script: trip_2026_10.py VERSION (writes ~/Downloads/trip_2026_10_cruise_us_{map,interactive}_VERSION, refuses to overwrite);
page template: trip_page_template.html (the Japan page made generic, with a notes box). Read-only: photo list comes from
../album_survey/cache (no refetch), only missing thumbnails are fetched. Needs geo/ne_50m_admin_0_countries.geojson and
geo/ne_50m_admin_1_states_provinces.geojson (public Natural Earth, not copied). survey: trip_survey.py, trip_survey_html.py, review_2026_10.py.
- Trip spanning two continents = two map panels in one PNG (each its own projection), with an arrow leaving one panel and entering the other.
  Put the panels so the arrow reads in the direction of travel (here North America left, Europe right).
- Page layout: map full width on top (a side-by-side map was unreadably small), legend + notes as real HTML text under the map, photos below.
- Cruise at sea: no-GPS photos on sea days are placed by interpolating by time between the bracketing ports (orange dot, approximate).
  Check the GPS fixes at sea: identical coordinates for 2 days = stale fix (phone had no signal), not the ship's position.
- Port-day no-GPS photos go to the nearest geotagged place if within 6 h; otherwise they are sea days.
- Photos from other family phones (iPhone 16e/17) and screenshots (PNG, no camera model) turn up in the album; the review page flags them; drop by (date, filename).
- File-number gaps (IMG_nnnn) in an album show missing uploads; the cause cannot be told from Immich (not uploaded vs deleted on the phone).
- Ask the user for facts the photos cannot show (here: flew PA to Charlotte, drove to Pigeon Forge, no photos in Charlotte that day);
  the route and date labels are hard-coded from that (ROUTE_B, LABEL_DATES).
- Page must fit on screen: trip_page_template.html caps the map at 56% of the window height (width = 56vh x aspect ratio, set per map by the builder) so some thumbnails show without scrolling. Keep this for every new map.
- 50m coastlines miss coastal points (Miami fell in the sea): tint the state by hand if the point test misses.

## 2019 trips (Dec 2026)
trip_build.py TRIP VERSION (germany2019, spain2019, cruise2019): one-panel generic builder; per-trip config (city merges, route, label sides, drops, notes) is the CFG dict at the top.
review_trip.py "ALBUM" THUMBDIR OUT.html: review page for any album; info_2019_questions.py: metadata cards for the open questions.
- Same-day geotagged place wins for no-GPS photos; land trips otherwise use the nearest geotagged photo in time; cruises interpolate sea days by time.
- Bulk-uploaded photos (all uploaded the same day, no camera model, no GPS) can sit days outside the trip: ask before dropping.

## Cautions
- Hard-coded dates/years; the builders read files made by earlier steps (data_YEAR.json, map PNGs).
- Version names (v4/v6/v7) are from iteration; newest outputs: 2018 interactive v7, 2019 v4.

## Year-by-year pass, 2018 back to 2009 (Dec 2026)
Workflow per year: trip_year_page.py YEAR SURVEY_JSON THUMBDIR OUT.html (survey page; albums + trip windows, 8 thumbnails each) -> choose trips ->
review_trip.py (review page of uncertain photos) -> answer -> trip_build.py TRIP VERSION (final map + page) -> delete work files only after approval.
Trips built: 2018 two cruises (cruise2018a/b), 2017 Australia + Prague/Berlin, 2016 Italy, 2015 Bekah graduation trip + trans cruise + Suriname + Oregon,
2014 California + Month of Donovan + Netherlands train + Suriname, 2012 four trips, 2011 cruise + Rhode Island. Config names are the keys of the CFG dict in trip_build.py.
- Photo GPS only exists from 2010 on (2008: 31 photos, 2009: 216, 2004-2007: none), so 2009 and older have nothing to map automatically; some 2010-2011 trips have no GPS either (Italy 2010, Europe Apr 2011, Celebrity Cruise Jan 2011): a map needs the user to say where each day was.
- trip_build.py CFG keys added: albums=[...] (merge albums), window=(START, END) (also photos in that date range that are in NO album), dropfn=[file names], dropt=[stored times], dropcity=[city names],
  drop=[dates], unfix=True (blank GPS without a country), home="PLACE", tint=[countries], tint_states=[US states], fl=True (US state layer), inset=dict(bbox, w, pos "br"/"tr"/"bl"/"tl", lab).
  The inset is a zoomed panel on the map: its dots use the raw (unmerged) city names and are clickable (each opens its geotagged photos only).
- review_trip.py also accepts "ALBUM A|ALBUM B@START..END" (several albums + no-album photos in that range). Put it in a script file if the names have odd characters (a zsh loop mangled the names once).
- temp_2018_questions.py / temp_2011_questions.py: temp pages that show the photos behind a question (per-day contact sheets for trips with no GPS).
- Japan wide maps: japan_map_wide.py YEAR START END (env JP_W, JP_FS, JP_MINLAB, JP_PAGE), japan_wide_page.py YEAR IN_PAGE MAP.png OUT.html, japan_relayout.py IN OUT (finished Japan page -> template layout). Needs geo/japan.geojson.
- Lessons: show the photos in an HTML before asking about them; suggest only trips to places away from home (map-worthy); stale GPS = identical coordinates over days; a city name can hide a different place (Riverside was Connecticut);
  the 50m country/state outlines have no lakes or streets, so a city-scale zoom cannot show detail.

## 2024 back to 2022 (Dec 2026): what was new in trip_build.py
- CFG keys added: dropid=[Immich asset ids], force_album={"ALBUM": "Place"} (its no-GPS photos go to Place), force_day={"YYYY-MM-DD": "Place"} (that day's no-GPS photos go to Place),
  arc={(from, to): bulge} (bigger bulge keeps a return leg off the outbound line), datelabel={place: text} (override the photo dates), nocity (name for GPS fixes with no place name, default "At sea (GPS fix)"),
  cal_places={name: (lon, lat, "port"|"sea"|"via")} (places known only from the calendar or an itinerary: grey port dot, orange sea dot, or an invisible route waypoint),
  inset side="right" (inset panel beside the map, wider image) and inset pos "bc"/"tc" (centred); label offset None hides a label on the main map.
- Long routes: the arc path is sampled at 300 points; a coarse path aliased with the dash pattern and dropped the dashes on long legs.
- The user's Google Calendar (cruise events with the itinerary) gives the real start/end dates and ports; use it to draw a return leg that has no photos (cal_places + datelabel) and to place no-GPS photos on sea days.
  A cruise itinerary sheet from the user beats guesses (the Barcelona 2023 round trip looked wrong until the sheet showed Nov 28 = back in Barcelona; Charlotte Speedway was a separate trip).
- GPS fixes at sea have real coordinates but no city name; keep them as their own dot ("At sea (GPS fix)") instead of treating them as no-GPS.
- Album date ranges can hide two trips (the Barcelona cruise and the Charlotte Speedway album): do not combine albums on date proximity alone, ask.
- trip_build.py configs for 2022-2024 and the 2023 trips are kept in the CFG dict; the 2023 Barcelona + Charlotte combination was wrong and was removed.

## 2021 to 2026 and finishing up (Dec 2026)
- Done for every year from 2026 back to 2011; 2010 and older have too little GPS (2020 and 2025 had nothing worth a map). Trips with no GPS (Europe Apr 2011, Celebrity Cruise Jan 2011, Italy 2010, Anniversary Cruise 2010) need the user to say where each day was.
- Deliver only the self-contained interactive HTML in ~/Downloads (the map is embedded); trip_build.py writes its map PNG to a temp folder, not Downloads.
- Zoom panels (inset side="right") are big (650-1000 px wide) so the dots in them are easy to click; trip_build.py caps a panel's height at the map's height.
- A title can differ from the Immich album name: set album="NEW TITLE" and albums=["REAL ALBUM"] (2021 11 Cross country train trip w Jeff).
- Keep only the latest version of each map in Downloads; clean old versions and review/survey pages only after the user approves the list.

## Publishing for family (`trip_publish.py`, Dec 2026)
Finished pages are turned into locked pages with no photos in them and served by Tailscale from `workbenchunix:/home/dhm/trips`
at `https://workbenchunix.tailb73767.ts.net/trips/` (`sudo tailscale funnel --bg --set-path=/trips /home/dhm/trips`; `off` to undo).
- Pages are AES-GCM encrypted; the key is in the description of `trip-maps-key.png` (dated 1970-01-01) in Immich. Do not delete or edit it.
  A visitor must be logged in to Immich as an account that can see that picture (owner, or a partner such as "Mathes Family").
- `../venv/bin/python trip_publish.py OUTDIR PAGE.html ... [--replaced OLDID=NEWID ...]`, then `scp OUTDIR/*.html workbenchunix:trips/`.
  Pass every page at once: the index lists only the pages given. Needs `cryptography` and `Pillow` in `Immich/venv`.
- Trashed photos are left out at build time, so rebuild after trashing photos.
