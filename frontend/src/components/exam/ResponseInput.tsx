import { cn } from "@/components/ui";

export interface ExamQuestion {
  id: number;
  question_type: string;
  stem: string;
  points: number;
  image_url: string | null;
  response_kind: "option" | "true_false" | "blanks" | "matching" | "list" | "short_text" | "long_text";
  options?: { id: number; text: string; label?: string; is_correct?: boolean }[];
  blank_count?: number;
  left_items?: string[];
  right_choices?: string[];
  expected_count?: number;
}

/** Response value shapes accepted by the grading engine for each response kind. */
export function isAnswered(q: ExamQuestion, value: unknown): boolean {
  if (value === null || value === undefined) return false;
  switch (q.response_kind) {
    case "option":
      return typeof value === "object" && (value as { option_id?: number }).option_id != null;
    case "true_false":
      return typeof value === "object" && typeof (value as { value?: boolean }).value === "boolean";
    case "blanks":
    case "list":
      return Array.isArray(value) && value.some((v) => String(v ?? "").trim());
    case "matching":
      return typeof value === "object" && Object.values(value as Record<string, string>).some((v) => v);
    default:
      return typeof value === "string" && value.trim().length > 0;
  }
}

const LETTERS = "ABCDEFGHIJ";

export function ResponseInput({ q, value, onChange, disabled }: { q: ExamQuestion; value: unknown; onChange: (v: unknown) => void; disabled?: boolean }) {
  const name = `q-${q.id}`;
  switch (q.response_kind) {
    case "option": {
      const selected = (value as { option_id?: number } | null)?.option_id;
      return (
        <fieldset className="space-y-2" disabled={disabled}>
          <legend className="sr-only">Choose one answer</legend>
          {(q.options ?? []).map((o, i) => (
            <label key={o.id} className={cn("flex cursor-pointer items-start gap-3 rounded-lg border px-3 py-2.5 text-sm transition",
              selected === o.id ? "border-brand-700 bg-brand-50 ring-1 ring-brand-700" : "border-slate-200 hover:border-slate-300 hover:bg-slate-50")}>
              <input type="radio" name={name} className="mt-0.5 size-4 text-brand-900" checked={selected === o.id} onChange={() => onChange({ option_id: o.id })} />
              <span className="font-semibold text-slate-500">{o.label ?? LETTERS[i]}.</span>
              <span className="text-slate-800">{o.text}</span>
            </label>
          ))}
        </fieldset>
      );
    }
    case "true_false": {
      const v = (value as { value?: boolean } | null)?.value;
      return (
        <div className="flex gap-3" role="radiogroup" aria-label="True or False">
          {[true, false].map((b) => (
            <button key={String(b)} type="button" role="radio" aria-checked={v === b} disabled={disabled} onClick={() => onChange({ value: b })}
              className={cn("min-w-28 rounded-lg border px-4 py-2.5 text-sm font-medium transition",
                v === b ? "border-brand-700 bg-brand-50 text-brand-900 ring-1 ring-brand-700" : "border-slate-200 text-slate-700 hover:bg-slate-50")}>
              {b ? "True" : "False"}
            </button>
          ))}
        </div>
      );
    }
    case "blanks":
    case "list": {
      const n = q.response_kind === "blanks" ? Math.max(1, q.blank_count ?? 1) : Math.max(1, q.expected_count ?? 1);
      const arr = Array.isArray(value) ? (value as string[]) : [];
      return (
        <div className="space-y-2">
          {Array.from({ length: n }, (_, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-16 shrink-0 text-xs font-medium text-slate-500">{q.response_kind === "blanks" ? `Blank ${i + 1}` : `${i + 1}.`}</span>
              <input className="input" disabled={disabled} value={arr[i] ?? ""} maxLength={500} aria-label={q.response_kind === "blanks" ? `Blank ${i + 1}` : `Item ${i + 1}`}
                onChange={(e) => { const next = Array.from({ length: n }, (_, j) => arr[j] ?? ""); next[i] = e.target.value; onChange(next); }} />
            </div>
          ))}
        </div>
      );
    }
    case "matching": {
      const map = (value as Record<string, string> | null) ?? {};
      return (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">Match each item in Column A with the correct answer from Column B.</p>
          {(q.left_items ?? []).map((left, i) => (
            <div key={i} className="grid items-center gap-2 sm:grid-cols-2">
              <span className="text-sm text-slate-800"><span className="font-semibold text-slate-500">{i + 1}.</span> {left}</span>
              <select className="input" disabled={disabled} value={map[String(i)] ?? ""} aria-label={`Match for ${left}`}
                onChange={(e) => onChange({ ...map, [String(i)]: e.target.value })}>
                <option value="">Select a match</option>
                {(q.right_choices ?? []).map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </div>
          ))}
        </div>
      );
    }
    case "short_text":
      return <input className="input" disabled={disabled} maxLength={500} aria-label="Your answer" placeholder="Type your answer" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} />;
    default:
      return (
        <div>
          <textarea className="input min-h-40" disabled={disabled} maxLength={20000} aria-label="Your answer" placeholder="Write your answer here" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value)} />
          <p className="mt-1 text-right text-xs text-slate-400">{((value as string) ?? "").trim().split(/\s+/).filter(Boolean).length} words</p>
        </div>
      );
  }
}
