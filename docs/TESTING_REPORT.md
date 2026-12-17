# Testing Report

**Date of run:** 16 December 2026
**Environment:** Linux container. Python 3.13.18, Node 22.23, PostgreSQL 16.15, Chromium via Playwright 1.63, Vitest 3.2.

Every number below comes from an actual run of the commands shown, against the final code.

## Summary

| Suite | Command | Result |
|---|---|---|
| Backend lint (ruff, incl. security rules `S`) | `cd backend && .venv/bin/ruff check app tests` | **Passed**, no findings |
| Backend tests (pytest, real PostgreSQL) | `cd backend && .venv/bin/python -m pytest --cov=app` | **117 passed**, 0 failed, 0 skipped. **73%** line coverage. |
| Frontend type check | `cd frontend && npm run typecheck` | **Passed**, 0 errors |
| Frontend lint (ESLint, React hooks rules) | `cd frontend && npm run lint` | **Passed**, 0 problems |
| Frontend unit and component tests (Vitest + Testing Library) | `cd frontend && npm test` | **41 passed** in 8 files |
| Production build | `cd frontend && npm run build` | **Succeeded** |
| End-to-end (Playwright, Chromium, real API + DB) | `./scripts/e2e.sh` | **6 passed** (≈18 s) |
| Container build and smoke test | `docker compose … build` / `up` | **Passed**. All 3 services healthy. Migrations and seed ran. SPA, deep links, health, login (staff and LRN), CSRF enforcement, PDF report, security headers and client-address logging verified through nginx. |

The only warning in the backend run is a deprecation notice from the Starlette test client (it suggests a newer HTTP client package). It does not affect the application.

## Backend tests (117)

The tests run against a dedicated PostgreSQL database (`assessify_test`), not SQLite, so constraints, `FOR UPDATE` locking and JSON behave as in production. Each test starts from an empty schema.

| File | Tests | What is covered |
|---|---:|---|
| `test_auth.py` | 17 | Login with username or LRN, httpOnly session and CSRF cookies, CSRF rejection, bearer tokens, generic and audited failures, lockout, deactivation, logout revocation, password change signing out other sessions, weak-password rejection, forgot/reset flow, forced password change, per-account and per-address rate limits (including a forged `X-Forwarded-For`), security headers, public privacy notice |
| `test_authorization.py` | 21 | Learners blocked from 9 staff areas, staff blocked from the learner portal, teacher vs administrator boundaries, school administrator limited to own school, teachers isolated from each other's assessments, learners and questions, learner isolation between attempts, unassigned learners cannot start, protected administrator permissions |
| `test_exam_flow.py` | 8 | Full lifecycle: publish → start → autosave → resume → submit → idempotent resubmission → no edits after submit → grading notification link → essay rubric grading (suggestion never finalizes) → final result → learner view. Also: override requires a reason, manual release hides results, attempt limits and closed windows, **server-side deadline auto-submission**, questions locked after attempts, learners see only approved recommendations in learner wording. |
| `test_content_api.py` | 20 | Question CRUD and validation, usage, export/import round-trip (JSON and CSV, including formula-like text), formula-injection neutralisation, uploads (disguised files rejected, cross-school access denied), generator template fallback and save, provider outage fallback, invalid requests, TOS compute/save/export, learner registration and bulk import, reports in PDF, Excel, CSV and JSON for every report type, class analytics with teacher review of recommendations |
| `test_item_analysis.py` | 4 | **Difficulty, discrimination and distractor statistics match a hand calculation**, results persisted, small samples withhold indices, distractor judgments and KR-20, open-ended items never auto-finalized |
| `test_integrity.py` | 8 | All 37 tables exist, **migrations match the models** (no drift), check constraints, LRN unique per school, duplicate enrolment rejected, attempt numbers unique, cascade rules, questions in use cannot be deleted |
| `test_ai_providers.py` | 9 | OpenAI, Anthropic and Gemini request and response shapes (with a mock transport, not live calls), clean error mapping, AI items used with per-item fallback, AI keys never returned, assistant never sends learner identities, all assistant tasks work without a key, tolerant JSON parsing |
| `test_units.py` | 30 | Password hashing (including passwords over 72 bytes), token hashing, secret encryption, rate-limiter window, TOS largest-remainder allocation (checked by hand), TOS reconciliation, grading for every objective format with partial credit, near-miss routing, text-matching variants, question validation, template generator output valid for **all 11 formats**, deterministic generation, duplicate detection, math engine distinct options, consistent word-problem answers and explanations, whole-word topic detection, natural competency phrasing, rubric totals, settings validation, CORS parsing, production configuration guards |

