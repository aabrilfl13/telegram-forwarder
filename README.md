# Telegram forwarder

Mirrors messages from the topics of one Telegram forum group into topics of another, archives every message to a
database, and serves a web app with daily summaries of chosen topics. See [ARCHITECTURE.md](ARCHITECTURE.md) for the
layout and every entry point.

## Run locally

Needs [uv](https://docs.astral.sh/uv/). From the repo root:

```bash
uv sync
cp example.env .env   # set at least DJANGO_SECRET_KEY
cp example.summary_topics.jsonc app/data/summary_topics.jsonc   # the topics to summarize and their strategies
```

Without `DATABASE_URL` everything uses SQLite at `app/data/messages.db`. To work with real data, copy the database
from the server that runs the stack. This example assumes the server keeps it in the Docker volume
`telegram-forwarder_data`, which only root can read:

```bash
ssh -t <server> 'sudo cp /var/lib/docker/volumes/telegram-forwarder_data/_data/messages.db /tmp/messages.db && sudo chmod 644 /tmp/messages.db'
scp <server>:/tmp/messages.db app/data/messages.db
ssh <server> 'rm /tmp/messages.db'
```

### Web app

```bash
cd app
uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver   # http://localhost:8000
```

### Google login

The report is open until `SUPABASE_URL` is set. To ask for a Google login, through a [Supabase](https://supabase.com)
project:

1. Supabase, **Authentication > Sign In / Providers > Google**: copy the callback URL it shows,
   `https://<project-ref>.supabase.co/auth/v1/callback`.
2. [Google Cloud](https://console.cloud.google.com/auth/clients): create an OAuth client of type **Web application**
   and paste that URL in **Authorized redirect URIs**.
3. Back in Supabase, enable Google with the client ID and secret.
4. Supabase, **Authentication > URL Configuration**: add `<SITE_URL>/login/callback` to **Redirect URLs**.
5. Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SITE_URL` and `LOGIN_ALLOWED_EMAILS` (see `example.env`) and
   restart `web`.

Only the emails in `LOGIN_ALLOWED_EMAILS` get in. `/admin/` keeps its own username and password.

### Daily summary

From `app/`:

```bash
uv run python -m summaries.interface.cli --day 2026-12-14 --dry-run   # digest only, no model call
uv run python -m summaries.interface.cli --day 2026-12-14             # summarize and store it; the web app shows it
```

Without `--dry-run` it needs Claude Code logged in on your machine (or `CLAUDE_CODE_OAUTH_TOKEN`), or
`NVIDIA_API_KEY` for the Nemotron fallback.

### With Docker

```bash
docker compose up --build web redis                     # web app on http://localhost:8000
docker compose up --build web redis worker scheduler    # plus the summary jobs
```

The compose file reads `app/data/docker-data/messages.db`, so put the copied database there. Create the login once with `docker compose exec web python manage.py createsuperuser`. Leave out the
`telegram-forwarder` service unless the Telegram variables in `.env` are set: it forwards for real.

## Formatting

Each file type has one formatter:

- Python: [ruff](https://docs.astral.sh/ruff/), `uv run ruff format app && uv run ruff check --fix app`
- Django templates (`app/web/templates/`): [djLint](https://djlint.com/), `uv run djlint app/web/templates --reformat`
- HTML, CSS, JS, JSON and YAML: [Prettier](https://prettier.io/), `npm install` once, then `npm run format`

`npm run format:check` and `uv run ruff format --check app` only report, for CI or a pre-commit hook.
