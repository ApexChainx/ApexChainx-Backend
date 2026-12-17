# Database migrations

`alembic/env.py` takes the database URL from `DATABASE_URL` (`app/core/config.py`).

## Run

```bash
alembic upgrade head      # or: make migrate
alembic current           # revision your database is on
alembic heads             # should print exactly one revision
alembic history --verbose
```

## Create

```bash
alembic revision --autogenerate -m "add example column"
python scripts/lint_migrations.py
```

- Read the generated file. Autogenerate only sees models imported in `alembic/env.py`, and can miss or invent
  changes (some tables are not imported there).
- Add new model modules to `env.py` before autogenerating.
- Set `down_revision` to the current head. If two branches created heads, join them with `alembic merge heads`.
- Write a working `downgrade()`.

## Roll back

See [the migration rollback playbook](ROLLBACK.md) before changing an environment.
It covers:

- deciding whether to downgrade or forward-fix;
- pre-change backups and safety checks;
- downgrade and re-upgrade procedures;
- forward-fix releases;
- verification, audit, security, and operational impact checks.

Quick SQL preview and downgrade commands:

```bash
alembic upgrade head --sql      # preview upgrade SQL without applying it
alembic downgrade -1            # one revision
alembic downgrade <revision>    # to a specific revision
```

Past merge revisions make `-1` ambiguous at a merge point; name the target revision there.
A downgrade can drop columns or tables and the data in them. `tests/test_migration_round_trip.py`
exercises upgrade and downgrade, but it does not replace environment-specific rollback rehearsal.
