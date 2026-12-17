import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCheck, Pencil, RefreshCw, RotateCcw, Save, Sparkles, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ReferencePicker } from "@/components/ReferenceMaterials";
import { toPayload, validateDraft, withTypeDefaults, type QuestionDraft } from "@/components/questions/draft";
import { QuestionCard } from "@/components/questions/QuestionCard";
import { QuestionForm } from "@/components/questions/QuestionForm";
import { Alert, Badge, Button, Card, Checkbox, Input, Modal, PageHeader, Select, Textarea, useToast } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { ASSESSMENT_TYPES, QUESTION_TYPES } from "@/lib/format";
import { opts, useBlueprints, useCompetencies, useGradeLevels, useSubjects } from "@/lib/hooks";
import { defaultGeneratorConfig, GENERATOR_STORE as STORE, type GenItem, type GeneratorConfig, type GenResult } from "./generatorStore";

type Review = GenItem & { status: "pending" | "approved" | "rejected" };

export default function GeneratorPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const blueprints = useBlueprints();
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<{ provider: string; ai_available: boolean; message: string }>("/ai/status") });
  const saved = useMemo(() => { try { return JSON.parse(sessionStorage.getItem(STORE) ?? "null"); } catch { return null; } }, []);
  const [cfg, setCfg] = useState<GeneratorConfig>(() => ({ ...defaultGeneratorConfig(), ...(saved?.cfg ?? {}) }));
  const [items, setItems] = useState<Review[]>(saved?.items ?? []);
  const [meta, setMeta] = useState<Omit<GenResult, "items"> | null>(saved?.meta ?? null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState<{ index: number; draft: QuestionDraft } | null>(null);
  const [editErrors, setEditErrors] = useState<string[]>([]);
  const [saveOpen, setSaveOpen] = useState(false);
  const [itemErrors, setItemErrors] = useState<Record<number, string[]>>({});
  const comps = useCompetencies({ subject_id: cfg.subject_id, grade_level_id: cfg.grade_level_id, quarter: cfg.quarter });

  useEffect(() => { sessionStorage.setItem(STORE, JSON.stringify({ cfg, items, meta })); }, [cfg, items, meta]);

  const totalCount = Object.values(cfg.type_counts as Record<string, number>).reduce((a, b) => a + (Number(b) || 0), 0);
  const diffTotal = Object.values(cfg.difficulty as Record<string, number>).reduce((a, b) => a + (Number(b) || 0), 0);

  const generate = useMutation({
    mutationFn: () => api.post<GenResult>("/ai/generate", {
      title: cfg.title.trim(), assessment_type: cfg.assessment_type, subject_id: num(cfg.subject_id), grade_level_id: num(cfg.grade_level_id), quarter: num(cfg.quarter),
      competency_ids: cfg.competency_ids, competency_text: cfg.competency_text.trim() || null, type_counts: cfg.type_counts, difficulty: cfg.difficulty,
      language: cfg.language, duration_minutes: num(cfg.duration_minutes), total_points: num(cfg.total_points), reference_text: cfg.reference_text.trim() || null,
      reference_material_ids: cfg.reference_material_ids, blueprint_id: num(cfg.blueprint_id), provider: cfg.template_only ? "template" : null,
    }),
    onSuccess: (r) => {
      setItems(r.items.map((i) => ({ ...i, status: "pending" })));
      const { items: _i, ...rest } = r;
      setMeta(rest);
      setItemErrors({});
      toast.success(`${r.items.length} item(s) generated for your review.`);
    },
    onError: (e) => toast.error(e),
  });

  const regenerate = useMutation({
    mutationFn: (index: number) => {
      const it = items[index];
      return api.post<GenItem>("/ai/regenerate", {
        spec: { question_type: it.question_type, difficulty: it.difficulty, cognitive_level: it.cognitive_level, competency_id: it.competency_id, competency_text: it.competency_text ?? cfg.competency_text, points: it.points },
        subject_id: num(cfg.subject_id), grade_level_id: num(cfg.grade_level_id), language: cfg.language, reference_text: cfg.reference_text.trim() || null,
        reference_material_ids: cfg.reference_material_ids, existing_stems: items.map((x) => x.stem), provider: cfg.template_only ? "template" : null,
      });
    },
    onSuccess: (item, index) => { setItems((prev) => prev.map((x, i) => (i === index ? { ...item, status: "pending" } : x))); toast.success(`Item ${index + 1} regenerated.`); },
    onError: (e) => toast.error(e),
  });

  function startGenerate() {
    const err: Record<string, string> = {};
    if (cfg.title.trim().length < 3) err.title = "Enter an assessment title.";
    if (totalCount < 1 || totalCount > 100) err.types = "Request between 1 and 100 questions.";
    if (diffTotal !== 100) err.difficulty = `Difficulty percentages must add up to 100 (currently ${diffTotal}).`;
    if (!cfg.blueprint_id && !cfg.competency_ids.length && !cfg.competency_text.trim()) err.competency = "Select at least one learning competency, use a TOS, or type the competency.";
    setErrors(err);
    if (!Object.keys(err).length) generate.mutate();
  }

  function toDraft(it: GenItem): QuestionDraft {
    return withTypeDefaults({ ...it, language: cfg.language, subject_id: num(cfg.subject_id), grade_level_id: num(cfg.grade_level_id), quarter: num(cfg.quarter), image_attachment_id: null, tags: [], visibility: "private", ai_provider: it.provider ?? null });
  }

  const approved = items.filter((i) => i.status === "approved");
  const setStatus = (index: number, s: Review["status"]) => setItems((prev) => prev.map((x, i) => (i === index ? { ...x, status: s } : x)));

  // ------------------------------------------------------------ save
  const [saveCfg, setSaveCfg] = useState({ visibility: "private", create_assessment: true, instructions: "Read each question carefully and choose or write the best answer.", passing_percentage: "75" });
  const save = useMutation({
    mutationFn: () => api.post<{ question_ids: number[]; assessment_id: number | null }>("/ai/save", {
      items: approved.map((it) => {
        const p = toPayload(toDraft(it));
        return { question_type: p.question_type, stem: p.stem, options: p.options, answer_key: p.answer_key, explanation: p.explanation, learning_objective: p.learning_objective,
          difficulty: p.difficulty, cognitive_level: p.cognitive_level, competency_id: p.competency_id, points: p.points, source: it.source, provider: it.provider ?? null, tags: [] };
      }),
      subject_id: num(cfg.subject_id), grade_level_id: num(cfg.grade_level_id), quarter: num(cfg.quarter), language: cfg.language, visibility: saveCfg.visibility,
      create_assessment: saveCfg.create_assessment,
      assessment: saveCfg.create_assessment ? { title: cfg.title.trim(), assessment_type: cfg.assessment_type, instructions: saveCfg.instructions, duration_minutes: num(cfg.duration_minutes), passing_percentage: Number(saveCfg.passing_percentage) || 75, blueprint_id: num(cfg.blueprint_id) } : null,
    }),
    onSuccess: (r) => {
      toast.success(`${r.question_ids.length} question(s) saved to your bank.`);
      sessionStorage.removeItem(STORE);
      navigate(r.assessment_id ? `/assessments/${r.assessment_id}` : "/questions");
    },
    onError: (e) => {
      if (e instanceof ApiError && e.detail && typeof e.detail === "object" && Array.isArray((e.detail as any).items)) {
        const map: Record<number, string[]> = {};
        (e.detail as any).items.forEach((x: { item: number; errors: string[] }) => { map[approvedIndexes[x.item - 1]] = x.errors; });
        setItemErrors(map);
        setSaveOpen(false);
        toast.error("Some approved items need changes before saving. They are highlighted below.");
      } else toast.error(errorMessage(e));
    },
  });
  const approvedIndexes = items.map((x, i) => (x.status === "approved" ? i : -1)).filter((i) => i >= 0);

  function approve(index: number) {
    const problems = validateDraft(toDraft(items[index]));
    if (problems.length) {
      setItemErrors({ ...itemErrors, [index]: problems });
      toast.error(`Item ${index + 1} needs editing before it can be approved.`);
      return;
    }
    const next = { ...itemErrors };
    delete next[index];
    setItemErrors(next);
    setStatus(index, "approved");
  }

  return (
    <>
      <PageHeader title="AI assessment generator" description="Generate draft questions from your learning competencies and reference materials, then review, edit and approve each item before saving." />
      {status.data && (
        <Alert className="mb-4" tone={status.data.ai_available ? "info" : "warning"} title={status.data.ai_available ? `AI provider: ${status.data.provider}` : "Template engine (no AI provider configured)"}>
          {status.data.message} Only competency statements and the reference text you supply are sent for generation; learner information is never included.
        </Alert>
      )}
      <div className="grid gap-5 xl:grid-cols-[26rem_1fr]">
        {/* ------------------------------------------------------------ configuration */}
        <div className="space-y-4">
          <Card title="1. Assessment details">
            <div className="grid gap-3 sm:grid-cols-2">
              <Input wrapperClassName="sm:col-span-2" label="Assessment title" required value={cfg.title} error={errors.title} onChange={(e) => setCfg({ ...cfg, title: e.target.value })} />
              <Select label="Assessment type" options={Object.entries(ASSESSMENT_TYPES).map(([v, l]) => ({ value: v, label: l }))} value={cfg.assessment_type} onChange={(e) => setCfg({ ...cfg, assessment_type: e.target.value })} />
              <Select label="Language" options={["English", "Filipino"].map((x) => ({ value: x, label: x }))} value={cfg.language} onChange={(e) => setCfg({ ...cfg, language: e.target.value })} />
              <Select label="Subject" placeholder="Select" options={opts(subjects.data, (s) => s.name)} value={cfg.subject_id} onChange={(e) => setCfg({ ...cfg, subject_id: e.target.value, competency_ids: [] })} />
              <Select label="Grade level" placeholder="Select" options={opts(grades.data, (g) => g.name)} value={cfg.grade_level_id} onChange={(e) => setCfg({ ...cfg, grade_level_id: e.target.value, competency_ids: [] })} />
              <Select label="Quarter" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Quarter ${q}` }))} value={cfg.quarter} onChange={(e) => setCfg({ ...cfg, quarter: e.target.value, competency_ids: [] })} />
              <Input label="Duration (minutes)" type="number" min={1} value={cfg.duration_minutes} onChange={(e) => setCfg({ ...cfg, duration_minutes: e.target.value })} />
              <Input label="Total points (optional)" type="number" min={1} value={cfg.total_points} onChange={(e) => setCfg({ ...cfg, total_points: e.target.value })} hint="Points are spread across items." />
              <Select label="Follow a TOS (optional)" placeholder="No TOS" options={opts(blueprints.data, (b) => `${b.title} (${b.total_items} items)`)} value={cfg.blueprint_id} onChange={(e) => setCfg({ ...cfg, blueprint_id: e.target.value })} />
            </div>
          </Card>
          <Card title="2. Learning competencies" description="Generation is grounded on the competencies you select or type. Verify mappings against your official curriculum guide.">
            {errors.competency && <p className="mb-2 text-xs text-red-600">{errors.competency}</p>}
            <div className="max-h-56 space-y-1.5 overflow-auto">
              {(comps.data ?? []).map((c) => (
                <Checkbox key={c.id} label={`${c.code ? `${c.code} – ` : ""}${c.description}`} hint={c.is_illustrative ? "Illustrative example" : c.is_verified ? "Verified" : "Unverified"}
                  checked={cfg.competency_ids.includes(c.id)} onChange={(v) => setCfg({ ...cfg, competency_ids: v ? [...cfg.competency_ids, c.id] : cfg.competency_ids.filter((x: number) => x !== c.id) })} />
              ))}
              {comps.data && !comps.data.length && <p className="text-xs text-slate-500">No competencies saved for this subject, grade and quarter. Type one below or add them under Subjects &amp; Competencies.</p>}
            </div>
            <Textarea className="mt-3" label="Or type the competency / topic" rows={2} value={cfg.competency_text} onChange={(e) => setCfg({ ...cfg, competency_text: e.target.value })} />
          </Card>
          <Card title="3. Question formats and difficulty">
            {errors.types && <p className="mb-2 text-xs text-red-600">{errors.types}</p>}
            <div className="grid grid-cols-2 gap-2">
              {Object.entries(QUESTION_TYPES).map(([k, label]) => (
                <label key={k} className="flex items-center justify-between gap-2 rounded-md border border-slate-200 px-2 py-1 text-sm">
                  <span className="truncate">{label}</span>
                  <input type="number" min={0} max={100} aria-label={`${label} count`} className="w-16 rounded border border-slate-300 px-1.5 py-0.5 text-right text-sm" value={cfg.type_counts[k] ?? 0}
                    onChange={(e) => setCfg({ ...cfg, type_counts: { ...cfg.type_counts, [k]: Math.max(0, Number(e.target.value) || 0) } })} />
                </label>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-500">Total: {totalCount} item(s)</p>
            <p className="mt-3 label">Difficulty distribution (%)</p>
            <div className="grid grid-cols-3 gap-2">
              {["easy", "moderate", "difficult"].map((d) => (
                <Input key={d} label={d.charAt(0).toUpperCase() + d.slice(1)} type="number" min={0} max={100} value={cfg.difficulty[d]} onChange={(e) => setCfg({ ...cfg, difficulty: { ...cfg.difficulty, [d]: Number(e.target.value) || 0 } })} />
              ))}
            </div>
            {errors.difficulty && <p className="mt-1 text-xs text-red-600">{errors.difficulty}</p>}
          </Card>
          <Card title="4. Reference materials (optional)" description="Lesson notes or curriculum excerpts improve relevance. Do not include learner data.">
            <ReferencePicker selected={cfg.reference_material_ids} onChange={(ids) => setCfg({ ...cfg, reference_material_ids: ids })} />
            <Textarea className="mt-3" label="Or paste reference text" rows={4} value={cfg.reference_text} onChange={(e) => setCfg({ ...cfg, reference_text: e.target.value })} />
            {status.data?.ai_available && <div className="mt-3"><Checkbox label="Use the built-in template engine only (no AI request)" checked={cfg.template_only} onChange={(v) => setCfg({ ...cfg, template_only: v })} /></div>}
          </Card>
          <Button className="w-full" icon={Sparkles} loading={generate.isPending} onClick={startGenerate}>{items.length ? "Generate again (replaces review list)" : "Generate questions"}</Button>
        </div>

        {/* ------------------------------------------------------------ review */}
        <div>
          {meta && (
            <div className="mb-4 space-y-2">
              <Alert tone="info" title={`Review ${items.length} draft item(s)`}>
                {meta.disclaimer} Provider: {meta.provider}. AI items: {meta.summary.ai_items}, template items: {meta.summary.template_items}{meta.summary.scaffolds ? `, scaffolds needing completion: ${meta.summary.scaffolds}` : ""}.
              </Alert>
              {meta.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
            </div>
          )}
          {items.length > 0 ? (
            <>
              <div className="sticky top-14 z-10 mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 backdrop-blur">
                <div className="flex gap-2 text-sm">
                  <Badge tone="green">{approved.length} approved</Badge>
                  <Badge tone="red">{items.filter((i) => i.status === "rejected").length} rejected</Badge>
                  <Badge>{items.filter((i) => i.status === "pending").length} pending</Badge>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" icon={CheckCheck} onClick={() => items.forEach((_, i) => items[i].status === "pending" && !validateDraft(toDraft(items[i])).length && setStatus(i, "approved"))}>Approve all valid</Button>
                  <Button size="sm" icon={Save} disabled={!approved.length} onClick={() => setSaveOpen(true)}>Save approved ({approved.length})</Button>
                </div>
              </div>
              <div className="space-y-3">
                {items.map((it, i) => (
                  <div key={it.temp_id} className={it.status === "rejected" ? "opacity-50" : it.status === "approved" ? "rounded-xl ring-2 ring-emerald-300" : ""}>
                    <QuestionCard q={toDraft(it)} number={i + 1} competency={it.competency_text}
                      meta={<>
                        <Badge tone={it.source === "ai" ? "violet" : "slate"}>{it.source === "ai" ? `AI${it.provider ? ` · ${it.provider}` : ""}` : "Template"}</Badge>
                        {it.needs_completion && <Badge tone="amber"><AlertTriangle className="size-3" /> Needs completion</Badge>}
                        {it.status === "approved" && <Badge tone="green">Approved</Badge>}
                        {it.status === "rejected" && <Badge tone="red">Rejected</Badge>}
                      </>}
                      actions={<>
                        <Button size="sm" variant="ghost" icon={Pencil} onClick={() => { setEditing({ index: i, draft: toDraft(it) }); setEditErrors([]); }}>Edit</Button>
                        <Button size="sm" variant="ghost" icon={RefreshCw} loading={regenerate.isPending && regenerate.variables === i} onClick={() => regenerate.mutate(i)}>Regenerate</Button>
                        {it.status !== "approved" && <Button size="sm" variant="ghost" icon={Check} onClick={() => approve(i)}>Approve</Button>}
                        {it.status !== "rejected" ? <Button size="sm" variant="ghost" icon={X} onClick={() => setStatus(i, "rejected")}>Reject</Button>
                          : <Button size="sm" variant="ghost" icon={RotateCcw} onClick={() => setStatus(i, "pending")}>Undo</Button>}
                      </>} />
                    {(it.warnings?.length || itemErrors[i]) && (
                      <div className="mt-1 space-y-1">
                        {it.warnings?.map((w) => <p key={w} className="text-xs text-amber-700">⚠ {w}</p>)}
                        {itemErrors[i]?.map((w) => <p key={w} className="text-xs text-red-600">✕ {w}</p>)}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="card flex h-full min-h-80 flex-col items-center justify-center p-8 text-center">
              <Sparkles className="size-10 text-brand-300" />
              <p className="mt-3 font-medium text-slate-800">Generated items appear here for review</p>
              <p className="mt-1 max-w-md text-sm text-slate-500">Nothing is saved until you approve items and click Save. Every item can be edited, regenerated or rejected.</p>
            </div>
          )}
        </div>
      </div>

      {editing && (
        <Modal open onClose={() => setEditing(null)} title={`Edit item ${editing.index + 1}`} size="lg"
          footer={<><Button variant="outline" onClick={() => setEditing(null)}>Cancel</Button><Button onClick={() => {
            const problems = validateDraft(editing.draft);
            setEditErrors(problems);
            if (problems.length) return;
            const d = editing.draft;
            setItems((prev) => prev.map((x, i) => (i === editing.index ? { ...x, question_type: d.question_type, stem: d.stem, options: d.options, answer_key: d.answer_key, explanation: d.explanation,
              learning_objective: d.learning_objective, difficulty: d.difficulty, cognitive_level: d.cognitive_level, competency_id: d.competency_id, points: d.points, needs_completion: false, status: "approved" } : x)));
            const next = { ...itemErrors };
            delete next[editing.index];
            setItemErrors(next);
            setEditing(null);
          }}>Save and approve</Button></>}>
          {editErrors.length > 0 && <Alert tone="error" className="mb-3"><ul className="list-disc pl-5">{editErrors.map((e) => <li key={e}>{e}</li>)}</ul></Alert>}
          <QuestionForm compact value={editing.draft} onChange={(d) => setEditing({ ...editing, draft: d })} />
        </Modal>
      )}
      <Modal open={saveOpen} onClose={() => setSaveOpen(false)} title="Save approved items"
        footer={<><Button variant="outline" onClick={() => setSaveOpen(false)}>Cancel</Button><Button icon={Save} loading={save.isPending} onClick={() => save.mutate()}>Save {approved.length} item(s)</Button></>}>
        <div className="space-y-3">
          <p className="text-sm text-slate-600">{approved.length} approved item(s) will be added to your question bank, tagged with their source. Rejected and pending items are discarded.</p>
          <Select label="Visibility" options={[{ value: "private", label: "Private – only me" }, { value: "school", label: "Share with teachers in my school" }]} value={saveCfg.visibility} onChange={(e) => setSaveCfg({ ...saveCfg, visibility: e.target.value })} />
          <Checkbox label={`Also create a draft assessment “${cfg.title || "Untitled"}”`} checked={saveCfg.create_assessment} onChange={(v) => setSaveCfg({ ...saveCfg, create_assessment: v })} />
          {saveCfg.create_assessment && (
            <>
              <Textarea label="Instructions" rows={2} value={saveCfg.instructions} onChange={(e) => setSaveCfg({ ...saveCfg, instructions: e.target.value })} />
              <Input label="Passing percentage" type="number" min={0} max={100} value={saveCfg.passing_percentage} onChange={(e) => setSaveCfg({ ...saveCfg, passing_percentage: e.target.value })} />
            </>
          )}
        </div>
      </Modal>
    </>
  );
}

function num(v: unknown): number | null {
  if (v === "" || v === null || v === undefined) return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
