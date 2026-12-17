import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, ArrowLeft, FileBarChart, KeyRound, Pencil, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { PerformanceView, type Performance } from "@/components/analytics/PerformanceView";
import { CredentialsDialog, type Credential } from "@/components/CredentialsDialog";
import { Badge, Button, Card, ConfirmDialog, PageHeader, QueryState, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, fmtPct } from "@/lib/format";
import type { Learner } from "@/lib/types";
import { LearnerFormModal } from "./LearnerFormModal";

interface AttemptRow { attempt_id: number; assessment_id: number; title: string; status: string; attempt_number: number; submitted_at: string | null; percentage: number | null; score: number | null; max_score: number | null }

export default function LearnerProfilePage() {
  const { id } = useParams();
  const { can } = useAuth();
  const learner = useQuery({ queryKey: ["learner", id], queryFn: () => api.get<Learner>(`/learners/${id}`) });
  const perf = useQuery({ queryKey: ["learner", id, "performance"], queryFn: () => api.get<Performance>(`/learners/${id}/performance`), retry: false });
  const attempts = useQuery({ queryKey: ["learner", id, "attempts"], queryFn: () => api.get<AttemptRow[]>(`/learners/${id}/attempts`), retry: false });
  const [tab, setTab] = useState<"performance" | "history">("performance");
  const [editing, setEditing] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [creds, setCreds] = useState<Credential[]>([]);
  const qc = useQueryClient();
  const toast = useToast();

  const archive = useMutation({
    mutationFn: (value: boolean) => api.post(`/learners/${id}/archive`, undefined, { archived: value }),
    onSuccess: () => { toast.success("Learner record updated."); qc.invalidateQueries({ queryKey: ["learner", id] }); qc.invalidateQueries({ queryKey: ["learners"] }); },
    onError: (e) => toast.error(e),
  });
  const account = useMutation({
    mutationFn: () => api.post<{ learner: Learner; username: string; temporary_password: string }>(`/learners/${id}/account`),
    onSuccess: (r) => { setCreds([{ name: r.learner.full_name, username: r.username, temporary_password: r.temporary_password }]); qc.invalidateQueries({ queryKey: ["learner", id] }); },
    onError: (e) => toast.error(e),
  });
  const reset = useMutation({
    mutationFn: (userId: number) => api.post<{ temporary_password: string }>(`/users/${userId}/reset-password`),
    onSuccess: (r) => { setCreds([{ name: learner.data!.full_name, username: learner.data!.username ?? "", temporary_password: r.temporary_password }]); setConfirmReset(false); },
    onError: (e) => toast.error(e),
  });

  return (
    <QueryState query={learner}>
      {(l) => (
        <>
          <PageHeader
            back={<Link to="/learners" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Learners</Link>}
            title={l.full_name}
            description={<span className="font-mono">LRN {l.lrn}</span>}
            actions={can("students.manage") && <>
              <Link to={`/reports?report=learner&target=${l.id}`}><Button variant="outline" icon={FileBarChart}>Report</Button></Link>
              <Button variant="outline" icon={Pencil} onClick={() => setEditing(true)}>Edit</Button>
              {!l.has_account && <Button variant="secondary" icon={UserPlus} loading={account.isPending} onClick={() => account.mutate()}>Create portal account</Button>}
              {l.has_account && l.user_id && <Button variant="secondary" icon={KeyRound} onClick={() => setConfirmReset(true)}>Reset password</Button>}
              <Button variant="ghost" icon={l.is_archived ? ArchiveRestore : Archive} loading={archive.isPending} onClick={() => archive.mutate(!l.is_archived)}>{l.is_archived ? "Restore" : "Archive"}</Button>
            </>} />
          <div className="mb-5 grid gap-4 md:grid-cols-3">
            <Card title="Learner information">
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <dt className="text-slate-500">Grade level</dt><dd>{l.grade_level ?? "-"}</dd>
                <dt className="text-slate-500">Sex</dt><dd>{l.sex ?? "-"}</dd>
                <dt className="text-slate-500">Status</dt><dd>{l.is_archived ? <Badge tone="orange">Archived</Badge> : <Badge tone="blue">Current</Badge>}</dd>
                <dt className="text-slate-500">Portal account</dt><dd>{l.has_account ? <span className="font-mono text-xs">{l.username}</span> : "None"}</dd>
                <dt className="text-slate-500">Registered</dt><dd>{fmtDate(l.created_at)}</dd>
              </dl>
            </Card>
            <Card title="Classes" className="md:col-span-2">
              {l.classes?.length ? (
                <ul className="flex flex-wrap gap-2">
                  {l.classes.map((c) => <li key={c.class_id}><Link to={`/classes/${c.class_id}`}><Badge tone={c.status === "active" ? "blue" : "slate"}>{c.name}{c.status !== "active" ? ` (${c.status})` : ""}</Badge></Link></li>)}
                </ul>
              ) : <p className="text-sm text-slate-500">Not enrolled in any class.</p>}
            </Card>
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[{ value: "performance", label: "Performance and competencies" }, { value: "history", label: "Examination history", count: attempts.data?.length }]} />
          {tab === "performance" ? (
            <QueryState query={perf}>{(d) => <PerformanceView data={d} audience="teacher" />}</QueryState>
          ) : (
            <QueryState query={attempts}>
              {(rows) => rows.length ? (
                <Table>
                  <thead><tr><th>Examination</th><th>Attempt</th><th>Status</th><th>Submitted</th><th>Score</th><th /></tr></thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.attempt_id}>
                        <td className="font-medium">{r.title}</td><td>{r.attempt_number}</td>
                        <td><Badge tone={r.status === "graded" ? "green" : r.status === "needs_review" ? "amber" : "blue"}>{r.status.replace("_", " ")}</Badge></td>
                        <td className="text-xs text-slate-500">{fmtDate(r.submitted_at, true)}</td>
                        <td className="tabular-nums">{r.score !== null ? `${r.score}/${r.max_score} (${fmtPct(r.percentage)})` : "-"}</td>
                        <td>{can("grading.manage") && r.status !== "in_progress" && <Link className="text-sm font-medium text-brand-800 hover:underline" to={`/grading/${r.attempt_id}`}>Open</Link>}</td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              ) : <p className="text-sm text-slate-500">No examination attempts yet.</p>}
            </QueryState>
          )}
          {editing && <LearnerFormModal open learner={l} onClose={() => setEditing(false)} />}
          <ConfirmDialog open={confirmReset} onClose={() => setConfirmReset(false)} title="Reset portal password?" confirmLabel="Reset password" loading={reset.isPending}
            onConfirm={() => l.user_id && reset.mutate(l.user_id)}
            message="A new temporary password will be generated and all of the learner's active sessions will be signed out." />
          <CredentialsDialog rows={creds} onClose={() => setCreds([])} />
        </>
      )}
    </QueryState>
  );
}
