import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Bot, CheckCircle2, Save } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { describeKey, describeResponse, ScoreIcon } from "@/components/exam/AnswerReview";
import { Alert, Badge, Button, Card, PageHeader, ProgressBar, QueryState, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, fmtPct, QUESTION_TYPES } from "@/lib/format";
import type { QueueItem } from "./GradingQueuePage";

interface GQ {
  number: number; question_id: number; question_type: string; stem: string; response: unknown; max_points: number; score: number | null; feedback: string | null;
  grading_status: string; competency: string | null; is_correct: boolean | null; answer_key: Record<string, any>; explanation: string;
  options?: { id: number; label?: string; text: string; is_correct?: boolean }[];
  answer_id: number | null; auto_score: number | null; ai_suggested_score: number | null; ai_feedback: string | null; manual_score: number | null;
  grading_note: string | null; rubric_scores: Record<string, number> | null; override_reason: string | null; graded_by: string | null; graded_at: string | null;
  rubric: { name: string; max_points: number; levels?: { label: string; points: number; descriptor: string }[] }[] | null; needs_review: boolean;
}
interface AttemptDetail {
  attempt_id: number; assessment_id: number; title: string; status: string; student: { id: number; name: string; lrn: string }; submitted_at: string | null; started_at: string | null; auto_submitted: boolean;
  result: { total_score: number; max_score: number; percentage: number; passed: boolean; pending_items: number; is_final: boolean; teacher_feedback: string | null } | null;
  competencies: { competency_id: number | null; description: string; score: number; max_score: number; percentage: number; items: number }[];
  questions: GQ[]; ai_essay_assist_enabled: boolean;
}

