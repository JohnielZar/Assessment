# API Documentation

- **Base path:** `/api`. Behind nginx this is `http://<host>:8080/api`. In development it is `http://127.0.0.1:8000/api`.
- **Interactive documentation:** the live OpenAPI explorer at **`/api/docs`** (Swagger UI) and **`/api/redoc`**, generated from the running code. The machine-readable schema is at `/api/openapi.json`.

This document explains conventions and lists every endpoint with the permission it requires.

## Authentication

### Browser sessions (cookie + CSRF)

```http
POST /api/auth/login
Content-Type: application/json

{"identifier": "teacher.reyes", "password": "…"}
```

- `identifier` may be a username, an e-mail address, or, for learners, their LRN.
- On success the response body is `{user, csrf_token, expires_at}`, and two cookies are set:

| Cookie | Flags | Purpose |
|---|---|---|
| `assessify_session` | `HttpOnly`, `SameSite=Lax`, `Secure` when `COOKIE_SECURE=true` | Opaque session token. Only its SHA-256 hash is stored. |
| `assessify_csrf` | readable by JavaScript, `SameSite=Lax` | CSRF token for the same session |

Every **unsafe** request (`POST`, `PUT`, `PATCH`, `DELETE`) authenticated by cookie must send the CSRF token in a header:

```http
X-CSRF-Token: <value of the assessify_csrf cookie>
```

A missing or wrong token returns `403 Missing or invalid CSRF token.` `GET /api/auth/csrf` re-issues the token for the current session.

### API clients (bearer token)

Send `{"identifier": "...", "password": "...", "issue_bearer": true}` to receive `access_token` in the body (no cookies are set). Then call the API with `Authorization: Bearer <token>`. Bearer requests do not need a CSRF token. Revoke the token with `POST /api/auth/logout` or from the session list.

### Session rules

- Sessions expire after `session_ttl_hours` (default 12). They can be listed and revoked by their owner (`GET/DELETE /api/auth/sessions`), and are revoked when the password changes.
- After 5 wrong passwords (configurable) the account is locked for 15 minutes (`423`).
- Deactivated accounts receive `401`/`403`.
- Accounts flagged `must_change_password` (new accounts, administrator resets) can call only `/auth/me`, `/auth/change-password` and `/auth/logout` until they change it.

### Rate limits

Limits use a sliding one-minute window:

| Scope | Limit |
|---|---|
| Login, per account identifier | `RATE_LIMIT_LOGIN_PER_MINUTE` (10), in addition to the lockout after repeated failures |
| Login, per client address | `RATE_LIMIT_LOGIN_IP_PER_MINUTE` (120). Kept generous because a whole class often signs in from one school address. |
| Forgot password | 5 per minute |
| Reset password | 10 per minute |
| AI generation, regeneration, assistant | `RATE_LIMIT_AI_PER_MINUTE` (20) per user |

Exceeding a limit returns `429` with a `Retry-After` header.

## Conventions

- **JSON** everywhere except uploads (`multipart/form-data`) and report downloads.
- **Timestamps** are ISO 8601 in UTC (`2026-12-16T09:00:00+00:00`).
- **Lists** that can grow return `{items, total, page, page_size}`. Query with `?page=1&page_size=50` (maximum 200) plus filters such as `search`, `subject_id`, `grade_level_id`, `status` and `class_id`. See each endpoint in `/api/docs`.
- **Archiving.** Most "delete" operations archive (`POST …/archive`) so results remain intact.
- **Audit.** Every change is written to `audit_logs` with the actor, action, entity, details, address and request id.

### Errors

| Status | Meaning | Body |
|---|---|---|
| 400 | Business rule violated (for example, publishing an assessment without items) | `{"detail": "…"}` |
| 401 | Not signed in, or session expired | `{"detail": "Authentication required."}` |
| 403 | Signed in but not permitted, or CSRF failure | `{"detail": "…"}` |
| 404 | Not found **or not visible to you**. Records outside your scope return 404, so they cannot be probed. | `{"detail": "… not found."}` |
| 409 | Conflict: duplicate data, record still referenced, attempt already submitted, deadline passed | `{"detail": "…"}` |
| 413 / 415 | Upload too large / not an allowed file type | `{"detail": "…"}` |
| 422 | Validation failed | `{"detail": "field: message; …", "errors": [{"field": "…", "message": "…"}]}` |
| 423 | Account temporarily locked | `{"detail": "…"}` |
| 429 | Rate limited | `{"detail": "…"}` |
| 500 | Unexpected error (logged with request id, no stack trace returned) | `{"detail": "…", "request_id": "…"}` |

