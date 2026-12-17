import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive, ArchiveRestore, ArrowDown, ArrowLeft, ArrowUp, BarChart3, CalendarPlus, ClipboardCheck, Copy, Download, Eye, EyeOff, Lock, Pencil, Plus, Rocket, Search, Settings, Trash2, Undo2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { QuestionEditorModal } from "@/components/questions/QuestionEditorModal";
import { Alert, Badge, Button, Card, Checkbox, ConfirmDialog, EmptyState, Input, Modal, PageHeader, QueryState, Select, StatCard, StatusBadge, Table, Tabs, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ASSESSMENT_TYPES, COGNITIVE_LEVELS, fmtDate, fmtPct, fromLocalInput, QUESTION_TYPES, titleCase, toLocalInput } from "@/lib/format";
import { opts, useClasses } from "@/lib/hooks";
import type { Assessment, Page, Question } from "@/lib/types";
import { AssessmentFormModal } from "./AssessmentFormModal";

interface Item { question_id: number; sort_order: number; points: number; points_override: number | null; question_type: string; stem: string; difficulty: string; cognitive_level: string; competency: string | null; competency_id: number | null; needs_completion: boolean; review_status: string }
interface Assignment { id: number; class_id: number | null; class_name: string | null; student_id: number | null; student_name: string | null; available_from: string | null; available_until: string | null }
type Detail = Assessment & { items: Item[]; assignments: Assignment[]; locked: boolean };
interface Results {
  rows: { student_id: number; name: string; lrn: string; attempts: number; attempt_id: number | null; status: string; submitted_at: string | null; auto_submitted: boolean; score: number | null; max_score: number | null; percentage: number | null; passed: boolean | null; pending_items: number }[];
  summary: { assigned: number; submitted: number; in_progress: number; needs_review: number; graded: number; mean_percentage: number | null; passed: number };
}
interface Coverage { rows: { competency_text: string; competency_id: number | null; planned: Record<string, number>; actual: Record<string, number> }[] }

