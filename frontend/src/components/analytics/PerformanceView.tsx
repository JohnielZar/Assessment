import { ChartFrame, levelColor, PercentBars, SimpleTable, TrendLine } from "@/components/charts";
import { Badge, Card, EmptyState, StatCard } from "@/components/ui";
import { fmtDate, fmtPct, masteryTone, titleCase } from "@/lib/format";
import type { Recommendation } from "@/lib/types";
import { BookOpenCheck, GraduationCap, TrendingDown, TrendingUp } from "lucide-react";

export interface CompetencyRow { competency_id: number; description: string; subject: string | null; percentage: number; items: number; level: string; enough_evidence: boolean }
export interface Performance {
  student: { id: number; name: string; lrn: string; grade_level: string | null };
  summary: { assessments_completed: number; average: number | null; level: string | null; trend: number | null };
  timeline: { attempt_id: number; assessment_id: number; title: string; subject: string | null; quarter: number | null; date: string | null; percentage: number; score: number; max_score: number; passed: boolean }[];
  by_subject: { subject: string; average: number; count: number }[];
  by_quarter: { quarter: string; average: number; count: number }[];
  competencies: CompetencyRow[];
  strengths: CompetencyRow[];
  gaps: CompetencyRow[];
  recommendations: Recommendation[];
  criteria: { mastery_threshold: number; developing_threshold: number; min_items_per_competency: number };
}

/** Learner performance view shared by the student portal and the teacher's learner profile. */
export function PerformanceView({ data, audience }: { data: Performance; audience: "student" | "teacher" }) {
  const s = data.summary;
  const timeline = data.timeline.map((t, i) => ({ ...t, label: `#${i + 1}` }));
  if (!s.assessments_completed) {
    return <EmptyState icon={BookOpenCheck} title="No graded examinations yet">Performance analytics appear after results are finalized{audience === "student" ? " and released" : ""}.</EmptyState>;
  }
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="Examinations" value={s.assessments_completed} icon={BookOpenCheck} />
        <StatCard label="Average" value={fmtPct(s.average)} icon={GraduationCap} tone="amber" />
        <StatCard label="Overall level" value={<span className="text-base">{s.level ?? "-"}</span>} tone="violet" />
        <StatCard label="Trend" value={s.trend === null ? "-" : `${s.trend > 0 ? "+" : ""}${s.trend.toFixed(1)} pts`} icon={s.trend !== null && s.trend < 0 ? TrendingDown : TrendingUp} tone="slate"
          hint="Change between first and latest result" />
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <ChartFrame title="Performance over time" description={`Percentage per examination; passing reference at ${data.criteria.mastery_threshold}%`}
          table={<SimpleTable head={["#", "Examination", "Date", "Score", "%"]} rows={timeline.map((t) => [t.label, t.title, fmtDate(t.date), `${t.score}/${t.max_score}`, fmtPct(t.percentage)])} />}>
          <TrendLine data={timeline} x="label" y="percentage" threshold={data.criteria.mastery_threshold} />
        </ChartFrame>
        <ChartFrame title="By subject" height={Math.max(140, data.by_subject.length * 34 + 30)}
          table={<SimpleTable head={["Subject", "Average", "Examinations"]} rows={data.by_subject.map((r) => [r.subject, fmtPct(r.average), r.count])} />}>
          <PercentBars data={data.by_subject} label="subject" value="average" threshold={data.criteria.mastery_threshold} />
        </ChartFrame>
      </div>
      {data.by_quarter.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {data.by_quarter.map((q) => <Badge key={q.quarter} tone="blue">{q.quarter}: {fmtPct(q.average)} ({q.count})</Badge>)}
        </div>
      )}
      <ChartFrame title="Learning competency mastery" description={`Mastered ≥ ${data.criteria.mastery_threshold}% · Developing ≥ ${data.criteria.developing_threshold}%. Competencies with fewer than ${data.criteria.min_items_per_competency} items are marked as limited evidence.`}
        height={Math.max(140, data.competencies.length * 34 + 30)}
        table={<SimpleTable head={["Competency", "Subject", "Items", "%", "Level", "Evidence"]} rows={data.competencies.map((c) => [c.description, c.subject ?? "-", c.items, fmtPct(c.percentage), c.level, c.enough_evidence ? "Sufficient" : "Limited"])} />}>
        <PercentBars data={data.competencies} label="description" value="percentage" threshold={data.criteria.mastery_threshold} colorOf={(r) => levelColor(r.level)} />
      </ChartFrame>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={audience === "student" ? "What you do well" : "Strengths"}>
          {data.strengths.length ? <ul className="space-y-2">{data.strengths.map((c) => <li key={c.competency_id} className="flex justify-between gap-2 text-sm"><span>{c.description}</span><Badge tone="green">{fmtPct(c.percentage)}</Badge></li>)}</ul>
            : <p className="text-sm text-slate-500">Not enough evidence yet.</p>}
        </Card>
        <Card title={audience === "student" ? "Areas to keep practicing" : "Competencies to reinforce"}>
          {data.gaps.length ? <ul className="space-y-2">{data.gaps.map((c) => <li key={c.competency_id} className="flex justify-between gap-2 text-sm"><span>{c.description}</span><Badge tone={masteryTone(c.level)}>{fmtPct(c.percentage)}</Badge></li>)}</ul>
            : <p className="text-sm text-slate-500">No competency is currently below the developing threshold.</p>}
        </Card>
      </div>
      {data.recommendations.length > 0 && (
        <Card title={audience === "student" ? "Recommended activities from your teacher" : "Recommendations"}>
          <ul className="space-y-3">
            {data.recommendations.map((r) => (
              <li key={r.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2"><Badge tone="blue">{audience === "student" ? r.label ?? "Keep learning" : titleCase(r.rec_type)}</Badge>{audience === "teacher" && <Badge tone={r.status === "approved" ? "green" : "amber"}>{r.status.replace("_", " ")}</Badge>}<span className="text-xs text-slate-500">{r.competency}</span></div>
                <p className="mt-1 text-slate-800">{r.recommendation}</p>
                {r.activities.length > 0 && <ul className="mt-1 list-disc pl-5 text-slate-600">{r.activities.map((a) => <li key={a}>{a}</li>)}</ul>}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