Every response carries `X-Request-ID`. Quote it when reporting a problem.

## Response formats

Learners send answers to `PUT /api/student/attempts/{id}/answers` (autosave) and `POST /api/student/attempts/{id}/submit`:

```json
{"answers": [{"question_id": 12, "response": {"option_id": 48}, "flagged": false}]}
```

| Question type | `response` shape | Scoring |
|---|---|---|
| `multiple_choice`, option-based `situational` / `hots` | `{"option_id": 48}` | Automatic |
| `true_false` | `{"value": true}` | Automatic |
| `identification` | `"photosynthesis"` | Automatic against accepted answers (case and accent insensitive by default). Near-misses go to the teacher. |
| `fill_blank` | `["7", "-3"]` (one per blank, in order) | Automatic, partial credit per blank |
| `matching` | `{"0": "Manila", "1": "Cebu"}` (left-item index → chosen right item) | Automatic, partial credit per pair |
| `enumeration` | `["mercury", "venus"]` | Automatic, partial credit, order-insensitive unless `ordered` |
| `short_answer` | `"text"` | Automatic if it matches an accepted answer, otherwise teacher review |
| `essay`, open `problem_solving` / `situational` / `hots` | `"text"` | Teacher (rubric), with optional suggestion |

Answer keys use the formats in `backend/app/services/questions.py` (module docstring). The question editor and importers produce them.

## Reports

```
GET /api/reports/types                          → available reports and their target kind
GET /api/reports/{code}/{target_id}?format=pdf|xlsx|csv|json
```

| `code` | Target | Contents |
|---|---|---|
| `exam_results` | assessment | Each learner's score, percentage, status and pass/fail, plus a summary (fully graded attempts) |
| `item_analysis` | assessment | Per-item p, D, labels, recommendation, flags and distractor table, plus warnings |
| `assessment_summary` | assessment | Settings, items by type, difficulty and Bloom level, competency results |
| `tos` | blueprint | Table of Specifications with totals |
| `class_performance` | class | Learner averages and assessment results |
| `competency_mastery` | class | Mastery per competency and learner counts per level |
| `interventions` | class | Recommendations with status and teacher notes |
| `learner` | learner | One learner's results, competencies and approved recommendations |
| `school_summary` | school | School-level participation and performance (school administrators) |

Every report header includes the school, teacher, subject, grade level, section, title and reporting period where they apply. `json` returns `{title, meta, notes, sections: [{heading, columns, rows, note}]}`, which the web client uses for previews and the print view. Downloads set `Content-Disposition: attachment`.

## Example: build and publish an examination

```bash
# 1. Sign in and keep cookies
curl -c jar -b jar -H 'Content-Type: application/json' \
     -d '{"identifier":"teacher.reyes","password":"TeacherDemo2026"}' http://localhost:8080/api/auth/login
CSRF=$(awk '$6=="assessify_csrf"{print $7}' jar)

# 2. Create an assessment, add bank questions, assign to a class, publish
curl -b jar -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
     -d '{"title":"Integers Quiz","assessment_type":"quiz","subject_id":1,"grade_level_id":8,"quarter":1,
          "duration_minutes":30,"passing_percentage":75}' http://localhost:8080/api/assessments
curl -b jar -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
     -d '{"question_ids":[1,2,3]}' http://localhost:8080/api/assessments/6/items
curl -b jar -H "X-CSRF-Token: $CSRF" -H 'Content-Type: application/json' \
     -d '{"class_id":1}' http://localhost:8080/api/assessments/6/assignments
curl -b jar -H "X-CSRF-Token: $CSRF" -X POST http://localhost:8080/api/assessments/6/publish
```

Field names and optional settings (shuffling, attempts, availability window, result release) are listed in `/api/docs`.

## Endpoints

The **Access** column shows the permission required by the route. "`a` or `b`" means either is enough, and "`a` and `b`" means both are needed. Default role grants are listed below and can be changed by a system administrator.

