import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, BookOpenCheck, Copy, Download, FileUp, History, Pencil, Plus, Search, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ImportDialog } from "@/components/ImportDialog";
import { fromQuestion } from "@/components/questions/draft";
import { QuestionCard } from "@/components/questions/QuestionCard";
import { QuestionEditorModal } from "@/components/questions/QuestionEditorModal";
import { Badge, Button, Checkbox, EmptyState, Input, Modal, PageHeader, Pagination, QueryState, Select, Table, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { COGNITIVE_LEVELS, DIFFICULTIES, fmtDate, fmtNum, QUESTION_TYPES, titleCase } from "@/lib/format";
import { opts, useCompetencies, useGradeLevels, useSubjects } from "@/lib/hooks";
import type { Page, Question } from "@/lib/types";

interface Usage { question_id: number; times_used: number; total_responses: number; assessments: { assessment_id: number; title: string; status: string; owner: string; created_at: string; difficulty_index: number | null; discrimination_index: number | null; recommendation: string | null }[] }

function UsageModal({ q, onClose }: { q: Question; onClose: () => void }) {
  const usage = useQuery({ queryKey: ["questions", q.id, "usage"], queryFn: () => api.get<Usage>(`/questions/${q.id}/usage`) });
  return (
    <Modal open onClose={onClose} title="Question usage history" size="lg">
      <p className="mb-3 text-sm text-slate-700">{q.stem}</p>
      <QueryState query={usage}>
        {(u) => u.assessments.length ? (
          <>
            <p className="mb-2 text-xs text-slate-500">Used in {u.times_used} assessment(s) · {u.total_responses} learner response(s)</p>
            <Table>
              <thead><tr><th>Assessment</th><th>Owner</th><th>Status</th><th>p</th><th>D</th><th>Decision</th></tr></thead>
              <tbody>{u.assessments.map((a) => (
                <tr key={a.assessment_id}><td>{a.title}</td><td className="text-xs">{a.owner}</td><td><Badge>{a.status}</Badge></td>
                  <td className="tabular-nums">{fmtNum(a.difficulty_index)}</td><td className="tabular-nums">{fmtNum(a.discrimination_index)}</td>
                  <td>{a.recommendation ? <Badge tone={a.recommendation === "retain" ? "green" : a.recommendation === "reject" ? "red" : "amber"}>{a.recommendation}</Badge> : "-"}</td></tr>
              ))}</tbody>
            </Table>
            <p className="mt-2 text-xs text-slate-500">p = difficulty index, D = discrimination index from the most recent item analysis of each assessment.</p>
          </>
        ) : <p className="text-sm text-slate-500">This question has not been used in an assessment yet.</p>}
      </QueryState>
    </Modal>
  );
}

export default function QuestionBankPage() {
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const [f, setF] = useState({ q: "", subject_id: "", grade_level_id: "", quarter: "", competency_id: "", question_type: "", difficulty: "", cognitive_level: "", tag: "", source: "", include_archived: false, mine_only: false });
  const [page, setPage] = useState(1);
  const comps = useCompetencies({ subject_id: f.subject_id, grade_level_id: f.grade_level_id, quarter: f.quarter });
  const tags = useQuery({ queryKey: ["questions", "tags"], queryFn: () => api.get<string[]>("/questions/tags") });
  const list = useQuery({
    queryKey: ["questions", f, page],
    queryFn: () => api.get<Page<Question>>("/questions", { ...f, q: f.q.trim() || undefined, page, page_size: 20 }),
    placeholderData: (p) => p,
  });
  const [editing, setEditing] = useState<Question | null | undefined>(undefined);
  const [usage, setUsage] = useState<Question | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const qc = useQueryClient();
  const toast = useToast();
  const set = (k: keyof typeof f, v: string | boolean) => { setF({ ...f, [k]: v, ...(k === "subject_id" || k === "grade_level_id" ? { competency_id: "" } : {}) }); setPage(1); };
  const archive = useMutation({
    mutationFn: (q: Question) => api.post(`/questions/${q.id}/archive`, undefined, { archived: !q.is_archived }),
    onSuccess: () => { toast.success("Question updated."); qc.invalidateQueries({ queryKey: ["questions"] }); },
    onError: (e) => toast.error(e),
  });
  const duplicate = useMutation({
    mutationFn: (q: Question) => api.post<Question>(`/questions/${q.id}/duplicate`),
    onSuccess: (q) => { toast.success("A copy was added to your bank."); qc.invalidateQueries({ queryKey: ["questions"] }); setEditing(q); },
    onError: (e) => toast.error(e),
  });
  const exportAs = (format: "json" | "csv") =>
    download("/questions/export", { format, subject_id: f.subject_id || undefined, ids: selected.size ? [...selected].join(",") : undefined }, `question_bank.${format}`).catch(toast.error);

  return (
    <>
      <PageHeader title="Question bank" description="Your reusable, categorized questions. Shared school questions are read-only; duplicate one to adapt it."
        actions={<>
          <Button variant="outline" icon={Download} onClick={() => exportAs("json")}>Export JSON{selected.size ? ` (${selected.size})` : ""}</Button>
          <Button variant="outline" icon={Download} onClick={() => exportAs("csv")}>CSV</Button>
          <Button variant="secondary" icon={FileUp} onClick={() => setImportOpen(true)}>Import</Button>
          <Link to="/generator"><Button variant="secondary" icon={Sparkles}>Generate</Button></Link>
          <Button icon={Plus} onClick={() => setEditing(null)}>New question</Button>
        </>} />
      <div className="card mb-4 space-y-3 p-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" />
            <Input aria-label="Search questions" className="pl-9" placeholder="Search question text" value={f.q} onChange={(e) => set("q", e.target.value)} />
          </div>
          <Select aria-label="Subject" placeholder="All subjects" options={opts(subjects.data, (s) => s.name)} value={f.subject_id} onChange={(e) => set("subject_id", e.target.value)} />
          <Select aria-label="Grade level" placeholder="All grades" options={opts(grades.data, (g) => g.name)} value={f.grade_level_id} onChange={(e) => set("grade_level_id", e.target.value)} />
        </div>
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Select aria-label="Quarter" placeholder="Any quarter" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Q${q}` }))} value={f.quarter} onChange={(e) => set("quarter", e.target.value)} />
          <Select aria-label="Competency" placeholder="Any competency" options={opts(comps.data, (c) => c.code ?? c.description.slice(0, 50))} value={f.competency_id} onChange={(e) => set("competency_id", e.target.value)} />
          <Select aria-label="Format" placeholder="Any format" options={Object.entries(QUESTION_TYPES).map(([v, l]) => ({ value: v, label: l }))} value={f.question_type} onChange={(e) => set("question_type", e.target.value)} />
          <Select aria-label="Difficulty" placeholder="Any difficulty" options={DIFFICULTIES.map((x) => ({ value: x, label: titleCase(x) }))} value={f.difficulty} onChange={(e) => set("difficulty", e.target.value)} />
          <Select aria-label="Cognitive level" placeholder="Any level" options={COGNITIVE_LEVELS.map((x) => ({ value: x, label: titleCase(x) }))} value={f.cognitive_level} onChange={(e) => set("cognitive_level", e.target.value)} />
          <Select aria-label="Tag" placeholder="Any tag" options={(tags.data ?? []).map((t) => ({ value: t, label: t }))} value={f.tag} onChange={(e) => set("tag", e.target.value)} />
        </div>
        <div className="flex flex-wrap gap-4">
          <Select aria-label="Source" placeholder="Any source" options={[{ value: "manual", label: "Written manually" }, { value: "ai", label: "AI-generated" }, { value: "template", label: "Template generator" }, { value: "import", label: "Imported" }]} value={f.source} onChange={(e) => set("source", e.target.value)} />
          <Checkbox label="Only my questions" checked={f.mine_only} onChange={(v) => set("mine_only", v)} />
          <Checkbox label="Include archived" checked={f.include_archived} onChange={(v) => set("include_archived", v)} />
          {selected.size > 0 && <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>Clear selection ({selected.size})</Button>}
        </div>
      </div>
      <QueryState query={list}>
        {(d) => d.items.length ? (
          <>
            <div className="space-y-3">
              {d.items.map((q) => (
                <div key={q.id} className="flex gap-2">
                  <input type="checkbox" className="mt-5 size-4 shrink-0" aria-label="Select for export" checked={selected.has(q.id)}
                    onChange={(e) => { const s = new Set(selected); if (e.target.checked) s.add(q.id); else s.delete(q.id); setSelected(s); }} />
                  <div className="min-w-0 flex-1">
                    <QuestionCard q={{ ...fromQuestion(q), id: q.id }} competency={q.competency}
                      meta={<>
                        {q.is_archived && <Badge tone="orange">Archived</Badge>}
                        {q.source !== "manual" && <Badge tone="violet">{titleCase(q.source)}</Badge>}
                        {q.competency_id && (q.competency_verified ? <Badge tone="green">Verified competency</Badge> : <Badge tone="amber">Unverified competency</Badge>)}
                        {q.visibility === "school" && <Badge>Shared</Badge>}
                        {q.subject && <span className="text-xs text-slate-500">{q.subject} · {q.grade_level}{q.quarter ? ` · Q${q.quarter}` : ""}</span>}
                      </>}
                      actions={<>
                        <Button size="sm" variant="ghost" icon={History} onClick={() => setUsage(q)} title="Usage history">{q.usage_count ?? 0}</Button>
                        {q.can_edit !== false && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEditing(q)} aria-label="Edit" />}
                        <Button size="sm" variant="ghost" icon={Copy} loading={duplicate.isPending && duplicate.variables?.id === q.id} onClick={() => duplicate.mutate(q)} aria-label="Duplicate" />
                        {q.can_edit !== false && <Button size="sm" variant="ghost" icon={q.is_archived ? ArchiveRestore : Archive} onClick={() => archive.mutate(q)} aria-label={q.is_archived ? "Restore" : "Archive"} />}
                      </>} />
                    <p className="mt-1 text-right text-xs text-slate-400">By {q.owner_name} · {fmtDate(q.created_at)}</p>
                  </div>
                </div>
              ))}
            </div>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={BookOpenCheck} title="No questions match" action={<Button icon={Plus} onClick={() => setEditing(null)}>Write a question</Button>}>Write questions, generate them from competencies, or import a JSON/CSV file.</EmptyState>}
      </QueryState>
      {editing !== undefined && <QuestionEditorModal question={editing} onClose={() => setEditing(undefined)}
        defaults={{ subject_id: f.subject_id ? Number(f.subject_id) : null, grade_level_id: f.grade_level_id ? Number(f.grade_level_id) : null, quarter: f.quarter ? Number(f.quarter) : null }} />}
      {usage && <UsageModal q={usage} onClose={() => setUsage(null)} />}
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} title="Import questions" endpoint="/questions/import" accept=".json,.csv"
        help={<>Upload an ASSESSIFY JSON export or a CSV with the columns <code>question_type, stem, option_a…option_e, correct, acceptable_answers, explanation, difficulty, cognitive_level, points, subject_code, grade_code, quarter, competency_code, tags</code>. Every row is validated before anything is saved.</>}
        onDone={(r) => { toast.success(`${r.created ?? 0} question(s) imported.`); qc.invalidateQueries({ queryKey: ["questions"] }); setImportOpen(false); }} />
    </>
  );
}
