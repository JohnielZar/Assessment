# Database Schema

- **Engine:** PostgreSQL 16, accessed through SQLAlchemy 2 (psycopg 3).
- **Migrations:** Alembic, in `backend/alembic/versions`. Revision `0001_initial_schema` creates every table below, and its `downgrade()` removes them.
- **Models:** `backend/app/models/` (`core.py`, `academic.py`, `assessment.py`).

The schema has **37 tables**, normalised to third normal form except for the deliberate denormalisations listed at the end. Integrity is enforced in the database with foreign keys (explicit `ON DELETE` rules), **unique constraints**, **check constraints** on every enumerated status or type, and indexes on all foreign keys and common filters.

## Entity overview

```
schools ─┬─< users >── roles >──< permissions          (role_permissions)
         │     ├── teachers (1:1 profile)                user_sessions, password_reset_tokens,
         │     └── students (1:1 optional portal login)  notifications, audit_logs
         ├─< sections >── grade_levels
         ├─< classes (section × subject × teacher × school year) ─< enrollments >── students
         └─< students

curriculum_versions ─< learning_competencies >── subjects, grade_levels (quarter 1–4)

questions ─< question_options          questions >──< tags (question_tags)
    ├── grading_rubrics (optional)     questions ── attachments (image)
    └── learning_competencies          reference_materials (teacher-supplied source text)

assessment_blueprints (TOS) ─< tos_entries (competency × hours/weight × Bloom counts)
assessments ─< assessment_questions >── questions        assessments ── assessment_blueprints (optional)
    └─< examination_assignments (class OR learner, window, attempts)
             └─< examination_attempts (learner, deadline, order, status)
                    ├─< student_answers (response JSON, auto/ai-suggested/teacher scores)
                    ├── grading_results (1:1 totals, percentage, passed, finalised by)
                    └─< competency_results (per competency score)

item_analysis_results (assessment × question indices, distractor data)
intervention_recommendations (learner or class × competency, type, status, evidence, teacher notes)
system_settings (typed JSON settings, secrets flagged)       ai_request_logs (metadata only)
```

## Tables by area

| Area | Tables |
|---|---|
| Identity and access | `users`, `roles`, `permissions`, `role_permissions`, `user_sessions`, `password_reset_tokens`, `teachers` |
| Organisation | `schools`, `sections`, `classes`, `enrollments`, `students` |
| Curriculum | `grade_levels`, `subjects`, `curriculum_versions`, `learning_competencies` |
| Question bank | `questions`, `question_options`, `question_tags`, `grading_rubrics`, `attachments`, `reference_materials` |
| Assessment design | `assessment_blueprints`, `tos_entries`, `assessments`, `assessment_questions` |
| Examination | `examination_assignments`, `examination_attempts`, `student_answers` |
| Results and analytics | `grading_results`, `competency_results`, `item_analysis_results`, `intervention_recommendations` |
| Platform | `system_settings`, `notifications`, `audit_logs`, `ai_request_logs` |

## Key rules enforced by the database

| Rule | Constraint |
|---|---|
| A learner's LRN is unique within a school | `uq_student_school_lrn (school_id, lrn)` |
| One class per section, subject and school year | `uq_class_section_subject_year` |
| One enrolment per learner per class | unique on `enrollments (class_id, student_id)` |
| A question appears once per assessment | unique on `assessment_questions (assessment_id, question_id)` |
| Attempt numbers do not repeat | `uq_attempt_number (assessment_id, student_id, attempt_number)` |
| One stored answer per question per attempt | `uq_answer_attempt_question` |
| One competency result per attempt and competency | `uq_competency_result` |
| An assignment targets a class **or** a learner | `ck_assignment_target` |
| Valid question formats, difficulty, Bloom level, review status | `ck_question_type`, `ck_question_difficulty`, `ck_question_cognitive`, `ck_question_review` |
| Valid attempt and grading statuses | `ck_attempt_status`, `ck_answer_grading_status` |
| Passing percentage 0–100, at least one attempt | `ck_assessment_passing`, `ck_assessment_attempts` |
| Quarter 1–4 | `ck_competency_quarter` |
| Positive points and item totals | `ck_question_points`, `ck_blueprint_items`, `ck_tos_items` |

Deletion policy:

- **Restrict** where history must survive. A school with learners cannot be deleted, and a question used in an assessment cannot be hard-deleted (it is archived instead).
- **Cascade** for owned detail rows (options, answers, entries).
- **Set null** for authorship references (`created_by_id`, `graded_by_id`), so audit history survives account removal.

