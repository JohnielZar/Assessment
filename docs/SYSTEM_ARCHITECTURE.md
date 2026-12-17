# System Architecture

## Overview

ASSESSIFY is a three-tier web application:

```
 Browser (React SPA)
        │  HTTPS, same origin; session cookie + CSRF header
        ▼
 nginx ── serves /  (built SPA, security headers, gzip)
        └ proxies /api/ ─────────────▶  FastAPI application (uvicorn)
                                         │  SQLAlchemy 2 (psycopg 3)
                                         ▼
                                       PostgreSQL 16
                                         ▲
             optional HTTPS calls ◀──────┘  AI providers (OpenAI / Anthropic / Gemini)
                                            via the provider adapter layer
```

In development, Vite (port 5173) replaces nginx and proxies `/api` to uvicorn (port 8000).

| Layer | Technology | Responsibility |
|---|---|---|
| Web client | React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, React Router, Recharts | Role-specific pages, forms with client-side validation, charts with table views, exam-taking interface |
| Web server | nginx 1.27 | Static files, SPA fallback, `/api` reverse proxy, CSP and other headers |
| API | FastAPI, Pydantic 2 | REST endpoints, validation, authentication, RBAC and row-level access, business services |
| Persistence | PostgreSQL 16, SQLAlchemy 2, Alembic | 37 normalised tables, constraints, indexes, migrations |
| Files | Local volume (`uploads`) | Question images and reference documents, served only through the API |
| AI | httpx adapters and a built-in template engine | Item generation, regeneration, assistant tasks, optional essay-scoring suggestions |

## Backend structure (`backend/app`)

```
main.py              App factory, middleware (request id, security headers, structured request log),
                     error handlers, health endpoints, attempt-expiry background loop
cli.py               create-admin, bootstrap, seed, expire-attempts
seed.py              Fictional demonstration data
core/
  config.py          Pydantic settings from environment / .env, production guards
  security.py        bcrypt (SHA-256 prehash), session/CSRF tokens, Fernet encryption for stored AI keys
  permissions.py     Role and permission catalogue + defaults
  rate_limit.py      In-process sliding-window limiter (login, password reset, AI)
  logging.py         JSON-lines logging
db/session.py        Engine, SessionLocal, declarative Base
models/              core.py (users, roles, schools, sessions, audit, settings, notifications)
                     academic.py (grade levels, subjects, curriculum, competencies, sections, classes, learners)
                     assessment.py (questions, rubrics, blueprints/TOS, assessments, attempts, answers, results,
                     analysis, recommendations, attachments, reference materials, AI logs)
schemas/common.py    Shared Pydantic models
api/deps.py          Session/CSRF authentication, require_permission, require_role, helpers
api/routes/          One router per module (17 routers, 155 endpoints)
services/
  access.py          Row-level scoping: which classes, learners, questions, assessments a user may see or edit
  questions.py       Question validation per format, normalisation, option handling
  tos.py             Table of Specifications allocation (largest-remainder) and reconciliation
  exams.py           Availability, attempts, deadlines, autosave, submission, expiry
  grading.py         Auto-grading per format, partial credit, rubric scores, result recomputation
  item_analysis.py   Difficulty, discrimination, distractors, KR-20, descriptive statistics, warnings
  analytics.py       Competency mastery, learner and class analytics, intervention recommendations
  reports.py         Report builders → JSON / PDF (reportlab) / Excel (openpyxl) / CSV
  settings_service.py  Typed system settings with defaults
  audit.py           Audit log writer
  ai/providers.py    Provider adapters, key resolution (env → encrypted DB), request logging
  ai/generator.py    Generation pipeline: plan → provider or templates → validate → de-duplicate
  ai/templates.py    Template engine: competency parsing, per-format item templates, rubrics
  ai/math_engine.py  Computed mathematics items with worked solutions and plausible distractors
  ai/assistant.py    AI Teaching Assistant tasks with template fallbacks
```

### Request lifecycle

1. The middleware assigns an `X-Request-ID` and adds security headers. API responses get `Cache-Control: no-store` and a restrictive CSP.
2. `get_current_session` reads the `assessify_session` cookie (or `Authorization: Bearer` for API clients) and checks it against `user_sessions` (hashed token, expiry, revocation). For cookie-authenticated **unsafe** methods it requires an `X-CSRF-Token` header matching the session's CSRF hash (double-submit token bound to the session).
3. `get_active_user` rejects deactivated accounts. It also blocks every route except password change when `must_change_password` is set.
4. Route dependencies `require_permission(...)` / `require_role(...)` enforce RBAC. Services in `access.py` enforce **row-level** rules: teachers see their own classes, learners and assessments, school administrators see their school, learners see only their own attempts.
5. Business logic runs in services. Changes are recorded with `audit(...)` and committed once per request.
6. Errors map to consistent JSON: `422 {detail, errors[]}`, `409` for integrity conflicts, `500 {detail, request_id}` without stack traces.

### Background work

`main.lifespan` starts a loop that runs `expire_overdue` every minute and submits attempts whose deadline passed (for example, when a learner closed the browser). Attempts are also expired lazily whenever a learner opens their exam list. The loop is disabled in `ENVIRONMENT=test`.

## Key domain flows

### Assessment design

```
Competencies (verified by teacher) ──▶ TOS blueprint (hours or weights × Bloom levels → item counts)
          │                                         │
          ▼                                         ▼
 AI generator / template engine ──▶ draft items ──▶ teacher edits / regenerates / approves / rejects
                                                    │
                                                    ▼
                                    Question bank ◀──▶ Assessment (items, points, order, settings)
                                                    │
                                                    ▼
                         Assignment (class or individual learners, window, attempts) ──▶ Publish
```