\* *Signed in:* any signed-in user may call the endpoint, and the handler applies role and row-level checks. Examples: teachers see only their own classes, learners and assessments. School administrators see their school. Learners see only their own records. `/dashboard/admin` and `/analytics/system` are for system administrators only. `/users/{id}/reset-password` is allowed for user managers and, for learner accounts, for staff with `students.manage` in the same school.

### Health

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/health` | Public | Health |
| GET | `/api/health/ready` | Public | Ready |

### Authentication

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/api/auth/login` | Public | Login |
| POST | `/api/auth/logout` | Signed in* | Logout |
| GET | `/api/auth/me` | Signed in* | Me |
| GET | `/api/auth/csrf` | Signed in* | Rotate the CSRF token for the current cookie session (e.g. after a page reload). |
| PUT | `/api/auth/profile` | Signed in* | Update Profile |
| POST | `/api/auth/change-password` | Signed in* | Change Password |
| POST | `/api/auth/forgot-password` | Public | Forgot Password |
| POST | `/api/auth/reset-password` | Public | Reset Password |
| GET | `/api/auth/sessions` | Signed in* | List Sessions |
| DELETE | `/api/auth/sessions/{session_id}` | Signed in* | Revoke Session |

### User management

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/users` | `users.manage` or `users.manage_school` | List Users |
| POST | `/api/users` | `users.manage` or `users.manage_school` | Create User |
| GET | `/api/users/{user_id}` | `users.manage` or `users.manage_school` | Get User |
| PUT | `/api/users/{user_id}` | `users.manage` or `users.manage_school` | Update User |
| POST | `/api/users/{user_id}/deactivate` | `users.manage` or `users.manage_school` | Deactivate User |
| POST | `/api/users/{user_id}/activate` | `users.manage` or `users.manage_school` | Activate User |
| POST | `/api/users/{user_id}/reset-password` | Signed in* | Admin Reset Password |

### Administration

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/schools` | Signed in* | List Schools |
| POST | `/api/schools` | `schools.manage` | Create School |
| GET | `/api/schools/{school_id}` | Signed in* | Get School |
| PUT | `/api/schools/{school_id}` | `schools.manage` | Update School |
| GET | `/api/roles` | `users.manage` or `users.manage_school` | List Roles |
| GET | `/api/permissions` | `roles.manage` | List Permissions |
| PUT | `/api/roles/{role_id}/permissions` | `roles.manage` | Set Role Permissions |
| GET | `/api/audit-logs` | `audit.view` | List Audit Logs |
| GET | `/api/notifications` | Signed in* | List Notifications |
| POST | `/api/notifications/{notification_id}/read` | Signed in* | Mark Read |
| POST | `/api/notifications/read-all` | Signed in* | Mark All Read |

### System settings

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/settings` | `settings.manage` | Read Settings |
| GET | `/api/settings/notice` | Public | Platform name and data-privacy notice (shown on the sign-in page) |
| GET | `/api/settings/public` | Signed in* | Non-sensitive settings every signed-in user may read (thresholds shown in analytics UI). |
| PUT | `/api/settings/{key}` | `settings.manage` | Update Setting |
| GET | `/api/settings/ai/status` | `ai.configure` | Ai Status |
| PUT | `/api/settings/ai/keys` | `ai.configure` | Set Ai Key |
| POST | `/api/settings/ai/test` | `ai.configure` | Test Ai |

### Curriculum

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/grade-levels` | Signed in* | List Grade Levels |
| POST | `/api/grade-levels` | `curriculum.manage` | Create Grade Level |
| PUT | `/api/grade-levels/{gl_id}` | `curriculum.manage` | Update Grade Level |
| GET | `/api/subjects` | Signed in* | List Subjects |
| POST | `/api/subjects` | `curriculum.manage` | Create Subject |
| PUT | `/api/subjects/{subject_id}` | `curriculum.manage` | Update Subject |
| GET | `/api/curriculum-versions` | Signed in* | List Versions |
| POST | `/api/curriculum-versions` | `curriculum.manage` | Create Version |
| PUT | `/api/curriculum-versions/{version_id}` | `curriculum.manage` | Update Version |
| GET | `/api/competencies` | Signed in* | List Competencies |
| POST | `/api/competencies` | `competencies.manage` | Create Competency |
| PUT | `/api/competencies/{cid}` | `competencies.manage` | Update Competency |
| POST | `/api/competencies/{cid}/verify` | `competencies.manage` | Verify Competency |
| POST | `/api/competencies/{cid}/archive` | `competencies.manage` | Archive Competency |
| POST | `/api/competencies/import` | `competencies.manage` | CSV columns: subject_code, grade_code, quarter, code, description, source_reference |

