import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, Table2, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, ConfirmDialog, EmptyState, PageHeader, QueryState, Table, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useBlueprints } from "@/lib/hooks";
import type { Blueprint } from "@/lib/types";

export default function TosListPage() {
  const q = useBlueprints();
  const [deleting, setDeleting] = useState<Blueprint | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const del = useMutation({
    mutationFn: (b: Blueprint) => api.del(`/tos/${b.id}`),
    onSuccess: () => { toast.success("TOS deleted."); qc.invalidateQueries({ queryKey: ["tos"] }); setDeleting(null); },
    onError: (e) => toast.error(e),
  });
  return (
    <>
      <PageHeader title="Tables of Specifications" description="Plan balanced examinations: allocate items by instructional time and distribute them across revised Bloom's cognitive levels."
        actions={<Link to="/tos/new"><Button icon={Plus}>New TOS</Button></Link>} />
      <QueryState query={q}>
        {(rows) => rows.length ? (
          <Table>
            <thead><tr><th>Title</th><th>Subject / Grade</th><th>Quarter</th><th>Items</th><th>Hours</th><th>Status</th><th>Created</th><th /></tr></thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id}>
                  <td><Link className="font-medium text-brand-900 hover:underline" to={`/tos/${b.id}`}>{b.title}</Link></td>
                  <td className="text-xs">{b.subject ?? "-"}<br />{b.grade_level ?? ""}</td>
                  <td>{b.quarter ? `Q${b.quarter}` : "-"}</td>
                  <td>{b.total_items}</td>
                  <td>{b.total_hours}</td>
                  <td>{b.errors.length ? <Badge tone="amber">{b.errors.length} issue(s)</Badge> : <Badge tone="green">Reconciled</Badge>}{b.linked_assessments ? <Badge className="ml-1" tone="blue">{b.linked_assessments} assessment(s)</Badge> : null}</td>
                  <td className="text-xs text-slate-500">{fmtDate(b.created_at)}</td>
                  <td className="text-right whitespace-nowrap">
                    <Button size="sm" variant="ghost" icon={Download} onClick={() => download(`/reports/tos/${b.id}`, { format: "pdf" }, "tos.pdf").catch(toast.error)}>PDF</Button>
                    <Button size="sm" variant="ghost" icon={Download} onClick={() => download(`/reports/tos/${b.id}`, { format: "xlsx" }, "tos.xlsx").catch(toast.error)}>Excel</Button>
                    <Button size="sm" variant="ghost" icon={Trash2} aria-label="Delete" onClick={() => setDeleting(b)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState icon={Table2} title="No TOS yet" action={<Link to="/tos/new"><Button icon={Plus}>Create a TOS</Button></Link>}>A TOS maps learning competencies to the number of items per cognitive level.</EmptyState>}
      </QueryState>
      <ConfirmDialog open={!!deleting} onClose={() => setDeleting(null)} title="Delete TOS?" danger confirmLabel="Delete" loading={del.isPending}
        onConfirm={() => deleting && del.mutate(deleting)} message={`“${deleting?.title}” will be deleted. Assessments built from it keep their questions but lose the link.`} />
    </>
  );
}
