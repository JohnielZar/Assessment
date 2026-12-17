import { useQuery } from "@tanstack/react-query";
import { ClipboardList, Plus, Search, Sparkles } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, EmptyState, Input, PageHeader, QueryState, Select, StatusBadge, Table, Tabs } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { ASSESSMENT_TYPES, fmtDate } from "@/lib/format";
import { opts, useSubjects } from "@/lib/hooks";
import type { Assessment } from "@/lib/types";
import { AssessmentFormModal } from "./AssessmentFormModal";

export default function AssessmentsPage() {
  const { can } = useAuth();
  const subjects = useSubjects();
  const [tab, setTab] = useState<"" | "draft" | "published" | "archived">("");
  const [q, setQ] = useState("");
  const [subject, setSubject] = useState("");
  const list = useQuery({ queryKey: ["assessments", tab, q, subject], queryFn: () => api.get<Assessment[]>("/assessments", { status: tab || undefined, q: q.trim() || undefined, subject_id: subject || undefined }) });
  const [creating, setCreating] = useState(false);
  const manage = can("assessments.manage");
  return (
    <>
      <PageHeader title="Assessments" description="Create examinations, select questions, schedule them for classes and monitor results."
        actions={manage && <><Link to="/generator"><Button variant="secondary" icon={Sparkles}>Generate with AI</Button></Link><Button icon={Plus} onClick={() => setCreating(true)}>New assessment</Button></>} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={tab} onChange={setTab} tabs={[{ value: "", label: "All" }, { value: "draft", label: "Drafts" }, { value: "published", label: "Published" }, { value: "archived", label: "Archived" }]} />
        <div className="mb-4 flex gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" />
            <Input aria-label="Search assessments" className="pl-9" placeholder="Search title" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <Select aria-label="Subject" placeholder="All subjects" options={opts(subjects.data, (s) => s.name)} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </div>
      </div>
      <QueryState query={list}>
        {(rows) => rows.length ? (
          <Table>
            <thead><tr><th>Assessment</th><th>Type</th><th>Items</th><th>Assigned</th><th>Submissions</th><th>Status</th><th>Updated</th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link to={`/assessments/${a.id}`} className="font-medium text-brand-900 hover:underline">{a.title}</Link>
                    <p className="text-xs text-slate-500">{[a.subject, a.grade_level, a.quarter ? `Q${a.quarter}` : null].filter(Boolean).join(" · ")}{a.owner_name ? ` · ${a.owner_name}` : ""}</p>
                  </td>
                  <td className="text-xs">{ASSESSMENT_TYPES[a.assessment_type] ?? a.assessment_type}</td>
                  <td>{a.item_count} <span className="text-xs text-slate-500">({a.total_points} pts)</span></td>
                  <td>{a.assignment_count}</td>
                  <td>{a.attempt_count}{a.pending_review > 0 && <Badge className="ml-1" tone="amber">{a.pending_review} to review</Badge>}</td>
                  <td><StatusBadge status={a.status} /></td>
                  <td className="text-xs text-slate-500">{fmtDate(a.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState icon={ClipboardList} title="No assessments found" action={manage && <Button icon={Plus} onClick={() => setCreating(true)}>Create an assessment</Button>} />}
      </QueryState>
      {creating && <AssessmentFormModal assessment={null} onClose={() => setCreating(false)} />}
    </>
  );
}
