import { expect, test, type Page } from "@playwright/test";

/**
 * The core ASSESSIFY workflow end to end, against the real API and database (seeded demo data):
 * administrator and teacher sign-in, class creation, learner registration with a portal account,
 * question creation, TOS generation, assessment creation and publication, the learner taking the
 * examination, automatic grading, item analysis and report download.
 *
 * Run with scripts/e2e.sh, which starts both servers on a fresh database.
 */
test.describe.configure({ mode: "serial" });

const run = Date.now().toString().slice(-6);
const LRN = `99980${run}0`.slice(0, 12);
const QUESTION = `E2E ${run}: What is the value of (-7) + 12?`;
const TITLE = `E2E Quiz ${run}`;
const state: { assessmentUrl?: string; tempPassword?: string } = {};

async function signIn(page: Page, user: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("Username, email or LRN").fill(user);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

async function signOut(page: Page) {
  await page.context().clearCookies();
}

test("administrator signs in and sees the system dashboard", async ({ page }) => {
  await signIn(page, "admin", "AdminDemo2026");
  await expect(page).toHaveURL(/\/admin/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("System administration");
  await page.getByRole("link", { name: "User Management" }).click();
  await expect(page.getByText("teacher.reyes")).toBeVisible();
  await signOut(page);
});

test("teacher creates a class and registers a learner with a portal account", async ({ page }) => {
  await signIn(page, "teacher.reyes", "TeacherDemo2026");
  await expect(page).toHaveURL(/\/dashboard/);

  // class creation
  await page.goto("/classes");
  await page.getByRole("button", { name: "New class" }).click();
  const classDialog = page.getByRole("dialog");
  await classDialog.getByLabel("Section").selectOption({ label: "Grade 7 – Narra (2026-2027)" });
  await classDialog.getByLabel("Subject").selectOption({ label: "English" });
  await classDialog.getByLabel("Class name (optional)").fill(`English 7 - Narra E2E ${run}`);
  await classDialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Class created.")).toBeVisible();
  await page.getByRole("link", { name: `English 7 - Narra E2E ${run}` }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(`English 7 - Narra E2E ${run}`);

  // learner registration (enrolled in the new class, with an account)
  await page.getByRole("button", { name: "New learner" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Learner Reference Number (LRN)").fill(LRN);
  await dlg.getByLabel("Last name").fill("Tester");
  await dlg.getByLabel("First name").fill(`Elena ${run}`);
  await dlg.getByLabel("Grade level").selectOption({ label: "Grade 7" });
  const account = dlg.getByLabel("Create a student portal account");
  if (!(await account.isChecked())) await account.check();
  await dlg.getByRole("button", { name: "Save" }).click();
  const creds = page.getByRole("dialog", { name: "Temporary sign-in credentials" });
  await expect(creds).toBeVisible();
  const row = creds.getByRole("row", { name: new RegExp(LRN) });
  state.tempPassword = (await row.getByRole("cell").nth(2).innerText()).trim();
  expect(state.tempPassword.length).toBeGreaterThanOrEqual(8);
  await creds.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(`Tester, Elena ${run}`).or(page.getByText(`Elena ${run} Tester`))).toBeVisible();
  await signOut(page);
});

test("teacher writes a question and generates a table of specifications", async ({ page }) => {
  await signIn(page, "teacher.reyes", "TeacherDemo2026");

  await page.goto("/questions");
  await page.getByRole("button", { name: "New question" }).click();
  const q = page.getByRole("dialog", { name: "New question" });
  await q.getByLabel("Question stem").fill(QUESTION);
  await q.getByRole("textbox", { name: "Option A", exact: true }).fill("5");
  await q.getByRole("textbox", { name: "Option B", exact: true }).fill("-5");
  await q.getByRole("textbox", { name: "Option C", exact: true }).fill("19");
  await q.getByRole("textbox", { name: "Option D", exact: true }).fill("-19");
  await q.getByLabel("Mark option A correct").check();
  await q.getByLabel("Subject").selectOption({ label: "Mathematics" });
  await q.getByRole("button", { name: "Save question" }).click();
  await expect(q).toBeHidden();
  await page.getByPlaceholder(/Search/).first().fill(`E2E ${run}`);
  await expect(page.getByText(QUESTION)).toBeVisible();

  await page.goto("/tos/new");
  await page.getByLabel("Title").fill(`E2E TOS ${run}`);
  await page.getByLabel("Total examination items").fill("20");
  await page.getByLabel("Competency 1").fill("Performs the four fundamental operations on integers (illustrative).");
  await page.getByLabel("Hours 1").fill("6");
  await page.getByRole("button", { name: "Add row" }).click();
  await page.getByLabel("Competency 2").fill("Solves problems involving percent (illustrative).");
  await page.getByLabel("Hours 2").fill("4");
  await page.getByRole("button", { name: "Compute from hours" }).click();
  await expect(page.getByText("Distribution computed.", { exact: false })).toBeVisible();
  await expect(page.getByLabel("Items 1")).toHaveValue("12"); // 6 of 10 hours -> 60% of 20 items
  await expect(page.getByLabel("Items 2")).toHaveValue("8");
  await page.getByRole("button", { name: "Save TOS" }).click();
  await expect(page.getByText("TOS saved.")).toBeVisible();
  await expect(page).toHaveURL(/\/tos\/\d+$/);
  await signOut(page);
});

test("teacher builds, assigns and publishes an assessment", async ({ page }) => {
  await signIn(page, "teacher.reyes", "TeacherDemo2026");
  await page.goto("/assessments");
  await page.getByRole("button", { name: "New assessment" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Title").fill(TITLE);
  await form.getByLabel("Subject").selectOption({ label: "Mathematics" });
  await form.getByLabel("Release of results").selectOption({ label: "Immediately after submission" });
  await form.getByLabel("Passing percentage").fill("50");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(TITLE);
  state.assessmentUrl = page.url();

  // add our question plus one seeded integers question from the bank
  await page.getByRole("button", { name: "Add from bank" }).first().click();
  const bank = page.getByRole("dialog", { name: "Add questions from the bank" });
  await bank.getByLabel("Search questions").fill(`E2E ${run}`);
  await bank.locator("label", { hasText: QUESTION }).click();
  await bank.getByLabel("Search questions").fill("(-");
  await bank.locator("label").filter({ hasNotText: QUESTION }).filter({ has: page.locator("input[type=checkbox]") }).first().click();
  await bank.getByRole("button", { name: /Add 2 question/ }).click();
  await expect(bank).toBeHidden();

  // assign to the new class and publish
  await page.getByRole("tab", { name: /Assignments and schedule/ }).click();
  await page.getByRole("button", { name: "Assign" }).click();
  const assign = page.getByRole("dialog", { name: "Assign and schedule" });
  await assign.getByLabel("Class").selectOption({ label: `English 7 - Narra E2E ${run}` });
  await assign.getByRole("button", { name: "Save" }).click();
  await expect(assign).toBeHidden();
  await page.getByRole("button", { name: "Publish" }).click();
  await page.getByRole("dialog", { name: "Publish this assessment?" }).getByRole("button", { name: "Publish" }).click();
  await expect(page.getByText("Assessment published.")).toBeVisible();
  await signOut(page);
});

test("learner changes the temporary password, takes the examination and is graded automatically", async ({ page }) => {
  expect(state.tempPassword).toBeTruthy();
  await signIn(page, LRN, state.tempPassword!);
  await expect(page).toHaveURL(/change-password/);
  await page.getByLabel("Temporary password").fill(state.tempPassword!);
  await page.getByLabel("New password", { exact: true }).fill(`Learner${run}x`);
  await page.getByLabel("Confirm new password").fill(`Learner${run}x`);
  await page.getByRole("button", { name: "Save and continue" }).click();
  await expect(page).toHaveURL(/\/student/);

  const card = page.locator(".card", { hasText: TITLE });
  await card.getByRole("button", { name: "Start examination" }).click();
  await expect(page).toHaveURL(/\/student\/exam\/\d+/);
  await page.getByRole("button", { name: "Begin examination" }).click();

  // answer our question correctly wherever it appears; answer the other one with any option
  for (let i = 0; i < 2; i++) {
    const stem = await page.locator("#question-heading").innerText();
    if (stem.includes(`E2E ${run}`)) await page.locator("label", { hasText: /^A?\.?\s*5$/ }).or(page.getByLabel("5", { exact: true })).first().click();
    else await page.locator("fieldset input[type=radio]").first().check();
    if (i === 0) await page.getByRole("button", { name: "Next" }).click();
  }
  await expect(page.getByText(/Saved/)).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Review and submit" }).click();
  await page.getByRole("button", { name: "Submit now" }).click();
  await expect(page.getByRole("heading", { name: "Examination submitted" })).toBeVisible();
  await expect(page.getByText(/%/).first()).toBeVisible(); // score shown immediately (automatic grading, immediate release)
  await signOut(page);
});

test("teacher sees the graded result, item analysis and downloads a report", async ({ page }) => {
  await signIn(page, "teacher.reyes", "TeacherDemo2026");
  await page.goto(state.assessmentUrl!);
  await page.getByRole("tab", { name: /Results/ }).click();
  const row = page.getByRole("row", { name: new RegExp(LRN) });
  await expect(row).toContainText(/graded/i);
  await expect(row).toContainText(/\d+(\.\d+)? \/ 2|\d+%/);

  const id = state.assessmentUrl!.match(/assessments\/(\d+)/)![1];
  await page.goto(`/item-analysis/${id}`);
  await expect(page.getByText("Examinees", { exact: true })).toBeVisible();
  await expect(page.getByText("Interpret with caution: results are not reliable")).toBeVisible(); // one examinee
  await expect(page.getByText("not computed (too few examinees)")).toBeVisible();

  await page.goto(`/reports?report=exam_results&target=${id}`);
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF" }).click()]);
  expect(download.suggestedFilename()).toMatch(/\.pdf$/);
  const path = await download.path();
  expect(path).toBeTruthy();
  const [xlsx] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Excel" }).click()]);
  expect(xlsx.suggestedFilename()).toMatch(/\.xlsx$/);
});