### Coverage by area

| Module | Line coverage |
|---|---:|
| `services/reports.py` | 97% |
| `services/ai/math_engine.py` | 98% |
| `core/config.py`, `core/permissions.py`, `core/rate_limit.py` | 99%, 100%, 95% |
| `services/grading.py` | 91% |
| `services/ai/templates.py` | 91% |
| `services/exams.py` | 90% |
| `services/analytics.py` | 90% |
| `core/security.py` | 89% |
| `services/tos.py` | 87% |
| `services/ai/providers.py` | 86% |
| `services/ai/generator.py` | 82% |
| `services/item_analysis.py` | 80% |
| **Overall** (`app/`, including seed and CLI) | **73%** |

Lower-coverage modules are mostly CRUD routes whose list, filter and update branches are exercised by the browser crawl and E2E run but not by dedicated API tests: `routes/classes.py` 42%, `routes/curriculum.py` 42%, `services/ai/assistant.py` 47% (narrative task variants), `routes/dashboard.py` 54%.

## Frontend tests (41)

| File | Tests | Covered behaviour |
|---|---:|---|
| `pages/student/ExamPage.test.tsx` | 5 | **Student exam interaction:** autosave of answers and flags, restoring unsent answers after a refresh, **exactly one submission** when the confirm button is pressed twice, finished-attempt state, answers kept on the device when offline |
| `components/exam/ResponseInput.test.tsx` | 6 | Response shapes sent to the API for multiple choice, true/false, fill-in-the-blanks and matching. Locked inputs. Blank answers counted as unanswered. |
| `pages/auth/LoginPage.test.tsx` | 5 | Required-field validation without a server call, server error message, sign-in and role redirect, privacy notice, forced password change |
| `components/questions/draft.test.ts` | 9 | **Question form validation** for every format (options, blanks, pairs, enumeration, rubric, points, unfinished AI scaffolds) and the payload sent to the API |
| `test/validation.test.ts` | 9 | **Form validation:** password policy, learner (LRN), assessment settings, user and school forms, TOS reconciliation and item numbering |
| `components/Markdown.test.tsx` | 2 | Safe Markdown rendering. HTML from model output is never injected. |
| `lib/auth.test.tsx` | 2 | Session handling: a 401 before sign-in keeps public data (regression test). An expired session clears all cached private data. |
| `lib/format.test.ts` | 3 | Number and percentage formatting (regression for whole numbers), mastery labels that do not rely on colour |

## End-to-end tests (6, Playwright)

`scripts/e2e.sh` recreates a throwaway database (`assessify_e2e`), applies migrations, loads demo data, starts the API (port 8001) and the web client (port 5174), and runs `frontend/e2e/critical-workflows.spec.ts` in Chromium through the real UI:

| # | Workflow | Result |
|---|---|---|
| 1 | **Administrator login** → system dashboard, user list | ✓ |
| 2 | **Teacher login** → **class creation** → **learner registration** with a portal account (temporary password captured) | ✓ |
| 3 | **Question creation** (multiple choice) → **TOS generation** (20 items from hours 6 and 4 gives 12 and 8) → saved | ✓ |
| 4 | **Assessment creation** → add questions from the bank → assign to the class → **examination publication** | ✓ |
| 5 | **Learner** signs in with LRN → changes temporary password → **takes the examination** → submits → **automatic grading** shows the score | ✓ |
| 6 | Teacher sees the graded result → **item analysis** (with the small-sample warning) → **report generation** (PDF and Excel downloads) | ✓ |

