export const QUESTION_TYPES: Record<string, string> = {
  multiple_choice: "Multiple Choice",
  true_false: "True or False",
  identification: "Identification",
  matching: "Matching Type",
  fill_blank: "Fill in the Blanks",
  enumeration: "Enumeration",
  short_answer: "Short Answer",
  essay: "Essay",
  problem_solving: "Problem Solving",
  situational: "Situational",
  hots: "HOTS",
};

export const ASSESSMENT_TYPES: Record<string, string> = {
  quiz: "Quiz",
  long_test: "Long Test",
  periodical_exam: "Periodical Examination",
  summative: "Summative Test",
  formative: "Formative Assessment",
  diagnostic: "Diagnostic Test",
  performance_task: "Performance Task",
};

export const COGNITIVE_LEVELS = ["remember", "understand", "apply", "analyze", "evaluate", "create"] as const;
export const DIFFICULTIES = ["easy", "moderate", "difficult"] as const;

export function titleCase(s: string | null | undefined): string {
  if (!s) return "";
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function fmtDate(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleString("en-PH", withTime
    ? { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }
    : { year: "numeric", month: "short", day: "numeric" });
}

export function fmtPct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? "-" : `${v.toFixed(digits)}%`;
}

export function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "-";
  const fixed = Number(v).toFixed(digits);
  // trim trailing zeros of the fractional part only: 2.50 -> 2.5, 3.00 -> 3, 100 -> 100
  return fixed.includes(".") ? fixed.replace(/0+$/, "").replace(/\.$/, "") : fixed;
}

export function fmtDuration(seconds: number | null): string {
  if (seconds === null) return "No time limit";
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${pad(m)}:${pad(sec)}`;
}

/** datetime-local input value (local time) <-> ISO string */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 16);
}

export function fromLocalInput(v: string): string | null {
  return v ? new Date(v).toISOString() : null;
}

export function masteryTone(level: string | null | undefined): "green" | "amber" | "orange" | "slate" {
  if (level === "Mastered") return "green";
  if (level === "Developing") return "amber";
  if (level === "Needs additional support") return "orange";
  return "slate";
}
