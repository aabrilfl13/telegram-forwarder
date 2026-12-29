# Architecture

**Read this before creating or editing code in `app/`.**

Hexagonal, like `kpp/apps/backend`: a core that knows nothing about Telegram, SQL, Redis or the
model providers, with adapters around it. One package per feature.

```
app/
  shared/            what every feature uses: the DB schema and engine (`database.py`), logging
  forwarding/        mirror the source chat into the destination chat and archive every message
  summaries/         daily summaries of a feed topic and its comment topic, and the HTML report
  quotes/            stock prices in EUR or USD for the report's charts (`QuoteSource` port, Twelve Data adapter)
  web/               Django: the report page, its Google login (`login.py`) and a read-only admin over the archive
  <feature>/
    domain/          entities, rules and errors. Plain Python
    application/     use cases (services) and ports: the contracts the core owns (ABC)
    infrastructure/  DRIVEN side, what the feature calls: Pyrogram, SQLAlchemy, Redis, Claude Code,
                     Nemotron, files; plus the config/factory that wires them from the environment
    interface/       DRIVING side, what calls the feature: entry points (listener, CLI, RQ jobs)
    tests/
```

- **Dependency rule:** `interface -> application -> domain`, and `infrastructure -> application`
  (it implements the ports). `domain/` and `application/` never import Pyrogram, SQLAlchemy,
  Redis, Django or a model SDK.
- **Ports are ABCs** in `application/ports.py` and every adapter inherits from one, fakes in tests
  included, so a missing method fails when the adapter is created. A repository exists even with
  one real store: it lets the use cases be tested with in-memory fakes.
- **Entry points wire the adapters** (`forwarding/interface/listener.py`,
  `summaries/infrastructure/factory.py`) and call a service. No rule lives in `interface/`.
- **The forwarder owns the schema** (`shared/database.py`, created and migrated by `init_db`).
  Django's models in `web/models.py` are unmanaged views of those tables for the admin; Django only
  migrates its own tables.
- **Tests:** `uv run pytest` from the repo root. Domain and application with fakes, no database.

## Running

From `app/` (Docker's working directory is `/app`):

| What | Command | Compose service |
|---|---|---|
| Listener | `python -m forwarding.interface.listener` | `telegram-forwarder` |
| Backfill | `python -m forwarding.interface.populate` | (run by hand) |
| Summary of a day | `python -m summaries.interface.cli --day YYYY-MM-DD` | `worker` via `scheduler` |
| Web | `python manage.py runserver` | `web` |
| Summary worker | `rq worker summaries` | `worker` |
| Schedule | `rq cron summaries/interface/schedule.py` | `scheduler` |
