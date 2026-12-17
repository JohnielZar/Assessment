import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ScrollText } from "lucide-react";
import { Fragment, useState } from "react";
import { EmptyState, Input, PageHeader, Pagination, QueryState, Select, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import type { Page } from "@/lib/types";

interface AuditRow { id: number; action: string; entity_type: string | null; entity_id: string | null; details: Record<string, unknown> | null; ip_address: string | null; created_at: string; user_name: string | null }

const CATEGORIES = [
  { value: "auth.", label: "Sign-in and passwords" }, { value: "user.", label: "User accounts" }, { value: "settings.", label: "Settings" },
  { value: "role.", label: "Roles and permissions" }, { value: "ai.", label: "AI use and keys" }, { value: "assessment.", label: "Assessments" },
  { value: "exam.", label: "Examinations" }, { value: "grading.", label: "Grading" }, { value: "question.", label: "Question bank" },
  { value: "learner.", label: "Learners" }, { value: "class.", label: "Classes" }, { value: "reports.", label: "Reports" },
  { value: "interventions.", label: "Interventions" }, { value: "tos.", label: "Tables of specifications" },
];

export default function AuditLogPage() {
  const [f, setF] = useState({ action: "", date_from: "", date_to: "" });
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["audit", f, page],
    queryFn: () => api.get<Page<AuditRow>>("/audit-logs", {
      action: f.action || undefined, page, page_size: 50,
      date_from: f.date_from ? new Date(`${f.date_from}T00:00:00`).toISOString() : undefined,
      date_to: f.date_to ? new Date(`${f.date_to}T23:59:59`).toISOString() : undefined,
    }),
    placeholderData: keepPreviousData,
  });
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  return (
    <>
      <PageHeader title="Audit log" description="A tamper-evident trail of sign-ins, account changes, grading decisions, settings changes and report generation." />
      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-3">
        <Select aria-label="Activity" placeholder="All activity" options={CATEGORIES} value={f.action} onChange={(e) => set("action", e.target.value)} />
        <Input aria-label="From date" type="date" value={f.date_from} onChange={(e) => set("date_from", e.target.value)} />
        <Input aria-label="To date" type="date" value={f.date_to} onChange={(e) => set("date_to", e.target.value)} />
      </div>
      <QueryState query={q}>
        {(d) => d.items.length ? (
          <>
            <Table>
              <thead><tr><th className="w-8" /><th>When</th><th>User</th><th>Action</th><th>Record</th><th>IP address</th></tr></thead>
              <tbody>
                {d.items.map((r) => (
                  <Fragment key={r.id}>
                    <tr>
                      <td>{r.details && Object.keys(r.details).length > 0 && (
                        <button type="button" aria-label={open === r.id ? "Hide details" : "Show details"} aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)} className="rounded p-0.5 text-slate-500 hover:bg-slate-100">
                          {open === r.id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                        </button>
                      )}</td>
                      <td className="whitespace-nowrap text-xs">{fmtDate(r.created_at, true)}</td>
                      <td className="text-sm">{r.user_name ?? <span className="text-slate-400">System / anonymous</span>}</td>
                      <td><code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">{r.action}</code></td>
                      <td className="text-xs text-slate-600">{r.entity_type ? `${r.entity_type}${r.entity_id ? ` #${r.entity_id}` : ""}` : "-"}</td>
                      <td className="font-mono text-xs text-slate-500">{r.ip_address ?? "-"}</td>
                    </tr>
                    {open === r.id && r.details && (
                      <tr><td /><td colSpan={5}><pre className="max-h-64 overflow-auto rounded bg-slate-50 p-2 text-xs text-slate-700">{JSON.stringify(r.details, null, 2)}</pre></td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </Table>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={ScrollText} title="No audit entries match these filters" />}
      </QueryState>
    </>
  );
}
