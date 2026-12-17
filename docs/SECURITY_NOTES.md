# Security and Data Privacy Notes

ASSESSIFY processes personal information about minors: learner names, LRNs, responses and results. This document describes the controls built into the application, the operator's responsibilities, and how the design supports compliance with the **Data Privacy Act of 2012 (Republic Act No. 10173)** and its Implementing Rules. It is not legal advice. Schools should involve their Data Protection Officer (DPO).

## 1. Authentication

| Control | Implementation |
|---|---|
| Password storage | bcrypt (cost 12) over a SHA-256 prehash, so passwords longer than bcrypt's 72-byte limit are handled safely. Plain passwords are never stored or logged. |
| Password policy | 8–128 characters with letters and digits. Checked by the API and the forms. |
| Temporary passwords | New accounts and administrator resets get a random one-time password shown once. `must_change_password` blocks all other API calls until it is changed. |
| Sessions | Random 256-bit tokens. Only SHA-256 hashes are stored (`user_sessions`). They expire (12 h by default), can be revoked per device, are revoked when the password changes, and are rejected at once when an account is deactivated. |
| Cookies | `assessify_session` is `HttpOnly` and `SameSite=Lax`. It is `Secure` when `COOKIE_SECURE=true`, which production requires. |
| CSRF | A per-session double-submit token: cookie `assessify_csrf` plus header `X-CSRF-Token`, compared in constant time against the stored hash. Required for every unsafe method authenticated by cookie. |
| Brute force | Per-account limit (10 per minute) plus lockout after 5 failures for 15 minutes (configurable). Per-address limit of 120 per minute, generous because a class often shares one school address. Identical error messages and a dummy hash check for unknown users prevent account enumeration. |
| Password reset | Single-use random token, stored hashed, valid 30 minutes. The response never reveals whether an account exists. Reset links are logged only in development, and never in production. |
| API clients | Optional bearer tokens (`issue_bearer`) use the same session table and revocation. |

## 2. Authorization

- **Role-based access control** is enforced on the server for every endpoint (`require_permission`), never only by hiding buttons. Permissions are stored in the database and editable by the system administrator. `users.manage`, `roles.manage` and `settings.manage` cannot be removed from the administrator role, which prevents lock-out.
- **Row-level access** (`services/access.py`):
  - Teachers reach only their own classes, enrolled learners, their own questions (plus questions shared with the school), and their own assessments and results.
  - School administrators are limited to their school and can monitor but not edit teachers' assessments.
  - Learners reach only their own attempts and **released** results.
  - Records outside scope return 404, so their existence cannot be probed.
- Learners see intervention recommendations only after a teacher approves them, in learner-friendly wording without teacher-facing evidence.
- Automated tests check these rules (`tests/test_authorization.py`, `tests/test_exam_flow.py`).

## 3. Input handling and output encoding

| Threat | Control |
|---|---|
| SQL injection | All database access goes through SQLAlchemy with bound parameters. No string-built SQL. |
| XSS | React escapes all rendered text. The assistant's Markdown renderer supports a safe subset and never injects raw HTML. Strict CSP (`script-src 'self'`, `frame-ancestors 'none'`, `object-src` via `default-src 'self'`). API responses have `default-src 'none'`. |
| Clickjacking | `X-Frame-Options: DENY` and `frame-ancestors 'none'` |
| MIME sniffing | `X-Content-Type-Options: nosniff` on every response |
| Validation | Pydantic models with length, range and pattern limits on every request. Per-format question validation. Matching validation in the web forms. |
| Spreadsheet formula injection | Text cells in CSV and Excel exports that begin with `= + - @` are prefixed with `'`. Importing an exported file removes the prefix again. |
| Uploads | Images: size limit (`MAX_UPLOAD_MB`, default 5), type detected from **file content** (PNG, JPEG, GIF, WEBP), random stored names, original names never used as paths, path traversal checks, served only through the API to users of the same school, with `nosniff`. Reference materials (`.txt`, `.md`, `.pdf`, `.docx`): signature checked, only the extracted text is kept, 100-page cap. Imports: 2–5 MB caps and row limits. |
| Mass assignment | Explicit input schemas. Ownership, school and status fields are set by the server. |
| Error leakage | Unhandled errors return a generic message and a request id. Stack traces only go to the server log. |
| Forwarded headers | The rate limiter and audit log use the address resolved by the ASGI server. The bundled nginx overwrites `X-Forwarded-For` with the real peer, so clients cannot spoof it. |

## 4. Secrets and configuration

- All secrets come from the environment or a git-ignored `.env`. `.env.example` contains placeholders only.
- AI provider keys entered in the UI are **Fernet-encrypted** with a key derived from `SECRET_KEY`. They are never returned by the API, never written to logs, and only the provider name is audited.
- In production the API **refuses to start** with a weak or default `SECRET_KEY`, `COOKIE_SECURE=false`, `DEBUG=true`, or the development database password. Demonstration data cannot be loaded.
- Containers run as a non-root user. The database is not exposed outside the Compose network in the production configuration.
- Docker builds behind TLS-inspecting proxies use a BuildKit secret for the CA bundle, which is not stored in the image.

