# Alembic migration rollback playbook

Use this playbook for a failed or harmful migration in a deployed environment. The goal is
to restore service safely, with no untracked database or application changes.

## Choose the response

Prefer a **forward fix** when application code must remain deployable with the new schema,
when a downgrade would discard data, or when the installed migration cannot safely reverse:

1. Stop/rollback the application deployment if the incompatible release is unhealthy.
2. Decide whether application compatibility can be restored by redeploying the previous
   application version or requires a new application release.
3. Create and review a new Alembic revision that repairs or completes the change.
4. Upgrade to the repair revision and verify the application.

Use a **downgrade** only when the target revision and every intervening revision have been
reviewed and rehearsed, the application release is compatible with the target schema, and
rollback will not discard required data.

Do not downgrade automatically if a migration has destructive `downgrade()`, irreversible
data transformation, encryption/key handling, or if application and schema compatibility is
unknown. Escalate to the database/on-call owner and use a forward fix or restore plan.

## Before changing the database

1. Declare an incident/change owner and record the affected environment, migration revision,
   application release, start time, and reason.
2. Put the service into the change window or maintenance mode if traffic may be corrupted or
   unavailable during rollback. Pause writers or background workers that depend on the schema
   unless they have been explicitly checked for compatibility.
3. Confirm database reachability and credentials:

   ```bash
   alembic current
   alembic heads
   alembic history --verbose
   ```

   `alembic heads` should have exactly one revision unless the environment is intentionally
   expecting and has planned for a merge. Review the chain and any merge revision instead of
   relying on `-1` at a merge point.

4. Identify the exact source and target revisions and inspect both `upgrade()` and
   `downgrade()` in `alembic/versions/`.
5. Review application compatibility in both directions. A database/schema rollback may require
   redeploying or retaining a compatible application build. If both cannot run against the
   target schema, do not proceed with only a database rollback.
6. Obtain change approval and an up-to-date backup. Store backups and restore logs in the
   approved backup system; do not paste database credentials or connection URLs into tickets or
   logs. For PostgreSQL:

   ```bash
   pg_dump --format=custom --file=pre-migration-rollback.dump "$DATABASE_URL"
   pg_restore --list pre-migration-rollback.dump >/dev/null
   ```

   Confirm the database name and server being backed up. Test restore to an isolated,
   authorized database before relying on a backup for recovery. Point-in-time recovery or
   vendor snapshot procedures may be required for an environment that cannot be restored with
   `pg_dump`.

7. Preview commands without changing the database:

   ```bash
   alembic upgrade head --sql
   alembic downgrade <target_revision> --sql
   ```

   SQL preview requires a known target and may not reproduce environment-specific,
   data-dependent, or operationally managed SQL. Validate the migration file and the generated
   SQL with the database/on-call owner.

## Downgrade procedure

1. Stop application traffic/writers or confirm they are compatible with the target schema.
   Drain or pause long-running jobs that could hold locks or write during the downgrade.
2. Record the starting revision and a pre-change schema/data checksum or representative
   invariants:

   ```bash
   alembic current
   alembic current > rollback-start-revision.txt
   alembic downgrade <target_revision>
   alembic current
   ```

   Replace or supplement the revision file with environment-standard audit output.
3. If the first downgrade fails:
   - do not rerun blindly;
   - record the Alembic and database error;
   - inspect whether Alembic or the database transaction partially changed state;
   - stop and escalate if transaction state or target revision is uncertain.

4. Redeploy an application release compatible with the target revision, or confirm the current
   release is compatible.
5. Resume workers and traffic gradually, then perform the verification below.

## Forward-fix procedure

A forward fix is usually safer than making an irreversible downgrade:

1. Keep destructive or incompatible migrations from receiving traffic by pausing affected
   workers and/or rolling back the application to a compatible release.
2. Add a reviewable Alembic revision that repairs schema/data state. Include reversible
   `downgrade()` behavior and data-preservation behavior unless a documented exception is
   approved.
3. Rehearse the upgrade and repair in a staging clone that has representative data.
4. Preview and review the SQL/locking impact:

   ```bash
   alembic upgrade head --sql
   alembic heads
   ```

5. Apply the repair in the change window and record:

   ```bash
   alembic upgrade head
   alembic current
   alembic heads
   ```

6. Verify application behavior and data invariants before resuming normal traffic.

## Verification

Run applicable checks for the target environment:

- `alembic current` reports the intended revision.
- `alembic heads` reports the intended single head (or documented multiple-head state).
- Application health/readiness and database connectivity checks pass.
- Migrations lint and chain checks pass:

  ```bash
  python scripts/lint_migrations.py
  npx tsx tests/verify_migrations.ts
  ```

- The migration round-trip suite passes in an isolated PostgreSQL test database; it may require
  destructive reset and must not be run as a substitute for an environment backup:

  ```bash
  pytest tests/test_migration_round_trip.py
  ```

- Representative read/write flows for changed tables pass.
- Expected row counts, constraints, indexes, and application-specific data invariants are correct.
- Workers, queues, and scheduled jobs resume cleanly and do not emit elevated errors.
- Error rate, latency, database locks, and resource utilization return to their baseline.
- Confirm no secrets, credentials, full database dumps, or unnecessary personal data have been
  written into source control or incident logs.

If verification fails, pause traffic/writers, preserve evidence and the current revision, and
escalate. Do not improvise additional schema changes or retries.

## Restore, security, and operational impact

- Downgrades can destroy columns, tables, constraints, indexes, and data. A migration that
  appears reversible can still lose post-migration writes or make irreversible transformations.
- Backups and restores need authorized access, retention, encryption, and isolation; restrict
  access to database operators and rotate or revoke credentials if they may have been exposed.
- Encrypted data, keys, tokens, audit records, retention policies, and personally identifiable
  data require explicit review. Never use a rollback to bypass their retention or deletion
  requirements.
- Migration locks, table rewrites, index builds, and long transactions can block writes or
  consume capacity. Use maintenance windows or database-specific online/concurrent techniques
  when appropriate, and follow the lock/timeout policy of the environment.
- A schema rollback is not complete until the application release is compatible and traffic,
  workers, monitoring, and data invariants are healthy.
- Record the outcome, revision, backup/restore location, application release, verification
  results, and follow-up actions. Schedule a post-incident review if data loss, security impact,
  prolonged outage, or an unreheatable migration was involved.
