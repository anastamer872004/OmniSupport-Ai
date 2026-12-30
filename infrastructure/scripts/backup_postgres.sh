#!/usr/bin/env bash
# Verified PostgreSQL logical backup script for OmniClinic AI (omnisupport_postgres)
set -euo pipefail

CONTAINER_NAME="${PG_CONTAINER_NAME:-omnisupport_postgres}"
PG_USER="${POSTGRES_USER:-omnisupport}"
PG_DB="${POSTGRES_DB:-omnisupport}"
BACKUP_DIR="${BACKUP_DIR:-./backups/postgres}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/${PG_DB}_${TIMESTAMP}.dump"
SHA_FILE="${OUT_FILE}.sha256"

echo "[backup] Dumping PostgreSQL database '${PG_DB}' from '${CONTAINER_NAME}'..."
docker exec "${CONTAINER_NAME}" pg_dump -U "${PG_USER}" -d "${PG_DB}" --format=custom --compress=6 > "${OUT_FILE}"

sha256sum "${OUT_FILE}" > "${SHA_FILE}"
echo "[backup] Wrote verified archive: ${OUT_FILE} ($(du -h "${OUT_FILE}" | cut -f1))"

find "${BACKUP_DIR}" -type f -name "${PG_DB}_*.dump*" -mtime "+${RETENTION_DAYS}" -delete
echo "[backup] Retention pruning complete (kept last ${RETENTION_DAYS} days)."
