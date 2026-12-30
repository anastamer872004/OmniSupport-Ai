# OmniClinic AI — Backup & Disaster Recovery Runbook

## 1. Recovery Objectives

| Target | Value | Notes |
| --- | --- | --- |
| **RPO (Recovery Point Objective)** | 24 hours (daily automated `pg_dump`) / <=5 min with managed WAL archiving (PITR) | Logical dump scripts cover self-hosted Docker deployments; managed PostgreSQL (e.g., Railway/RDS) adds continuous WAL PITR. |
| **RTO (Recovery Time Objective)** | <= 15 minutes | Single-transaction `pg_restore` + `alembic upgrade head` + `/api/v1/ready` verification. |
| **Retention Policy** | 14 days local (`RETENTION_DAYS=14`), 30+ days off-host encrypted object storage | Controlled by `infrastructure/scripts/backup_postgres.sh`. |

---

## 2. What Must Be Backed Up

| Component | Persistence Strategy | Backup Required? |
| --- | --- | --- |
| **PostgreSQL 16 + pgvector (`omnisupport_pg_data`)** | System of record for all 23 tables (tenants, users, patients, appointments, messages, embeddings, audit logs). | **CRITICAL — Daily + Pre-Migration** |
| **Redis 7 (`omnisupport_redis_data`)** | Ephemeral rate-limit counters, short-lived locks (30s), and 60s read-through caches. | Optional (rebuilds automatically; AOF enabled in `docker-compose.prod.yml`). |
| **n8n Workflows (`n8n/workflows/*.json`)** | Version-controlled in Git repository. | Backed up via Git. |
| **Environment Secrets (`.env`)** | Stored in platform secret manager (Railway/GitHub Secrets); never committed to Git. | Backed up in password/secret vault. |

---

## 3. Taking a Verified Backup

Run from the repository root (targets only the isolated `omnisupport_postgres` container — never affects protected host databases):

```bash
chmod +x infrastructure/scripts/backup_postgres.sh infrastructure/scripts/restore_postgres.sh
./infrastructure/scripts/backup_postgres.sh
```

What the script guarantees:
1. Executes `pg_dump --format=custom --compress=6` inside `omnisupport_postgres`.
2. Writes timestamped archive `./backups/postgres/omnisupport_YYYYMMDDTHHMMSSZ.dump`.
3. Generates a SHA-256 digest file (`.sha256`) for integrity verification prior to restore.
4. Prunes archives older than `RETENTION_DAYS` (default 14 days).

---

## 4. Restoring From Backup (Disaster Recovery Procedure)

1. **Stop write traffic** to `omnisupport_backend` (keep `omnisupport_postgres` running):
   ```bash
   docker compose stop omnisupport_backend
   ```
2. **Take a safety snapshot** of the current state (if DB is still reachable) before overwriting.
3. **Run verified single-transaction restore:**
   ```bash
   ./infrastructure/scripts/restore_postgres.sh ./backups/postgres/omnisupport_YYYYMMDDTHHMMSSZ.dump
   ```
   The script verifies SHA-256 checksum, runs `pg_restore --clean --if-exists --no-owner --single-transaction`, and validates both the `vector` extension and `tenants` table row count.
4. **Re-apply migrations (if restoring into a newer app version) and restart backend:**
   ```bash
   docker compose up -d omnisupport_backend
   curl -fsS http://127.0.0.1:8000/api/v1/ready
   ```
5. **Verify critical clinical paths:** Check `/api/v1/ready`, run a read-only `GET /api/v1/appointments`, and confirm `GET /api/v1/knowledge/documents` returns indexed documents with embeddings intact.

---

## 5. Recommended Automated Schedule & Monthly Restore Drill

- **Daily Cron (02:00 UTC):** Execute `backup_postgres.sh` and sync `./backups/postgres/` to encrypted off-site object storage (S3/R2/GCS with server-side encryption).
- **Pre-Release Rule:** Always run `backup_postgres.sh` immediately before running any destructive Alembic migration.
- **Monthly Drill:** Restore the latest `.dump` into a temporary disposable PostgreSQL container, verify checksum + `alembic current` + sample query latency, then destroy only the temporary drill container.
