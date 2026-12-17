import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, RefreshCcw } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, ConfirmDialog, EmptyState, PageHeader, QueryState, Select, StatusBadge, Table, Tabs, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, fmtPct } from "@/lib/format";
import type { Assessment } from "@/lib/types";

export interface QueueItem { attempt_id: number; assessment_id: number; assessment: string; student_id: number; student: string; lrn: string; status: string; submitted_at: string | null; auto_submitted: boolean; score: number | null; max_score: number | null; percentage: number | null; pending_items: number }
interface Queue { counts: Record<string, number>; items: QueueItem[] }

export default function GradingQueuePage() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState<"needs_review" | "graded" | "submitted" | "all">("needs_review");
  const assessmentId = params.get("assessment") ?? "";
  const assessments = useQuery({ queryKey: ["assessments", "published"], queryFn: () => api.get<Assessment[]>("/assessments", { status: "published" }) });
  const q = useQuery({ queryKey: ["grading", "queue", status, assessmentId], queryFn: () => api.get<Queue>("/grading/queue", { status_filter: status, assessment_id: assessmentId || undefined }) });
  const [confirmRegrade, setConfirmRegrade] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const regrade = useMutation({
    mutationFn: () => api.post<{ regraded_attempts: number }>(`/grading/assessments/${assessmentId}/regrade`),
    onSuccess: (r) => { toast.success(`${r.regraded_attempts} attempt(s) re-checked. Teacher-graded answers were kept.`); qc.invalidateQueries({ queryKey: ["grading"] }); setConfirmRegrade(false); },
    onError: (e) => { toast.error(e); setConfirmRegrade(false); },
  });
  const counts = q.data?.counts ?? {};
  return (
    <>
      <PageHeader title="Grading" description="Objective items are checked automatically. Essays, open responses and possible misspellings wait here for your review; AI suggestions are never final until you save them."
        actions={<>
          <Select aria-label="Assessment" placeholder="All assessments" options={(assessments.data ?? []).map((a) => ({ value: a.id, label: a.title }))} value={assessmentId}
            onChange={(e) => setParams(e.target.value ? { assessment: e.target.value } : {})} />
          {assessmentId && <Button variant="outline" icon={RefreshCcw} onClick={() => setConfirmRegrade(true)}>Re-check automatically</Button>}
        </>} />
      <Tabs value={status} onChange={setStatus} tabs={[
        { value: "needs_review", label: "Needs review", count: counts.needs_review ?? 0 },
        { value: "graded", label: "Graded", count: counts.graded ?? 0 },
        { value: "submitted", label: "Being checked", count: counts.submitted ?? 0 },
        { value: "all", label: "All submitted" },
      ]} />
      <QueryState query={q}>
        {(d) => d.items.length ? (
          <Table>
            <thead><tr><th>Learner</th><th>Assessment</th><th>Submitted</th><th>Status</th><th>Current score</th><th>To grade</th><th /></tr></thead>
            <tbody>
              {d.items.map((x) => (
                <tr key={x.attempt_id}>
                  <td><span className="font-medium">{x.student}</span><br /><span className="font-mono text-xs text-slate-500">{x.lrn}</span></td>
                  <td className="text-sm">{x.assessment}</td>
                  <td className="text-xs text-slate-500">{fmtDate(x.submitted_at, true)}{x.auto_submitted && <Badge className="ml-1">Auto</Badge>}</td>
                  <td><StatusBadge status={x.status} /></td>
                  <td className="tabular-nums">{x.score ?? 0}/{x.max_score ?? "-"} {x.percentage !== null && <span className="text-xs text-slate-500">({fmtPct(x.percentage)})</span>}</td>
                  <td>{x.pending_items ? <Badge tone="amber">{x.pending_items} item(s)</Badge> : <Badge tone="green">None</Badge>}</td>
                  <td className="text-right"><Link to={`/grading/${x.attempt_id}?from=${status}${assessmentId ? `&assessment=${assessmentId}` : ""}`}><Button size="sm" variant={x.pending_items ? "primary" : "outline"} icon={ClipboardCheck}>{x.pending_items ? "Grade" : "Review"}</Button></Link></td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState icon={ClipboardCheck} title={status === "needs_review" ? "Nothing waiting for review" : "No attempts in this list"}>{status === "needs_review" ? "All submitted answers have been checked." : undefined}</EmptyState>}
      </QueryState>
      <ConfirmDialog open={confirmRegrade} onClose={() => setConfirmRegrade(false)} title="Re-check all attempts automatically?" confirmLabel="Re-check" loading={regrade.isPending}
        onConfirm={() => regrade.mutate()} message="Use this after correcting an answer key. Automatically scored answers are recomputed; answers you graded or overrode are kept." />
    </>
  );
}
