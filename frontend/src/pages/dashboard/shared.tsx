import { Activity } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState } from "@/components/ui";
import { fmtDate, titleCase } from "@/lib/format";

export interface ActivityRow { id: number; action: string; entity_type: string | null; entity_id: string | null; user: string | null; created_at: string }
export interface ScheduleRow { assessment_id: number; title: string; assignment_id: number; target: string; available_from: string | null; available_until: string | null }

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Signed in",
  "auth.logout": "Signed out",
  "auth.login_failed": "Failed sign-in attempt",
  "exam.started": "Started an examination",
  "exam.submitted": "Submitted an examination",
  "assessment.published": "Published an assessment",
  "assessment.created": "Created an assessment",
  "grading.answer_graded": "Graded an answer",
  "grading.finalized": "Finalized a result",
  "question.created": "Created a question",
  "report.downloaded": "Downloaded a report",
};

export function actionLabel(action: string) {
  return ACTION_LABELS[action] ?? titleCase(action.replace(/\./g, " "));
}

export function ActivityList({ rows }: { rows: ActivityRow[] }) {
  if (!rows.length) return <EmptyState icon={Activity} title="No recent activity" />;
  return (
    <ul className="divide-y divide-slate-100">
      {rows.map((r) => (
        <li key={r.id} className="flex items-start justify-between gap-3 py-2 text-sm">
          <div className="min-w-0">
            <p className="text-slate-800">{actionLabel(r.action)}</p>
            <p className="truncate text-xs text-slate-500">{r.user ?? "System"}{r.entity_type ? ` · ${r.entity_type} #${r.entity_id}` : ""}</p>
          </div>
          <time className="shrink-0 text-xs text-slate-500" dateTime={r.created_at}>{fmtDate(r.created_at, true)}</time>
        </li>
      ))}
    </ul>
  );
}

export function ScheduleList({ rows, empty = "Nothing scheduled", linkable = true }: { rows: ScheduleRow[]; empty?: string; linkable?: boolean }) {
  if (!rows.length) return <p className="py-4 text-center text-sm text-slate-500">{empty}</p>;
  return (
    <ul className="divide-y divide-slate-100">
      {rows.map((r) => (
        <li key={r.assignment_id} className="py-2 text-sm">
          {linkable ? <Link to={`/assessments/${r.assessment_id}`} className="font-medium text-brand-900 hover:underline">{r.title}</Link> : <p className="font-medium text-slate-800">{r.title}</p>}
          <p className="text-xs text-slate-500">{r.target} · {fmtDate(r.available_from, true)} – {fmtDate(r.available_until, true)}</p>
        </li>
      ))}
    </ul>
  );
}
