#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "Usage: $0 <ssh-user> <host-or-ip> [remote-dir]" >&2
  echo "Example: $0 ubuntu 203.0.113.10 ~/videodownloader" >&2
  exit 1
fi

SSH_USER="$1"
HOST="$2"
REMOTE_DIR="${3:-~/videodownloader}"
SSH_OPTS=()
RSYNC_SSH="ssh"

if [[ -n "${SSH_KEY_PATH:-}" ]]; then
  SSH_OPTS=(-i "${SSH_KEY_PATH}")
  RSYNC_SSH="ssh -i ${SSH_KEY_PATH}"
fi

if [[ ! -f ".env" ]]; then
  echo "Missing .env. Create it locally before deploying." >&2
  exit 1
fi

if grep -q '^BOT_TOKEN=replace_me$' .env; then
  echo ".env still contains BOT_TOKEN=replace_me. Set the real token first." >&2
  exit 1
fi

echo "Creating remote directory..."
ssh "${SSH_OPTS[@]}" "${SSH_USER}@${HOST}" "mkdir -p ${REMOTE_DIR}"

echo "Syncing project files..."
rsync -az --delete \
  -e "${RSYNC_SSH}" \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude '__pycache__/' \
  --exclude '.pytest_cache/' \
  --exclude '*.pyc' \
  ./ "${SSH_USER}@${HOST}:${REMOTE_DIR}/"

echo "Starting services and applying migrations..."
ssh "${SSH_OPTS[@]}" "${SSH_USER}@${HOST}" "cd ${REMOTE_DIR} && docker compose up -d --build && docker compose run --rm bot alembic upgrade head && docker compose ps"

echo
echo "Deployment complete."
echo "Watch logs with:"
echo "ssh ${SSH_USER}@${HOST} 'cd ${REMOTE_DIR} && docker compose logs -f bot worker'"
