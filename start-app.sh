#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$(realpath "$0")")"

if [[ ! -f .env.deploy ]]; then
  echo "Missing .env.deploy in $(pwd)" >&2
  exit 1
fi

if [[ ! -f frontend/dist/index.html ]]; then
  echo "Missing frontend/dist/index.html. Build the frontend locally and copy it to EC2 first." >&2
  exit 1
fi

if ! grep -qx 'DATA_ROOT=/srv/student-app-data' .env.deploy; then
  echo "Set DATA_ROOT=/srv/student-app-data in .env.deploy before starting the EC2 deployment." >&2
  exit 1
fi

if ! mountpoint -q /srv/student-app-data; then
  echo "/srv/student-app-data is not a mounted filesystem. Refusing to start so app data is not written to the root volume." >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Engine and the Docker Compose plugin must be installed." >&2
  exit 1
fi

sudo docker compose --env-file .env.deploy config -q
sudo docker compose --env-file .env.deploy up --build -d
sudo docker compose ps