## Additional verification

- **Browser crawl:** a Playwright script visited every navigation page as the system administrator, school administrator, teacher and learner on the seeded database and recorded console errors and failed requests. None were found, apart from the expected 401 on `/auth/me` before sign-in. Screenshots were reviewed for layout problems.
- **Docker:** images built from the Dockerfiles, `docker compose up` with demo data, all services healthy, verified through nginx on a non-default port.
- **Migrations:** `alembic upgrade head` and `downgrade base` run cleanly. `test_migrations_match_models` checks that the migration and the models do not drift.

## Defects found by testing and fixed

| Defect | Found by | Fix |
|---|---|---|
| Item analysis page crashed for non-multiple-choice items (`distractors` is null) | Browser crawl | Null-safe rendering, plus app-wide error boundaries |
| Whole numbers displayed without trailing zeros (100 → "1") | Visual review | Formatting fix with a regression test |
| Distractor effectiveness shown as 0% with a single examinee | Visual review | Judgments withheld below the minimum sample, with a test |
| Learners could see teacher-facing recommendation text and category | Review and test | Learner-specific wording. Only approved items shown. |
| Template generator mixed topics ("operations" matched "ratio"), awkward verb forms, mismatched model answers | Generated-output review | Whole-word topic detection, verb normalisation, consistent explanations, with tests |
| Forced password change ignored when already signed in on the login page | Component test | Redirect respects `must_change_password` |
| `CORS_ORIGINS` as a comma-separated list crashed startup | Docker verification | Accepts comma-separated or JSON lists, with a test |
| Grading notification linked to a non-existent page | Documentation review | Correct route, asserted in the lifecycle test |
| Any signed-in user could fetch another school's uploaded images | Security review | Scoped to the uploader's school (404 otherwise), with a test |
| Rate limiter trusted a client-supplied `X-Forwarded-For` | Security review | Uses the server-resolved address. nginx overwrites the header. Tested. |
| Per-address login limit would block a class signing in from one school network | Security review | Separate per-account (10/min) and per-address (120/min) limits, with `Retry-After` |
| CSV export escaping (`'-3 + 5`) survived re-import | Security review | Import removes the escape, with a round-trip test |
| The configured privacy notice was never displayed | Documentation review | Shown on the sign-in page and learner dashboard, with tests |
| A 401 before sign-in cleared the whole query cache, so public data on the sign-in page disappeared | Browser check after the fix above | The cache is cleared only when a signed-in session ends, with a regression test that fails on the old code |
| Tests would empty whatever database `DATABASE_URL` pointed to | Documentation review | Tests use `TEST_DATABASE_URL` only and refuse databases not named `*_test` |

## Not covered by automated tests

- **Live AI provider calls.** No API key was available. Adapters are tested with a mock HTTP transport that checks request and response formats. Configure a key and use **System Settings → AI providers → Test connection** to verify a live provider.
- **SMTP delivery** of password-reset e-mails. No mail server was available. The reset flow itself is tested.
- **Visual regression and accessibility audits** (for example, axe) are not automated. Pages were reviewed manually at desktop and mobile widths.
- **Load testing** was not performed.

## How to run everything

```bash
cd backend && .venv/bin/ruff check app tests && .venv/bin/python -m pytest -q
```

```bash
cd frontend && npm run typecheck && npm run lint && npm test && npm run build
```

```bash
./scripts/e2e.sh
```

The backend tests need an empty PostgreSQL database whose name ends in `_test`, given by `TEST_DATABASE_URL` (default `postgresql+psycopg://assessify:assessify_dev_pw@localhost:5432/assessify_test`). Every table is emptied between tests, so the suite ignores `DATABASE_URL` and refuses to run against any database not named `*_test`.
