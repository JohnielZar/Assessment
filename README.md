# ASSESSIFY

**AI-powered assessment and learning analytics system for DepEd teachers.**

ASSESSIFY is a web platform for preparing assessments, administering online examinations, checking answers automatically, analysing test quality, and finding the competencies learners still need help with. It is built around three ideas:

1. **TOS-based assessment design.** Build a Table of Specifications from learning competencies, instructional time and revised Bloom's levels. Then generate or select items that match it.
2. **Psychometric item analysis.** After an examination it reports difficulty index, discrimination index (upper/lower 27%), distractor analysis, KR-20 and score distribution, with sample-size warnings.
3. **Competency-based intervention.** It computes mastery per learner and competency and drafts remediation, reinforcement and enrichment recommendations. Learners see them only after a teacher approves them.

The core system works without any paid AI service: a built-in template engine generates items when no AI provider key is configured.

> **Curriculum note:** the demonstration competencies are *illustrative* and are not official DepEd learning competencies. Teachers enter or import official references and verify each competency. Generated questions are drafts for teacher review and are never presented as officially validated.

---

## Features

| Area | What you can do |
|---|---|
| Roles | System administrator, school administrator, teacher, learner. Permissions are enforced by the API and editable per role. |
| Classes & learners | Sections, classes, enrolment, learner profiles, CSV/Excel import, portal accounts with temporary passwords. Grade levels from Kindergarten to Grade 12. |
| Curriculum | Grade levels, subjects, curriculum versions, learning competencies (verify, archive, import). |
| Question bank | 11 formats: multiple choice, true/false, identification, matching, fill-in-the-blanks, enumeration, short answer, essay, problem solving, situational, HOTS. Includes images, rubrics, tags, import/export, usage history and duplication. |
| AI assessment generator | Set grade, subject, quarter, competencies, count, difficulty mix, formats, language, duration and points. You can edit, regenerate, approve or reject each item, then save to the bank or to a new assessment. |
| TOS generator | Allocation by instructional time or weights across Bloom's levels, with reconciliation checks. Export to PDF and Excel. Shows coverage against an assessment. |
| Examinations | Schedules, time limits, attempt limits, passing score, question and option shuffling, class or individual assignment, preview, publish, unpublish, archive and result release. |
| Learner exam interface | Server-side deadline, autosave with offline backup, flags, question navigator, safe refresh/resume and single submission. |
| Grading | Auto-grading of objective formats. Teacher review for short answers, rubric grading for essays, optional AI suggestions (never final without the teacher), regrading and an audit trail. |
| Item analysis | Difficulty, discrimination, distractors, KR-20, mean/median/SD and distributions. Small-sample and pending-grading warnings. |
| Learning analytics | Class, learner and competency mastery, trends, learners who may need support (configurable criteria), and teacher-reviewed recommendations. |
| Reports | Exam results, item analysis, assessment summary, TOS, class performance, competency mastery, interventions, learner report and school summary. Formats: **PDF, Excel, CSV** and a print view. |
| AI teaching assistant | Quizzes, variations, improvements, HOTS items, distractors, explanations, remediation and enrichment activities, rubrics, result analysis and interventions, all with contextual prompts. |
| Security | bcrypt, httpOnly sessions, CSRF tokens, rate limiting, lockout, audit log, upload sniffing, encrypted AI keys, account deactivation. See [docs/SECURITY_NOTES.md](docs/SECURITY_NOTES.md). |

## Technology

- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, Pydantic 2, reportlab (PDF), openpyxl (Excel), httpx (AI providers)
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, React Router, Recharts, lucide icons
- **Tests:** pytest, Vitest and Testing Library, Playwright (end-to-end)
- **Deployment:** Docker Compose (PostgreSQL, API, and nginx serving the web client)

## Quick start (Docker)

```bash
cp .env.example .env
```

Edit `.env` and set at least `POSTGRES_PASSWORD` and `SECRET_KEY`. Then start the stack with demonstration data:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
```

Open <http://localhost:8080>. For a production-style start without demo data, use `docker compose up -d --build`, then create an administrator (see the [installation guide](docs/INSTALLATION_GUIDE.md#creating-the-first-administrator)).

## Quick start (local development)

Requires Python 3.12+, Node 20+ and PostgreSQL 16.

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
cd backend && cp .env.example .env && .venv/bin/alembic upgrade head && .venv/bin/python -m app.cli seed
```

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend && npm install && npm run dev
```

Open <http://localhost:5173>. Vite forwards `/api` to the API on port 8000. API docs are at <http://localhost:8000/api/docs>.

## Demonstration accounts (local development only)

`python -m app.cli seed` (or `SEED_DEMO_DATA=true` in Docker) creates **fictional** demonstration data: one school, two teachers, two Grade 7 classes, 50 learners, illustrative competencies, 35 questions, 5 assessments with attempts and results. The seed command refuses to run when `ENVIRONMENT=production`.

| Role | Username | Password |
|---|---|---|
| System administrator | `admin` | `AdminDemo2026` |
| School administrator | `schooladmin` | `SchoolDemo2026` |
| Teacher | `teacher.reyes` or `teacher.santos` | `TeacherDemo2026` |
| Learner | LRN `999100000000` to `999100000049` | `StudentDemo2026` |

These passwords are public. Never load demonstration data into a server that holds real learner records.

## AI providers

AI is optional. Without a key, the **template engine** generates complete items for mathematics topics (integers, fractions, decimals, percent, ratio, linear equations) and for any pasted reference material. For other subjects it produces scaffold items for the teacher to complete.

To enable an AI provider, either:

- set `AI_PROVIDER` and the matching key (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`) in `.env`, or
- sign in as the system administrator and open **System Settings → AI providers**. Choose the provider and model, paste the key (stored encrypted with `SECRET_KEY`) and press **Test connection**.

Only curriculum content (competencies, reference text, question text) is sent to a provider. Learner names, LRNs and answers are never included. If a provider fails, generation falls back to the template engine and says so.

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q
```

```bash
cd frontend && npm run typecheck && npm run lint && npm test
```

```bash
./scripts/e2e.sh
```

The end-to-end script recreates a throwaway `assessify_e2e` database, starts both servers on ports 8001 and 5174, and runs the Playwright workflow suite. Latest results are in [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

## Documentation

| Document | Contents |
|---|---|
| [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md) | Installation, configuration, migrations, administrators, backups, deployment |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Walkthrough for each role, item-analysis method, mastery criteria |
| [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) | Components, request flow, modules, AI layer, design decisions |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | All 37 tables, relationships, constraints and indexes |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Authentication, conventions and every endpoint with its permission |
| [docs/SECURITY_NOTES.md](docs/SECURITY_NOTES.md) | Security controls, Data Privacy Act 2012 considerations, AI data handling |
| [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) | Test suites, coverage and latest results |

## Repository layout

```
backend/            FastAPI application (app/), Alembic migrations, tests, Dockerfile
frontend/           React application (src/), unit tests, Playwright e2e/, nginx config, Dockerfile
scripts/e2e.sh      End-to-end test runner
docs/               Project documentation
docker-compose*.yml Container orchestration (base, development, proxy CA)
.env.example        Configuration template (copy to .env; never commit .env)
```

## Licence and data

The project is intended for school use. All bundled data is fictional. Operators remain responsible for complying with the Data Privacy Act of 2012 (RA 10173) and DepEd data-privacy policies when processing real learner information.
