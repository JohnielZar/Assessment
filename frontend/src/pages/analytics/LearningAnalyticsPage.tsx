import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ClipboardList, FileBarChart, Lightbulb, Plus, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChartFrame, levelColor, PercentBars, SimpleTable } from "@/components/charts";
import { Alert, Badge, Button, Card, EmptyState, Modal, PageHeader, QueryState, Select, StatCard, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, fmtPct, masteryTone, titleCase } from "@/lib/format";
import { opts, useClasses } from "@/lib/hooks";
import type { Recommendation } from "@/lib/types";

interface ClassAnalytics {
  class: { id: number; name: string; subject: string; section: string; grade_level: string; school_year: string };
  summary: { enrolled: number; assessments: number; class_average: number | null; learners_needing_support: number; competencies_tracked: number };
  assessments: { assessment_id: number; title: string; type: string; quarter: number | null; date: string | null; submitted: number; enrolled: number; completion_rate: number; mps: number | null; pass_rate: number | null; pending_review: number }[];
  learners: { student_id: number; name: string; lrn: string; assessments_taken: number; average: number | null; level: string | null; competency_gaps: { competency_id: number; description: string; percentage: number }[]; needs_support: boolean }[];
  competencies: { competency_id: number; description: string; code: string | null; is_illustrative: boolean; items: number; learners_assessed: number; mean_percentage: number; level: string; mastered: number; developing: number; needs_support: number }[];
  criteria: { mastery_threshold: number; developing_threshold: number; enrichment_threshold: number; min_items_per_competency: number; class_reinforcement_threshold: number };
}

const REC_TONE = { remediation: "orange", reinforcement: "blue", enrichment: "violet" } as const;

