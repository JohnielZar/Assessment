import { CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { Badge } from "@/components/ui";
import { QUESTION_TYPES } from "@/lib/format";

export interface ReviewQuestion {
  number: number;
  question_id: number;
  question_type: string;
  stem: string;
  response: unknown;
  max_points: number;
  score: number | null;
  feedback: string | null;
  grading_status: string;
  competency: string | null;
  options?: { id: number; label?: string; text: string; is_correct?: boolean }[];
  is_correct: boolean | null;
  answer_key?: Record<string, any>;
  explanation?: string;
}

/** Human-readable rendering of a stored response. */
export function describeResponse(q: Pick<ReviewQuestion, "response" | "options" | "question_type" | "answer_key">): string {
  const r = q.response as any;
  if (r === null || r === undefined || r === "") return "No answer";
  if (typeof r === "object" && !Array.isArray(r) && "option_id" in r) {
    const o = q.options?.find((x) => x.id === r.option_id);
    return o ? `${o.label ? `${o.label}. ` : ""}${o.text}` : "Option no longer available";
  }
  if (typeof r === "object" && !Array.isArray(r) && "value" in r) return r.value ? "True" : "False";
  if (typeof r === "object" && "text" in r) return String(r.text);
  if (Array.isArray(r)) return r.filter((x) => String(x ?? "").trim()).join("; ") || "No answer";
  if (typeof r === "object") {
    const pairs = (q.answer_key?.pairs as { left: string }[] | undefined) ?? [];
    return Object.entries(r).map(([k, v]) => `${pairs[Number(k)]?.left ?? `#${Number(k) + 1}`} → ${v || "—"}`).join("; ");
  }
  return String(r);
}

export function describeKey(q: Pick<ReviewQuestion, "options" | "answer_key" | "question_type">): string | null {
  const correct = q.options?.find((o) => o.is_correct);
  if (correct) return `${correct.label ? `${correct.label}. ` : ""}${correct.text}`;
  const k = q.answer_key ?? {};
  if (typeof k.value === "boolean") return k.value ? "True" : "False";
  if (Array.isArray(k.acceptable) && k.acceptable.length) return k.acceptable.join(" / ");
  if (Array.isArray(k.blanks)) return k.blanks.map((b: string[], i: number) => `Blank ${i + 1}: ${b.join(" / ")}`).join("; ");
  if (Array.isArray(k.pairs)) return k.pairs.map((p: { left: string; right: string }) => `${p.left} → ${p.right}`).join("; ");
  if (Array.isArray(k.items)) return k.items.join("; ");
  if (k.model_answer) return String(k.model_answer);
  return null;
}

export function ScoreIcon({ q }: { q: Pick<ReviewQuestion, "score" | "max_points" | "grading_status"> }) {
  if (q.score === null || q.grading_status === "needs_review" || q.grading_status === "pending") return <CircleDashed className="size-5 text-status-warning" aria-label="Awaiting teacher review" />;
  if (q.score >= q.max_points) return <CheckCircle2 className="size-5 text-status-good" aria-label="Correct" />;
  if (q.score > 0) return <CheckCircle2 className="size-5 text-status-warning" aria-label="Partially correct" />;
  return <XCircle className="size-5 text-status-critical" aria-label="Incorrect" />;
}

export function AnswerReviewItem({ q, showKey = true }: { q: ReviewQuestion; showKey?: boolean }) {
  const key = showKey ? describeKey(q) : null;
  return (
    <li className="card p-4">
      <div className="flex items-start gap-3">
        <ScoreIcon q={q} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-500">Question {q.number} · {QUESTION_TYPES[q.question_type] ?? q.question_type}{q.competency ? ` · ${q.competency}` : ""}</p>
            <Badge tone={q.score === null ? "amber" : "slate"}>{q.score === null ? "Being checked" : `${q.score} / ${q.max_points}`}</Badge>
          </div>
          <p className="mt-1 text-sm whitespace-pre-line text-slate-900">{q.stem}</p>
          <dl className="mt-2 space-y-1 text-sm">
            <div><dt className="inline text-slate-500">Your answer: </dt><dd className="inline whitespace-pre-line text-slate-800">{describeResponse(q)}</dd></div>
            {key && <div><dt className="inline text-slate-500">Correct answer: </dt><dd className="inline text-slate-800">{key}</dd></div>}
          </dl>
          {q.explanation && <p className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">{q.explanation}</p>}
          {q.feedback && <p className="mt-2 rounded-md bg-brand-50 px-3 py-2 text-xs text-brand-900">Feedback: {q.feedback}</p>}
        </div>
      </div>
    </li>
  );
}
