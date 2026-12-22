#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for file in database/{01_create_schema,05_staff_permissions}.sql qa/{fixture.sql,mvp.py}; do
  test -s "$file" || { echo "Не найден $file"; exit 1; }
done
mode=${1:-quick}
case "$mode" in
  coverage|quick|full) ;;
  *) echo "bash qa/nfr.sh [coverage|quick|full]"; exit 2 ;;
esac
mkdir -p qa/results
log="qa/results/$mode-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee "$log") 2>&1
echo "$log"
git rev-parse HEAD || true
git status --short || true
find backend qa -type f \( -name '*.py' -o -name '*.html' -o -name '*.sql' -o -name '*.conf' \) -print0 | sort -z | xargs -0 sha256sum | sha256sum
docker info --format 'CPUs={{.NCPU}} RAM={{.MemTotal}}'
docker image inspect coworkinghub-web:dev --format '{{.Id}}'
if [[ $mode == coverage ]]; then
  docker build -t coworkinghub-qa:coverage - <<'EOF'
FROM coworkinghub-web:dev
USER root
RUN python -m pip install --no-cache-dir --target=/opt/qa coverage==7.18.0
EOF
fi
tag="coworking-qa-$$-$RANDOM"
docker network create --internal "$tag" > /dev/null
db='' web='' proxy='' runner=''
cleanup() {
  for id in "$runner" "$proxy" "$web"; do
    if [[ -n "$id" ]]; then docker rm -fv "$id" >/dev/null 2>&1 || true; fi
  done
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
opts=(--network "$tag" -v "$PWD/backend:/app:ro" -v "$PWD/qa:/qa:ro" -w /app
      -e PYTHONPATH=/app:/qa:/opt/qa -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONUNBUFFERED=1 --entrypoint python)
if [[ $mode == coverage ]]; then
  runner=$(docker create "${opts[@]}" coworkinghub-qa:coverage /qa/branches.py)
else
  docker exec -i "$db" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d hub_qa <qa/load.sql
  web=$(docker run -d "${opts[@]}" --network-alias qa-web coworkinghub-web:dev -m gunicorn -w 3 -b 0.0.0.0:8000 stand:application)
  proxy=$(docker run -d --network "$tag" --network-alias qa-proxy -v "$PWD/qa/nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:alpine)
  docker inspect --format '{{.Image}}' "$db" "$proxy"
  runner=$(docker create "${opts[@]}" coworkinghub-web:dev /qa/load.py "$mode")
fi
docker start -a "$runner" || {
  if [[ -n "$web" ]]; then docker logs --tail 12 "$web"; docker logs --tail 8 "$proxy"; fi
  exit 1
}
exit "$(docker inspect --format '{{.State.ExitCode}}' "$runner")"
