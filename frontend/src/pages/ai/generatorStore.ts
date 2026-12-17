/** Shared state of the assessment generator, so other pages (e.g. the AI assistant) can hand drafts over for review. */
export interface GenItem {
  question_type: string; stem: string; options: { text: string; is_correct: boolean }[]; answer_key: Record<string, any>;
  explanation: string; learning_objective: string; difficulty: string; cognitive_level: string; competency_id: number | null;
  competency_text?: string; points: number; needs_completion?: boolean; warnings?: string[]; source: string; provider?: string | null;
  strategy?: string; temp_id: string;
}
export interface GenResult {
  items: GenItem[]; provider: string; warnings: string[];
  summary: { requested: number; ai_items: number; template_items: number; scaffolds: number; total_points: number }; disclaimer: string;
}

export const GENERATOR_STORE = "assessify-generator";

export function defaultGeneratorConfig() {
  return {
    title: "", assessment_type: "quiz", subject_id: "" as string | number, grade_level_id: "" as string | number, quarter: "1" as string | number,
    language: "English", duration_minutes: "", total_points: "",
    competency_ids: [] as number[], competency_text: "", reference_text: "", reference_material_ids: [] as number[], blueprint_id: "" as string | number,
    type_counts: { multiple_choice: 10, true_false: 0, identification: 0, matching: 0, fill_blank: 0, enumeration: 0, short_answer: 0, essay: 0, problem_solving: 0, situational: 0, hots: 0 } as Record<string, number>,
    difficulty: { easy: 30, moderate: 50, difficult: 20 } as Record<string, number>, template_only: false,
  };
}
export type GeneratorConfig = ReturnType<typeof defaultGeneratorConfig>;

/** Put draft items into the generator's review list (replacing any unsaved session there). */
export function handOffToGenerator(items: GenItem[], context: { title: string; subject_id?: number | null; grade_level_id?: number | null; competency_id?: number | null; competency_text?: string; provider: string }) {
  const cfg: GeneratorConfig = {
    ...defaultGeneratorConfig(),
    title: context.title,
    subject_id: context.subject_id ?? "",
    grade_level_id: context.grade_level_id ?? "",
    competency_ids: context.competency_id ? [context.competency_id] : [],
    competency_text: context.competency_text ?? "",
  };
  const ai = items.filter((i) => i.source === "ai").length;
  const meta: Omit<GenResult, "items"> = {
    provider: context.provider, warnings: [],
    summary: { requested: items.length, ai_items: ai, template_items: items.length - ai, scaffolds: items.filter((i) => i.needs_completion).length, total_points: items.reduce((a, b) => a + (Number(b.points) || 0), 0) },
    disclaimer: "Drafts from the AI teaching assistant. Review, edit and approve every item before saving; generated content is not officially validated.",
  };
  sessionStorage.setItem(GENERATOR_STORE, JSON.stringify({ cfg, items: items.map((i) => ({ ...i, status: "pending" })), meta }));
}