function ReviewModal({ rec, onClose }: { rec: Recommendation; onClose: () => void }) {
  const [text, setText] = useState(rec.recommendation);
  const [activities, setActivities] = useState(rec.activities.join("\n"));
  const [notes, setNotes] = useState(rec.teacher_notes ?? "");
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: (status: string) => api.put(`/analytics/interventions/${rec.id}`, { status, teacher_notes: notes.trim() || null, recommendation: text.trim(), activities: activities.split("\n").map((a) => a.trim()).filter(Boolean) }),
    onSuccess: (_d, status) => { toast.success(status === "approved" ? "Approved. The learner can now see the suggested activities." : "Recommendation updated."); qc.invalidateQueries({ queryKey: ["interventions"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open onClose={onClose} title="Review recommendation" size="lg"
      footer={<>
        <Button variant="ghost" icon={X} loading={save.isPending && save.variables === "dismissed"} onClick={() => save.mutate("dismissed")}>Dismiss</Button>
        {rec.status === "approved" && <Button variant="outline" loading={save.isPending && save.variables === "completed"} onClick={() => save.mutate("completed")}>Mark completed</Button>}
        <Button icon={Check} loading={save.isPending && save.variables === "approved"} onClick={() => save.mutate("approved")}>Approve</Button>
      </>}>
      <div className="space-y-3 text-sm">
        <p><Badge tone={REC_TONE[rec.rec_type]}>{titleCase(rec.rec_type)}</Badge> <span className="ml-1 text-slate-600">{rec.student_name ?? `Whole class: ${rec.class_name}`}{rec.competency ? ` · ${rec.competency}` : ""}</span></p>
        <Alert tone="info" title="Evidence">{rec.evidence}</Alert>
        <Textarea label="Recommendation" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <Textarea label="Activities (one per line)" rows={4} value={activities} onChange={(e) => setActivities(e.target.value)} />
        <Textarea label="Teacher notes (shared with the learner when approved)" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        <p className="text-xs text-slate-500">Recommendations are evidence-based suggestions; use them alongside your classroom observations. Learners only see approved recommendations, never labels.</p>
      </div>
    </Modal>
  );
}

function ManualModal({ classId, analytics, onClose }: { classId: number; analytics?: ClassAnalytics; onClose: () => void }) {
  const [f, setF] = useState({ student_id: "", competency_id: "", rec_type: "remediation", recommendation: "", evidence: "", activities: "" });
  const [err, setErr] = useState<string>();
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => api.post("/analytics/interventions", { class_id: classId, student_id: f.student_id ? Number(f.student_id) : null, competency_id: f.competency_id ? Number(f.competency_id) : null,
      rec_type: f.rec_type, recommendation: f.recommendation.trim(), evidence: f.evidence.trim(), activities: f.activities.split("\n").map((a) => a.trim()).filter(Boolean) }),
    onSuccess: () => { toast.success("Recommendation added."); qc.invalidateQueries({ queryKey: ["interventions"] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open onClose={onClose} title="Add a recommendation" size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => (f.recommendation.trim().length < 5 ? setErr("Describe the recommendation.") : save.mutate())}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Learner" placeholder="Whole class" options={(analytics?.learners ?? []).map((l) => ({ value: l.student_id, label: l.name }))} value={f.student_id} onChange={(e) => setF({ ...f, student_id: e.target.value })} />
        <Select label="Type" options={["remediation", "reinforcement", "enrichment"].map((t) => ({ value: t, label: titleCase(t) }))} value={f.rec_type} onChange={(e) => setF({ ...f, rec_type: e.target.value })} />
        <Select wrapperClassName="sm:col-span-2" label="Competency" placeholder="Not specific" options={(analytics?.competencies ?? []).map((c) => ({ value: c.competency_id, label: c.description }))} value={f.competency_id} onChange={(e) => setF({ ...f, competency_id: e.target.value })} />
        <Textarea wrapperClassName="sm:col-span-2" label="Recommendation" required rows={3} value={f.recommendation} error={err} onChange={(e) => setF({ ...f, recommendation: e.target.value })} />
        <Textarea wrapperClassName="sm:col-span-2" label="Evidence / basis" rows={2} value={f.evidence} onChange={(e) => setF({ ...f, evidence: e.target.value })} />
        <Textarea wrapperClassName="sm:col-span-2" label="Activities (one per line)" rows={3} value={f.activities} onChange={(e) => setF({ ...f, activities: e.target.value })} />
      </div>
    </Modal>
  );
}

function InterventionsTab({ classId, analytics }: { classId: string; analytics?: ClassAnalytics }) {
  const { can } = useAuth();
  const [status, setStatus] = useState("pending_review");
  const q = useQuery({ queryKey: ["interventions", classId, status], queryFn: () => api.get<Recommendation[]>("/analytics/interventions", { class_id: classId || undefined, status_filter: status || undefined }) });
  const [reviewing, setReviewing] = useState<Recommendation | null>(null);
  const [adding, setAdding] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const generate = useMutation({
    mutationFn: () => api.post<{ created: number; updated?: number }>(`/analytics/classes/${classId}/interventions/generate`),
    onSuccess: (r) => { toast.success(`${r.created} new recommendation(s) generated for your review.`); qc.invalidateQueries({ queryKey: ["interventions"] }); },
    onError: (e) => toast.error(e),
  });
  const manage = can("interventions.manage");
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Select aria-label="Status" options={[{ value: "pending_review", label: "Pending review" }, { value: "approved", label: "Approved" }, { value: "completed", label: "Completed" }, { value: "dismissed", label: "Dismissed" }, { value: "", label: "All" }]}
          value={status} onChange={(e) => setStatus(e.target.value)} />
        {manage && classId && <div className="flex gap-2">
          <Button variant="outline" icon={Plus} onClick={() => setAdding(true)}>Add manually</Button>
          <Button icon={Sparkles} loading={generate.isPending} onClick={() => generate.mutate()}>Generate from latest results</Button>
        </div>}
      </div>
      <QueryState query={q}>
        {(rows) => rows.length ? (
          <div className="space-y-3">
            {rows.map((r) => (
              <div key={r.id} className="card p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <Badge tone={REC_TONE[r.rec_type]}>{titleCase(r.rec_type)}</Badge>
                    {r.student_id ? <Link to={`/learners/${r.student_id}`} className="font-medium text-brand-900 hover:underline">{r.student_name}</Link> : <span className="font-medium">Whole class</span>}
                    <span className="text-slate-500">{r.class_name}{r.competency ? ` · ${r.competency}` : ""}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={r.status === "approved" ? "green" : r.status === "pending_review" ? "amber" : "slate"}>{titleCase(r.status)}</Badge>
                    {manage && <Button size="sm" variant="outline" onClick={() => setReviewing(r)}>Review</Button>}
                  </div>
                </div>
                <p className="mt-2 text-sm text-slate-800">{r.recommendation}</p>
                <p className="mt-1 text-xs text-slate-500">Evidence: {r.evidence}</p>
                {r.activities.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-slate-600">{r.activities.map((a) => <li key={a}>{a}</li>)}</ul>}
                <p className="mt-1 text-[11px] text-slate-400">{r.generated_by === "system" ? "Generated from results" : "Added by teacher"} · {fmtDate(r.created_at)}{r.reviewed_at ? ` · reviewed ${fmtDate(r.reviewed_at)}` : ""}</p>
              </div>
            ))}
          </div>
        ) : <EmptyState icon={Lightbulb} title="No recommendations in this list">{classId ? "Generate recommendations from the latest graded results, or add your own." : "Select a class to generate recommendations."}</EmptyState>}
      </QueryState>
      {reviewing && <ReviewModal rec={reviewing} onClose={() => setReviewing(null)} />}
      {adding && <ManualModal classId={Number(classId)} analytics={analytics} onClose={() => setAdding(false)} />}
    </>
  );
}

export default function LearningAnalyticsPage() {
  const [params, setParams] = useSearchParams();
  const classes = useClasses();
  const classId = params.get("class") ?? (classes.data?.[0] ? String(classes.data[0].id) : "");
  const tab = (params.get("tab") as "class" | "learners" | "interventions") ?? "class";
  const setTab = (t: string) => setParams({ ...(classId ? { class: classId } : {}), tab: t });
  const q = useQuery({ queryKey: ["analytics", "class", classId], queryFn: () => api.get<ClassAnalytics>(`/analytics/classes/${classId}`), enabled: !!classId });
  const [onlySupport, setOnlySupport] = useState(false);

  return (
    <>
      <PageHeader title="Learning analytics" description="Competency mastery, learner progress and evidence-based, teacher-reviewed interventions."
        actions={<>
          <Select aria-label="Class" placeholder={classes.data?.length ? undefined : "No classes"} options={opts(classes.data, (c) => c.name)} value={classId} onChange={(e) => setParams({ class: e.target.value, tab })} />
          {classId && <Link to={`/reports?report=competency_mastery&target=${classId}`}><Button variant="outline" icon={FileBarChart}>Report</Button></Link>}
        </>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ value: "class", label: "Class overview" }, { value: "learners", label: "Learners" }, { value: "interventions", label: "Interventions" }]} />
      {tab === "interventions" ? <InterventionsTab classId={classId} analytics={q.data} /> : !classId ? (
        <EmptyState icon={ClipboardList} title="No class selected">Create a class and record examination results to see analytics.</EmptyState>
      ) : (
        <QueryState query={q}>
          {(d) => tab === "class" ? (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <StatCard label="Learners" value={d.summary.enrolled} />
                <StatCard label="Assessments analysed" value={d.summary.assessments} tone="violet" />
                <StatCard label="Class average" value={fmtPct(d.summary.class_average)} tone="amber" />
                <StatCard label="May need support" value={d.summary.learners_needing_support} tone="slate" hint={`Average below ${d.criteria.developing_threshold}%`} />
              </div>
              <ChartFrame title="Competency mastery" description={`Mean score per competency. Mastered ≥ ${d.criteria.mastery_threshold}%, Developing ≥ ${d.criteria.developing_threshold}%. Whole-class reinforcement is suggested below ${d.criteria.class_reinforcement_threshold}%.`}
                height={Math.max(160, d.competencies.length * 34 + 30)}
                table={<SimpleTable head={["Competency", "Items", "Mean %", "Mastered", "Developing", "Needs support"]} rows={d.competencies.map((c) => [`${c.code ? `${c.code} – ` : ""}${c.description}${c.is_illustrative ? " (illustrative)" : ""}`, c.items, fmtPct(c.mean_percentage), c.mastered, c.developing, c.needs_support])} />}>
                {d.competencies.length ? <PercentBars data={d.competencies} label="description" value="mean_percentage" threshold={d.criteria.mastery_threshold} colorOf={(r) => levelColor(r.level)} />
                  : <EmptyState title="No competency data">Map questions to learning competencies to track mastery.</EmptyState>}
              </ChartFrame>
              {d.competencies.length > 0 && (
                <Card title="Learners per mastery level">
                  <div className="space-y-2">
                    {d.competencies.map((c) => {
                      const tot = c.mastered + c.developing + c.needs_support || 1;
                      return (
                        <div key={c.competency_id} className="text-xs">
                          <p className="mb-0.5 text-slate-700">{c.description}</p>
                          <div className="flex h-4 gap-0.5 overflow-hidden rounded" role="img" aria-label={`${c.mastered} mastered, ${c.developing} developing, ${c.needs_support} need support`}>
                            {[["Mastered", c.mastered], ["Developing", c.developing], ["Needs additional support", c.needs_support]].map(([l, n]) => Number(n) > 0 && (
                              <div key={l as string} className="flex items-center justify-center text-[10px] font-medium text-white" style={{ width: `${(Number(n) / tot) * 100}%`, background: levelColor(l as string) }} title={`${l}: ${n}`}>{n}</div>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-600">
                    {["Mastered", "Developing", "Needs additional support"].map((l) => <span key={l} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: levelColor(l) }} />{l}</span>)}
                  </div>
                </Card>
              )}
              <Card title="Assessment results">
                {d.assessments.length ? (
                  <Table className="border-0">
                    <thead><tr><th>Assessment</th><th>Date</th><th>Completion</th><th>MPS</th><th>Passing rate</th><th /></tr></thead>
                    <tbody>{d.assessments.map((a) => (
                      <tr key={a.assessment_id}>
                        <td><Link className="font-medium text-brand-900 hover:underline" to={`/assessments/${a.assessment_id}`}>{a.title}</Link><p className="text-xs text-slate-500">{titleCase(a.type)}{a.quarter ? ` · Q${a.quarter}` : ""}</p></td>
                        <td className="text-xs">{fmtDate(a.date)}</td>
                        <td>{a.submitted}/{a.enrolled} ({fmtPct(a.completion_rate, 0)})</td>
                        <td className="tabular-nums">{fmtPct(a.mps)}</td>
                        <td className="tabular-nums">{fmtPct(a.pass_rate)}{a.pending_review ? <Badge className="ml-1" tone="amber">{a.pending_review} pending</Badge> : null}</td>
                        <td><Link to={`/item-analysis/${a.assessment_id}`} className="text-xs font-medium text-brand-800 hover:underline">Item analysis</Link></td>
                      </tr>
                    ))}</tbody>
                  </Table>
                ) : <p className="text-sm text-slate-500">No graded assessments yet.</p>}
              </Card>
            </div>
          ) : (
            <Card title="Learner progress" description="Levels describe current evidence, not the learner. Review gaps together with classroom observations."
              actions={<label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlySupport} onChange={(e) => setOnlySupport(e.target.checked)} /> Only learners who may need support</label>}>
              <div className="overflow-x-auto">
                <table className="table-base">
                  <thead><tr><th>Learner</th><th>Assessments</th><th>Average</th><th>Level</th><th>Competencies to reinforce</th></tr></thead>
                  <tbody>
                    {d.learners.filter((l) => !onlySupport || l.needs_support).map((l) => (
                      <tr key={l.student_id}>
                        <td><Link className="font-medium text-brand-900 hover:underline" to={`/learners/${l.student_id}`}>{l.name}</Link><p className="font-mono text-xs text-slate-500">{l.lrn}</p></td>
                        <td>{l.assessments_taken}</td>
                        <td className="tabular-nums">{fmtPct(l.average)}</td>
                        <td>{l.level ? <Badge tone={masteryTone(l.level)}>{l.level}</Badge> : <span className="text-xs text-slate-500">No results</span>}</td>
                        <td className="max-w-sm text-xs text-slate-600">{l.competency_gaps.length ? l.competency_gaps.map((g) => `${g.description} (${fmtPct(g.percentage, 0)})`).join("; ") : "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </QueryState>
      )}
    </>
  );
}