- **TOS allocation** uses the largest-remainder method. Item counts always reconcile with the total, per competency and per cognitive level, and `/tos/validate` reports any mismatch. `/tos/{id}/coverage` compares a blueprint with the items in an assessment.
- **Generation** never invents competencies. It uses the competencies, reference text and settings the teacher supplies. Every generated item is marked with its source (AI provider or template) and carries review warnings. Nothing is saved until the teacher approves it, and saved questions keep `source = ai | template` for transparency.

### Examination and grading

```
start ─▶ attempt (deadline = min(start + time limit, window end), shuffled order stored)
       ─▶ autosave (PUT answers; rejected after deadline + grace) ─▶ submit (idempotent)
       ─▶ auto-grade objective items ─▶ status graded | needs_review
       ─▶ teacher grades open items (rubric; optional suggestion) ─▶ finalize ─▶ release results
```

- The **server is the source of truth for time**. The client timer is a display, and the server rejects late answers and submits expired attempts.
- **Submission is idempotent.** The attempt row is locked (`SELECT … FOR UPDATE`), so a second or concurrent submit returns the already-submitted attempt. Starting while an attempt is in progress resumes it, and a unique constraint on (assessment, learner, attempt number) prevents duplicates.
- **Grading is auditable.** Each answer stores the auto score, any suggested score (`ai_suggested_score`), the teacher score, who graded it and when. A regrade recomputes from stored responses. Subjective items are never finalized without a teacher.

### Analytics

- **Item analysis** (`services/item_analysis.py`): the method is described in the [user guide](USER_GUIDE.md#item-analysis-method). Each time the owning teacher opens the analysis, the per-item results are stored in `item_analysis_results` (with the examinee count and time computed). Reports recompute without storing.
- **Competency mastery**: the percentage of points earned per competency, per learner and class, compared against configurable thresholds (mastery 75%, developing 50%, enrichment 90%, at least 2 items). Labels are neutral: *Mastered*, *Developing*, *Needs additional support*.
- **Interventions**: the system drafts `remediation`, `reinforcement` (class-level) and `enrichment` recommendations with the evidence that triggered them, in status `pending_review`. Only teacher-approved items are shown to learners, using learner-friendly wording without the teacher-facing evidence.

## AI integration layer

```
              ┌──────── get_provider(db) ────────┐
request ──▶   │ configured provider + key?       │── yes ─▶ Provider adapter (OpenAI | Anthropic | Gemini)
              │ (env key first, then encrypted   │            │ JSON-mode prompt, timeout, error mapping
              │  key from system_settings)       │            ▼
              └───────────── no ─────────────────┘      parse + validate each item
                                │                           │ invalid / failure
                                ▼                           ▼
                        Template engine  ◀─────────── fallback (reported to the teacher)
```

- Adapters share one interface (`complete(system, prompt, json_mode, max_tokens)`). Adding a provider means adding one class to `_CLASSES`.
- **Data minimisation.** Prompts contain curriculum content, teacher-supplied reference text, question text and aggregate statistics. Learner names, LRNs and individual responses are never sent. The one exception is the optional essay-scoring suggestion, which sends the anonymous response text and only after an administrator enables `allow_ai_essay_assist`.
- Every provider call is logged in `ai_request_logs` with metadata only.

## Frontend structure (`frontend/src`)

```
App.tsx               Routes, role guards (RequireAuth), lazy-loaded pages, error boundaries
lib/api.ts            fetch wrapper: credentials, CSRF header from cookie, typed errors, downloads
lib/auth.tsx          Auth context (current user, permissions, login/logout)
lib/hooks.ts, format.ts, types.ts
components/ui         Buttons, inputs, selects, modals, tables, badges, alerts, empty/loading states
components/layout     Responsive sidebar and top bar, permission-aware navigation
components/charts     Chart frame with built-in table view, palette, tooltips
components/exam       Response inputs for each question format
components/questions  Question editor (all 11 formats), draft conversion
components/reports    Print-friendly report document
pages/…               One folder per module (21+ pages)
```

- **Server state** uses TanStack Query, with cache invalidation after changes.
- **Validation** runs on the client for immediate feedback and is enforced again by the API.
- **Exam page**: answers autosave about a second after the last change. Unsaved changes are kept in `localStorage` until the server confirms them, so they survive a refresh or a dropped connection. The page resumes from the server after a refresh, and a submit lock prevents double submission.
- **Charts** follow one palette and always offer a table view. Status colours are paired with text labels.

## Configuration and environments

| `ENVIRONMENT` | Behaviour |
|---|---|
| `development` | Defaults are permissive (HTTP cookies). The password-reset link is logged when SMTP is absent. Seeding is allowed. |
| `test` | Used by pytest and e2e. The background expiry loop is off. |
| `production` | Startup fails on insecure settings. Seeding is refused and reset links are never logged. |

All configuration comes from environment variables (see `.env.example`). Business settings (thresholds, AI provider, security policy) live in `system_settings` and are edited from the UI.

## Design decisions

- **Server-rendered PDFs and Excel files** (reportlab and openpyxl) make exports identical for every user and avoid browser-specific printing. A print view is also provided.
- **Cookie sessions** stored in the database (instead of JWTs) allow immediate revocation, a per-device session list and deactivation that takes effect at once.
- **A single PostgreSQL database** holds everything, including system settings and AI keys (encrypted), so a database backup plus the uploads volume and `.env` fully restores an installation.
- **The template engine is a first-class feature**, not a stub, so schools without AI budgets can still build TOS-aligned assessments.
