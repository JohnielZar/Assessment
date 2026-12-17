import type { Question } from "@/lib/types";

export interface RubricLevel { label: string; points: number; descriptor: string }
export interface RubricCriterion { name: string; max_points: number; levels: RubricLevel[] }

export interface QuestionDraft {
  question_type: string;
  stem: string;
  options: { text: string; is_correct: boolean }[];
  answer_key: Record<string, any>;
  explanation: string;
  learning_objective: string;
  difficulty: string;
  cognitive_level: string;
  points: number;
  language: string;
  subject_id: number | null;
  grade_level_id: number | null;
  quarter: number | null;
  competency_id: number | null;
  image_attachment_id: number | null;
  image_url?: string | null;
  tags: string[];
  visibility: "private" | "school";
  source?: string;
  ai_provider?: string | null;
}

export const OPTION_TYPES = ["multiple_choice", "situational", "hots"];
export const OPEN_TYPES = ["short_answer", "essay", "problem_solving", "situational", "hots"];
export const PLACEHOLDER = "[Complete this option]";
export const BLANK_RE = /_{3,}/g;

export function blankCount(stem: string) {
  return (stem.match(BLANK_RE) ?? []).length;
}

/** situational/HOTS items can be either option-based or open-ended. */
export function usesOptions(d: Pick<QuestionDraft, "question_type" | "options">) {
  return d.question_type === "multiple_choice" || (OPTION_TYPES.includes(d.question_type) && d.options.length > 0);
}

export function emptyDraft(type = "multiple_choice", defaults: Partial<QuestionDraft> = {}): QuestionDraft {
  return withTypeDefaults({
    question_type: type, stem: "", options: [], answer_key: {}, explanation: "", learning_objective: "",
    difficulty: "moderate", cognitive_level: "remember", points: 1, language: "English", subject_id: null, grade_level_id: null,
    quarter: null, competency_id: null, image_attachment_id: null, tags: [], visibility: "private", ...defaults,
  });
}

/** Ensure the answer-key structure matches the question type when switching types. */
export function withTypeDefaults(d: QuestionDraft): QuestionDraft {
  const k = d.answer_key ?? {};
  switch (d.question_type) {
    case "multiple_choice":
      return { ...d, options: d.options.length >= 2 ? d.options : [0, 1, 2, 3].map((i) => ({ text: "", is_correct: i === 0 })), answer_key: {} };
    case "true_false":
      return { ...d, options: [], answer_key: { value: typeof k.value === "boolean" ? k.value : true } };
    case "identification":
      return { ...d, options: [], answer_key: { acceptable: k.acceptable ?? [""], case_sensitive: !!k.case_sensitive } };
    case "fill_blank":
      return { ...d, options: [], answer_key: { blanks: k.blanks ?? [[""]], case_sensitive: !!k.case_sensitive } };
    case "matching":
      return { ...d, options: [], answer_key: { pairs: k.pairs ?? [{ left: "", right: "" }, { left: "", right: "" }, { left: "", right: "" }], extra_choices: k.extra_choices ?? [] } };
    case "enumeration":
      return { ...d, options: [], answer_key: { items: k.items ?? ["", ""], ordered: !!k.ordered } };
    case "essay":
      return { ...d, options: [], answer_key: { model_answer: k.model_answer ?? "", rubric: k.rubric ?? defaultRubric(d.points) } };
    case "short_answer":
      return { ...d, options: [], answer_key: { acceptable: k.acceptable ?? [], model_answer: k.model_answer ?? "", ...(k.rubric ? { rubric: k.rubric } : {}) } };
    case "problem_solving":
      return { ...d, options: [], answer_key: { acceptable: k.acceptable ?? [], numeric_tolerance: k.numeric_tolerance ?? 0, model_answer: k.model_answer ?? "", ...(k.rubric ? { rubric: k.rubric } : {}) } };
    default: // situational, hots: keep whichever mode is in use
      return d.options.length ? { ...d, answer_key: {} } : { ...d, answer_key: { model_answer: k.model_answer ?? "", acceptable: k.acceptable ?? [], ...(k.rubric ? { rubric: k.rubric } : {}) } };
  }
}

export function defaultRubric(points = 5): RubricCriterion[] {
  const a = Math.max(1, Math.ceil(points * 0.6));
  const b = Math.max(1, points - a);
  return [
    { name: "Content and accuracy", max_points: a, levels: [] },
    { name: "Organization and clarity", max_points: b, levels: [] },
  ];
}

