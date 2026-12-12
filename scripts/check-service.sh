#!/usr/bin/env bash
# Run the app image against a disposable PostgreSQL instance. No AWS credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
db='' web=''
cleanup() {
  if [[ -n "$web" ]]; then docker rm -fv "$web" >/dev/null; fi
  if [[ -n "$db" ]]; then docker rm -fv "$db" >/dev/null; fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# CI passes the image it will export. Local builds need no pre-existing image tag.
image=${1:-}
if [[ -z "$image" ]]; then image=$(docker build -q app); fi
POSTGRES_PASSWORD=$(openssl rand -hex 24)
BOOKING_PASSWORD=$(openssl rand -hex 24)
ORGANIZER_PASSWORD=$(openssl rand -hex 24)
export POSTGRES_PASSWORD BOOKING_PASSWORD ORGANIZER_PASSWORD

# Share the database container's network namespace. Only the web port is published.
db=$(docker run -d -e POSTGRES_PASSWORD -e POSTGRES_DB=events -p 127.0.0.1::8080 \
  postgres:16-alpine -c listen_addresses=127.0.0.1)
for attempt in {1..45}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres -d events; then break; fi
  if [[ "$attempt" == 45 ]]; then exit 1; fi
  sleep 1
done
network=(--network "container:$db" -e PGHOST=127.0.0.1 -e PGDATABASE=events)
export PGPASSWORD="$POSTGRES_PASSWORD"
for pass in 1 2; do
  docker run --rm "${network[@]}" -e PGUSER=postgres -e PGPASSWORD -e BOOKING_PASSWORD \
    "$image" python migrate.py
done
export PGPASSWORD="$BOOKING_PASSWORD"
booking=("${network[@]}" -e PGUSER=booking -e PGPASSWORD -e ORGANIZER_PASSWORD)
docker run --rm -i "${booking[@]}" -e PYTHONPATH=/srv "$image" python - < tests/service.py
web=$(docker run -d "${booking[@]}" "$image")
port=$(docker port "$db" 8080/tcp)
[[ "$port" =~ ^127\.0\.0\.1:[0-9]+$ ]]
url="http://$port"
# Docker publishes the port before Gunicorn listens. The proxy can reset a
# connection during this interval, so retry only the read-only readiness probe.
for attempt in {1..16}; do
  if curl --silent --fail --max-time 4 "$url/ready" | grep -q '"ready"'; then
    echo "PASS /ready on attempt $attempt"
    break
  fi
  if [[ "$attempt" == 16 || "$(docker inspect --format '{{.State.Running}}' "$web")" != true ]]; then
    echo 'Web container stopped or failed its database readiness check' >&2
    exit 1
  fi
  sleep 1
done
curl --fail -s "$url/" | grep -q '캠퍼스 행사 예약'
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
  google-chrome --headless --no-sandbox --disable-dev-shm-usage --virtual-time-budget=5000 \
    --dump-dom "$url/" > "$RUNNER_TEMP/campus-home.html"
  grep -q '캠퍼스 영화 상영회' "$RUNNER_TEMP/campus-home.html"
  echo 'PASS React rendered the sample event'
fi
python scripts/measure.py --local "${port##*:}" smoke
echo 'PASS service image, two migrations, PostgreSQL 16 and 25 requests'
