#!/bin/bash
# Test Image Maint's changes against a throwaway Immich: own containers, empty library, 127.0.0.1:2299 only. The real
# library is never touched. Run on wbu (needs docker). Another version:  VERSION=v4.0.1 ./test_immich.sh
set -euo pipefail
cd "$(dirname "$0")"
VERSION="${VERSION:-$(docker inspect immich_server --format '{{.Config.Image}}' | sed 's/.*://')}"
DBIMG="$(docker inspect immich_postgres --format '{{.Config.Image}}')"
N=maint-test
clean() { docker rm -fv $N-server $N-db $N-redis >/dev/null 2>&1 || true; docker network rm $N >/dev/null 2>&1 || true; }
clean; trap clean EXIT
docker network create $N >/dev/null
docker run -d --name $N-redis --network $N --network-alias redis valkey/valkey:9 >/dev/null
docker run -d --name $N-db --network $N --network-alias database --memory 1g --shm-size 128m \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=test -e POSTGRES_DB=immich -e POSTGRES_INITDB_ARGS=--data-checksums "$DBIMG" >/dev/null
for _ in $(seq 60); do docker exec $N-db psql -U postgres -d immich -h 127.0.0.1 -c 'select 1' >/dev/null 2>&1 && break; sleep 1; done
docker run -d --name $N-server --network $N --memory 2g --cpus 3 -p 127.0.0.1:2299:2283 \
  -e DB_PASSWORD=test -e DB_USERNAME=postgres -e DB_DATABASE_NAME=immich -e TZ=Europe/Amsterdam -e IMMICH_MACHINE_LEARNING_ENABLED=false \
  "ghcr.io/immich-app/immich-server:$VERSION" >/dev/null
for _ in $(seq 90); do curl -sf http://127.0.0.1:2299/api/server/ping >/dev/null && break; sleep 1; done
curl -sf http://127.0.0.1:2299/api/server/ping >/dev/null || { docker logs --tail 40 $N-server; exit 1; }
echo "Immich $VERSION is up"
python3 test_maint.py "$@"
