#!/usr/bin/env bash
# Verified PostgreSQL restore script for OmniClinic AI (omnisupport_postgres)
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <path-to-backup.dump>" >&2
  exit 1
fi

DUMP_FILE="$1"
SHA_FILE="${DUMP_FILE}.sha256"
CONTAINER_NAME="${PG_CONTAINER_NAME:-omnisupport_postgres}"
PG_USER="${POSTGRES_USER:-omnisupport}"
PG_DB="${POSTGRES_DB:-omnisupport}"

if [[ ! -f "${DUMP_FILE}" ]]; then
  echo "[restore] ERROR: Backup file not found: ${DUMP_FILE}" >&2
  exit 1
fi

if [[ -f "${SHA_FILE}" ]]; then
  echo "[restore] Verifying SHA-256 checksum..."
  sha256sum -c "${SHA_FILE}"
fi

echo "[restore] Restoring '${DUMP_FILE}' into '${CONTAINER_NAME}/${PG_DB}'..."
docker exec -i "${CONTAINER_NAME}" pg_restore \
  -U "${PG_USER}" \
  -d "${PG_DB}" \
  --clean \
  --if-exists \
  --no-owner \
  --single-transaction < "${DUMP_FILE}"

echo "[restore] Verifying pgvector extension and row visibility..."
docker exec "${CONTAINER_NAME}" psql -U "${PG_USER}" -d "${PG_DB}" -c "SELECT extname FROM pg_extension WHERE extname = 'vector'; SELECT count(*) AS tenants FROM tenants;"
echo "[restore] Restore completed successfully."