## 5. Audit logging

`audit_logs` records who did what, when, from which address and with which request id. It covers:

- sign-ins, failures, lockouts, password changes and resets;
- user creation, update, activation, deactivation and administrator resets;
- role-permission and settings changes (including AI key changes, without the key);
- schools, sections, classes and enrolments;
- learner creation, import, update, archive and portal accounts;
- competencies and curriculum;
- questions, rubrics and imports;
- TOS;
- assessments (creation, items, publication, assignment, release);
- exam start and submission;
- every grading action (score, override reason, AI suggestion, finalisation, regrade);
- intervention generation and review;
- AI generation and assistant use;
- report generation and file uploads.

Logs are viewable by system administrators (all) and school administrators (their school) under **Audit Log**, with filters. Application logs are JSON lines on stdout with the same request id.

## 6. Data Privacy Act of 2012 (RA 10173)

How the design supports the Act's principles of **transparency, legitimate purpose and proportionality**:

| Requirement | How ASSESSIFY supports it | Operator action |
|---|---|---|
| Legitimate purpose | Data is used for instruction, assessment and intervention only. There is no advertising, profiling for other purposes, or sale. | State the purpose in the school's privacy notice. |
| Proportionality / data minimisation | A learner record holds LRN, name, optional sex, grade level and school. No birth date, address, contact numbers, guardian details or photos are collected. E-mail is optional for staff and not needed for learners. | Do not add personal data in free-text fields. Prefer LRN-based sign-in. |
| Transparency | A configurable privacy notice (System Settings → General) is shown in the application. Learners can see their own released results and recommendations. | Publish a privacy notice to learners and parents. Explain AI use if enabled. |
| Security of personal data (Sec. 20) | The controls in sections 1–5, plus encrypted transport in production (HTTPS required). | Run on HTTPS, keep servers patched, restrict server access, encrypt backups. |
| Access limited to authorised personnel | RBAC and row-level scoping, deactivation that takes effect immediately, audit trail. | Deactivate accounts of staff who leave. Review permissions each school year. |
| Rights of data subjects (access, correction) | Learner profile and results can be viewed and corrected by authorised staff. Learners see their own results. | Handle requests through the DPO. Use the learner report to provide a copy. |
| Retention and disposal | Archiving keeps history. Records can be deleted at database level when retention ends. | Define a retention period (for example, the current and previous school year) and purge or anonymise older records and backups accordingly. |
| Breach management | Audit logs and request ids support investigation. | Follow the NPC breach-notification rules (notification within 72 hours where required). Keep an incident-response contact. |
| Third-party processing (AI providers) | **Off by default.** See section 7. | If enabled, document the provider as a personal information processor where applicable and keep a data-processing agreement. |

## 7. AI and learner data

- **No identifiable learner data is sent to AI providers.** Generation and assistant prompts contain only curriculum content, teacher-supplied reference text, question text and **aggregate** statistics (class averages, item indices). Learner names, LRNs and individual responses are excluded by construction (`services/ai/assistant.py`, `services/ai/generator.py`).
- The **optional essay-scoring suggestion** is the only feature that sends learner-written text. It is **disabled by default** and must be enabled explicitly by a system administrator (`allow_ai_essay_assist`), which is the authorised data-processing workflow. It sends the response text **without** the learner's name or LRN. The result is stored as a suggestion and never becomes a grade until a teacher confirms or changes it.
- Teachers should avoid typing learner names into the assistant's free-text request, and the interface reminds them of this.
- Every provider call is recorded in `ai_request_logs` (provider, purpose, status, duration) without prompt or response content.
- Generated content is labelled as a draft, carries review warnings, and is never presented as officially validated by DepEd. Competencies are entered and verified by teachers. Demonstration competencies are marked illustrative.

## 8. Backups

See [INSTALLATION_GUIDE.md → Backups](INSTALLATION_GUIDE.md#backups-and-restore). Backups contain personal data: encrypt them, restrict access, keep them on separate storage, test restores, and delete them according to the retention schedule.

## 9. Known limitations and recommendations

| Item | Recommendation |
|---|---|
| The rate limiter is in-process (per API process). | Run one API process (the default), or add a shared limiter at the reverse proxy when scaling out. |
| No multi-factor authentication. | Recommended for administrator accounts in a future version. Meanwhile use strong passwords and restrict administrator access to school networks. |
| Without SMTP, self-service password reset cannot deliver links. | Configure SMTP, or have administrators and teachers reset passwords from User Management. |
| Images are visible to all signed-in users of the uploader's school (needed so learners see them in examinations). | Do not put personal data in question images. |
| The database is not encrypted at rest by the application. | Use encrypted disks or volumes on the host. |

## 10. Reporting a vulnerability

Report suspected vulnerabilities privately to the system administrator or maintainer. Include the `X-Request-ID` of affected requests if available. Do not test against servers holding real learner data without written permission.