### Classes and sections

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/sections` | Signed in* | List Sections |
| POST | `/api/sections` | `sections.manage` or `classes.manage` | Create Section |
| PUT | `/api/sections/{section_id}` | `sections.manage` or `classes.manage` | Update Section |
| POST | `/api/sections/{section_id}/archive` | `sections.manage` or `classes.manage` | Archive Section |
| GET | `/api/classes` | Signed in* | List Classes |
| POST | `/api/classes` | `classes.manage` | Create Class |
| GET | `/api/classes/{class_id}` | Signed in* | Get Class Detail |
| PUT | `/api/classes/{class_id}` | `classes.manage` | Update Class |
| POST | `/api/classes/{class_id}/archive` | `classes.manage` | Archive Class |
| GET | `/api/classes/{class_id}/students` | Signed in* | Class Roster |
| POST | `/api/classes/{class_id}/students` | `classes.manage` | Enroll Students |
| DELETE | `/api/classes/{class_id}/students/{student_id}` | `classes.manage` | Unenroll Student |
| GET | `/api/teachers` | Signed in* | List Teachers |

### Learner management

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/learners` | Signed in* | List Learners |
| POST | `/api/learners` | `students.manage` | Create Learner |
| GET | `/api/learners/{student_id}` | Signed in* | Get Learner |
| PUT | `/api/learners/{student_id}` | `students.manage` | Update Learner |
| POST | `/api/learners/{student_id}/archive` | `students.manage` | Archive Learner |
| POST | `/api/learners/{student_id}/account` | `students.manage` | Create Learner Account |
| GET | `/api/learners/{student_id}/performance` | Signed in* | Learner Performance |
| GET | `/api/learners/{student_id}/attempts` | Signed in* | Learner Attempts |
| POST | `/api/learners/import` | `students.manage` | Columns: lrn, last_name, first_name, middle_name, sex (M/F), grade_code (K, G1 ... G12). |
| GET | `/api/learners/import/template` | `students.manage` | Import Template |

### Question bank

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/questions` | `questions.manage` | List Questions |
| POST | `/api/questions` | `questions.manage` | Create |
| GET | `/api/questions/tags` | `questions.manage` | List Tags |
| GET | `/api/questions/export` | `questions.manage` | Export Questions |
| POST | `/api/questions/import` | `questions.manage` | Import Questions |
| GET | `/api/questions/{question_id}` | `questions.manage` | Get One |
| PUT | `/api/questions/{question_id}` | `questions.manage` | Update |
| POST | `/api/questions/{question_id}/archive` | `questions.manage` | Archive |
| POST | `/api/questions/{question_id}/duplicate` | `questions.manage` | Duplicate |
| GET | `/api/questions/{question_id}/usage` | `questions.manage` | Usage |
| GET | `/api/rubrics` | `questions.manage` | List Rubrics |
| POST | `/api/rubrics` | `questions.manage` | Create Rubric |
| PUT | `/api/rubrics/{rubric_id}` | `questions.manage` | Update Rubric |
| DELETE | `/api/rubrics/{rubric_id}` | `questions.manage` | Delete Rubric |

### Table of Specifications

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/api/tos/compute` | `tos.manage` | Stateless calculation used by the TOS editor before saving. |
| POST | `/api/tos/validate` | `tos.manage` | Validate |
| GET | `/api/tos` | `tos.manage` | List Blueprints |
| POST | `/api/tos` | `tos.manage` | Create Blueprint |
| GET | `/api/tos/{bp_id}` | `tos.manage` | Get One |
| PUT | `/api/tos/{bp_id}` | `tos.manage` | Update Blueprint |
| DELETE | `/api/tos/{bp_id}` | `tos.manage` | Delete Blueprint |
| GET | `/api/tos/{bp_id}/coverage` | `tos.manage` | Compare a TOS plan with the actual items of an assessment (by competency and cognitive level). |

