import type { ReactNode } from "react";
import { describeKey } from "@/components/exam/AnswerReview";
import { Badge } from "@/components/ui";
import { QUESTION_TYPES, titleCase } from "@/lib/format";
import { blankCount, usesOptions, type QuestionDraft } from "./draft";

const DIFF_TONE = { easy: "green", moderate: "blue", difficult: "violet" } as const;

/** Read-only rendering of a question with its key (teacher view). */
export function QuestionCard({ q, number, actions, meta, competency }: {
  q: QuestionDraft & { id?: number }; number?: number; actions?: ReactNode; meta?: ReactNode; competency?: string | null;
}) {
  const k = q.answer_key ?? {};
  const optionList = usesOptions(q) ? q.options : [];
  const key = describeKey({ options: optionList.map((o, i) => ({ id: i, label: String.fromCharCode(65 + i), text: o.text, is_correct: o.is_correct })), answer_key: k, question_type: q.question_type });
  return (
    <div className="card p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {number !== undefined && <span className="mr-1 text-sm font-semibold text-slate-500">{number}.</span>}
          <Badge tone="blue">{QUESTION_TYPES[q.question_type] ?? q.question_type}</Badge>
          <Badge tone={DIFF_TONE[q.difficulty as keyof typeof DIFF_TONE] ?? "slate"}>{titleCase(q.difficulty)}</Badge>
          <Badge>{titleCase(q.cognitive_level)}</Badge>
          <Badge>{q.points} pt</Badge>
          {meta}
        </div>
        {actions && <div className="flex flex-wrap gap-1">{actions}</div>}
      </div>
      <p className="mt-2 text-sm whitespace-pre-line text-slate-900">{q.stem}</p>
      {q.image_url && <img src={q.image_url} alt="" className="mt-2 max-h-40 rounded border border-slate-200" />}
      {optionList.length > 0 && (
        <ol className="mt-2 space-y-1 text-sm">
          {optionList.map((o, i) => (
            <li key={i} className={o.is_correct ? "font-medium text-emerald-700" : "text-slate-700"}>{String.fromCharCode(65 + i)}. {o.text}{o.is_correct && " ✓"}</li>
          ))}
        </ol>
      )}
      {q.question_type === "matching" && Array.isArray(k.pairs) && (
        <table className="mt-2 text-sm"><tbody>{k.pairs.map((p: { left: string; right: string }, i: number) => <tr key={i}><td className="pr-4 text-slate-700">{i + 1}. {p.left}</td><td className="text-emerald-700">→ {p.right}</td></tr>)}</tbody></table>
      )}
      {!optionList.length && q.question_type !== "matching" && key && <p className="mt-2 text-sm"><span className="text-slate-500">Answer: </span><span className="text-emerald-700">{key}</span></p>}
      {q.question_type === "fill_blank" && <p className="text-xs text-slate-500">{blankCount(q.stem)} blank(s)</p>}
      {Array.isArray(k.rubric) && k.rubric.length > 0 && (
        <p className="mt-1 text-xs text-slate-500">Rubric: {k.rubric.map((c: { name: string; max_points: number }) => `${c.name} (${c.max_points})`).join(", ")}</p>
      )}
      {competency && <p className="mt-2 text-xs text-slate-500">Competency: {competency}</p>}
      {q.explanation && <p className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">{q.explanation}</p>}
    </div>
  );
}