export function fromQuestion(q: Question): QuestionDraft {
  return {
    question_type: q.question_type, stem: q.stem, options: q.options.map((o) => ({ text: o.text, is_correct: o.is_correct })),
    answer_key: q.answer_key ?? {}, explanation: q.explanation ?? "", learning_objective: q.learning_objective ?? "",
    difficulty: q.difficulty, cognitive_level: q.cognitive_level, points: q.points, language: q.language,
    subject_id: q.subject_id, grade_level_id: q.grade_level_id, quarter: q.quarter, competency_id: q.competency_id,
    image_attachment_id: q.image_attachment_id, image_url: q.image_url, tags: q.tags, visibility: (q.visibility as "private" | "school") ?? "private",
    source: q.source, ai_provider: q.ai_provider,
  };
}

const clean = (arr: unknown[] | undefined) => (arr ?? []).map((x) => String(x ?? "").trim()).filter(Boolean);

/** Payload for POST/PUT /questions (empty entries stripped). */
export function toPayload(d: QuestionDraft) {
  const k = { ...d.answer_key };
  if (k.acceptable) k.acceptable = clean(k.acceptable);
  if (k.items) k.items = clean(k.items);
  if (k.extra_choices) k.extra_choices = clean(k.extra_choices);
  if (k.blanks) k.blanks = (k.blanks as string[][]).map((b) => clean(b));
  if (k.rubric && !(k.rubric as RubricCriterion[]).length) delete k.rubric;
  const { image_url: _img, ...rest } = d;
  return { ...rest, stem: d.stem.trim(), options: usesOptions(d) ? d.options.map((o) => ({ text: o.text.trim(), is_correct: o.is_correct })) : [], answer_key: k, points: Number(d.points) };
}

/** Client-side mirror of the server's validate_question(); the server remains authoritative. */
export function validateDraft(d: QuestionDraft): string[] {
  const e: string[] = [];
  const k = d.answer_key ?? {};
  if (d.stem.trim().length < 5) e.push("Question stem is too short.");
  if (!(Number(d.points) > 0)) e.push("Points must be greater than zero.");
  if (d.stem.includes(PLACEHOLDER)) e.push("Complete the placeholder text in the stem.");
  if (usesOptions(d)) {
    const texts = d.options.map((o) => o.text.trim());
    if (d.options.length < 2) e.push("Provide at least two options.");
    if (texts.some((t) => !t)) e.push("Options cannot be empty.");
    if (new Set(texts.map((t) => t.toLowerCase())).size !== texts.length) e.push("Options must be unique.");
    if (d.options.filter((o) => o.is_correct).length !== 1) e.push("Mark exactly one correct option.");
    if (texts.some((t) => t.includes(PLACEHOLDER))) e.push("Complete all placeholder options before saving.");
  } else if (d.question_type === "true_false") {
    if (typeof k.value !== "boolean") e.push("Select whether the statement is True or False.");
  } else if (d.question_type === "identification") {
    if (!clean(k.acceptable).length) e.push("Provide at least one acceptable answer.");
  } else if (d.question_type === "fill_blank") {
    const n = blankCount(d.stem);
    const blanks = (k.blanks ?? []) as string[][];
    if (n === 0) e.push("Mark each blank in the stem with four underscores (____).");
    else if (blanks.length !== n) e.push(`The stem has ${n} blank(s) but ${blanks.length} answer set(s) were provided.`);
    else if (blanks.some((b) => !clean(b).length)) e.push("Every blank needs at least one accepted answer.");
  } else if (d.question_type === "matching") {
    const pairs = (k.pairs ?? []) as { left: string; right: string }[];
    if (pairs.length < 2) e.push("Matching type needs at least two pairs.");
    const lefts = pairs.map((p) => p.left.trim().toLowerCase());
    const rights = pairs.map((p) => p.right.trim().toLowerCase());
    if ([...lefts, ...rights].some((x) => !x)) e.push("Matching pairs cannot be empty.");
    if (new Set(lefts).size !== lefts.length || new Set(rights).size !== rights.length) e.push("Matching items must be unique.");
  } else if (d.question_type === "enumeration") {
    if (clean(k.items).length < 2) e.push("Enumeration needs at least two expected items.");
  }
  const rubric = k.rubric as RubricCriterion[] | undefined;
  if (rubric && rubric.length) {
    rubric.forEach((c, i) => {
      if (!c.name?.trim()) e.push(`Rubric criterion ${i + 1} needs a name.`);
      else if (!(Number(c.max_points) > 0)) e.push(`Rubric criterion '${c.name}' needs positive points.`);
    });
  }
  if (d.question_type === "problem_solving" && k.numeric_tolerance !== undefined && k.numeric_tolerance !== "" && Number(k.numeric_tolerance) < 0) {
    e.push("Numeric tolerance cannot be negative.");
  }
  return e;
}