### AI generation and assistant

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/ai/status` | `ai.use` | Status For Teacher |
| POST | `/api/ai/generate` | `ai.use` | Generate |
| POST | `/api/ai/regenerate` | `ai.use` | Regenerate |
| POST | `/api/ai/save` | `ai.use` and `questions.manage` | Save teacher-approved generated items to the question bank (and optionally as a draft assessment). |
| GET | `/api/ai/assistant/tasks` | `ai.use` | Assistant Tasks |
| POST | `/api/ai/assistant` | `ai.use` | Assistant |

### Assessment management

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/assessments` | Signed in* | List Assessments |
| POST | `/api/assessments` | `assessments.manage` | Create Assessment |
| GET | `/api/assessments/{assessment_id}` | Signed in* | Get Detail |
| PUT | `/api/assessments/{assessment_id}` | `assessments.manage` | Update Assessment |
| POST | `/api/assessments/{assessment_id}/items` | `assessments.manage` | Add Items |
| PUT | `/api/assessments/{assessment_id}/items` | `assessments.manage` | Replace Items |
| DELETE | `/api/assessments/{assessment_id}/items/{question_id}` | `assessments.manage` | Remove Item |
| POST | `/api/assessments/{assessment_id}/publish` | `assessments.manage` | Publish |
| POST | `/api/assessments/{assessment_id}/unpublish` | `assessments.manage` | Unpublish |
| POST | `/api/assessments/{assessment_id}/archive` | `assessments.manage` | Archive |
| POST | `/api/assessments/{assessment_id}/duplicate` | `assessments.manage` | Duplicate |
| GET | `/api/assessments/{assessment_id}/preview` | Signed in* | Teacher preview: the learner view plus answer keys and explanations. |
| POST | `/api/assessments/{assessment_id}/assignments` | `assessments.manage` | Create Assignment |
| PUT | `/api/assessments/assignments/{assignment_id}` | `assessments.manage` | Update Assignment |
| DELETE | `/api/assessments/assignments/{assignment_id}` | `assessments.manage` | Delete Assignment |
| POST | `/api/assessments/{assessment_id}/release-results` | `assessments.manage` | Release Results |
| GET | `/api/assessments/{assessment_id}/results` | Signed in* | Results |

### Learner portal

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/student/dashboard` | `exams.take` | Dashboard |
| GET | `/api/student/exams` | `exams.take` | My Exams |
| POST | `/api/student/exams/{assessment_id}/start` | `exams.take` | Start |
| GET | `/api/student/attempts/{attempt_id}` | `exams.take` | Resume |
| PUT | `/api/student/attempts/{attempt_id}/answers` | `exams.take` | Autosave |
| POST | `/api/student/attempts/{attempt_id}/submit` | `exams.take` | Submit |
| GET | `/api/student/results` | `exams.take` | My Results |
| GET | `/api/student/results/{attempt_id}` | `exams.take` | Result Detail |
| GET | `/api/student/performance` | `exams.take` | My Performance |

### Grading

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/grading/queue` | `grading.manage` | Queue |
| GET | `/api/grading/attempts/{attempt_id}` | `grading.manage` | Attempt Detail |
| PUT | `/api/grading/answers/{answer_id}` | `grading.manage` | Grade Answer |
| POST | `/api/grading/answers/{answer_id}/suggest` | `grading.manage` | Store a scoring suggestion. It never becomes the final grade without the teacher's confirmation. |
| POST | `/api/grading/attempts/{attempt_id}/finalize` | `grading.manage` | Finalize |
| POST | `/api/grading/assessments/{assessment_id}/regrade` | `grading.manage` | Re-run automatic grading (e.g. after correcting an answer key). Teacher-graded answers are kept. |

