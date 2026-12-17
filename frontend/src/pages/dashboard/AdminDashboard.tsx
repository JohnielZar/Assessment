import { useQuery } from "@tanstack/react-query";
import { Activity, BookOpenCheck, Cpu, FileQuestion, KeyRound, School, ShieldAlert, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { Bars, ChartFrame, SimpleTable } from "@/components/charts";
import { Badge, Button, Card, PageHeader, QueryState, StatCard } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtPct } from "@/lib/format";
import { ActivityList, type ActivityRow } from "./shared";

interface AdminDash {
  stats: Record<string, number>;
  users_by_role: { role: string; count: number }[];
  recent_activity: ActivityRow[];
}
interface SystemAnalytics {
  schools: { school_id: number; name: string; learners: number; assessments: number; average: number | null }[];
  by_subject: { subject: string; average: number; results: number }[];
}

export default function AdminDashboard() {
  const q = useQuery({ queryKey: ["dashboard", "admin"], queryFn: () => api.get<AdminDash>("/dashboard/admin") });
  const sys = useQuery({ queryKey: ["analytics", "system"], queryFn: () => api.get<SystemAnalytics>("/analytics/system") });
  const ai = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<{ provider: string; ai_available: boolean; message: string }>("/ai/status") });
  return (
    <>
      <PageHeader title="System administration" description="Platform-wide statistics, security signals and configuration."
        actions={<><Link to="/users"><Button variant="secondary" icon={Users}>Users</Button></Link><Link to="/settings"><Button icon={Cpu}>Settings</Button></Link></>} />
      <QueryState query={q}>
        {(d) => (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Schools" value={d.stats.schools} icon={School} />
              <StatCard label="Users" value={d.stats.users} icon={Users} tone="violet" hint={`${d.stats.active_users} active`} />
              <StatCard label="Assessments" value={d.stats.assessments} icon={BookOpenCheck} tone="amber" hint={`${d.stats.attempts} examination attempts`} />
              <StatCard label="Question bank" value={d.stats.questions} icon={FileQuestion} tone="green" hint={`${d.stats.learners} learners · ${d.stats.classes} classes`} />
            </div>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <StatCard label="Active sessions" value={d.stats.active_sessions} icon={KeyRound} tone="slate" />
              <StatCard label="Sign-ins (24h)" value={d.stats.logins_24h} icon={Activity} tone="slate" />
              <StatCard label="Failed sign-ins (24h)" value={d.stats.failed_logins_24h} icon={ShieldAlert} tone={d.stats.failed_logins_24h ? "amber" : "slate"} hint="Repeated failures lock the account" />
              <StatCard label="AI requests (7 days)" value={d.stats.ai_requests_7d} icon={Cpu} tone="slate"
                hint={ai.data ? (ai.data.ai_available ? `Provider: ${ai.data.provider}` : "Template fallback active") : undefined} />
            </div>
            <div className="grid gap-5 lg:grid-cols-2">
              <ChartFrame title="Users by role" table={<SimpleTable head={["Role", "Users"]} rows={d.users_by_role.map((r) => [r.role, r.count])} />}>
                <Bars data={d.users_by_role} x="role" y="count" yLabel="Users" />
              </ChartFrame>
              <Card title="Schools" actions={<Link to="/schools" className="text-xs font-medium text-brand-800 hover:underline">Manage</Link>}>
                {sys.data ? (
                  <div className="overflow-x-auto">
                    <table className="table-base">
                      <thead><tr><th>School</th><th>Learners</th><th>Assessments</th><th>Average</th></tr></thead>
                      <tbody>
                        {sys.data.schools.map((s) => (
                          <tr key={s.school_id}><td className="font-medium">{s.name}</td><td>{s.learners}</td><td>{s.assessments}</td><td>{fmtPct(s.average)}</td></tr>
                        ))}
                      </tbody>
                    </table>
                    {sys.data.by_subject.length > 0 && (
                      <div className="mt-4 flex flex-wrap gap-2">
                        {sys.data.by_subject.map((s) => <Badge key={s.subject} tone="blue">{s.subject}: {fmtPct(s.average)} ({s.results} results)</Badge>)}
                      </div>
                    )}
                  </div>
                ) : <p className="text-sm text-slate-500">Loading...</p>}
              </Card>
            </div>
            <Card title="Recent system activity" actions={<Link to="/audit" className="text-xs font-medium text-brand-800 hover:underline">Full audit log</Link>}>
              <ActivityList rows={d.recent_activity} />
            </Card>
          </div>
        )}
      </QueryState>
    </>
  );
}
