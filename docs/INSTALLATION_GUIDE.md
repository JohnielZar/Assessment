# Installation Guide

This guide covers three ways to run ASSESSIFY:

- **A. Docker Compose:** recommended for servers and quick trials.
- **B. Local development:** separate API and Vite servers.
- **C. Production deployment:** checklist and hardening.

It also covers migrations, creating administrators, AI configuration and backups.

---

## Requirements

| Option | Software |
|---|---|
| Docker | Docker Engine 24+ with Compose v2 (`docker compose`) |
| Local | Python 3.12 or 3.13, Node.js 20 or 22, PostgreSQL 16 |

Hardware for a single school (about 1,500 learners): 2 vCPU, 4 GB RAM and 20 GB disk is comfortable.

---

## A. Docker Compose

1. Create the configuration file:

   ```bash
   cp .env.example .env
   ```

2. Edit `.env`:
   - `POSTGRES_PASSWORD`: a long random password.
   - `SECRET_KEY`: generate one with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. It signs nothing visible to users, but it **encrypts AI provider keys stored from the Settings page**, so keep it stable and backed up.
   - `HTTP_PORT`: the host port for the web client (default 8080).
   - `FRONTEND_BASE_URL`: the address users type, used in password-reset links.

3. Start the stack.

   With **demonstration data** (development and trials only):

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
   ```

   Without demonstration data:

   ```bash
   docker compose up -d --build
   ```

4. Open `http://localhost:8080` (or your `HTTP_PORT`).

What happens on start:

| Service | Image | Notes |
|---|---|---|
| `db` | postgres:16-alpine | Data in the `pgdata` volume. Health-checked with `pg_isready`. |
| `backend` | built from `backend/Dockerfile` | Runs as a non-root user. The entrypoint runs `alembic upgrade head`, and `python -m app.cli seed` when `SEED_DEMO_DATA=true`. Uploads go to the `uploads` volume. |
| `frontend` | built from `frontend/Dockerfile` | nginx serves the built React app, proxies `/api/` to the backend and adds security headers. |

Useful commands:

```bash
docker compose logs -f backend
```

```bash
docker compose exec backend python -m app.cli create-admin --username admin2 --full-name "Second Admin"
```

```bash
docker compose down
```

`docker compose down -v` also **deletes the database and uploads volumes**.

### Windows PC (GitHub Desktop, VS Code, Docker Desktop)

1. Install **Docker Desktop** (accept the WSL 2 option), start it, and wait until it shows *Engine running*.
2. In **GitHub Desktop**: *File → Clone repository*, pick `JohnielZar/Assessment`, choose a folder, then *Clone*.
3. *Repository → Open in Visual Studio Code*, then open a terminal in VS Code (*Terminal → New Terminal*).
4. Create the configuration file and open it:

   ```powershell
   Copy-Item .env.example .env
   ```

   In `.env`, replace `POSTGRES_PASSWORD` and `SECRET_KEY` with long random values (any 40+ random letters and digits), then save.
5. Start everything with demonstration data. The first build downloads and installs everything, so it takes several minutes:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
   ```

6. Open <http://localhost:8080> and sign in, for example as `teacher.reyes` / `TeacherDemo2026`.

Day to day:

| Task | Command (in the project folder) |
|---|---|
| Stop (data is kept) | `docker compose down` |
| Start again | `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d` |
| After pulling new code in GitHub Desktop | the start command with `--build` added |
| See the API log | `docker compose logs -f backend` |
| Start over with fresh demo data | `docker compose down -v`, then the start command (this **deletes** the database) |

The development setup also makes the API available at `http://localhost:8000/api/docs` and the database at `localhost:5433` (for pgAdmin or VS Code database tools: user and database `assessify`, password from `.env`). Both are reachable from your PC only. If port 8080 is taken, change `HTTP_PORT` in `.env`.

### Building behind a TLS-inspecting proxy

Some school and office networks intercept HTTPS, so `pip install` and `npm ci` fail with certificate errors during the build. Pass the proxy's CA bundle as a BuildKit secret. It is used only for downloads and is not copied into the images:

