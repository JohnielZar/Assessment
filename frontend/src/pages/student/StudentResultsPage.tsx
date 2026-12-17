import { useQuery } from "@tanstack/react-query";
import { FileCheck2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, EmptyState, PageHeader, QueryState, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, fmtPct } from "@/lib/format";

interface ResultRow {
  attempt_id: number; assessment_id: number; title: string; subject: string | null; submitted_at: string | null; attempt_number: number;
  visible: boolean; score: number | null; max_score: number | null; percentage: number | null; passed: boolean | null; status?: string;
}

export default function StudentResultsPage() {
  const q = useQuery({ queryKey: ["student", "results"], queryFn: () => api.get<ResultRow[]>("/student/results") });
  return (
    <>
      <PageHeader title="My results" description="Scores appear here once your teacher releases them. Only you can see your results." />
      <QueryState query={q}>
        {(rows) => rows.length ? (
          <Table>
            <thead><tr><th>Examination</th><th>Subject</th><th>Submitted</th><th>Attempt</th><th>Score</th><th>Remarks</th><th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.attempt_id}>
                  <td className="font-medium">{r.title}</td>
                  <td>{r.subject ?? "-"}</td>
                  <td className="text-xs text-slate-500">{fmtDate(r.submitted_at, true)}</td>
                  <td>{r.attempt_number}</td>
                  <td className="tabular-nums">{r.visible ? `${r.score}/${r.max_score} (${fmtPct(r.percentage)})` : <span className="text-slate-500">Not yet released</span>}</td>
                  <td>{r.visible ? (r.passed ? <Badge tone="green">Passed</Badge> : r.passed === false ? <Badge tone="orange">Below passing</Badge> : <Badge tone="amber">Being checked</Badge>) : <Badge>Pending</Badge>}</td>
                  <td>{r.visible && <Link className="text-sm font-medium text-brand-800 hover:underline" to={`/student/results/${r.attempt_id}`}>Review</Link>}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState icon={FileCheck2} title="No submitted examinations yet" />}
      </QueryState>
    </>
  );
}
