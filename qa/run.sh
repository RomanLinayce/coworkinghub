#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for file in database/{01_create_schema,05_staff_permissions}.sql qa/{fixture.sql,mvp.py}; do
  test -s "$file" || { echo "Не найден $file"; exit 1; }
done
tag="coworking-qa-$$-$RANDOM"
docker network create --internal "$tag" > /dev/null
db=''
cleanup() {
  if [[ -n "$db" ]]; then docker rm -fv "$db" >/dev/null || true; fi
  docker network rm "$tag" >/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
db=$(docker run -d --network "$tag" --network-alias qa-db --tmpfs /var/lib/postgresql/data:rw,size=384m \
  -e POSTGRES_DB=hub_qa -e POSTGRES_PASSWORD="$tag" postgres:16 -c max_connections=140 -c shared_buffers=64MB)
ready=0
for i in {1..60}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres -d hub_qa >/dev/null; then ready=1; break; fi
  sleep 1
done
if [[ $ready != 1 ]]; then docker logs "$db"; exit 1; fi
for sql in database/01_create_schema.sql qa/fixture.sql database/05_staff_permissions.sql; do
  docker exec -i "$db" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d hub_qa < "$sql"
done
docker run --rm --network "$tag" -v "$PWD/backend:/app:ro" -v "$PWD/qa:/qa:ro" \
  -w /app -e PYTHONPATH=/app -e PYTHONDONTWRITEBYTECODE=1 --entrypoint python coworkinghub-web:dev /qa/mvp.py
