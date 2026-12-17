import { useMutation, useQuery } from "@tanstack/react-query";
import { BookOpenCheck, CalendarClock, CheckCircle2, Clock, PlayCircle, Sparkles } from "lucide-react";
import { useNavigate, Link } from "react-router-dom";
import { Badge, Button, Card, EmptyState, PageHeader, QueryState, StatCard, Tabs, useToast } from "@/components/ui";
import { PrivacyNotice } from "@/components/PrivacyNotice";
import { api } from "@/lib/api";
import { ASSESSMENT_TYPES, fmtDate, fmtPct } from "@/lib/format";
import type { Recommendation } from "@/lib/types";
import { useState } from "react";

export interface ExamCard {
  assessment_id: number;
  title: string;
  assessment_type: string;
  subject: string | null;
  teacher: string;
  duration_minutes: number | null;
  item_count: number;
  total_points: number;
  available_from: string | null;
  available_until: string | null;
  max_attempts: number;
  attempts_used: number;
  state: "available" | "in_progress" | "upcoming" | "completed" | "missed" | "closed";
  in_progress_attempt_id: number | null;
  latest_attempt_id: number | null;
  latest_status: string | null;
  result: { attempt_id: number; score: number; max_score: number; percentage: number; passed: boolean } | null;
  results_pending: boolean;
}

interface StudentDash {
  student: { name: string; lrn: string; grade_level: string | null; school: string | null };
  counts: { upcoming: number; available: number; completed: number; results_released: number };
  average: number | null;
  exams: ExamCard[];
  recommendations: Recommendation[];
}

const STATE_TONE = { available: "green", in_progress: "blue", upcoming: "slate", completed: "violet", missed: "red", closed: "slate" } as const;
const STATE_LABEL = { available: "Open now", in_progress: "In progress", upcoming: "Upcoming", completed: "Completed", missed: "Missed", closed: "Closed" };

export function ExamCardView({ e }: { e: ExamCard }) {
  const navigate = useNavigate();
  const toast = useToast();
  const start = useMutation({
    mutationFn: () => api.post<{ attempt_id: number }>(`/student/exams/${e.assessment_id}/start`),
    onSuccess: (r) => navigate(`/student/exam/${r.attempt_id}`),
    onError: (err) => toast.error(err),
  });
  return (
    <div className="card flex flex-col p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs text-slate-500">{e.subject ?? "General"} · {ASSESSMENT_TYPES[e.assessment_type] ?? e.assessment_type}</p>
          <h3 className="mt-0.5 font-semibold text-slate-900">{e.title}</h3>
        </div>
        <Badge tone={STATE_TONE[e.state] ?? "slate"}>{STATE_LABEL[e.state] ?? e.state}</Badge>
      </div>
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
        <div><dt className="text-slate-500">Items</dt><dd className="font-medium text-slate-800">{e.item_count}</dd></div>
        <div><dt className="text-slate-500">Time limit</dt><dd className="font-medium text-slate-800">{e.duration_minutes ? `${e.duration_minutes} min` : "None"}</dd></div>
        <div><dt className="text-slate-500">Attempts</dt><dd className="font-medium text-slate-800">{e.attempts_used} / {e.max_attempts}</dd></div>
      </dl>
      <p className="mt-2 flex items-center gap-1.5 text-xs text-slate-500"><CalendarClock className="size-3.5" /> {fmtDate(e.available_from, true)} – {fmtDate(e.available_until, true)}</p>
      <p className="text-xs text-slate-500">Teacher: {e.teacher}</p>
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
        {e.state === "in_progress" && e.in_progress_attempt_id && (
          <Button size="sm" icon={PlayCircle} onClick={() => navigate(`/student/exam/${e.in_progress_attempt_id}`)}>Resume</Button>
        )}
        {e.state === "available" && <Button size="sm" icon={PlayCircle} loading={start.isPending} onClick={() => start.mutate()}>{e.attempts_used ? "Start new attempt" : "Start examination"}</Button>}
        {e.result && (
          <>
            <span className="text-sm font-semibold text-slate-900 tabular-nums">{e.result.score}/{e.result.max_score} ({fmtPct(e.result.percentage)})</span>
            <Link to={`/student/results/${e.result.attempt_id}`} className="text-xs font-medium text-brand-800 hover:underline">Review</Link>
          </>
        )}
        {e.results_pending && <span className="flex items-center gap-1 text-xs text-slate-500"><Clock className="size-3.5" /> Results not yet released</span>}
      </div>
    </div>
  );
}

export default function StudentDashboard() {
  const q = useQuery({ queryKey: ["student", "dashboard"], queryFn: () => api.get<StudentDash>("/student/dashboard"), refetchInterval: 60000 });
  const [tab, setTab] = useState<"open" | "upcoming" | "completed">("open");
  return (
    <QueryState query={q}>
      {(d) => {
        const open = d.exams.filter((e) => e.state === "available" || e.state === "in_progress");
        const upcoming = d.exams.filter((e) => e.state === "upcoming");
        const done = d.exams.filter((e) => ["completed", "missed", "closed"].includes(e.state));
        const list = tab === "open" ? open : tab === "upcoming" ? upcoming : done;
        return (
          <>
            <PageHeader title={`Hello, ${d.student.name.split(", ")[1] ?? d.student.name}`} description={[d.student.grade_level, d.student.school].filter(Boolean).join(" · ")} />
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Open now" value={d.counts.available} icon={PlayCircle} tone="green" />
              <StatCard label="Upcoming" value={d.counts.upcoming} icon={CalendarClock} />
              <StatCard label="Completed" value={d.counts.completed} icon={CheckCircle2} tone="violet" hint={`${d.counts.results_released} result(s) released`} />
              <StatCard label="My average" value={fmtPct(d.average)} icon={BookOpenCheck} tone="amber" hint="Released results only" />
            </div>
            <div className="mt-6">
              <Tabs value={tab} onChange={setTab} tabs={[
                { value: "open", label: "Open examinations", count: open.length },
                { value: "upcoming", label: "Upcoming", count: upcoming.length },
                { value: "completed", label: "Completed", count: done.length },
              ]} />
              {list.length ? (
                <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{list.map((e) => <ExamCardView key={e.assessment_id} e={e} />)}</div>
              ) : (
                <EmptyState icon={BookOpenCheck} title={tab === "open" ? "No examination is open right now" : tab === "upcoming" ? "No upcoming examinations" : "No completed examinations yet"} />
              )}
            </div>
            <Card className="mt-6" title="Recommended learning activities" description="Shared by your teacher to help you keep improving.">
              {d.recommendations.length ? (
                <ul className="space-y-3">
                  {d.recommendations.map((r) => (
                    <li key={r.id} className="rounded-lg border border-slate-200 p-3">
                      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><Sparkles className="size-3.5 text-brand-700" />{r.label && <span className="font-semibold text-brand-800">{r.label}</span>}<span>{r.competency ?? r.class_name}</span></div>
                      <p className="mt-1 text-sm text-slate-800">{r.recommendation}</p>
                      {r.activities.length > 0 && <ul className="mt-1 list-disc pl-5 text-sm text-slate-600">{r.activities.map((a) => <li key={a}>{a}</li>)}</ul>}
                      {r.teacher_notes && <p className="mt-1 text-xs text-slate-500 italic">Teacher's note: {r.teacher_notes}</p>}
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-slate-500">No activities have been shared yet.</p>}
            </Card>
            <PrivacyNotice className="mt-6" />
          </>
        );
      }}
    </QueryState>
  );
}
