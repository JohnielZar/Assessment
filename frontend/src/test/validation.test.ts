import { validateUser } from "@/pages/admin/UsersPage";
import { validateSchool } from "@/pages/admin/SchoolsPage";
import { validateAssessment } from "@/pages/assessments/AssessmentFormModal";
import { passwordProblems, validateNewPassword } from "@/pages/auth/password";
import { validateLearner } from "@/pages/learners/LearnerFormModal";
import { levelSum, placements, reconcile } from "@/pages/tos/tosMath";
import type { TosEntry } from "@/lib/types";

describe("password policy (mirrors the server)", () => {
  it("requires 8-128 characters with letters and digits", () => {
    expect(passwordProblems("abc12345")).toEqual([]);
    expect(passwordProblems("short1")).toContain("at least 8 characters");
    expect(passwordProblems("lettersonly")).toContain("both letters and numbers");
    expect(passwordProblems("12345678")).toContain("both letters and numbers");
    expect(passwordProblems("a1".repeat(65))).toContain("at most 128 characters");
  });
  it("checks the confirmation", () => {
    expect(validateNewPassword("abc12345", "abc12346").confirm).toBe("Passwords do not match.");
    expect(validateNewPassword("abc12345", "abc12345")).toEqual({});
  });
});

describe("learner, assessment, user and school forms", () => {
  it("requires a 12-digit LRN and names", () => {
    expect(validateLearner({ lrn: "12345", first_name: "", last_name: "Cruz" })).toEqual({ lrn: "LRN must be exactly 12 digits.", first_name: "First name is required." });
    expect(validateLearner({ lrn: "123456789012", first_name: "Ana", last_name: "Cruz" })).toEqual({});
  });
  it("bounds assessment settings", () => {
    expect(validateAssessment({ title: "Q1", duration_minutes: "0", passing_percentage: "101", max_attempts: "0" })).toEqual({
      title: "Title must have at least 3 characters.", duration_minutes: "Use 1 to 600 minutes, or leave blank for no limit.",
      passing_percentage: "Use 0 to 100.", max_attempts: "Allow 1 to 10 attempts.",
    });
    expect(validateAssessment({ title: "Quarter 1 Quiz", duration_minutes: "", passing_percentage: "75", max_attempts: "1" })).toEqual({});
  });
  it("validates new accounts", () => {
    const base = { username: "ana.cruz", full_name: "Ana Cruz", email: "", role: "teacher", school_id: "1", password: "" };
    expect(validateUser(base, true, true)).toEqual({});
    expect(validateUser({ ...base, username: "a b" }, true, true).username).toBeDefined();
    expect(validateUser({ ...base, school_id: "" }, true, true).school_id).toBe("Select the school.");
    expect(validateUser({ ...base, role: "system_admin", school_id: "" }, true, true)).toEqual({});
    expect(validateUser({ ...base, password: "weak" }, true, true).password).toMatch(/Password needs/);
    expect(validateUser({ ...base, email: "not-an-email" }, false, false).email).toBe("Enter a valid e-mail address.");
  });
  it("validates school details", () => {
    const s = { name: "Rizal NHS", school_code: "300123", region: "", division: "", district: "", address: "", contact_email: "", head_name: "", is_active: true };
    expect(validateSchool(s)).toEqual({});
    expect(validateSchool({ ...s, school_code: "bad code!" }).school_code).toBeDefined();
  });
});

describe("table of specifications math", () => {
  const row = (over: Partial<TosEntry>): TosEntry => ({
    competency_id: null, competency_text: "Competency", instructional_hours: 2, weight_percent: 0, total_items: 0,
    remember: 0, understand: 0, apply: 0, analyze: 0, evaluate: 0, create: 0, ...over,
  });
  const weights = { remember: 20, understand: 20, apply: 20, analyze: 20, evaluate: 10, create: 10 };

  it("reconciles when every count adds up", () => {
    const entries = [row({ total_items: 6, remember: 3, apply: 3 }), row({ total_items: 4, understand: 4 })];
    expect(reconcile(entries, 10, weights)).toEqual([]);
    expect(levelSum(entries[0])).toBe(6);
  });

  it("reports totals that do not reconcile", () => {
    const entries = [row({ total_items: 6, remember: 2 }), row({ competency_text: " ", total_items: 3, understand: 3, instructional_hours: 0 })];
    const problems = reconcile(entries, 10, { ...weights, create: 5 });
    expect(problems).toEqual(expect.arrayContaining([
      "Competency items add up to 9, but the examination has 10 items.",
      "Row 1: cognitive-level items add up to 2, not 6.",
      "Row 2: enter the learning competency.",
      "Cognitive level weights add up to 95%, not 100%.",
    ]));
  });

  it("numbers item placements consecutively", () => {
    expect(placements([row({ total_items: 3 }), row({ total_items: 1 }), row({ total_items: 0 }), row({ total_items: 2 })])).toEqual(["1-3", "4", "", "5-6"]);
  });
});