// ---------------------------------------------------------------- add from bank
function AddItemsModal({ a, onClose }: { a: Detail; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [sameSubject, setSameSubject] = useState(true);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [page, setPage] = useState(1);
  const list = useQuery({
    queryKey: ["questions", "picker", a.id, q, sameSubject, page],
    queryFn: () => api.get<Page<Question>>("/questions", { q: q.trim() || undefined, exclude_assessment_id: a.id, subject_id: sameSubject ? a.subject_id ?? undefined : undefined, grade_level_id: sameSubject ? a.grade_level_id ?? undefined : undefined, page, page_size: 25 }),
    placeholderData: (p) => p,
  });
  const qc = useQueryClient();
  const toast = useToast();
  const add = useMutation({
    mutationFn: () => api.post(`/assessments/${a.id}/items`, { question_ids: [...picked] }),
    onSuccess: () => { toast.success(`${picked.size} question(s) added.`); qc.invalidateQueries({ queryKey: ["assessment", String(a.id)] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open onClose={onClose} title="Add questions from the bank" size="xl"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={!picked.size} loading={add.isPending} onClick={() => add.mutate()}>Add {picked.size || ""} question(s)</Button></>}>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="relative min-w-60 flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" />
          <Input aria-label="Search questions" className="pl-9" placeholder="Search question text" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </div>
        {(a.subject_id || a.grade_level_id) && <Checkbox label={`Only ${[a.subject, a.grade_level].filter(Boolean).join(" ")}`} checked={sameSubject} onChange={(v) => { setSameSubject(v); setPage(1); }} />}
      </div>
      <QueryState query={list}>
        {(d) => d.items.length ? (
          <>
            <div className="max-h-[55vh] space-y-2 overflow-auto">
              {d.items.map((x) => (
                <label key={x.id} className="flex cursor-pointer items-start gap-3 rounded-lg border border-slate-200 p-3 hover:bg-slate-50">
                  <input type="checkbox" className="mt-1 size-4" checked={picked.has(x.id)} onChange={(e) => { const s = new Set(picked); if (e.target.checked) s.add(x.id); else s.delete(x.id); setPicked(s); }} />
                  <span className="min-w-0">
                    <span className="flex flex-wrap gap-1"><Badge tone="blue">{QUESTION_TYPES[x.question_type]}</Badge><Badge>{titleCase(x.difficulty)}</Badge><Badge>{titleCase(x.cognitive_level)}</Badge><Badge>{x.points} pt</Badge></span>
                    <span className="mt-1 block text-sm text-slate-800">{x.stem}</span>
                    {x.competency && <span className="text-xs text-slate-500">{x.competency}</span>}
                  </span>
                </label>
              ))}
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
              <span>{d.total} available · {picked.size} selected</span>
              <span className="flex gap-2">
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <Button size="sm" variant="outline" disabled={page * d.page_size >= d.total} onClick={() => setPage(page + 1)}>Next</Button>
              </span>
            </div>
          </>
        ) : <EmptyState title="No more questions match">Write new questions or generate them with the AI generator.</EmptyState>}
      </QueryState>
    </Modal>
  );
}

// ---------------------------------------------------------------- assignment
function AssignmentModal({ a, existing, onClose }: { a: Detail; existing: Assignment | null; onClose: () => void }) {
  const classes = useClasses();
  const [mode, setMode] = useState<"class" | "learners">(existing?.student_id ? "learners" : "class");
  const [classId, setClassId] = useState(existing?.class_id ? String(existing.class_id) : "");
  const [picked, setPicked] = useState<Set<number>>(new Set(existing?.student_id ? [existing.student_id] : []));
  const now = new Date();
  const [from, setFrom] = useState(existing ? toLocalInput(existing.available_from) : toLocalInput(now.toISOString()));
  const [until, setUntil] = useState(existing ? toLocalInput(existing.available_until) : toLocalInput(new Date(now.getTime() + 2 * 86400000).toISOString()));
  const [error, setError] = useState<string | null>(null);
  const roster = useQuery({ queryKey: ["roster", Number(classId)], queryFn: () => api.get<{ student_id: number; name: string; status: string }[]>(`/classes/${classId}/students`), enabled: mode === "learners" && !!classId });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = { class_id: mode === "class" ? Number(classId) : null, student_ids: mode === "learners" ? [...picked] : [], available_from: fromLocalInput(from), available_until: fromLocalInput(until) };
      return existing ? api.put(`/assessments/assignments/${existing.id}`, body) : api.post(`/assessments/${a.id}/assignments`, body);
    },
    onSuccess: () => { toast.success(existing ? "Schedule updated." : "Examination assigned. Learners are notified."); qc.invalidateQueries({ queryKey: ["assessment", String(a.id)] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  function submit() {
    if (mode === "class" && !classId) return setError("Select a class.");
    if (mode === "learners" && !picked.size) return setError("Select at least one learner.");
    if (from && until && new Date(until) <= new Date(from)) return setError("The closing time must be after the opening time.");
    setError(null);
    save.mutate();
  }
  return (
    <Modal open onClose={onClose} title={existing ? "Edit schedule" : "Assign and schedule"} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>Save</Button></>}>
      <div className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        {!existing && (
          <div className="flex gap-2">
            <Button size="sm" variant={mode === "class" ? "primary" : "outline"} onClick={() => setMode("class")}>Whole class</Button>
            <Button size="sm" variant={mode === "learners" ? "primary" : "outline"} onClick={() => setMode("learners")}>Selected learners</Button>
          </div>
        )}
        {!existing && <Select label="Class" placeholder="Select class" options={opts(classes.data, (c) => c.name)} value={classId} onChange={(e) => { setClassId(e.target.value); setPicked(new Set()); }} />}
        {mode === "learners" && !existing && classId && (
          <div className="max-h-56 space-y-1 overflow-auto rounded-lg border border-slate-200 p-2">
            {(roster.data ?? []).filter((r) => r.status === "active").map((r) => (
              <Checkbox key={r.student_id} label={r.name} checked={picked.has(r.student_id)} onChange={(v) => { const s = new Set(picked); if (v) s.add(r.student_id); else s.delete(r.student_id); setPicked(s); }} />
            ))}
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <Input label="Opens" type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />
          <Input label="Closes" type="datetime-local" value={until} onChange={(e) => setUntil(e.target.value)} />
        </div>
        <p className="text-xs text-slate-500">Learners can start only inside this window. {a.duration_minutes ? `Each attempt is limited to ${a.duration_minutes} minutes and never runs past the closing time.` : "There is no per-attempt time limit; attempts end at the closing time."}</p>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- page
export default function AssessmentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can } = useAuth();
  const manage = can("assessments.manage");
  const q = useQuery({ queryKey: ["assessment", id], queryFn: () => api.get<Detail>(`/assessments/${id}`) });
  const results = useQuery({ queryKey: ["assessment", id, "results"], queryFn: () => api.get<Results>(`/assessments/${id}/results`), enabled: !!q.data && q.data.status !== "draft" });
  const coverage = useQuery({ queryKey: ["assessment", id, "coverage"], queryFn: () => api.get<Coverage>(`/tos/${q.data!.blueprint_id}/coverage`, { assessment_id: id }), enabled: !!q.data?.blueprint_id });
  const [tab, setTab] = useState<"items" | "schedule" | "results" | "coverage">("items");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [creatingQ, setCreatingQ] = useState(false);
  const [editingQ, setEditingQ] = useState<Question | null>(null);
  const [assigning, setAssigning] = useState<Assignment | null | undefined>(undefined);
  const [confirm, setConfirm] = useState<null | "publish" | "unpublish" | "archive">(null);
  const [order, setOrder] = useState<{ question_id: number; points: number | null }[] | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["assessment", id] }); qc.invalidateQueries({ queryKey: ["assessments"] }); };

  useEffect(() => { setOrder(null); }, [q.data?.updated_at, q.data?.items.length]);

  const action = useMutation({
    mutationFn: ({ path, query }: { path: string; query?: Record<string, string | boolean> }) => api.post<any>(`/assessments/${id}/${path}`, undefined, query),
    onSuccess: (res, v) => {
      setConfirm(null);
      if (v.path === "duplicate") { toast.success("Copy created as a draft."); navigate(`/assessments/${res.id}`); return; }
      toast.success({ publish: "Assessment published.", unpublish: "Assessment moved back to draft.", archive: "Assessment updated.", "release-results": "Result visibility updated." }[v.path] ?? "Done.");
      refresh();
    },
    onError: (e) => { setConfirm(null); toast.error(e); },
  });
  const saveItems = useMutation({
    mutationFn: (items: { question_id: number; points: number | null }[]) => api.put(`/assessments/${id}/items`, { items }),
    onSuccess: () => { toast.success("Item order and points saved."); setOrder(null); refresh(); },
    onError: (e) => toast.error(e),
  });
  const removeItem = useMutation({
    mutationFn: (qid: number) => api.del(`/assessments/${id}/items/${qid}`),
    onSuccess: () => { toast.success("Question removed from this assessment."); refresh(); },
    onError: (e) => toast.error(e),
  });
  const delAssignment = useMutation({
    mutationFn: (aid: number) => api.del(`/assessments/assignments/${aid}`),
    onSuccess: () => { toast.success("Assignment removed."); refresh(); },
    onError: (e) => toast.error(e),
  });
  const openQuestion = async (qid: number) => {
    try { setEditingQ(await api.get<Question>(`/questions/${qid}`)); } catch (e) { toast.error(e); }
  };

  return (
    <QueryState query={q}>
      {(a) => {
        const items = order ? order.map((o) => ({ ...a.items.find((i) => i.question_id === o.question_id)!, points_override: o.points })) : a.items;
        const editable = manage && !a.locked && a.status !== "archived";
        const total = items.reduce((s, i) => s + (i.points_override ?? i.points), 0);
        const move = (idx: number, dir: -1 | 1) => {
          const base = order ?? a.items.map((i) => ({ question_id: i.question_id, points: i.points_override }));
          const next = [...base];
          const [x] = next.splice(idx, 1);
          next.splice(idx + dir, 0, x);
          setOrder(next);
        };
        const setPoints = (qid: number, v: string) => {
          const base = order ?? a.items.map((i) => ({ question_id: i.question_id, points: i.points_override }));
          setOrder(base.map((o) => (o.question_id === qid ? { ...o, points: v === "" ? null : Number(v) } : o)));
        };
        return (
          <>
            <PageHeader
              back={<Link to="/assessments" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Assessments</Link>}
              title={<span className="flex flex-wrap items-center gap-2">{a.title} <StatusBadge status={a.status} />{a.locked && <Badge tone="slate"><Lock className="size-3" /> Questions locked</Badge>}</span>}
              description={`${ASSESSMENT_TYPES[a.assessment_type] ?? a.assessment_type} · ${[a.subject, a.grade_level, a.quarter ? `Quarter ${a.quarter}` : null].filter(Boolean).join(" · ")} · ${a.item_count} items · ${a.total_points} points · ${a.duration_minutes ? `${a.duration_minutes} min` : "no time limit"} · pass at ${a.passing_percentage}%`}
              actions={<>
                <Link to={`/assessments/${a.id}/preview`}><Button variant="outline" icon={Eye}>Preview</Button></Link>
                {manage && <Button variant="outline" icon={Settings} onClick={() => setSettingsOpen(true)}>Settings</Button>}
                {manage && a.status === "draft" && <Button icon={Rocket} onClick={() => setConfirm("publish")}>Publish</Button>}
                {manage && a.status === "published" && <Button variant="outline" icon={Undo2} onClick={() => setConfirm("unpublish")}>Unpublish</Button>}
                {manage && <Button variant="ghost" icon={Copy} loading={action.isPending && action.variables?.path === "duplicate"} onClick={() => action.mutate({ path: "duplicate" })}>Duplicate</Button>}
                {manage && (a.status === "archived"
                  ? <Button variant="ghost" icon={ArchiveRestore} onClick={() => action.mutate({ path: "archive", query: { archived: false } })}>Restore</Button>
                  : <Button variant="ghost" icon={Archive} onClick={() => setConfirm("archive")}>Archive</Button>)}
              </>} />

            {a.locked && <Alert className="mb-4" tone="info">Learners have taken this assessment, so its questions and points are locked to keep results comparable. Duplicate it to make a revised version.</Alert>}

            <Tabs value={tab} onChange={setTab} tabs={[
              { value: "items", label: "Questions", count: a.item_count },
              { value: "schedule", label: "Assignments and schedule", count: a.assignments.length },
              { value: "results", label: "Results", count: a.attempt_count },
              ...(a.blueprint_id ? [{ value: "coverage" as const, label: "TOS coverage" }] : []),
            ]} />

            {tab === "items" && (
              <Card title={`${items.length} question(s) · ${total} point(s)`}
                actions={editable && <>
                  {order && <Button size="sm" loading={saveItems.isPending} onClick={() => saveItems.mutate(order)}>Save order and points</Button>}
                  {order && <Button size="sm" variant="ghost" onClick={() => setOrder(null)}>Discard</Button>}
                  <Button size="sm" variant="outline" icon={Plus} onClick={() => setCreatingQ(true)}>Write new</Button>
                  <Button size="sm" variant="secondary" icon={Search} onClick={() => setAdding(true)}>Add from bank</Button>
                </>}>
                {items.length ? (
                  <div className="overflow-x-auto">
                    <table className="table-base">
                      <thead><tr><th>#</th><th>Question</th><th>Format</th><th>Level</th><th>Points</th><th /></tr></thead>
                      <tbody>
                        {items.map((it, i) => (
                          <tr key={it.question_id}>
                            <td className="text-slate-500">{i + 1}</td>
                            <td className="max-w-xl">
                              <p className="line-clamp-2 text-sm">{it.stem}</p>
                              <p className="text-xs text-slate-500">{it.competency ?? "No competency mapped"}{it.needs_completion && <Badge className="ml-1" tone="amber">Needs completion</Badge>}</p>
                            </td>
                            <td className="text-xs">{QUESTION_TYPES[it.question_type]}</td>
                            <td className="text-xs">{titleCase(it.difficulty)}<br />{titleCase(it.cognitive_level)}</td>
                            <td>
                              {editable ? <input className="input w-20" type="number" min={0.5} step={0.5} aria-label={`Points for item ${i + 1}`} placeholder={String(it.points)}
                                value={it.points_override ?? ""} onChange={(e) => setPoints(it.question_id, e.target.value)} /> : (it.points_override ?? it.points)}
                            </td>
                            <td className="text-right whitespace-nowrap">
                              {editable && <Button size="sm" variant="ghost" icon={ArrowUp} aria-label="Move up" disabled={i === 0} onClick={() => move(i, -1)} />}
                              {editable && <Button size="sm" variant="ghost" icon={ArrowDown} aria-label="Move down" disabled={i === items.length - 1} onClick={() => move(i, 1)} />}
                              {manage && <Button size="sm" variant="ghost" icon={Pencil} aria-label="Edit question" onClick={() => openQuestion(it.question_id)} />}
                              {editable && <Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove" onClick={() => removeItem.mutate(it.question_id)} />}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {editable && <p className="mt-2 text-xs text-slate-500">Leave points blank to use each question's default points.</p>}
                  </div>
                ) : <EmptyState title="No questions yet" action={editable && <Button icon={Search} onClick={() => setAdding(true)}>Add from question bank</Button>}>Add questions from your bank, write new ones, or generate them with AI.</EmptyState>}
              </Card>
            )}

            {tab === "schedule" && (
              <Card title="Who takes this examination and when" actions={manage && a.status !== "archived" && <Button size="sm" icon={CalendarPlus} onClick={() => setAssigning(null)}>Assign</Button>}>
                {a.status === "draft" && <Alert tone="info" className="mb-3">You can schedule now; learners see the examination only after it is published.</Alert>}
                {a.assignments.length ? (
                  <Table className="border-0">
                    <thead><tr><th>Assigned to</th><th>Opens</th><th>Closes</th><th>Window</th><th /></tr></thead>
                    <tbody>
                      {a.assignments.map((x) => {
                        const now = Date.now();
                        const open = (!x.available_from || new Date(x.available_from).getTime() <= now) && (!x.available_until || new Date(x.available_until).getTime() > now);
                        const past = x.available_until && new Date(x.available_until).getTime() <= now;
                        return (
                          <tr key={x.id}>
                            <td className="font-medium">{x.class_name ?? x.student_name}</td>
                            <td className="text-xs">{fmtDate(x.available_from, true)}</td>
                            <td className="text-xs">{fmtDate(x.available_until, true)}</td>
                            <td>{past ? <Badge>Closed</Badge> : open ? <Badge tone="green">Open now</Badge> : <Badge tone="blue">Upcoming</Badge>}</td>
                            <td className="text-right">
                              {manage && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setAssigning(x)}>Edit</Button>}
                              {manage && <Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove assignment" onClick={() => delAssignment.mutate(x.id)} />}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </Table>
                ) : <p className="py-6 text-center text-sm text-slate-500">Not assigned to any class or learner yet.</p>}
              </Card>
            )}

            {tab === "results" && (
              a.status === "draft" ? <EmptyState title="No results yet">Results appear after the assessment is published and learners submit.</EmptyState> : (
                <QueryState query={results}>
                  {(r) => (
                    <div className="space-y-4">
                      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                        <StatCard label="Submitted" value={`${r.summary.submitted} / ${r.summary.assigned}`} hint={`${r.summary.in_progress} in progress`} />
                        <StatCard label="Mean percentage" value={fmtPct(r.summary.mean_percentage)} tone="violet" />
                        <StatCard label="Passed" value={r.summary.passed} tone="green" hint={`Passing score ${a.passing_percentage}%`} />
                        <StatCard label="Needs review" value={r.summary.needs_review} tone="amber" hint="Essays and ambiguous answers" />
                      </div>
                      <Card title="Learner results"
                        actions={<>
                          {manage && a.results_release === "manual" && (a.results_released_at
                            ? <Button size="sm" variant="outline" icon={EyeOff} onClick={() => action.mutate({ path: "release-results", query: { release: false } })}>Withhold results</Button>
                            : <Button size="sm" icon={Eye} onClick={() => action.mutate({ path: "release-results", query: { release: true } })}>Release results to learners</Button>)}
                          <Link to={`/item-analysis/${a.id}`}><Button size="sm" variant="secondary" icon={BarChart3}>Item analysis</Button></Link>
                          {(["pdf", "xlsx", "csv"] as const).map((f) => <Button key={f} size="sm" variant="ghost" icon={Download} onClick={() => download(`/reports/exam_results/${a.id}`, { format: f }, `results.${f}`).catch(toast.error)}>{f.toUpperCase()}</Button>)}
                        </>}>
                        <p className="mb-2 text-xs text-slate-500">{a.results_release === "immediate" ? "Results are shown to learners immediately after submission." : a.results_released_at ? `Released to learners on ${fmtDate(a.results_released_at, true)}.` : "Results are not yet visible to learners."}</p>
                        <div className="overflow-x-auto">
                          <table className="table-base">
                            <thead><tr><th>Learner</th><th>LRN</th><th>Status</th><th>Submitted</th><th>Score</th><th>Remarks</th><th /></tr></thead>
                            <tbody>
                              {r.rows.map((x) => (
                                <tr key={x.student_id}>
                                  <td className="font-medium">{x.name}</td>
                                  <td className="font-mono text-xs">{x.lrn}</td>
                                  <td><StatusBadge status={x.status} />{x.auto_submitted && <Badge className="ml-1">Auto-submitted</Badge>}</td>
                                  <td className="text-xs text-slate-500">{fmtDate(x.submitted_at, true)}</td>
                                  <td className="tabular-nums">{x.score !== null ? `${x.score}/${x.max_score} (${fmtPct(x.percentage)})` : "-"}</td>
                                  <td>{x.passed === true ? <Badge tone="green">Passed</Badge> : x.passed === false ? <Badge tone="orange">Below passing</Badge> : x.pending_items ? <Badge tone="amber">{x.pending_items} to check</Badge> : "-"}</td>
                                  <td className="text-right">{x.attempt_id && can("grading.manage") && <Link to={`/grading/${x.attempt_id}`}><Button size="sm" variant="ghost" icon={ClipboardCheck}>{x.status === "needs_review" ? "Grade" : "Review"}</Button></Link>}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </Card>
                    </div>
                  )}
                </QueryState>
              )
            )}

            {tab === "coverage" && (
              <QueryState query={coverage}>
                {(c) => (
                  <Card title="Planned (TOS) versus actual items" description="Each cell shows actual / planned. Differences are highlighted.">
                    <div className="overflow-x-auto">
                      <table className="table-base">
                        <thead><tr><th>Competency</th>{COGNITIVE_LEVELS.map((l) => <th key={l} className="text-center">{titleCase(l)}</th>)}<th className="text-center">Total</th></tr></thead>
                        <tbody>
                          {c.rows.map((r, i) => {
                            const pt = COGNITIVE_LEVELS.reduce((s, l) => s + (r.planned[l] ?? 0), 0);
                            const at = COGNITIVE_LEVELS.reduce((s, l) => s + (r.actual[l] ?? 0), 0);
                            return (
                              <tr key={i}>
                                <td className="max-w-sm text-sm">{r.competency_text}</td>
                                {COGNITIVE_LEVELS.map((l) => {
                                  const diff = (r.actual[l] ?? 0) !== (r.planned[l] ?? 0);
                                  return <td key={l} className={`text-center tabular-nums ${diff ? "bg-amber-50 font-semibold text-amber-800" : ""}`}>{r.actual[l] ?? 0} / {r.planned[l] ?? 0}</td>;
                                })}
                                <td className={`text-center tabular-nums ${pt !== at ? "bg-amber-50 font-semibold text-amber-800" : ""}`}>{at} / {pt}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </Card>
                )}
              </QueryState>
            )}

            {settingsOpen && <AssessmentFormModal assessment={a} locked={a.locked} onClose={() => setSettingsOpen(false)} />}
            {adding && <AddItemsModal a={a} onClose={() => setAdding(false)} />}
            {creatingQ && <QuestionEditorModal question={null} defaults={{ subject_id: a.subject_id, grade_level_id: a.grade_level_id, quarter: a.quarter, language: a.language }}
              onClose={() => setCreatingQ(false)}
              onSaved={(question) => api.post(`/assessments/${a.id}/items`, { question_ids: [question.id] }).then(refresh).catch(toast.error)} />}
            {editingQ && <QuestionEditorModal question={editingQ} onClose={() => setEditingQ(null)} onSaved={refresh} />}
            {assigning !== undefined && <AssignmentModal a={a} existing={assigning} onClose={() => setAssigning(undefined)} />}
            <ConfirmDialog open={confirm === "publish"} onClose={() => setConfirm(null)} title="Publish this assessment?" confirmLabel="Publish" loading={action.isPending}
              onConfirm={() => action.mutate({ path: "publish" })}
              message={<div className="space-y-2"><p>Assigned learners will be able to take it during the scheduled window.</p>{!a.assignments.length && <p className="text-amber-700">It is not assigned to any class yet; assign it so learners can see it.</p>}<p>Every item is validated first (answer keys, placeholders, rubrics).</p></div>} />
            <ConfirmDialog open={confirm === "unpublish"} onClose={() => setConfirm(null)} title="Unpublish?" confirmLabel="Unpublish" loading={action.isPending}
              onConfirm={() => action.mutate({ path: "unpublish" })} message="Learners will no longer see this assessment. Submitted attempts are kept." />
            <ConfirmDialog open={confirm === "archive"} onClose={() => setConfirm(null)} title="Archive assessment?" confirmLabel="Archive" loading={action.isPending}
              onConfirm={() => action.mutate({ path: "archive", query: { archived: true } })} message="Archived assessments are hidden from learners and cannot be edited, but results and reports remain available." />
          </>
        );
      }}
    </QueryState>
  );
}
