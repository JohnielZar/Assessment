import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileUp, GraduationCap, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CredentialsDialog, type Credential } from "@/components/CredentialsDialog";
import { ImportDialog } from "@/components/ImportDialog";
import { Badge, Button, Checkbox, EmptyState, Input, PageHeader, Pagination, QueryState, Select, Table, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { opts, useClasses, useGradeLevels } from "@/lib/hooks";
import type { Learner, Page } from "@/lib/types";
import { LearnerFormModal } from "./LearnerFormModal";

export default function LearnersPage() {
  const [filters, setFilters] = useState({ q: "", grade_level_id: "", class_id: "", sex: "", include_archived: false });
  const [page, setPage] = useState(1);
  const grades = useGradeLevels();
  const classes = useClasses();
  const q = useQuery({
    queryKey: ["learners", filters, page],
    queryFn: () => api.get<Page<Learner>>("/learners", { ...filters, q: filters.q.trim() || undefined, page, page_size: 25 }),
    placeholderData: (prev) => prev,
  });
  const [formOpen, setFormOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [creds, setCreds] = useState<Credential[]>([]);
  const qc = useQueryClient();
  const toast = useToast();
  const set = (k: keyof typeof filters, v: string | boolean) => { setFilters({ ...filters, [k]: v }); setPage(1); };

  return (
    <>
      <PageHeader title="Learners" description="Register learners, import class lists and open individual learner profiles."
        actions={<>
          <Button variant="outline" icon={Download} onClick={() => download("/learners/import/template", undefined, "learner-import-template.csv").catch(toast.error)}>CSV template</Button>
          <Button variant="secondary" icon={FileUp} onClick={() => setImportOpen(true)}>Import</Button>
          <Button icon={Plus} onClick={() => setFormOpen(true)}>Register learner</Button>
        </>} />
      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative lg:col-span-2">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" />
          <Input aria-label="Search learners" className="pl-9" placeholder="Search by name or LRN" value={filters.q} onChange={(e) => set("q", e.target.value)} />
        </div>
        <Select aria-label="Grade level" placeholder="All grade levels" options={opts(grades.data, (g) => g.name)} value={filters.grade_level_id} onChange={(e) => set("grade_level_id", e.target.value)} />
        <Select aria-label="Class" placeholder="All classes" options={opts(classes.data, (c) => c.name)} value={filters.class_id} onChange={(e) => set("class_id", e.target.value)} />
        <div className="flex items-center gap-3">
          <Select aria-label="Sex" placeholder="Any sex" options={[{ value: "M", label: "Male" }, { value: "F", label: "Female" }]} value={filters.sex} onChange={(e) => set("sex", e.target.value)} />
          <Checkbox label="Archived" checked={filters.include_archived} onChange={(v) => set("include_archived", v)} />
        </div>
      </div>
      <QueryState query={q}>
        {(d) => d.items.length ? (
          <>
            <Table>
              <thead><tr><th>Name</th><th>LRN</th><th>Sex</th><th>Grade level</th><th>Portal account</th><th>Status</th></tr></thead>
              <tbody>
                {d.items.map((l) => (
                  <tr key={l.id}>
                    <td><Link to={`/learners/${l.id}`} className="font-medium text-brand-900 hover:underline">{l.full_name}</Link></td>
                    <td className="font-mono text-xs">{l.lrn}</td>
                    <td>{l.sex ?? "-"}</td>
                    <td>{l.grade_level ?? "-"}</td>
                    <td>{l.has_account ? (l.account_active ? <Badge tone="green">Active</Badge> : <Badge tone="red">Deactivated</Badge>) : <Badge>None</Badge>}</td>
                    <td>{l.is_archived ? <Badge tone="orange">Archived</Badge> : <Badge tone="blue">Current</Badge>}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={GraduationCap} title={filters.q ? "No learner matches your search" : "No learners yet"} action={<Button icon={Plus} onClick={() => setFormOpen(true)}>Register learner</Button>} />}
      </QueryState>
      {formOpen && <LearnerFormModal open onClose={() => setFormOpen(false)} onCredentials={setCreds} />}
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} title="Import learners" endpoint="/learners/import" accept=".csv,.xlsx"
        fields={{ class_id: filters.class_id || undefined }}
        extraOptions={[{ name: "create_accounts", label: "Create student portal accounts", hint: "Temporary passwords are shown once after import." }]}
        help={<>Upload a CSV or Excel (.xlsx) file with the columns <code>lrn, last_name, first_name, middle_name, sex, grade_code</code>. Existing LRNs are updated, not duplicated.{filters.class_id && " Imported learners will also be enrolled in the selected class."}</>}
        onDone={(res) => {
          toast.success(res.message ?? "Import complete.");
          qc.invalidateQueries({ queryKey: ["learners"] });
          if (res.accounts?.length) setCreds(res.accounts);
          setImportOpen(false);
        }} />
      <CredentialsDialog rows={creds} onClose={() => setCreds([])} />
    </>
  );
}