```bash
CA_BUNDLE=/path/to/ca-bundle.pem docker compose -f docker-compose.yml -f docker-compose.ca.yml build
```

---

## B. Local development

### 1. Database

```bash
sudo -u postgres psql -c "CREATE ROLE assessify LOGIN PASSWORD 'choose-a-password';"
```

```bash
sudo -u postgres psql -c "CREATE DATABASE assessify OWNER assessify;"
```

For the backend test suite, also create `assessify_test` with the same owner. The tests read `TEST_DATABASE_URL` and refuse to run against a database whose name does not end in `_test`:

```bash
sudo -u postgres psql -c "CREATE DATABASE assessify_test OWNER assessify;"
```

### 2. Backend

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
cd backend && cp .env.example .env
```

In `backend/.env`, set `DATABASE_URL=postgresql+psycopg://assessify:<password>@localhost:5432/assessify` and a `SECRET_KEY`. Then:

```bash
cd backend && .venv/bin/alembic upgrade head
```

```bash
cd backend && .venv/bin/python -m app.cli seed
```

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/health`. Readiness (checks the database): `/api/health/ready`.
- Interactive API documentation: `http://127.0.0.1:8000/api/docs`.

### 3. Frontend

```bash
cd frontend && npm install && npm run dev
```

Open `http://localhost:5173`. Requests to `/api` are proxied to `http://127.0.0.1:8000`. To use a different target, set `VITE_API_PROXY`.

---

## Database migrations

Migrations live in `backend/alembic/versions`. `0001_initial_schema` creates all 37 tables, constraints and indexes.

| Task | Command (from `backend/`) |
|---|---|
| Apply all migrations | `.venv/bin/alembic upgrade head` |
| Show current revision | `.venv/bin/alembic current` |
| Roll back one revision | `.venv/bin/alembic downgrade -1` |
| Create a new migration after changing models | `.venv/bin/alembic revision --autogenerate -m "describe change"`, then review the generated file |

Alembic reads the database address from `DATABASE_URL`. In Docker, migrations run automatically on every backend start. Set `RUN_MIGRATIONS=false` to disable this.

## Creating the first administrator

On a fresh installation without demonstration data, create a system administrator:

```bash
cd backend && .venv/bin/python -m app.cli create-admin --username admin --full-name "System Administrator" --email admin@your-school.example
```

The command prompts for the password twice. Passwords need 8 to 128 characters with letters and digits. For unattended setups, put the password in an environment variable and pass its **name** with `--password-env`:

```bash
cd backend && ADMIN_PW='...' .venv/bin/python -m app.cli create-admin --username admin --full-name "System Administrator" --password-env ADMIN_PW
```

In Docker, prefix the command with `docker compose exec backend`.

The administrator then signs in and:

1. Creates the school under **Schools**.
2. Creates school administrators and teachers under **User Management**. Each new account gets a one-time temporary password and must change it at first sign-in.
3. Reviews **System Settings**: school year, passing percentage, item-analysis thresholds, mastery criteria, security and AI.

Other CLI commands:

| Command | Purpose |
|---|---|
| `python -m app.cli bootstrap` | Install roles, permissions, grade levels and default settings (the API also does this at start) |
| `python -m app.cli seed [--reset]` | Load or recreate demonstration data (refused when `ENVIRONMENT=production`) |
| `python -m app.cli expire-attempts` | Submit attempts whose deadline has passed (the API also runs this every minute) |

## Configuring AI providers

AI is optional. The template engine is always available.

**Option 1: environment.** Set these in `.env`, then restart the backend:

```
AI_PROVIDER=anthropic        # or openai, gemini, template
ANTHROPIC_API_KEY=...        # or OPENAI_API_KEY / GEMINI_API_KEY
```

**Option 2: Settings page.** Sign in as the system administrator and open **System Settings → AI providers**:

1. Choose the provider and model and set the temperature.
2. Paste the API key and save it. It is encrypted with a key derived from `SECRET_KEY` and is never returned by the API.
3. Press **Test connection**.
4. Optionally allow **AI essay assistance**. It is off by default. Even when it is on, suggestions require teacher approval.