User-facing "delete" actions for learners, classes, sections, questions and assessments **archive** (`is_archived` / `status='archived'`), preserving results.

## Personal data held

Learner data is minimised to what assessment requires:

- `students`: LRN, first/middle/last name, optional sex, grade level, school.
- Responses and results.

No birth date, address, contact details, guardian information or photos are collected. Staff accounts hold a name, username, optional e-mail and teacher profile fields. Passwords are stored only as bcrypt hashes, session and reset tokens only as SHA-256 hashes, and AI provider keys only Fernet-encrypted (`system_settings.is_secret`).

## Deliberate denormalisations

| Column | Why |
|---|---|
| `grading_results.total_score / percentage / passed` | Derived from `student_answers`, stored so dashboards and reports avoid recomputation. Always rewritten by `recompute_result`. |
| `competency_results` | Derived per attempt, for fast mastery analytics. Rewritten on grading. |
| `item_analysis_results` | Snapshot of the latest computed analysis, with `computed_at` and examinee count. |
| `examination_attempts.question_order` | The shuffled order for that learner, so resuming shows the same order. |
| `student_answers.max_points` | Points at the time of the attempt, so later edits to a question do not change past scores. |

## Column types

- Timestamps are `timestamptz` (UTC).
- Flexible structures use `JSON`: question answer keys, learner responses, rubric criteria, settings and distractor data. Their shapes are validated by the API (see [API_DOCUMENTATION.md](API_DOCUMENTATION.md#response-formats)).

## Table reference

Generated from the SQLAlchemy models. "indexed" means a single-column index exists. Multi-column and unique indexes are listed below each table.

### `ai_request_logs`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | yes | FK → `users.id`, on delete set null; indexed |
| provider | VARCHAR(30) | no |  |
| purpose | VARCHAR(60) | no |  |
| status | VARCHAR(20) | no |  |
| latency_ms | INTEGER | no |  |
| error_message | VARCHAR(500) | yes |  |
| created_at | TIMESTAMPTZ | no | indexed |

### `assessment_blueprints`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null |
| title | VARCHAR(200) | no |  |
| subject_id | INTEGER | yes | FK → `subjects.id`, on delete set null |
| grade_level_id | INTEGER | yes | FK → `grade_levels.id`, on delete set null |
| quarter | INTEGER | yes |  |
| school_year | VARCHAR(9) | yes |  |
| total_items | INTEGER | no |  |
| cognitive_weights | JSON | no |  |
| notes | TEXT | no |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

- Check `ck_blueprint_items`: `total_items > 0`

### `assessment_questions`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| assessment_id | INTEGER | no | FK → `assessments.id`, on delete cascade; indexed |
| question_id | INTEGER | no | FK → `questions.id`, on delete restrict; indexed |
| sort_order | INTEGER | no |  |
| points | DOUBLE PRECISION | yes |  |

- Unique `uq_assessment_question` (assessment_id, question_id)

### `assessments`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | no | FK → `users.id`, on delete restrict; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null; indexed |
| title | VARCHAR(200) | no |  |
| description | TEXT | no |  |
| instructions | TEXT | no |  |
| assessment_type | VARCHAR(30) | no |  |
| subject_id | INTEGER | yes | FK → `subjects.id`, on delete set null |
| grade_level_id | INTEGER | yes | FK → `grade_levels.id`, on delete set null |
| quarter | INTEGER | yes |  |
| language | VARCHAR(30) | no |  |
| duration_minutes | INTEGER | yes |  |
| passing_percentage | DOUBLE PRECISION | no |  |
| randomize_questions | BOOLEAN | no |  |
| randomize_options | BOOLEAN | no |  |
| max_attempts | INTEGER | no |  |
| status | VARCHAR(20) | no | indexed |
| results_release | VARCHAR(20) | no |  |
| results_released_at | TIMESTAMPTZ | yes |  |
| blueprint_id | INTEGER | yes | FK → `assessment_blueprints.id`, on delete set null |
| published_at | TIMESTAMPTZ | yes |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

- Check `ck_assessment_attempts`: `max_attempts >= 1`
- Check `ck_assessment_release`: `results_release IN ('immediate','manual')`
- Check `ck_assessment_passing`: `passing_percentage BETWEEN 0 AND 100`
- Check `ck_assessment_status`: `status IN ('draft','published','archived')`

### `attachments`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | yes | FK → `users.id`, on delete set null; indexed |
| original_name | VARCHAR(255) | no |  |
| stored_name | VARCHAR(100) | no | unique |
| content_type | VARCHAR(100) | no |  |
| size_bytes | INTEGER | no |  |
| purpose | VARCHAR(30) | no |  |
| created_at | TIMESTAMPTZ | no |  |

### `audit_logs`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | yes | FK → `users.id`, on delete set null; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null; indexed |
| action | VARCHAR(100) | no | indexed |
| entity_type | VARCHAR(60) | yes |  |
| entity_id | VARCHAR(60) | yes |  |
| details | JSON | yes |  |
| ip_address | VARCHAR(64) | yes |  |
| created_at | TIMESTAMPTZ | no | indexed |

### `classes`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| school_id | INTEGER | no | FK → `schools.id`, on delete restrict; indexed |
| section_id | INTEGER | no | FK → `sections.id`, on delete restrict |
| subject_id | INTEGER | no | FK → `subjects.id`, on delete restrict |
| teacher_id | INTEGER | no | FK → `users.id`, on delete restrict; indexed |
| school_year | VARCHAR(9) | no |  |
| name | VARCHAR(200) | no |  |
| description | TEXT | no |  |
| is_archived | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

- Unique `uq_class_section_subject_year` (section_id, subject_id, school_year)

### `competency_results`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| attempt_id | INTEGER | no | FK → `examination_attempts.id`, on delete cascade; indexed |
| competency_id | INTEGER | no | FK → `learning_competencies.id`, on delete cascade; indexed |
| score | DOUBLE PRECISION | no |  |
| max_score | DOUBLE PRECISION | no |  |
| percentage | DOUBLE PRECISION | no |  |
| item_count | INTEGER | no |  |

- Unique `uq_competency_result` (attempt_id, competency_id)

### `curriculum_versions`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| name | VARCHAR(150) | no | unique |
| description | TEXT | no |  |
| effective_school_year | VARCHAR(9) | yes |  |
| is_active | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |

### `enrollments`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| class_id | INTEGER | no | FK → `classes.id`, on delete cascade; indexed |
| student_id | INTEGER | no | FK → `students.id`, on delete cascade; indexed |
| status | VARCHAR(20) | no |  |
| enrolled_at | TIMESTAMPTZ | no |  |

- Check `ck_enrollment_status`: `status IN ('active','dropped','transferred')`
- Unique `uq_enrollment` (class_id, student_id)

### `examination_assignments`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| assessment_id | INTEGER | no | FK → `assessments.id`, on delete cascade; indexed |
| class_id | INTEGER | yes | FK → `classes.id`, on delete cascade |
| student_id | INTEGER | yes | FK → `students.id`, on delete cascade |
| available_from | TIMESTAMPTZ | yes |  |
| available_until | TIMESTAMPTZ | yes |  |
| created_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| created_at | TIMESTAMPTZ | no |  |

- Check `ck_assignment_target`: `class_id IS NOT NULL OR student_id IS NOT NULL`

### `examination_attempts`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| assessment_id | INTEGER | no | FK → `assessments.id`, on delete cascade |
| assignment_id | INTEGER | yes | FK → `examination_assignments.id`, on delete set null |
| student_id | INTEGER | no | FK → `students.id`, on delete cascade; indexed |
| attempt_number | INTEGER | no |  |
| status | VARCHAR(20) | no |  |
| started_at | TIMESTAMPTZ | no |  |
| deadline_at | TIMESTAMPTZ | yes |  |
| submitted_at | TIMESTAMPTZ | yes |  |
| auto_submitted | BOOLEAN | no |  |
| question_order | JSON | no |  |
| option_orders | JSON | no |  |
| last_saved_at | TIMESTAMPTZ | yes |  |
| ip_address | VARCHAR(64) | yes |  |

- Unique `uq_attempt_number` (assessment_id, student_id, attempt_number)
- Check `ck_attempt_status`: `status IN ('in_progress','submitted','needs_review','graded')`
- Index `ix_attempt_assessment_status` (assessment_id, status)

### `grade_levels`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| code | VARCHAR(10) | no | unique |
| name | VARCHAR(50) | no |  |
| key_stage | VARCHAR(50) | no |  |
| sort_order | INTEGER | no |  |
| is_active | BOOLEAN | no |  |

### `grading_results`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| attempt_id | INTEGER | no | FK → `examination_attempts.id`, on delete cascade; unique |
| total_score | DOUBLE PRECISION | no |  |
| max_score | DOUBLE PRECISION | no |  |
| percentage | DOUBLE PRECISION | no |  |
| passed | BOOLEAN | no |  |
| pending_items | INTEGER | no |  |
| is_final | BOOLEAN | no |  |
| teacher_feedback | TEXT | yes |  |
| finalized_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| finalized_at | TIMESTAMPTZ | yes |  |
| updated_at | TIMESTAMPTZ | no |  |

### `grading_rubrics`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null |
| title | VARCHAR(200) | no |  |
| description | TEXT | no |  |
| criteria | JSON | no |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

### `intervention_recommendations`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null |
| class_id | INTEGER | yes | FK → `classes.id`, on delete cascade |
| student_id | INTEGER | yes | FK → `students.id`, on delete cascade; indexed |
| competency_id | INTEGER | yes | FK → `learning_competencies.id`, on delete set null |
| assessment_id | INTEGER | yes | FK → `assessments.id`, on delete set null |
| rec_type | VARCHAR(20) | no |  |
| evidence | TEXT | no |  |
| recommendation | TEXT | no |  |
| activities | JSON | no |  |
| status | VARCHAR(20) | no |  |
| generated_by | VARCHAR(20) | no |  |
| teacher_notes | TEXT | yes |  |
| created_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| reviewed_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| reviewed_at | TIMESTAMPTZ | yes |  |
| created_at | TIMESTAMPTZ | no |  |

- Check `ck_intervention_type`: `rec_type IN ('remediation','reinforcement','enrichment')`
- Check `ck_intervention_status`: `status IN ('pending_review','approved','dismissed','completed')`
- Index `ix_intervention_class_status` (class_id, status)

### `item_analysis_results`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| assessment_id | INTEGER | no | FK → `assessments.id`, on delete cascade; indexed |
| question_id | INTEGER | no | FK → `questions.id`, on delete cascade |
| computed_at | TIMESTAMPTZ | no |  |
| n_examinees | INTEGER | no |  |
| n_correct | INTEGER | no |  |
| n_omitted | INTEGER | no |  |
| difficulty_index | DOUBLE PRECISION | yes |  |
| difficulty_label | VARCHAR(30) | yes |  |
| discrimination_index | DOUBLE PRECISION | yes |  |
| discrimination_label | VARCHAR(40) | yes |  |
| upper_group_size | INTEGER | no |  |
| lower_group_size | INTEGER | no |  |
| upper_correct | INTEGER | no |  |
| lower_correct | INTEGER | no |  |
| distractors | JSON | yes |  |
| flags | JSON | yes |  |
| recommendation | VARCHAR(30) | yes |  |

- Unique `uq_item_analysis` (assessment_id, question_id)

### `learning_competencies`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| curriculum_version_id | INTEGER | no | FK → `curriculum_versions.id`, on delete restrict |
| subject_id | INTEGER | no | FK → `subjects.id`, on delete restrict |
| grade_level_id | INTEGER | no | FK → `grade_levels.id`, on delete restrict |
| quarter | INTEGER | no |  |
| code | VARCHAR(60) | yes |  |
| description | TEXT | no |  |
| is_illustrative | BOOLEAN | no |  |
| source_reference | TEXT | yes |  |
| is_verified | BOOLEAN | no |  |
| verified_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| verified_at | TIMESTAMPTZ | yes |  |
| school_id | INTEGER | yes | FK → `schools.id`, on delete cascade; indexed |
| created_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| is_active | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |

- Check `ck_competency_quarter`: `quarter BETWEEN 1 AND 4`
- Index `ix_competency_lookup` (subject_id, grade_level_id, quarter)

### `notifications`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| title | VARCHAR(200) | no |  |
| message | TEXT | no |  |
| link | VARCHAR(300) | yes |  |
| is_read | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |

### `password_reset_tokens`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| token_hash | VARCHAR(128) | no | unique |
| expires_at | TIMESTAMPTZ | no |  |
| used_at | TIMESTAMPTZ | yes |  |
| created_at | TIMESTAMPTZ | no |  |

### `permissions`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| code | VARCHAR(64) | no | unique |
| description | VARCHAR(255) | no |  |

### `question_options`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| question_id | INTEGER | no | FK → `questions.id`, on delete cascade; indexed |
| label | VARCHAR(5) | no |  |
| text | TEXT | no |  |
| is_correct | BOOLEAN | no |  |
| sort_order | INTEGER | no |  |

### `question_tags`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| question_id | INTEGER | no | FK → `questions.id`, on delete cascade; indexed |
| tag | VARCHAR(50) | no | indexed |

- Unique `uq_question_tag` (question_id, tag)

### `questions`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | no | FK → `users.id`, on delete restrict; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null; indexed |
| subject_id | INTEGER | yes | FK → `subjects.id`, on delete set null |
| grade_level_id | INTEGER | yes | FK → `grade_levels.id`, on delete set null |
| quarter | INTEGER | yes |  |
| competency_id | INTEGER | yes | FK → `learning_competencies.id`, on delete set null; indexed |
| question_type | VARCHAR(30) | no | indexed |
| stem | TEXT | no |  |
| answer_key | JSON | no |  |
| explanation | TEXT | no |  |
| learning_objective | TEXT | no |  |
| difficulty | VARCHAR(20) | no |  |
| cognitive_level | VARCHAR(20) | no |  |
| points | DOUBLE PRECISION | no |  |
| language | VARCHAR(30) | no |  |
| image_attachment_id | INTEGER | yes | FK → `attachments.id`, on delete set null |
| rubric_id | INTEGER | yes | FK → `grading_rubrics.id`, on delete set null |
| source | VARCHAR(20) | no |  |
| ai_provider | VARCHAR(30) | yes |  |
| review_status | VARCHAR(20) | no |  |
| needs_completion | BOOLEAN | no |  |
| visibility | VARCHAR(20) | no |  |
| is_archived | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

- Check `ck_question_type`: `question_type IN ('multiple_choice','true_false','identification','matching','fill_blank','enumeration','short_answer','essay','problem_solving','situational','hots')`
- Check `ck_question_review`: `review_status IN ('draft','approved','rejected')`
- Check `ck_question_difficulty`: `difficulty IN ('easy','moderate','difficult')`
- Check `ck_question_cognitive`: `cognitive_level IN ('remember','understand','apply','analyze','evaluate','create')`
- Check `ck_question_points`: `points > 0`
- Check `ck_question_visibility`: `visibility IN ('private','school')`
- Index `ix_question_catalog` (subject_id, grade_level_id, quarter)

### `reference_materials`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| owner_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null |
| title | VARCHAR(200) | no |  |
| filename | VARCHAR(255) | yes |  |
| text_content | TEXT | no |  |
| created_at | TIMESTAMPTZ | no |  |

### `role_permissions`

| Column | Type | Null | Notes |
|---|---|---|---|
| role_id | INTEGER | no | PK; FK → `roles.id`, on delete cascade |
| permission_id | INTEGER | no | PK; FK → `permissions.id`, on delete cascade |

### `roles`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| code | VARCHAR(32) | no | unique |
| name | VARCHAR(100) | no |  |
| description | VARCHAR(255) | no |  |

### `schools`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| name | VARCHAR(200) | no |  |
| school_code | VARCHAR(20) | yes | unique |
| region | VARCHAR(100) | yes |  |
| division | VARCHAR(150) | yes |  |
| district | VARCHAR(150) | yes |  |
| address | VARCHAR(300) | yes |  |
| contact_email | VARCHAR(255) | yes |  |
| head_name | VARCHAR(200) | yes |  |
| is_active | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |

### `sections`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| school_id | INTEGER | no | FK → `schools.id`, on delete restrict; indexed |
| grade_level_id | INTEGER | no | FK → `grade_levels.id`, on delete restrict |
| name | VARCHAR(100) | no |  |
| school_year | VARCHAR(9) | no |  |
| adviser_id | INTEGER | yes | FK → `users.id`, on delete set null |
| is_archived | BOOLEAN | no |  |
| created_at | TIMESTAMPTZ | no |  |

- Unique `uq_section` (school_id, grade_level_id, name, school_year)

### `student_answers`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| attempt_id | INTEGER | no | FK → `examination_attempts.id`, on delete cascade; indexed |
| question_id | INTEGER | no | FK → `questions.id`, on delete restrict; indexed |
| response | JSON | yes |  |
| is_flagged | BOOLEAN | no |  |
| saved_at | TIMESTAMPTZ | no |  |
| max_points | DOUBLE PRECISION | no |  |
| auto_score | DOUBLE PRECISION | yes |  |
| ai_suggested_score | DOUBLE PRECISION | yes |  |
| ai_feedback | TEXT | yes |  |
| manual_score | DOUBLE PRECISION | yes |  |
| final_score | DOUBLE PRECISION | yes |  |
| is_correct | BOOLEAN | yes |  |
| grading_status | VARCHAR(20) | no |  |
| grading_note | TEXT | yes |  |
| rubric_scores | JSON | yes |  |
| feedback | TEXT | yes |  |
| override_reason | TEXT | yes |  |
| graded_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| graded_at | TIMESTAMPTZ | yes |  |

- Check `ck_answer_grading_status`: `grading_status IN ('pending','auto','needs_review','ai_suggested','teacher_graded')`
- Unique `uq_answer_attempt_question` (attempt_id, question_id)

### `students`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| school_id | INTEGER | no | FK → `schools.id`, on delete restrict; indexed |
| user_id | INTEGER | yes | FK → `users.id`, on delete set null; unique |
| lrn | VARCHAR(12) | no |  |
| first_name | VARCHAR(100) | no |  |
| middle_name | VARCHAR(100) | yes |  |
| last_name | VARCHAR(100) | no |  |
| sex | VARCHAR(1) | yes |  |
| grade_level_id | INTEGER | yes | FK → `grade_levels.id`, on delete set null |
| is_archived | BOOLEAN | no |  |
| created_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

- Unique `uq_student_school_lrn` (school_id, lrn)
- Check `ck_student_sex`: `sex IN ('M','F') OR sex IS NULL`
- Index `ix_student_name` (last_name, first_name)

### `subjects`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| code | VARCHAR(20) | no | unique |
| name | VARCHAR(120) | no |  |
| description | TEXT | no |  |
| is_active | BOOLEAN | no |  |

### `system_settings`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| key | VARCHAR(100) | no | unique |
| value | JSON | no |  |
| description | VARCHAR(300) | no |  |
| is_secret | BOOLEAN | no |  |
| updated_by_id | INTEGER | yes | FK → `users.id`, on delete set null |
| updated_at | TIMESTAMPTZ | no |  |

### `teachers`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | no | FK → `users.id`, on delete cascade; unique |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null; indexed |
| employee_number | VARCHAR(40) | yes |  |
| position | VARCHAR(100) | yes |  |
| department | VARCHAR(100) | yes |  |

### `tos_entries`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| blueprint_id | INTEGER | no | FK → `assessment_blueprints.id`, on delete cascade; indexed |
| competency_id | INTEGER | yes | FK → `learning_competencies.id`, on delete set null |
| competency_text | TEXT | no |  |
| instructional_hours | DOUBLE PRECISION | no |  |
| weight_percent | DOUBLE PRECISION | no |  |
| total_items | INTEGER | no |  |
| remember | INTEGER | no |  |
| understand | INTEGER | no |  |
| apply | INTEGER | no |  |
| analyze | INTEGER | no |  |
| evaluate | INTEGER | no |  |
| create | INTEGER | no |  |
| item_placement | VARCHAR(200) | yes |  |
| sort_order | INTEGER | no |  |

- Check `ck_tos_hours`: `instructional_hours >= 0`
- Check `ck_tos_items`: `total_items >= 0`

### `user_sessions`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| user_id | INTEGER | no | FK → `users.id`, on delete cascade; indexed |
| token_hash | VARCHAR(128) | no | unique |
| csrf_hash | VARCHAR(128) | no |  |
| created_at | TIMESTAMPTZ | no |  |
| expires_at | TIMESTAMPTZ | no |  |
| last_seen_at | TIMESTAMPTZ | no |  |
| revoked_at | TIMESTAMPTZ | yes |  |
| ip_address | VARCHAR(64) | yes |  |
| user_agent | VARCHAR(300) | yes |  |

### `users`

| Column | Type | Null | Notes |
|---|---|---|---|
| id | INTEGER | no | PK |
| username | VARCHAR(80) | no | unique |
| email | VARCHAR(255) | yes | unique |
| full_name | VARCHAR(200) | no |  |
| password_hash | VARCHAR(255) | no |  |
| role_id | INTEGER | no | FK → `roles.id`, on delete restrict; indexed |
| school_id | INTEGER | yes | FK → `schools.id`, on delete set null; indexed |
| is_active | BOOLEAN | no |  |
| must_change_password | BOOLEAN | no |  |
| failed_login_count | INTEGER | no |  |
| locked_until | TIMESTAMPTZ | yes |  |
| last_login_at | TIMESTAMPTZ | yes |  |
| created_at | TIMESTAMPTZ | no |  |
| updated_at | TIMESTAMPTZ | no |  |

