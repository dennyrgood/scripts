#!/bin/bash
# Created: 2026-12-24. Read-only: prints Immich's record counts, one per line, to compare
# before and after an upgrade. Works on Immich 2 and 3. Runs on any box with the immich_postgres container.
#   immich_counts.sh > ~/immich-before.txt      ...upgrade...      immich_counts.sh | diff ~/immich-before.txt -
set -euo pipefail
docker exec -i immich_postgres psql -X -v ON_ERROR_STOP=1 -U postgres -d immich -At -F': ' <<'SQL'
select 'assets', count(*) from asset union all
select 'assets in trash', count(*) from asset where "deletedAt" is not null union all
select 'albums', count(*) from album where "deletedAt" is null union all
select 'photos in albums', count(*) from album_asset union all
select 'albums shared as viewer', count(*) from album_user where role = 'viewer' union all
select 'people', count(*) from person union all
select 'named people', count(*) from person where name <> '' union all
select 'faces', count(*) from asset_face union all
select 'tags', count(*) from tag union all
select 'tagged photos', count(*) from tag_asset union all
select 'with description', count(*) from asset_exif where description <> '' union all
select 'with GPS', count(*) from asset_exif where latitude is not null union all
select 'stacks', count(*) from stack union all
select 'smart search entries', count(*) from smart_search union all
select 'users', count(*) from "user"
order by 1;
SQL
