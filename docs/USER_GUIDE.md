# User Guide

This guide follows the work of each role. The demonstration accounts in the [README](../README.md#demonstration-accounts-local-development-only) let you try every step.

- [Signing in](#signing-in)
- [System administrator](#system-administrator)
- [School administrator](#school-administrator)
- [Teacher](#teacher): classes, curriculum, question bank, AI generator, TOS, assessments, grading, item analysis, learning analytics, reports, AI assistant
- [Learner](#learner)
- [Item analysis method](#item-analysis-method)
- [Mastery and intervention criteria](#mastery-and-intervention-criteria)

---

## Signing in

- Staff sign in with a **username or e-mail**. Learners sign in with their **LRN**.
- New accounts receive a **temporary password** and must choose a new one at first sign-in. Passwords need 8 or more characters with letters and digits.
- **Forgot password** sends a reset link when the account has an e-mail and the school configured e-mail. Learners usually ask their teacher, who can reset the password from the learner's profile.
- After 5 wrong passwords the account is locked for 15 minutes.
- **Profile** (top-right menu): change your name and e-mail, change your password, and see and sign out of your other sessions.

---

## System administrator

**Admin Dashboard** shows accounts by role, schools, assessments, attempts, AI usage and recent activity.

| Page | What to do |
|---|---|
| **Schools** | Add schools (name, DepEd school ID, region, division, district, head). |
| **User Management** | Create school administrators and teachers, and assign their school. Edit, deactivate or reactivate accounts. **Reset password** issues a new temporary password, shown once. |
| **Subjects & Competencies** | Manage grade levels (Kindergarten to Grade 12 are pre-installed), subjects, curriculum versions and learning competencies. Competencies can be imported from CSV (`subject_code, grade_code, quarter, code, description, source_reference`). |
| **System Settings → General** | Platform name, current school year, default passing percentage, and the **data privacy notice** shown on the sign-in page and learner dashboard. |
| **System Settings → Item analysis** | Upper/lower group fraction (27%), difficulty and discrimination thresholds, minimum examinees, non-functioning distractor threshold. |
| **System Settings → Learning analytics** | Mastery, developing, enrichment and class reinforcement thresholds, and minimum items per competency. |
| **System Settings → Security** | Failed sign-ins before lockout, lockout minutes, session length. |
| **System Settings → AI providers** | Provider and model, API key (encrypted), **Test connection**, optional essay-scoring assistance, usage statistics. |
| **System Settings → Roles & permissions** | Tick or untick permissions per role. Core administrator permissions are protected. |
| **Audit Log** | Filter by category, user and date. Expand a row for details. |

## School administrator

- **School Dashboard**: teachers, learners, classes, active examinations, assessment activity and school-wide competency mastery.
- **User Management**: create and manage **teacher** accounts and see all accounts **in your school only**. Learner accounts are created from **Learners**.
- **Classes & Sections**: create sections (grade level, name, school year) and classes (section, subject, teacher).
- **Learners**: register and import learners.
- **Assessments**: monitor every teacher's assessments (read-only).
- **Learning Analytics** and **Reports**: school-level analytics and the **School summary** report.
- **Audit Log**: activity in your school.

---

## Teacher

The **Teacher Dashboard** shows:

- learners, classes, assessments, active, upcoming and completed examinations;
- average performance and competency mastery;
- learners who may need support;
- recent activity and the upcoming schedule.

Every card links to the related page.

### 1. Classes and learners

1. **Classes & Sections → New class**: choose the section, subject and school year. The class name is suggested.
2. Open the class and **Enrol learners** (search existing learners) or go to **Learners**.
3. **Learners → Register learner**: LRN (12 digits), name, optional sex and grade level, class. Tick **Create a portal account** to give the learner a sign-in. The temporary password is shown **once**: print or copy it.
4. **Learners → Import**: download the template, fill it in (CSV or Excel), upload, check the **preview** (row-level errors are shown), then confirm. Optionally enrol everyone in a class and create portal accounts.
5. A learner's **profile** shows their classes, assessment history, competency mastery and trends.

Only the minimum personal data is collected: LRN, name, optional sex and grade level.

### 2. Curriculum and competencies

Under **Subjects & Competencies**, add the competencies you teach. Copy the wording from the official curriculum guide and note its source. Mark a competency **verified** once you have checked it. Demonstration competencies are labelled *illustrative* and are **not** official DepEd competencies.

### 3. Question bank

- **New question**: choose one of 11 formats and fill in the stem, options or answer key, explanation, learning objective, difficulty, Bloom level, competency, points and optional image.

| Format | Answer key |
|---|---|
| Multiple choice | Mark exactly one correct option (2–10 unique options) |
| True or False | Choose True or False |
| Identification | One or more accepted answers |
| Fill in the blanks | Write `____` in the stem for each blank and give accepted answers per blank |
| Matching type | Pairs (left → right), plus optional extra choices as distractors |
| Enumeration | Expected items. Use `a\|b` for alternatives and tick *ordered* if order matters |
| Short answer | Optional accepted answers (auto-graded when matched) and a model answer |
| Essay | Model answer and a **rubric** (criteria with levels and points) |
| Problem solving | Accepted final answers, numeric tolerance and model solution. Otherwise rubric |
| Situational / HOTS | Either options (auto-graded) or an open response (rubric) |

- **Search and filter** by subject, grade, quarter, competency, type, difficulty and Bloom level, plus tags and text.
- **Preview** shows the question as learners will see it. **Duplicate** makes a variation. **Archive** hides it but keeps exam history. **Usage** lists the assessments that use it.
- **Visibility**: *private* (only you) or *share with teachers in my school*. Others can reuse shared questions but cannot edit them.
- **Import/Export**: JSON (complete) or CSV (spreadsheet-friendly). Imports show a preview before saving.

### 4. AI assessment generator

1. Choose **grade level, subject, quarter**, then pick competencies or type the competency or topic. Optionally choose reference materials or paste reference text (for example, a lesson excerpt).
2. Set the **title, assessment type, number of items, difficulty mix** (easy/moderate/difficult), **question formats**, **language**, duration and total points. Optionally **follow a TOS** so item counts per competency and Bloom level match your blueprint.
3. **Generate questions.** Each draft shows its format, difficulty, Bloom level, competency, answer key, explanation and any **warnings** (for example, "verify the computed answer" or "needs completion").
4. Review every item: **Edit**, **Regenerate** (a new version of that item only), **Approve** or **Reject**. **Approve all valid** approves items that have no warnings needing action.
5. **Save approved items** to the question bank and, optionally, as a **draft assessment** with instructions and a passing percentage.

Without an AI provider, the **template engine** writes complete items for mathematics topics (integers, fractions and decimals, percent, ratio, linear equations, each with worked explanations) and items drawn from pasted reference text. For other content it prepares **scaffold items** marked *needs completion* for you to finish. AI output is always a draft: check accuracy and alignment before use. Nothing is labelled as officially validated.

### 5. Table of Specifications (TOS)

1. **TOS Generator → New TOS**: set the title, subject, grade, quarter, school year and **total items**.
2. Add a row per competency with its **instructional hours** (or weight %), and the share of items per Bloom level (Remember, Understand, Apply, Analyze, Evaluate, Create).
3. **Compute from hours** fills the item counts:
   - Weight = hours ÷ total hours.
   - Items per competency = weight × total items, rounded with the largest-remainder method so the total is exact.
   - Items per competency are then split across the chosen Bloom levels the same way.
4. Adjust any count by hand. The checks show whether percentages total 100% and item counts reconcile per row, per column and overall.
5. **Save TOS**, then export to **PDF** or **Excel** from the list or from **Reports**.
6. When building an assessment from a TOS, the **coverage** panel compares the assessment's items with the blueprint.

### 6. Assessments and examinations

1. **Assessments → New** or save from the generator. Set the title, type, subject, grade, quarter, instructions, time limit, passing percentage, attempts (1–10), question and option shuffling, and result release (*immediate* or *manual*).
2. **Add from question bank** or **Write new**. Reorder items and set points, then **Save order and points**.
3. **Preview** the examination as a learner would see it.
4. **Assign** it to a **whole class** or **selected learners**, with an optional availability window (opens and closes).
5. **Publish.** Learners see it when the window opens. **Unpublish** hides it again (not possible while a learner is taking it). Items cannot be changed once learners have attempted it, so duplicate it to make a new version. **Archive** retires it. **Duplicate** copies it for another class or term.

The server controls time. Each attempt's deadline is the earlier of *start + time limit* and the window's closing time. Late answers are refused, and unfinished attempts are submitted automatically at the deadline.

### 7. Grading

- Objective formats are graded **instantly**. Fill-in-the-blanks, matching and enumeration give partial credit.
- Identification answers that look like misspellings, short answers that do not match an accepted answer, and essays or open responses go to the **Grading** queue.
- Open an attempt:
  - Score with the **rubric** or **Full credit** / **No credit**, add feedback, then **Save grade**.
  - **Suggest a score** proposes a score: a keyword heuristic, or AI if the administrator enabled essay assistance. It is only a suggestion until you save.
  - **Override automatic score** requires a reason and is logged.
  - When nothing is pending, **finalize** the attempt with overall feedback.
- **Regrade** (on the assessment) recomputes every attempt after you fix an answer key.
- **Release results to learners** (manual release) or **Withhold results**.

### 8. Item analysis

Open **Item Analysis** and choose an assessment. You will see:

- **Summary:** examinees, mean, median, highest, lowest, standard deviation, passing rate, KR-20 reliability, score distribution, and difficulty and discrimination distributions.
- **Warnings:** too few examinees, attempts still awaiting grading, items with no responses.
- **Per item:** difficulty index *p* with its label, discrimination index *D* with its label, a recommendation (*retain*, *revise*, *reject* or *insufficient data*), flags, and for option-based items a **distractor table** with counts and percentages overall and for the upper and lower groups.

The method and thresholds are described [below](#item-analysis-method). With fewer than 10 examinees the indices are withheld. With fewer than 30 they are shown with a caution and should be treated as indicative only.

### 9. Learning analytics and interventions

**Learning Analytics → choose a class:**

- **Class:** average, learners assessed, mastery per competency (bar chart with a table view), learners per mastery level, and assessment results.
- **Learners:** each learner's average and level. Filter to *only learners who may need support*. Open a learner for their full profile.
- **Interventions:**
  - **Generate recommendations** drafts, from the evidence: **remediation** for learners below the developing threshold, **reinforcement** for competencies the whole class has not mastered, and **enrichment** for learners above the enrichment threshold. Each draft lists the evidence and suggested activities.
  - **Review** each recommendation: edit the text and activities, add notes, then **Approve**, **Dismiss** or mark it **Completed**. You can also add your own.
  - Learners see **approved** recommendations only, in encouraging wording ("Keep practising", "Build confidence", "Go further"), without labels such as "low performer".

### 10. Reports

Under **Reports**, choose the report and the target (assessment, TOS, class, learner or school), then **Preview**, **PDF**, **Excel**, **CSV** or **Print view**. Reports include the school, teacher, subject, grade level, section, title and reporting period.

| Report | Use |
|---|---|
| Examination results | Scores and pass/fail for each learner |
| Item analysis | Test quality review, item improvement |
| Assessment summary | Composition of the test (types, difficulty, Bloom levels) and competency results |
| Table of Specifications | Blueprint documentation |
| Class performance | Overview of a class across assessments |
| Competency mastery | Mastery levels per competency |
| Intervention recommendations | Planning and documenting remediation |
| Learner performance | One learner's record (handle as confidential) |
| School summary | Consolidated school report (school administrators) |

### 11. AI teaching assistant

Choose a task, give context (subject, grade, competency, a question, an assessment or a class), and optionally type a request:

- generate a quiz or examination;
- create question variations, improve a question, generate HOTS questions;
- create distractors, generate answer explanations;
- create remediation or enrichment activities, create a rubric;
- analyse examination results, suggest competency-based interventions.

Item-producing tasks send you to the generator review screen. Everything else is shown as text you can copy. Suggestions on the page react to the selected assessment or class. Only aggregate statistics, question text and your own material are sent to an AI provider, never learner names, LRNs or answers. Avoid typing learner names in your request.

---

## Learner

- **My Dashboard** shows examinations that are **open now**, **upcoming** or **completed**, your average, and learning activities shared by your teachers.
- **Taking an examination:**
  1. Read the instructions and press **Start**. The timer starts.
  2. Answer in any order. Use the **question navigator** to jump between questions and **flag** questions to review later.
  3. Answers **save automatically**. If the connection drops, they are kept on your device and sent when it returns. If you refresh or reopen the page, you continue where you left off.
  4. **Submit** when done. You are warned about unanswered questions. When time runs out, your answers are submitted automatically.
- **My Results** shows released scores, the answer review with feedback, and competency results.
- **My Progress** shows your performance over time and by competency, and recommended activities.

You can see only your own results.

---

## Item analysis method

| Step | Rule |
|---|---|
| Examinees | Each learner's most recent submitted attempt |
| Ranking | Total score, highest first. Ties are broken consistently. |
| Upper and lower groups | Top and bottom **27%** (Kelley), configurable. Group size = round(0.27 × N), at least 1 and at most half of N. |
| Difficulty index *p* | Correct responses ÷ valid responses. "Correct" means full credit. Omitted items count as incorrect by default (configurable) and are also reported separately. |
| Difficulty label | *Easy* if *p* ≥ 0.71, *Difficult* if *p* ≤ 0.29, otherwise *Moderate* (configurable) |
| Discrimination index *D* | (correct in upper group ÷ upper group size) − (correct in lower group ÷ lower group size) |
| Discrimination label | *Very good* ≥ 0.40, *Good* ≥ 0.30, *Fair* ≥ 0.20, *Poor* < 0.20, *Negative* < 0 (configurable) |
| Rubric-scored items | Use the mean proportion of points instead of correct/incorrect, labelled *score-based* |
| Distractors | Selections overall and by group. **Non-functioning**: chosen by fewer than 5% of examinees. **Attracts upper group**: chosen more by the upper than the lower group. **Most common incorrect** and **as often as the key** are also flagged. |
| Reliability | KR-20 when every item is scored right or wrong |
| Sample size | Fewer than **10** examinees: *p*, *D*, distractor judgments and KR-20 are **withheld**. Response counts are still shown. From 10 to 29 examinees, indices are shown with a caution. Attempts awaiting grading are reported because they can change the rankings. |
| Recommendation | *Retain*: *D* ≥ 0.40, or *D* ≥ 0.30 with moderate difficulty. *Revise*: *D* ≥ 0.30 but easy or difficult, or *D* from 0.20 to 0.29. *Reject*: *D* < 0.20 or negative. *Insufficient data*: indices not computed. Check flagged distractors in every case. |

## Mastery and intervention criteria

| Setting | Default | Meaning |
|---|---|---|
| Mastery threshold | 75% | Points earned on a competency's items at or above this level → *Mastered* |
| Developing threshold | 50% | Between developing and mastery → *Developing*. Below → *Needs additional support*. |
| Enrichment threshold | 90% | Learners at or above this level may receive enrichment suggestions |
| Minimum items per competency | 2 | Fewer items → no mastery judgment for that competency |
| Class reinforcement threshold | 60% | Class mean below this (with at least 3 learners assessed) → a class-wide reinforcement suggestion |

All thresholds are editable in **System Settings → Learning analytics**. Recommendations are suggestions for the teacher. They are evidence-based, reviewed by the teacher, and shown to learners only after approval.