### Analytics

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/analytics/item-analysis/{assessment_id}` | `analytics.view` or `analytics.school` | Item Analysis |
| GET | `/api/analytics/classes/{class_id}` | `analytics.view` or `analytics.school` | Class View |
| GET | `/api/analytics/learners/{student_id}` | `analytics.view` or `analytics.school` | Learner View |
| GET | `/api/analytics/overview` | `analytics.view` or `analytics.school` | Teacher: own classes. School admin: own school. System admin: any school (or all). |
| GET | `/api/analytics/assessments/{assessment_id}/competencies` | `analytics.view` or `analytics.school` | Assessment Competencies |
| GET | `/api/analytics/interventions` | `analytics.view` or `analytics.school` | List Interventions |
| POST | `/api/analytics/interventions` | `interventions.manage` | Create Manual |
| POST | `/api/analytics/classes/{class_id}/interventions/generate` | `interventions.manage` | Generate |
| PUT | `/api/analytics/interventions/{rec_id}` | `interventions.manage` | Review |
| GET | `/api/analytics/system` | Signed in* | System Stats |

### Reports

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/reports/types` | `reports.generate` or `reports.school` | Types |
| GET | `/api/reports/{report}/{target_id}` | `reports.generate` or `reports.school` | Generate |

### Dashboard

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/dashboard/teacher` | Signed in* | Teacher Dashboard |
| GET | `/api/dashboard/school` | Signed in* | School Dashboard |
| GET | `/api/dashboard/admin` | Signed in* | Admin Dashboard |
| GET | `/api/dashboard` | Signed in* | Tell the frontend which dashboard to load for the current role. |

### Files and reference materials

| Method | Path | Access | Description |
|---|---|---|---|
| POST | `/api/files/images` | `questions.manage` | Upload Image |
| GET | `/api/files/{attachment_id}` | Signed in* | Get File |
| GET | `/api/reference-materials` | `ai.use` or `questions.manage` | List References |
| POST | `/api/reference-materials` | `ai.use` or `questions.manage` | Create Reference Text |
| POST | `/api/reference-materials/upload` | `ai.use` or `questions.manage` | Upload Reference |
| GET | `/api/reference-materials/{ref_id}` | Signed in* | Get Reference |
| DELETE | `/api/reference-materials/{ref_id}` | Signed in* | Delete Reference |

## Default role permissions

| Permission | System admin | School admin | Teacher | Learner |
|---|:-:|:-:|:-:|:-:|
| `users.manage`: Create, update and deactivate any user account | ✓ |  |  |  |
| `users.manage_school`: Manage teacher and learner accounts within own school | ✓ | ✓ |  |  |
| `roles.manage`: Edit role-permission assignments | ✓ |  |  |  |
| `schools.manage`: Create and edit schools | ✓ |  |  |  |
| `settings.manage`: Change system settings | ✓ |  |  |  |
| `ai.configure`: Configure AI providers and keys | ✓ |  |  |  |
| `audit.view`: View audit logs | ✓ | ✓ |  |  |
| `curriculum.manage`: Manage grade levels, subjects and curriculum versions | ✓ |  |  |  |
| `competencies.manage`: Create and verify learning competencies | ✓ | ✓ | ✓ |  |
| `sections.manage`: Manage sections | ✓ | ✓ |  |  |
| `classes.manage`: Manage classes and enrollments | ✓ | ✓ | ✓ |  |
| `students.manage`: Register and manage learners | ✓ | ✓ | ✓ |  |
| `questions.manage`: Manage the question bank | ✓ |  | ✓ |  |
| `tos.manage`: Create tables of specifications | ✓ |  | ✓ |  |
| `assessments.manage`: Create, publish and assign assessments | ✓ |  | ✓ |  |
| `grading.manage`: Grade examination attempts | ✓ |  | ✓ |  |
| `analytics.view`: View analytics for own classes | ✓ | ✓ | ✓ |  |
| `analytics.school`: View school-wide analytics | ✓ | ✓ |  |  |
| `reports.generate`: Generate reports for own classes | ✓ | ✓ | ✓ |  |
| `reports.school`: Generate consolidated school reports | ✓ | ✓ |  |  |
| `interventions.manage`: Review intervention recommendations | ✓ | ✓ | ✓ |  |
| `ai.use`: Use AI generation and the AI teaching assistant | ✓ | ✓ | ✓ |  |
| `exams.take`: Take assigned examinations |  |  |  | ✓ |
| `results.view_own`: View own released results |  |  |  | ✓ |

The system administrator always keeps `users.manage`, `roles.manage` and `settings.manage` to prevent lock-out.
