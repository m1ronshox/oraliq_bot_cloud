# Personal Cloud Storage Bot

## Setup

Use Python 3.12. Install the project and development dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

Set `BOT_TOKEN` and `DATABASE_URL` in `.env`.

## Database setup (Windows)

For quick development, set `DATABASE_URL=sqlite+aiosqlite:///./dev.db` in the
current PowerShell process or in `.env`, then run:

```powershell
$env:DATABASE_URL = "sqlite+aiosqlite:///./dev.db"
alembic upgrade head
python -m bot.main
```

For the real setup, install PostgreSQL 16 with the Windows installer, create
the `botuser`, `cloudbot`, and `cloudbot_test` databases, and set a URL such as:

```text
DATABASE_URL=postgresql+asyncpg://botuser:CHANGE_ME@localhost:5432/cloudbot
TEST_DATABASE_URL=postgresql+asyncpg://botuser:CHANGE_ME@localhost:5432/cloudbot_test
```

The helper script checks the client and TCP port:

```powershell
$env:DATABASE_URL = "postgresql+asyncpg://botuser:CHANGE_ME@localhost:5432/cloudbot"
.\scripts\dev_setup.ps1 -Mode postgres
```

`WinError 1225` means that no PostgreSQL service is listening on the selected
host and port; start PostgreSQL or switch to the SQLite URL. If PostgreSQL
reports `role/database does not exist`, create the user and databases shown by
`dev_setup.ps1`, then verify the username, password, host, port, and database
name in the URL.

To run the PostgreSQL tests safely, point `TEST_DATABASE_URL` at the separate
test database. The script refuses to run when it equals `DATABASE_URL`:

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://botuser:CHANGE_ME@localhost:5432/cloudbot_test"
.\scripts\run_tests_pg.ps1
```

## Run

```powershell
python -m bot.main
```

Send `/ping` to the bot; it replies `pong`.

## Deploy on Render (free, experimental)

For a new service, push the repository to GitHub, then choose **New > Blueprint**
in the Render dashboard and select the repository. The root `render.yaml` defines
the web service and its `/health` check. Enter `BOT_TOKEN` and `DATABASE_URL` in
Render. Use a PostgreSQL database in the same region if using its internal URL.
The service reads the Python version from `.python-version`.

For an existing Render service or a manual setup, use the settings below.

Build Command:

```text
pip install -r requirements.txt
```

Start Command:

```text
python -m bot.preflight && alembic upgrade head && python -m bot.main
```

Set these environment variables: `BOT_TOKEN`, `DATABASE_URL`,
`PYTHON_VERSION` (the same value as `.python-version`), and `LOG_LEVEL`.
Render sets `PORT` itself.

Troubleshooting: `Connect call failed ('127.0.0.1', 5432)` means
`DATABASE_URL` points to localhost. Use the Internal Database URL from the
Render Postgres page; the region must match the service. Edit environment
variables under **Environment** in the dashboard, then choose **Save, rebuild,
and deploy**.

The free web service sleeps after 15 minutes without inbound HTTP. An external
request to `/health` every 5 minutes may help, but this is unsupported. The
disk is ephemeral, so SQLite data is lost; use an external PostgreSQL database.
Free Render PostgreSQL is small and expires.
