import { ImagePlus, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Alert, Button, Checkbox, cn, Input, Select, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { COGNITIVE_LEVELS, DIFFICULTIES, QUESTION_TYPES, titleCase } from "@/lib/format";
import { opts, useCompetencies, useGradeLevels, useSubjects } from "@/lib/hooks";
import { blankCount, defaultRubric, usesOptions, withTypeDefaults, type QuestionDraft, type RubricCriterion } from "./draft";

function ListEditor({ label, values, onChange, placeholder, min = 1, hint }: { label: string; values: string[]; onChange: (v: string[]) => void; placeholder?: string; min?: number; hint?: string }) {
  return (
    <div>
      <p className="label">{label}</p>
      <div className="space-y-2">
        {values.map((v, i) => (
          <div key={i} className="flex gap-2">
            <input className="input" aria-label={`${label} ${i + 1}`} value={v} placeholder={placeholder} onChange={(e) => onChange(values.map((x, j) => (j === i ? e.target.value : x)))} />
            <Button variant="ghost" size="sm" icon={X} aria-label="Remove" disabled={values.length <= min} onClick={() => onChange(values.filter((_, j) => j !== i))} />
          </div>
        ))}
      </div>
      <Button className="mt-2" variant="ghost" size="sm" icon={Plus} onClick={() => onChange([...values, ""])}>Add</Button>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

export function RubricEditor({ rubric, points, onChange }: { rubric: RubricCriterion[]; points: number; onChange: (r: RubricCriterion[]) => void }) {
  const total = rubric.reduce((s, c) => s + Number(c.max_points || 0), 0);
  const set = (i: number, patch: Partial<RubricCriterion>) => onChange(rubric.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-medium text-slate-800">Scoring rubric</p>
        <span className={cn("text-xs", Math.abs(total - points) > 0.001 ? "text-amber-700" : "text-slate-500")}>Total {total} / item {points} pt</span>
      </div>
      {Math.abs(total - points) > 0.001 && <p className="mb-2 text-xs text-amber-700">The rubric total differs from the item's points. Teachers score against the rubric, so keep them equal unless intended.</p>}
      <div className="space-y-3">
        {rubric.map((c, i) => (
          <div key={i} className="rounded-md bg-slate-50 p-2">
            <div className="flex gap-2">
              <input className="input" aria-label={`Criterion ${i + 1} name`} placeholder="Criterion" value={c.name} onChange={(e) => set(i, { name: e.target.value })} />
              <input className="input w-24" type="number" min={0} step={0.5} aria-label={`Criterion ${i + 1} points`} value={c.max_points} onChange={(e) => set(i, { max_points: Number(e.target.value) })} />
              <Button variant="ghost" size="sm" icon={Trash2} aria-label="Remove criterion" onClick={() => onChange(rubric.filter((_, j) => j !== i))} />
            </div>
            <div className="mt-2 space-y-1 pl-2">
              {(c.levels ?? []).map((l, li) => (
                <div key={li} className="flex gap-2">
                  <input className="input w-32" placeholder="Level" aria-label="Level label" value={l.label} onChange={(e) => set(i, { levels: c.levels.map((x, k) => (k === li ? { ...x, label: e.target.value } : x)) })} />
                  <input className="input w-20" type="number" min={0} aria-label="Level points" value={l.points} onChange={(e) => set(i, { levels: c.levels.map((x, k) => (k === li ? { ...x, points: Number(e.target.value) } : x)) })} />
                  <input className="input" placeholder="Descriptor" aria-label="Level descriptor" value={l.descriptor} onChange={(e) => set(i, { levels: c.levels.map((x, k) => (k === li ? { ...x, descriptor: e.target.value } : x)) })} />
                  <Button variant="ghost" size="sm" icon={X} aria-label="Remove level" onClick={() => set(i, { levels: c.levels.filter((_, k) => k !== li) })} />
                </div>
              ))}
              <Button variant="ghost" size="sm" icon={Plus} onClick={() => set(i, { levels: [...(c.levels ?? []), { label: "", points: 0, descriptor: "" }] })}>Add performance level</Button>
            </div>
          </div>
        ))}
      </div>
      <Button className="mt-2" variant="ghost" size="sm" icon={Plus} onClick={() => onChange([...rubric, { name: "", max_points: 1, levels: [] }])}>Add criterion</Button>
    </div>
  );
}

/** Controlled editor for every supported question format. */
export function QuestionForm({ value, onChange, compact }: { value: QuestionDraft; onChange: (d: QuestionDraft) => void; compact?: boolean }) {
  const d = value;
  const k = d.answer_key ?? {};
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const comps = useCompetencies({ subject_id: d.subject_id, grade_level_id: d.grade_level_id, quarter: d.quarter });
  const toast = useToast();
  const [uploading, setUploading] = useState(false);
  const [tagInput, setTagInput] = useState("");
  const set = (patch: Partial<QuestionDraft>) => onChange({ ...d, ...patch });
  const setKey = (patch: Record<string, any>) => onChange({ ...d, answer_key: { ...k, ...patch } });
  const optionMode = usesOptions(d);
  const flexible = d.question_type === "situational" || d.question_type === "hots";

  async function uploadImage(file: File) {
    const form = new FormData();
    form.append("file", file);
    setUploading(true);
    try {
      const res = await api.upload<{ id: number; url: string }>("/files/images", form);
      set({ image_attachment_id: res.id, image_url: res.url });
    } catch (e) {
      toast.error(e);
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Select label="Question format" options={Object.entries(QUESTION_TYPES).map(([v, l]) => ({ value: v, label: l }))} value={d.question_type}
          onChange={(e) => onChange(withTypeDefaults({ ...d, question_type: e.target.value, options: e.target.value === "multiple_choice" ? d.options : [] }))} />
        <Input label="Points" type="number" min={0.5} step={0.5} value={d.points} onChange={(e) => set({ points: Number(e.target.value) })} />
        <Select label="Language" options={["English", "Filipino"].map((l) => ({ value: l, label: l }))} value={d.language} onChange={(e) => set({ language: e.target.value })} />
      </div>

      <Textarea label="Question stem" required rows={3} value={d.stem} onChange={(e) => set({ stem: e.target.value })}
        hint={d.question_type === "fill_blank" ? `Mark each blank with four underscores (____). Blanks found: ${blankCount(d.stem)}.` : undefined} />

      {!compact && (
        <div className="flex flex-wrap items-center gap-3">
          {d.image_url ? (
            <div className="flex items-center gap-2">
              <img src={d.image_url} alt="Question attachment" className="h-16 rounded border border-slate-200" />
              <Button variant="ghost" size="sm" icon={X} onClick={() => set({ image_attachment_id: null, image_url: null })}>Remove image</Button>
            </div>
          ) : (
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-sm font-medium text-brand-800 hover:underline">
              <ImagePlus className="size-4" /> {uploading ? "Uploading…" : "Attach image (PNG, JPG, GIF, WebP · max 5 MB)"}
              <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" className="sr-only" onChange={(e) => e.target.files?.[0] && uploadImage(e.target.files[0])} />
            </label>
          )}
        </div>
      )}

      {/* ------------------------------------------------ answer key by type */}
      <div className="rounded-lg border border-brand-100 bg-brand-50/40 p-3">
        <p className="mb-2 text-sm font-semibold text-brand-900">Answer key</p>
        {flexible && (
          <div className="mb-3 flex gap-2 text-sm">
            <Button size="sm" variant={optionMode ? "primary" : "outline"} onClick={() => !optionMode && onChange({ ...d, options: [0, 1, 2, 3].map((i) => ({ text: "", is_correct: i === 0 })), answer_key: {} })}>With options</Button>
            <Button size="sm" variant={!optionMode ? "primary" : "outline"} onClick={() => optionMode && onChange(withTypeDefaults({ ...d, options: [] }))}>Open response</Button>
          </div>
        )}
        {optionMode ? (
          <div className="space-y-2">
            {d.options.map((o, i) => (
              <div key={i} className="flex items-center gap-2">
                <input type="radio" name="correct-option" aria-label={`Mark option ${String.fromCharCode(65 + i)} correct`} checked={o.is_correct} className="size-4"
                  onChange={() => set({ options: d.options.map((x, j) => ({ ...x, is_correct: j === i })) })} />
                <span className="w-5 text-sm font-semibold text-slate-500">{String.fromCharCode(65 + i)}.</span>
                <input className={cn("input", o.is_correct && "border-emerald-400")} aria-label={`Option ${String.fromCharCode(65 + i)}`} value={o.text} onChange={(e) => set({ options: d.options.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} />
                <Button variant="ghost" size="sm" icon={X} aria-label="Remove option" disabled={d.options.length <= 2} onClick={() => {
                  const next = d.options.filter((_, j) => j !== i);
                  if (!next.some((x) => x.is_correct)) next[0] = { ...next[0], is_correct: true };
                  set({ options: next });
                }} />
              </div>
            ))}
            {d.options.length < 6 && <Button variant="ghost" size="sm" icon={Plus} onClick={() => set({ options: [...d.options, { text: "", is_correct: false }] })}>Add option</Button>}
            <p className="text-xs text-slate-500">Select the radio button of the single correct answer. Distractors should be plausible but clearly incorrect.</p>
          </div>
        ) : d.question_type === "true_false" ? (
          <div className="flex gap-2">
            {[true, false].map((b) => <Button key={String(b)} size="sm" variant={k.value === b ? "primary" : "outline"} onClick={() => setKey({ value: b })}>{b ? "True" : "False"}</Button>)}
          </div>
        ) : d.question_type === "identification" ? (
          <div className="space-y-2">
            <ListEditor label="Acceptable answers" values={k.acceptable ?? [""]} onChange={(v) => setKey({ acceptable: v })} hint="Near-miss spellings are flagged for teacher review instead of being marked wrong." />
            <Checkbox label="Case-sensitive" checked={!!k.case_sensitive} onChange={(v) => setKey({ case_sensitive: v })} />
          </div>
        ) : d.question_type === "fill_blank" ? (
          <div className="space-y-3">
            {Array.from({ length: Math.max(1, blankCount(d.stem)) }, (_, i) => (
              <ListEditor key={i} label={`Blank ${i + 1} – accepted answers`} values={(k.blanks?.[i] as string[]) ?? [""]}
                onChange={(v) => { const blanks = Array.from({ length: Math.max(1, blankCount(d.stem)) }, (_, j) => (k.blanks?.[j] as string[]) ?? [""]); blanks[i] = v; setKey({ blanks }); }} />
            ))}
            <Checkbox label="Case-sensitive" checked={!!k.case_sensitive} onChange={(v) => setKey({ case_sensitive: v })} />
          </div>
        ) : d.question_type === "matching" ? (
          <div className="space-y-2">
            <div className="grid grid-cols-[1fr_1fr_auto] gap-2 text-xs font-medium text-slate-500"><span>Column A (premise)</span><span>Column B (correct match)</span><span /></div>
            {(k.pairs as { left: string; right: string }[]).map((p, i) => (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-2">
                <input className="input" aria-label={`Premise ${i + 1}`} value={p.left} onChange={(e) => setKey({ pairs: k.pairs.map((x: any, j: number) => (j === i ? { ...x, left: e.target.value } : x)) })} />
                <input className="input" aria-label={`Match ${i + 1}`} value={p.right} onChange={(e) => setKey({ pairs: k.pairs.map((x: any, j: number) => (j === i ? { ...x, right: e.target.value } : x)) })} />
                <Button variant="ghost" size="sm" icon={X} aria-label="Remove pair" disabled={k.pairs.length <= 2} onClick={() => setKey({ pairs: k.pairs.filter((_: any, j: number) => j !== i) })} />
              </div>
            ))}
            <Button variant="ghost" size="sm" icon={Plus} onClick={() => setKey({ pairs: [...k.pairs, { left: "", right: "" }] })}>Add pair</Button>
            <ListEditor label="Extra choices (distractors in Column B)" min={0} values={k.extra_choices ?? []} onChange={(v) => setKey({ extra_choices: v })} />
          </div>
        ) : d.question_type === "enumeration" ? (
          <div className="space-y-2">
            <ListEditor label="Expected items" min={2} values={k.items ?? ["", ""]} onChange={(v) => setKey({ items: v })} hint="Separate alternative spellings with | (e.g. photosynthesis|photo-synthesis)." />
            <Checkbox label="Order matters" checked={!!k.ordered} onChange={(v) => setKey({ ordered: v })} />
          </div>
        ) : (
          <div className="space-y-3">
            <Textarea label="Model answer / scoring guide" rows={3} value={k.model_answer ?? ""} onChange={(e) => setKey({ model_answer: e.target.value })} />
            {d.question_type !== "essay" && (
              <ListEditor label="Acceptable short answers (optional, enables automatic checking)" min={0} values={k.acceptable ?? []} onChange={(v) => setKey({ acceptable: v })}
                hint="Responses that do not match are sent to you for review – never marked wrong automatically." />
            )}
            {d.question_type === "problem_solving" && (
              <Input label="Numeric tolerance (±)" type="number" min={0} step="any" value={k.numeric_tolerance ?? 0} onChange={(e) => setKey({ numeric_tolerance: Number(e.target.value) })} />
            )}
            {k.rubric ? <RubricEditor rubric={k.rubric} points={d.points} onChange={(r) => setKey({ rubric: r })} />
              : <Button variant="outline" size="sm" icon={Plus} onClick={() => setKey({ rubric: defaultRubric(d.points) })}>Add scoring rubric</Button>}
          </div>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Difficulty" options={DIFFICULTIES.map((x) => ({ value: x, label: titleCase(x) }))} value={d.difficulty} onChange={(e) => set({ difficulty: e.target.value })} />
        <Select label="Cognitive level (Bloom's)" options={COGNITIVE_LEVELS.map((x) => ({ value: x, label: titleCase(x) }))} value={d.cognitive_level} onChange={(e) => set({ cognitive_level: e.target.value })} />
      </div>
      {!compact && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Select label="Subject" placeholder="None" options={opts(subjects.data, (s) => s.name)} value={d.subject_id ?? ""} onChange={(e) => set({ subject_id: e.target.value ? Number(e.target.value) : null, competency_id: null })} />
            <Select label="Grade level" placeholder="None" options={opts(grades.data, (g) => g.name)} value={d.grade_level_id ?? ""} onChange={(e) => set({ grade_level_id: e.target.value ? Number(e.target.value) : null, competency_id: null })} />
            <Select label="Quarter" placeholder="None" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Quarter ${q}` }))} value={d.quarter ?? ""} onChange={(e) => set({ quarter: e.target.value ? Number(e.target.value) : null })} />
          </div>
        </>
      )}
      <Select label="Learning competency" placeholder={comps.data?.length ? "Not mapped" : "No competencies for the selected subject/grade"}
        options={opts(comps.data, (c) => `${c.code ? `${c.code} – ` : ""}${c.description}${c.is_illustrative ? " (illustrative)" : ""}`)}
        value={d.competency_id ?? ""} onChange={(e) => set({ competency_id: e.target.value ? Number(e.target.value) : null })} />
      <Textarea label="Explanation (shown to learners after results are released)" rows={2} value={d.explanation} onChange={(e) => set({ explanation: e.target.value })} />
      {!compact && (
        <>
          <Input label="Learning objective" value={d.learning_objective} onChange={(e) => set({ learning_objective: e.target.value })} />
          <div>
            <p className="label">Tags</p>
            <div className="flex flex-wrap items-center gap-1.5">
              {d.tags.map((t) => (
                <span key={t} className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                  {t}<button type="button" aria-label={`Remove tag ${t}`} onClick={() => set({ tags: d.tags.filter((x) => x !== t) })}><X className="size-3" /></button>
                </span>
              ))}
              <input className="input w-40" placeholder="Add tag and press Enter" aria-label="New tag" value={tagInput} onChange={(e) => setTagInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && tagInput.trim()) {
                    e.preventDefault();
                    const t = tagInput.trim().toLowerCase().slice(0, 50);
                    if (!d.tags.includes(t)) set({ tags: [...d.tags, t] });
                    setTagInput("");
                  }
                }} />
            </div>
          </div>
          <Select label="Visibility" options={[{ value: "private", label: "Private – only me" }, { value: "school", label: "Shared with teachers in my school (read-only)" }]}
            value={d.visibility} onChange={(e) => set({ visibility: e.target.value as "private" | "school" })} />
        </>
      )}
      {d.source && d.source !== "manual" && <Alert tone="info">Source: {titleCase(d.source)}{d.ai_provider ? ` (${d.ai_provider})` : ""}. Review accuracy and competency alignment before use.</Alert>}
    </div>
  );
}
