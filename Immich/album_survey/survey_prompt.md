Task: take inventory of my existing Immich albums, then look across the whole library for photos that probably deserve an album that does not exist yet (trips first, then events). Report only; do not create or change anything in Immich.

Setup: Immich is at http://workbenchunix:2283 (v2.7.5, needs Tailscale). API key is in ~/.config/immich/tools.key: read it inside scripts only, never print or open it. Use the Immich venv at /Users/dennishmathes/repos/scripts/Immich/venv/bin/python. Useful: GET /api/albums, GET /api/albums/{id}, POST /api/search/metadata (read-only; takenAfter, takenBefore, country, withExif, withArchived, size, page).

Read /Users/dennishmathes/repos/scripts/Immich/trip_maps/README.md first. It records the Japan 2018 and 2019 work and these lessons: albums define a trip and its dates; Immich stores localDateTime; Sony camera files have no GPS and unreliable clocks (JPG and RAW of a pair can be stored hours apart); family photos taken at home can carry another country's GPS; some album members are composite images made after the trip.

Step 1, inventory the albums: name, photo count, date range (first and last stored date), main places (country/city from exif), share of photos with GPS, camera models. Note the naming pattern ("2018 01 Japan Trip", "2019 02 Trip to Japan") and anything that breaks it, empty albums, tiny albums, and albums whose photos span a suspiciously long range. Also count assets in no album at all.

Step 2, scan every asset (page through the search, include archived) for candidate albums that do not exist:
- Trips: runs of days away from my home area, using GPS clusters and country/city. Work out the home area from the data and say what you used.
- Events: dense bursts of photos on one day or a weekend at one place, not in any album.
- For each candidate: dates, places, photo count, no-GPS count, camera models, how many photos are already in some other album, and whether a nearby album already covers it (overlap).
- Camera photos with no GPS: count them per candidate window; do not try to fix the clocks yet.

Step 3, write the results as files in ~/Downloads with new names (never overwrite): a CSV of albums, a CSV of candidates ranked by size, and one HTML page with a few sample thumbnails per candidate (embedded thumbnails via GET /api/assets/{id}/thumbnail?size=thumbnail, each linking to http://workbenchunix:2283/photos/<id>). Put the scripts in /Users/dennishmathes/repos/scripts/Immich/album_survey/.

Rules: read-only on Immich; page the API politely (no parallel floods; cache results to a local file so reruns do not refetch); do not delete or overwrite anything without asking; do not commit or push. Report what you read versus what you inferred, with counts. When done, give me a short summary and ask which candidates I want to review in detail.
