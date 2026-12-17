import { useQuery } from "@tanstack/react-query";
import { BookOpenCheck, CalendarClock, ClipboardCheck, FileQuestion, GraduationCap, LifeBuoy, PlayCircle, Sparkles, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { ChartFrame, levelColor, PercentBars, SimpleTable } from "@/components/charts";
import { Badge, Button, Card, EmptyState, PageHeader, ProgressBar, QueryState, StatCard } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtPct, masteryTone } from "@/lib/format";
import { ActivityList, ScheduleList, type ActivityRow, type ScheduleRow } from "./shared";

interface TeacherDash {
  stats: Record<string, number | null>;
  classes: { class_id: number; name: string; subject: string; section: string; grade_level: string; enrolled: number; average: number | null }[];
  competency_mastery: { competency_id: number; description: string; code: string | null; mean_percentage: number; level: string }[];
  learners_needing_support: { student_id: number; name: string; class_id: number; class_name: string; average: number | null; competencies: string[] }[];
  upcoming_schedule: ScheduleRow[];
  active_exams: ScheduleRow[];
  recent_activity: ActivityRow[];
  criteria: { mastery_threshold: number; developing_threshold: number };
}

export default function TeacherDashboard() {
  const { user } = useAuth();
  const q = useQuery({ queryKey: ["dashboard", "teacher"], queryFn: () => api.get<TeacherDash>("/dashboard/teacher") });
  return (
    <>
      <PageHeader
        title={`Good day, ${user?.full_name.split(" ")[0] ?? "Teacher"}`}
        description="Overview of your classes, examinations and learner progress."
        actions={
          <>
            <Link to="/generator"><Button variant="secondary" icon={Sparkles}>Generate assessment</Button></Link>
            <Link to="/assessments"><Button icon={BookOpenCheck}>Assessments</Button></Link>
          </>
        }
      />
      <QueryState query={q}>
        {(d) => {
          const s = d.stats;
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <StatCard label="Learners" value={s.learners ?? 0} icon={Users} hint={`${s.classes} classes · ${s.sections} sections`} />
                <StatCard label="Assessments" value={s.assessments ?? 0} icon={BookOpenCheck} tone="violet" hint={`${s.drafts} draft(s) · ${s.questions} questions in bank`} />
                <StatCard label="Active exams" value={s.active_exams ?? 0} icon={PlayCircle} tone="green" hint={`${s.upcoming_exams} upcoming · ${s.completed_exams} completed`} />
                <StatCard label="Average performance" value={fmtPct(s.average_performance as number | null)} icon={GraduationCap} tone="amber" hint="Mean percentage of finalized results" />
              </div>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Link to="/grading" className="block"><StatCard label="Attempts to review" value={s.attempts_to_review ?? 0} icon={ClipboardCheck} tone="amber" hint="Essays and ambiguous answers" /></Link>
                <Link to="/analytics" className="block"><StatCard label="Learners needing support" value={s.learners_needing_support ?? 0} icon={LifeBuoy} tone="slate" hint="Based on configurable mastery criteria" /></Link>
                <Link to="/analytics?tab=interventions" className="block"><StatCard label="Recommendations to review" value={s.pending_recommendations ?? 0} icon={Sparkles} tone="violet" hint="Generated suggestions awaiting your review" /></Link>
                <StatCard label="Learners in an exam now" value={s.learners_in_exam_now ?? 0} icon={FileQuestion} tone="green" />
              </div>

              <div className="grid gap-5 xl:grid-cols-3">
                <div className="xl:col-span-2">
                  <ChartFrame
                    title="Competency mastery overview"
                    description={`Mean score on items mapped to each competency. Mastery at ${d.criteria.mastery_threshold}% (dashed line).`}
                    height={Math.max(160, d.competency_mastery.length * 34 + 30)}
                    table={<SimpleTable head={["Competency", "Mean %", "Level"]} rows={d.competency_mastery.map((c) => [c.code ? `${c.code} – ${c.description}` : c.description, fmtPct(c.mean_percentage), c.level])} />}
                  >
                    {d.competency_mastery.length ? (
                      <PercentBars data={d.competency_mastery} label="description" value="mean_percentage" threshold={d.criteria.mastery_threshold} colorOf={(r) => levelColor(r.level)} />
                    ) : <EmptyState title="No graded results yet">Mastery appears once examinations mapped to competencies are graded.</EmptyState>}
                  </ChartFrame>
                  <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-600">
                    {["Mastered", "Developing", "Needs additional support"].map((l) => (
                      <span key={l} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: levelColor(l) }} aria-hidden />{l}</span>
                    ))}
                  </div>
                </div>
                <Card title="Upcoming and active examinations" actions={<CalendarClock className="size-4 text-slate-400" />}>
                  <p className="mb-1 text-xs font-medium tracking-wide text-slate-500 uppercase">Open now</p>
                  <ScheduleList rows={d.active_exams} empty="No examination is open right now." />
                  <p className="mt-4 mb-1 text-xs font-medium tracking-wide text-slate-500 uppercase">Upcoming</p>
                  <ScheduleList rows={d.upcoming_schedule} empty="No upcoming examinations scheduled." />
                </Card>
              </div>

              <div className="grid gap-5 xl:grid-cols-3">
                <Card title="My classes" className="xl:col-span-1" actions={<Link to="/classes" className="text-xs font-medium text-brand-800 hover:underline">Manage</Link>}>
                  {d.classes.length ? (
                    <ul className="space-y-3">
                      {d.classes.map((c) => (
                        <li key={c.class_id}>
                          <div className="flex items-center justify-between text-sm">
                            <Link to={`/classes/${c.class_id}`} className="font-medium text-slate-800 hover:text-brand-800">{c.name}</Link>
                            <span className="text-xs text-slate-500 tabular-nums">{c.enrolled} learners · {fmtPct(c.average)}</span>
                          </div>
                          <ProgressBar value={c.average} tone={c.average === null ? "blue" : c.average >= d.criteria.mastery_threshold ? "green" : c.average >= d.criteria.developing_threshold ? "amber" : "orange"} />
                        </li>
                      ))}
                    </ul>
                  ) : <EmptyState title="No classes yet" action={<Link to="/classes"><Button size="sm">Create a class</Button></Link>} />}
                </Card>
                <Card title="Learners who may need additional support" className="xl:col-span-2" description="Evidence-based flags for your review. These are not labels; confirm with classroom observation."
                  actions={<Link to="/analytics" className="text-xs font-medium text-brand-800 hover:underline">Learning analytics</Link>}>
                  {d.learners_needing_support.length ? (
                    <div className="overflow-x-auto">
                      <table className="table-base">
                        <thead><tr><th>Learner</th><th>Class</th><th>Average</th><th>Competencies to reinforce</th></tr></thead>
                        <tbody>
                          {d.learners_needing_support.slice(0, 8).map((l) => (
                            <tr key={`${l.student_id}-${l.class_id}`}>
                              <td><Link className="font-medium text-brand-900 hover:underline" to={`/learners/${l.student_id}`}>{l.name}</Link></td>
                              <td className="text-slate-600">{l.class_name}</td>
                              <td><Badge tone={masteryTone("Needs additional support")}>{fmtPct(l.average)}</Badge></td>
                              <td className="max-w-xs text-xs text-slate-600">{l.competencies.join("; ") || "-"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {d.learners_needing_support.length > 8 && <p className="mt-2 text-xs text-slate-500">Showing 8 of {d.learners_needing_support.length}. See Learning Analytics for the full list.</p>}
                    </div>
                  ) : <p className="py-4 text-center text-sm text-slate-500">No learner currently meets the support criteria.</p>}
                </Card>
              </div>

              <Card title="Recent activity"><ActivityList rows={d.recent_activity} /></Card>
            </div>
          );
        }}
      </QueryState>
    </>
  );
}
