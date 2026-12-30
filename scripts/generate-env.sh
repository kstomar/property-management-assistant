#!/bin/sh
# Create .env from .env.example with random secrets. An existing file is never overwritten.
# Usage: ./scripts/generate-env.sh [output file]
set -eu
cd "$(dirname "$0")/.."
output="${1:-.env}"

if [ -e "$output" ]; then
  echo "$output already exists, so nothing was changed." >&2
  exit 1
fi

owner_password="$(openssl rand -hex 10)"
umask 077
sed \
  -e "s|^OWNER_PASSWORD=.*|OWNER_PASSWORD=$owner_password|" \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
  -e "s|^SESSION_SECRET=.*|SESSION_SECRET=$(openssl rand -hex 32)|" \
  -e "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')|" \
  .env.example > "$output"

echo "Created $output"
echo "Sign in with owner@example.com and password $owner_password"
echo "Change OWNER_EMAIL in $output to use your own address."