function AnswerGrader({ q, attemptId, locked }: { q: GQ; attemptId: number; locked: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [score, setScore] = useState<string>(q.score !== null ? String(q.score) : "");
  const [rubric, setRubric] = useState<Record<string, number>>(q.rubric_scores ?? {});
  const [feedback, setFeedback] = useState(q.feedback ?? "");
  const [reason, setReason] = useState(q.override_reason ?? "");
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(q.needs_review || q.grading_status !== "auto");
  const hasRubric = !!q.rubric?.length;
  const rubricTotal = Object.values(rubric).reduce((a, b) => a + (Number(b) || 0), 0);
  const effective = hasRubric && Object.keys(rubric).length ? rubricTotal : Number(score);
  const overriding = q.grading_status === "auto" && q.auto_score !== null && score !== "" && Math.abs(q.auto_score - effective) > 1e-9;

  const save = useMutation({
    mutationFn: () => api.put(`/grading/answers/${q.answer_id}`, { score: effective, rubric_scores: hasRubric && Object.keys(rubric).length ? rubric : null, feedback: feedback.trim() || null, override_reason: reason.trim() || null }),
    onSuccess: () => { toast.success(`Question ${q.number} graded.`); qc.invalidateQueries({ queryKey: ["grading"] }); },
    onError: (e) => toast.error(e),
  });
  const suggest = useMutation({
    mutationFn: () => api.post<{ score: number; feedback: string; source: string }>(`/grading/answers/${q.answer_id}/suggest`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["grading", "attempt", attemptId] }),
    onError: (e) => toast.error(e),
  });

  function submit() {
    if (Number.isNaN(effective) || (score === "" && !(hasRubric && Object.keys(rubric).length))) return setError("Enter a score.");
    if (effective < 0 || effective > q.max_points) return setError(`Score must be between 0 and ${q.max_points}.`);
    if (hasRubric && Object.keys(rubric).length) {
      for (const c of q.rubric!) if ((rubric[c.name] ?? 0) > c.max_points) return setError(`'${c.name}' cannot exceed ${c.max_points}.`);
    }
    if (overriding && !reason.trim()) return setError("Give a reason for overriding the automatic score.");
    setError(null);
    save.mutate();
  }

  const key = describeKey(q);
  return (
    <li className={`card p-4 ${q.needs_review ? "ring-2 ring-amber-300" : ""}`} id={`q-${q.number}`}>
      <div className="flex items-start gap-3">
        <ScoreIcon q={q} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-500">Question {q.number} · {QUESTION_TYPES[q.question_type]}{q.competency ? ` · ${q.competency}` : ""}</p>
            <div className="flex flex-wrap gap-1">
              {q.needs_review && <Badge tone="amber">Needs your review</Badge>}
              {q.grading_status === "teacher_graded" && <Badge tone="green">Teacher graded{q.graded_by ? ` · ${q.graded_by}` : ""}</Badge>}
              {q.grading_status === "auto" && <Badge>Auto-checked</Badge>}
              {q.grading_status === "ai_suggested" && <Badge tone="violet">Suggestion pending your decision</Badge>}
              <Badge tone="slate">{q.score ?? "–"} / {q.max_points}</Badge>
            </div>
          </div>
          <p className="mt-1 text-sm whitespace-pre-line text-slate-900">{q.stem}</p>
          <div className="mt-2 rounded-md bg-slate-50 p-3 text-sm">
            <p className="text-xs font-medium text-slate-500">Learner's answer</p>
            <p className="mt-0.5 whitespace-pre-line text-slate-900">{describeResponse(q)}</p>
          </div>
          {key && <p className="mt-2 text-sm"><span className="text-slate-500">Key / model answer: </span><span className="text-emerald-800">{key}</span></p>}
          {q.grading_note && <p className="mt-1 text-xs text-amber-700">Note: {q.grading_note}</p>}
          {q.override_reason && <p className="mt-1 text-xs text-slate-500">Override reason on record: {q.override_reason}</p>}

          {q.answer_id && !locked && !open && (
            <Button className="mt-2" size="sm" variant="ghost" onClick={() => setOpen(true)}>Override automatic score</Button>
          )}
          {q.answer_id && !locked && open && (
            <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
              {(q.ai_suggested_score !== null || q.ai_feedback) && (
                <Alert tone="info" title={`Suggested score: ${q.ai_suggested_score ?? "-"} / ${q.max_points}`}>
                  <p>{q.ai_feedback}</p>
                  <button type="button" className="mt-1 font-medium underline" onClick={() => { setScore(String(q.ai_suggested_score ?? "")); setRubric({}); if (q.ai_feedback && !feedback) setFeedback(""); }}>Use this score (you still need to save)</button>
                </Alert>
              )}
              {hasRubric ? (
                <div className="space-y-2">
                  <p className="text-xs font-medium text-slate-600">Score with the rubric</p>
                  {q.rubric!.map((c) => (
                    <div key={c.name} className="rounded-md border border-slate-200 p-2">
                      <div className="flex items-center justify-between gap-2 text-sm">
                        <span>{c.name}</span>
                        <span className="flex items-center gap-1"><input className="input w-20" type="number" min={0} max={c.max_points} step={0.5} aria-label={`${c.name} score`} value={rubric[c.name] ?? ""}
                          onChange={(e) => setRubric({ ...rubric, [c.name]: Number(e.target.value) })} /> <span className="text-xs text-slate-500">/ {c.max_points}</span></span>
                      </div>
                      {c.levels && c.levels.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {c.levels.map((l) => <button key={l.label} type="button" title={l.descriptor} onClick={() => setRubric({ ...rubric, [c.name]: l.points })}
                            className={`rounded-full border px-2 py-0.5 text-xs ${rubric[c.name] === l.points ? "border-brand-700 bg-brand-50 text-brand-900" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}>{l.label} ({l.points})</button>)}
                        </div>
                      )}
                    </div>
                  ))}
                  <p className="text-sm">Total: <strong className="tabular-nums">{rubricTotal}</strong> / {q.max_points}</p>
                </div>
              ) : (
                <div className="flex items-center gap-2">
                  <label className="text-sm text-slate-600" htmlFor={`score-${q.answer_id}`}>Score</label>
                  <input id={`score-${q.answer_id}`} className="input w-24" type="number" min={0} max={q.max_points} step={0.5} value={score} onChange={(e) => setScore(e.target.value)} />
                  <span className="text-xs text-slate-500">/ {q.max_points}</span>
                  <Button size="sm" variant="ghost" onClick={() => setScore(String(q.max_points))}>Full credit</Button>
                  <Button size="sm" variant="ghost" onClick={() => setScore("0")}>No credit</Button>
                </div>
              )}
              <Textarea label="Feedback to the learner (optional)" rows={2} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              {overriding && <Textarea label="Reason for overriding the automatic score (required, recorded in the audit log)" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />}
              {error && <p className="text-xs text-red-600" role="alert">{error}</p>}
              <div className="flex flex-wrap gap-2">
                <Button size="sm" icon={Save} loading={save.isPending} onClick={submit}>Save grade</Button>
                {["essay", "short_answer", "problem_solving", "situational", "hots"].includes(q.question_type) && (
                  <Button size="sm" variant="outline" icon={Bot} loading={suggest.isPending} onClick={() => suggest.mutate()}>Suggest a score</Button>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </li>
  );
}

export default function GradeAttemptPage() {
  const { attemptId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const id = Number(attemptId);
  const q = useQuery({ queryKey: ["grading", "attempt", id], queryFn: () => api.get<AttemptDetail>(`/grading/attempts/${id}`) });
  const from = params.get("from") ?? "needs_review";
  const queue = useQuery({ queryKey: ["grading", "queue", from, params.get("assessment") ?? ""], queryFn: () => api.get<{ items: QueueItem[] }>("/grading/queue", { status_filter: from, assessment_id: params.get("assessment") || undefined }) });
  const [feedback, setFeedback] = useState<string | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const finalize = useMutation({
    mutationFn: (text: string) => api.post(`/grading/attempts/${id}/finalize`, { teacher_feedback: text.trim() || null }),
    onSuccess: () => { toast.success("Result finalized."); qc.invalidateQueries({ queryKey: ["grading"] }); },
    onError: (e) => toast.error(e),
  });
  const list = queue.data?.items ?? [];
  const idx = list.findIndex((x) => x.attempt_id === id);
  const next = list.find((x, i) => i !== idx && x.attempt_id !== id && (from !== "needs_review" || x.pending_items > 0));
  const qs = `?from=${from}${params.get("assessment") ? `&assessment=${params.get("assessment")}` : ""}`;

  return (
    <QueryState query={q}>
      {(d) => {
        const pending = d.result?.pending_items ?? d.questions.filter((x) => x.needs_review).length;
        const fb = feedback ?? d.result?.teacher_feedback ?? "";
        return (
          <>
            <PageHeader
              back={<Link to={`/grading${params.get("assessment") ? `?assessment=${params.get("assessment")}` : ""}`} className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Grading queue</Link>}
              title={d.student.name}
              description={`${d.title} · LRN ${d.student.lrn} · submitted ${fmtDate(d.submitted_at, true)}${d.auto_submitted ? " (auto-submitted when time ran out)" : ""}`}
              actions={next && <Button variant="outline" onClick={() => navigate(`/grading/${next.attempt_id}${qs}`)}>Next learner <ArrowRight className="size-4" /></Button>} />
            <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
              <ol className="space-y-3">
                {d.questions.map((x) => <AnswerGrader key={`${x.question_id}-${x.score}-${x.grading_status}-${x.ai_suggested_score}`} q={x} attemptId={id} locked={d.status === "in_progress"} />)}
              </ol>
              <aside className="space-y-4 lg:sticky lg:top-20 lg:h-fit">
                <Card title="Result">
                  {d.result ? (
                    <>
                      <p className="text-2xl font-semibold tabular-nums">{d.result.total_score} / {d.result.max_score}</p>
                      <p className="text-sm text-slate-600">{fmtPct(d.result.percentage)} · {d.result.passed ? "Passed" : "Below passing"}</p>
                      <div className="mt-2">{pending ? <Badge tone="amber">{pending} item(s) to grade</Badge> : d.result.is_final ? <Badge tone="green"><CheckCircle2 className="size-3" /> All items graded</Badge> : null}</div>
                    </>
                  ) : <p className="text-sm text-slate-500">Not yet computed.</p>}
                  <div className="mt-3 flex flex-wrap gap-1">
                    {d.questions.map((x) => (
                      <a key={x.number} href={`#q-${x.number}`} className={`flex size-7 items-center justify-center rounded text-xs font-semibold ${x.needs_review ? "bg-amber-100 text-amber-900" : x.score !== null && x.score >= x.max_points ? "bg-emerald-100 text-emerald-900" : x.score ? "bg-amber-50 text-amber-800" : "bg-slate-100 text-slate-600"}`}>{x.number}</a>
                    ))}
                  </div>
                </Card>
                <Card title="Overall feedback">
                  <Textarea aria-label="Overall feedback" rows={4} value={fb} onChange={(e) => setFeedback(e.target.value)} placeholder="Shown to the learner with the released result." />
                  <Button className="mt-2 w-full" disabled={pending > 0} loading={finalize.isPending} onClick={() => finalize.mutate(fb)}>{pending > 0 ? "Grade remaining items first" : "Save feedback and finalize"}</Button>
                </Card>
                {d.competencies.length > 0 && (
                  <Card title="By competency">
                    <ul className="space-y-2">
                      {d.competencies.map((c) => (
                        <li key={c.description} className="text-xs">
                          <div className="mb-0.5 flex justify-between gap-2"><span className="line-clamp-1">{c.description}</span><span className="tabular-nums">{fmtPct(c.percentage, 0)}</span></div>
                          <ProgressBar value={c.percentage} tone={c.percentage >= 75 ? "green" : c.percentage >= 50 ? "amber" : "orange"} />
                        </li>
                      ))}
                    </ul>
                  </Card>
                )}
              </aside>
            </div>
          </>
        );
      }}
    </QueryState>
  );
}