Environment keys take precedence over stored keys. Every AI request is recorded in `ai_request_logs` (provider, purpose, status and duration, never the content), and usage is shown on the Settings page.

## Backups and restore

Back up **three things**:

1. **The database.**

   ```bash
   docker compose exec -T db pg_dump -U assessify -Fc assessify > assessify-$(date +%F).dump
   ```

   Restore into an empty database:

   ```bash
   docker compose exec -T db pg_restore -U assessify -d assessify --clean --if-exists < assessify-2026-12-16.dump
   ```

   Outside Docker, use `pg_dump`/`pg_restore` with `-h localhost`.

2. **Uploaded files** (question images and reference materials) in the `uploads` volume (`backend/uploads` locally):

   ```bash
   docker run --rm -v assessify_uploads:/data -v "$PWD":/backup alpine tar czf /backup/uploads-$(date +%F).tgz -C /data .
   ```

3. **The `.env` file**, especially `SECRET_KEY`. Without it, stored AI keys cannot be decrypted. Re-entering them fixes that, and nothing else depends on the key permanently.

Recommendations:

- Run daily automated backups and keep at least 30 days.
- Store one copy off the server, **encrypted**, because backups contain learner personal data.
- Test a restore every term.
- Delete backups according to the school's records-retention policy.

## C. Production deployment checklist

- [ ] `ENVIRONMENT=production`. The API refuses to start with a weak `SECRET_KEY`, `COOKIE_SECURE=false`, `DEBUG=true`, or the development database password.
- [ ] Serve over **HTTPS** with a reverse proxy or load balancer in front of the `frontend` service, and set `COOKIE_SECURE=true` (this also enables HSTS).
- [ ] `FRONTEND_BASE_URL` matches the public address. `CORS_ORIGINS` is only needed when the web client is served from a different origin than the API.
- [ ] Do **not** set `SEED_DEMO_DATA`. The seed command is refused in production anyway.
- [ ] Configure SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`) so password-reset e-mails are delivered. Without SMTP, self-service reset is unavailable in production, and an administrator (or, for learner accounts, their teacher) resets the password from **User Management**. In development only, the reset link is written to the server log.
- [ ] Run **one backend process**. The login rate limiter and the attempt-expiry loop are in-process. To scale out, put a shared rate limiter (for example at the reverse proxy) in front and keep the expiry loop on a single instance, or run `python -m app.cli expire-attempts` from cron.
- [ ] Backups as above. Restrict database access to the backend container.
- [ ] Ship logs (JSON lines on stdout) to your log store. Each request carries an `X-Request-ID`.
- [ ] Review role permissions under **System Settings → Roles & permissions**.
- [ ] Publish a privacy notice to learners and parents (see [SECURITY_NOTES.md](SECURITY_NOTES.md)).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `error parsing value for field "cors_origins"` | Use a comma-separated list (`a,b`) or a JSON list (`["a","b"]`). |
| Backend exits with "Refusing to start with insecure production configuration" | Read the logged `configuration problem` lines and fix each one. |
| `CERTIFICATE_VERIFY_FAILED` during `docker compose build` | Use `docker-compose.ca.yml` as described above. |
| `exec /usr/local/bin/docker-entrypoint.sh: no such file or directory` | The script was checked out with Windows line endings by an older copy of the repository. Pull the latest version (the Dockerfile now fixes this) and rebuild with `--build`. |
| `port is already allocated` | Another program uses that port. Change `HTTP_PORT`, `DEV_DB_PORT` (default 5433) or `DEV_API_PORT` (default 8000) in `.env`. |
| Login returns 429 | Too many sign-in attempts for one account (10 per minute) or from one address (120 per minute). Wait for the time in `Retry-After`. Accounts lock for 15 minutes after 5 failed passwords (configurable). |
| Item analysis shows warnings instead of indices | With fewer than 10 examinees (configurable) difficulty, discrimination, distractor judgments and KR-20 are withheld. From 10 to 29 they are shown with a caution. |
