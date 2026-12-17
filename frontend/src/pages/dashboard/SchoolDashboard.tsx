import { useQuery } from "@tanstack/react-query";
import { BookOpenCheck, FileBarChart, GraduationCap, PlayCircle, School, UserCog, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ChartFrame, levelColor, PercentBars, SimpleTable } from "@/components/charts";
import { Badge, Button, Card, PageHeader, QueryState, Select, StatCard } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, fmtPct } from "@/lib/format";
import { ActivityList, ScheduleList, type ActivityRow, type ScheduleRow } from "./shared";

interface SchoolDash {
  school: { id: number; name: string; school_code: string | null; division: string | null; region: string | null };
  stats: Record<string, number | null>;
  teachers: { id: number; name: string; is_active: boolean; classes: number; assessments: number; published: number; to_review: number; last_login: string | null }[];
  upcoming_schedule: ScheduleRow[];
  recent_activity: ActivityRow[];
}

interface Overview {
  summary: { classes: number; learners: number; assessments: number; overall_average: number | null; learners_needing_support: number };
  classes: { class_id: number; name: string; teacher: string; enrolled: number; class_average: number | null; learners_needing_support: number }[];
  by_subject: { subject: string; average: number; classes: number }[];
  by_grade_level: { grade_level: string; average: number; classes: number }[];
}

export default function SchoolDashboard() {
  const { user } = useAuth();
  const isSys = user?.role === "system_admin";
  const schools = useQuery({ queryKey: ["schools"], queryFn: () => api.get<{ id: number; name: string }[]>("/schools"), enabled: isSys });
  const [schoolId, setSchoolId] = useState<string>("");
  const sid = isSys ? schoolId || (schools.data?.[0]?.id ? String(schools.data[0].id) : "") : "";
  const q = useQuery({
    queryKey: ["dashboard", "school", sid],
    queryFn: () => api.get<SchoolDash>("/dashboard/school", { school_id: sid || undefined }),
    enabled: !isSys || !!sid,
  });
  const ov = useQuery({ queryKey: ["analytics", "overview", sid], queryFn: () => api.get<Overview>("/analytics/overview", { school_id: sid || undefined }), enabled: !isSys || !!sid });

  return (
    <>
      <PageHeader
        title="School dashboard"
        description="School-level monitoring of teachers, assessments and learner performance."
        actions={
          <>
            {isSys && <Select aria-label="School" options={(schools.data ?? []).map((s) => ({ value: s.id, label: s.name }))} value={sid} onChange={(e) => setSchoolId(e.target.value)} />}
            {q.data && <Link to={`/reports?report=school_summary&target=${q.data.school.id}`}><Button variant="secondary" icon={FileBarChart}>Consolidated report</Button></Link>}
          </>
        }
      />
      <QueryState query={q}>
        {(d) => (
          <div className="space-y-5">
            <div className="card flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
              <School className="size-5 text-brand-800" />
              <span className="font-semibold text-slate-900">{d.school.name}</span>
              {d.school.school_code && <Badge>{d.school.school_code}</Badge>}
              <span className="text-slate-500">{[d.school.division, d.school.region].filter(Boolean).join(" · ")}</span>
            </div>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Teachers" value={d.stats.teachers ?? 0} icon={UserCog} hint={`${d.stats.active_teachers} active`} />
              <StatCard label="Learners" value={d.stats.learners ?? 0} icon={Users} tone="violet" hint={`${d.stats.sections} sections · ${d.stats.classes} classes`} />
              <StatCard label="Assessments" value={d.stats.assessments ?? 0} icon={BookOpenCheck} tone="amber" hint={`${d.stats.published} published`} />
              <StatCard label="Average performance" value={fmtPct(d.stats.average_performance as number | null)} icon={GraduationCap} tone="green" hint={`${d.stats.active_exams} open · ${d.stats.upcoming_exams} upcoming exams`} />
            </div>
            {ov.data && (
              <div className="grid gap-5 lg:grid-cols-2">
                <ChartFrame title="Average by subject" description="Mean percentage of finalized results"
                  height={Math.max(140, ov.data.by_subject.length * 34 + 30)}
                  table={<SimpleTable head={["Subject", "Average", "Classes"]} rows={ov.data.by_subject.map((r) => [r.subject, fmtPct(r.average), r.classes])} />}>
                  <PercentBars data={ov.data.by_subject} label="subject" value="average" />
                </ChartFrame>
                <ChartFrame title="Class performance" description="Class average and learners who may need support"
                  height={Math.max(140, ov.data.classes.length * 34 + 30)}
                  table={<SimpleTable head={["Class", "Teacher", "Enrolled", "Average", "Needs support"]} rows={ov.data.classes.map((c) => [c.name, c.teacher, c.enrolled, fmtPct(c.class_average), c.learners_needing_support])} />}>
                  <PercentBars data={ov.data.classes.filter((c) => c.class_average !== null)} label="name" value="class_average"
                    colorOf={(r) => levelColor(r.class_average >= 75 ? "Mastered" : r.class_average >= 50 ? "Developing" : "Needs additional support")} />
                </ChartFrame>
              </div>
            )}
            <div className="grid gap-5 xl:grid-cols-3">
              <Card title="Teacher activity" className="xl:col-span-2" actions={<Link to="/users" className="text-xs font-medium text-brand-800 hover:underline">Manage teachers</Link>}>
                <div className="overflow-x-auto">
                  <table className="table-base">
                    <thead><tr><th>Teacher</th><th>Classes</th><th>Assessments</th><th>Published</th><th>To review</th><th>Last sign-in</th></tr></thead>
                    <tbody>
                      {d.teachers.map((t) => (
                        <tr key={t.id}>
                          <td className="font-medium">{t.name} {!t.is_active && <Badge tone="red">Inactive</Badge>}</td>
                          <td>{t.classes}</td><td>{t.assessments}</td><td>{t.published}</td>
                          <td>{t.to_review ? <Badge tone="amber">{t.to_review}</Badge> : 0}</td>
                          <td className="text-xs text-slate-500">{fmtDate(t.last_login, true)}</td>
                        </tr>
                      ))}
                      {!d.teachers.length && <tr><td colSpan={6} className="text-center text-slate-500">No teachers yet.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </Card>
              <Card title="Upcoming examinations" actions={<PlayCircle className="size-4 text-slate-400" />}>
                <ScheduleList rows={d.upcoming_schedule} linkable={!isSys} />
              </Card>
            </div>
            <Card title="Recent activity"><ActivityList rows={d.recent_activity} /></Card>
          </div>
        )}
      </QueryState>
    </>
  );
}
