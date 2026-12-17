import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, BadgeCheck, FileUp, Pencil, Plus, Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ImportDialog } from "@/components/ImportDialog";
import { Alert, Badge, Button, Checkbox, ConfirmDialog, EmptyState, Input, Modal, PageHeader, QueryState, Select, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { opts, useCompetencies, useCurriculumVersions, useGradeLevels, useSubjects } from "@/lib/hooks";
import type { Competency, CurriculumVersion, GradeLevel, Subject } from "@/lib/types";

type Tab = "competencies" | "subjects" | "grades" | "versions";

// ---------------------------------------------------------------- generic simple editor
function SimpleEditor<T extends { id: number }>({ title, endpoint, queryKey, item, fields, onClose }: {
  title: string; endpoint: string; queryKey: string; item: T | null; onClose: () => void;
  fields: { name: string; label: string; type?: "text" | "number" | "checkbox" | "textarea"; required?: boolean; hint?: string }[];
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState<Record<string, any>>(() => Object.fromEntries(fields.map((f) => [f.name, (item as any)?.[f.name] ?? (f.type === "checkbox" ? true : f.type === "number" ? 0 : "")])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => item ? api.put(`${endpoint}/${item.id}`, body) : api.post(endpoint, body),
    onSuccess: () => { toast.success("Saved."); qc.invalidateQueries({ queryKey: [queryKey] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    fields.forEach((f) => { if (f.required && !String(form[f.name] ?? "").trim()) err[f.name] = `${f.label} is required.`; });
    setErrors(err);
    if (Object.keys(err).length) return;
    save.mutate(Object.fromEntries(fields.map((f) => [f.name, f.type === "number" ? Number(form[f.name]) : typeof form[f.name] === "string" ? form[f.name].trim() || (f.required ? "" : null) : form[f.name]])));
  }
  return (
    <Modal open onClose={onClose} title={`${item ? "Edit" : "New"} ${title}`} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="simple-editor" loading={save.isPending}>Save</Button></>}>
      <form id="simple-editor" className="space-y-4" onSubmit={submit} noValidate>
        {fields.map((f) => f.type === "checkbox"
          ? <Checkbox key={f.name} label={f.label} hint={f.hint} checked={!!form[f.name]} onChange={(v) => setForm({ ...form, [f.name]: v })} />
          : f.type === "textarea"
            ? <Textarea key={f.name} label={f.label} hint={f.hint} value={form[f.name] ?? ""} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} error={errors[f.name]} />
            : <Input key={f.name} label={f.label} required={f.required} hint={f.hint} type={f.type ?? "text"} value={form[f.name] ?? ""} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} error={errors[f.name]} />)}
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- competency editor
function CompetencyModal({ item, onClose }: { item: Competency | null; onClose: () => void }) {
  const { user } = useAuth();
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const versions = useCurriculumVersions();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState(() => ({
    curriculum_version_id: item ? String(item.curriculum_version_id) : "",
    subject_id: item ? String(item.subject_id) : "", grade_level_id: item ? String(item.grade_level_id) : "",
    quarter: item ? String(item.quarter) : "1", code: item?.code ?? "", description: item?.description ?? "",
    source_reference: item?.source_reference ?? "", is_illustrative: item?.is_illustrative ?? false, school_wide: !item && user?.role !== "teacher",
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => item ? api.put(`/competencies/${item.id}`, body) : api.post("/competencies", body),
    onSuccess: () => { toast.success("Competency saved."); qc.invalidateQueries({ queryKey: ["competencies"] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (!form.curriculum_version_id) err.curriculum_version_id = "Select a curriculum version.";
    if (!form.subject_id) err.subject_id = "Select a subject.";
    if (!form.grade_level_id) err.grade_level_id = "Select a grade level.";
    if (form.description.trim().length < 5) err.description = "Enter the competency statement.";
    setErrors(err);
    if (Object.keys(err).length) return;
    save.mutate({
      curriculum_version_id: Number(form.curriculum_version_id), subject_id: Number(form.subject_id), grade_level_id: Number(form.grade_level_id),
      quarter: Number(form.quarter), code: form.code.trim() || null, description: form.description.trim(),
      source_reference: form.source_reference.trim() || null, is_illustrative: form.is_illustrative, school_wide: form.school_wide,
    });
  }
  return (
    <Modal open onClose={onClose} title={item ? "Edit learning competency" : "Add learning competency"} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="comp-form" loading={save.isPending}>Save</Button></>}>
      <form id="comp-form" className="grid gap-4 sm:grid-cols-2" onSubmit={submit} noValidate>
        <Alert tone="info" className="sm:col-span-2">Enter competencies exactly as written in your official curriculum guide and cite the source document. ASSESSIFY does not supply official DepEd competencies.</Alert>
        <Select label="Curriculum version" required placeholder="Select version" options={opts(versions.data, (v) => v.name)} value={form.curriculum_version_id} onChange={(e) => setForm({ ...form, curriculum_version_id: e.target.value })} error={errors.curriculum_version_id} />
        <Select label="Subject" required placeholder="Select subject" options={opts(subjects.data, (s) => s.name)} value={form.subject_id} onChange={(e) => setForm({ ...form, subject_id: e.target.value })} error={errors.subject_id} />
        <Select label="Grade level" required placeholder="Select grade" options={opts(grades.data, (g) => g.name)} value={form.grade_level_id} onChange={(e) => setForm({ ...form, grade_level_id: e.target.value })} error={errors.grade_level_id} />
        <Select label="Quarter" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Quarter ${q}` }))} value={form.quarter} onChange={(e) => setForm({ ...form, quarter: e.target.value })} />
        <Input label="Code (optional)" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} hint="Use the code from your curriculum guide, if any." />
        <Input label="Source reference" value={form.source_reference} onChange={(e) => setForm({ ...form, source_reference: e.target.value })} hint="e.g. document title, page" />
        <Textarea wrapperClassName="sm:col-span-2" label="Competency statement" required rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} error={errors.description} />
        <Checkbox label="Illustrative example (not an official competency)" checked={form.is_illustrative} onChange={(v) => setForm({ ...form, is_illustrative: v })} />
        {!item && user?.role !== "teacher" && <Checkbox label="Share with all teachers in my school" checked={form.school_wide} onChange={(v) => setForm({ ...form, school_wide: v })} />}
      </form>
    </Modal>
  );
}

function VerifyModal({ item, onClose }: { item: Competency; onClose: () => void }) {
  const [ref, setRef] = useState(item.source_reference ?? "");
  const [err, setErr] = useState<string>();
  const qc = useQueryClient();
  const toast = useToast();
  const verify = useMutation({
    mutationFn: () => api.post(`/competencies/${item.id}/verify`, { source_reference: ref.trim() }),
    onSuccess: () => { toast.success("Competency marked as verified."); qc.invalidateQueries({ queryKey: ["competencies"] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  return (
    <Modal open onClose={onClose} title="Verify competency against the official reference"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button icon={BadgeCheck} loading={verify.isPending} onClick={() => (ref.trim().length < 3 ? setErr("Cite the official document you checked.") : verify.mutate())}>Mark as verified</Button></>}>
      <p className="text-sm text-slate-700">“{item.description}”</p>
      <Input className="mt-3" label="Official source reference" required value={ref} onChange={(e) => setRef(e.target.value)} error={err}
        hint="Name the curriculum guide or memorandum (and page) you compared this statement against. Your name and the date are recorded." />
    </Modal>
  );
}

function CompetenciesTab() {
  const { can } = useAuth();
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const versions = useCurriculumVersions();
  const [f, setF] = useState({ subject_id: "", grade_level_id: "", quarter: "", q: "" });
  const comps = useCompetencies(f);
  const [editing, setEditing] = useState<Competency | null | undefined>(undefined);
  const [verifying, setVerifying] = useState<Competency | null>(null);
  const [archiving, setArchiving] = useState<Competency | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importVersion, setImportVersion] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  const archive = useMutation({
    mutationFn: (c: Competency) => api.post(`/competencies/${c.id}/archive`),
    onSuccess: () => { toast.success("Competency archived."); qc.invalidateQueries({ queryKey: ["competencies"] }); setArchiving(null); },
    onError: (e) => toast.error(e),
  });
  const manage = can("competencies.manage");
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-slate-400" />
          <Input aria-label="Search competencies" className="pl-9" placeholder="Search competency or code" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        </div>
        <Select aria-label="Subject" placeholder="All subjects" options={opts(subjects.data, (s) => s.name)} value={f.subject_id} onChange={(e) => setF({ ...f, subject_id: e.target.value })} />
        <Select aria-label="Grade" placeholder="All grades" options={opts(grades.data, (g) => g.name)} value={f.grade_level_id} onChange={(e) => setF({ ...f, grade_level_id: e.target.value })} />
        <Select aria-label="Quarter" placeholder="All quarters" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Q${q}` }))} value={f.quarter} onChange={(e) => setF({ ...f, quarter: e.target.value })} />
        {manage && <><Button variant="outline" icon={FileUp} onClick={() => setImportOpen(true)}>Import CSV</Button><Button icon={Plus} onClick={() => setEditing(null)}>Add competency</Button></>}
      </div>
      <QueryState query={comps}>
        {(rows) => rows.length ? (
          <Table>
            <thead><tr><th>Code</th><th>Learning competency</th><th>Subject / Grade</th><th>Q</th><th>Status</th><th>Items</th><th /></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  <td className="font-mono text-xs whitespace-nowrap">{c.code ?? "-"}</td>
                  <td className="max-w-md">
                    <p>{c.description}</p>
                    {c.source_reference && <p className="text-xs text-slate-500">Source: {c.source_reference}</p>}
                  </td>
                  <td className="text-xs whitespace-nowrap">{c.subject}<br />{c.grade_level}</td>
                  <td>{c.quarter}</td>
                  <td className="space-y-1">
                    {c.is_illustrative && <Badge tone="amber">Illustrative</Badge>}
                    {c.is_verified ? <Badge tone="green"><BadgeCheck className="size-3" /> Verified</Badge> : <Badge>Unverified</Badge>}
                  </td>
                  <td>{c.question_count ?? 0}</td>
                  <td className="text-right whitespace-nowrap">
                    {manage && !c.is_verified && !c.is_illustrative && <Button size="sm" variant="ghost" icon={BadgeCheck} onClick={() => setVerifying(c)}>Verify</Button>}
                    {manage && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEditing(c)} aria-label="Edit" />}
                    {manage && <Button size="sm" variant="ghost" icon={Archive} onClick={() => setArchiving(c)} aria-label="Archive" />}
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState title="No learning competencies found" action={manage && <Button icon={Plus} onClick={() => setEditing(null)}>Add competency</Button>}>
          Add the competencies you teach from your official curriculum guide, or import them from a CSV file.
        </EmptyState>}
      </QueryState>
      {editing !== undefined && <CompetencyModal item={editing} onClose={() => setEditing(undefined)} />}
      {verifying && <VerifyModal item={verifying} onClose={() => setVerifying(null)} />}
      <ConfirmDialog open={!!archiving} onClose={() => setArchiving(null)} title="Archive competency?" confirmLabel="Archive" loading={archive.isPending}
        onConfirm={() => archiving && archive.mutate(archiving)} message="Archived competencies are hidden from new questions but remain on past results." />
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} title="Import learning competencies" endpoint="/competencies/import" accept=".csv"
        fields={{ curriculum_version_id: importVersion }}
        extraOptions={[{ name: "is_illustrative", label: "Mark imported rows as illustrative examples" }]}
        help={<div className="space-y-2">
          <p>CSV columns: <code>subject_code, grade_code, quarter, code, description, source_reference</code>. Import only statements copied from official curriculum documents.</p>
          <Select label="Curriculum version" placeholder="Select version" options={opts(versions.data, (v) => v.name)} value={importVersion} onChange={(e) => setImportVersion(e.target.value)} />
        </div>}
        onDone={(r) => { toast.success(`${r.created ?? 0} competencies imported${r.errors?.length ? `, ${r.errors.length} row(s) skipped` : ""}.`); qc.invalidateQueries({ queryKey: ["competencies"] }); setImportOpen(false); }} />
    </>
  );
}

export default function CurriculumPage() {
  const { can } = useAuth();
  const admin = can("curriculum.manage");
  const [tab, setTab] = useState<Tab>("competencies");
  const subjects = useQuery({ queryKey: ["subjects", "all"], queryFn: () => api.get<Subject[]>("/subjects", { include_inactive: true }) });
  const grades = useQuery({ queryKey: ["grade-levels", "all"], queryFn: () => api.get<GradeLevel[]>("/grade-levels", { include_inactive: true }) });
  const versions = useCurriculumVersions();
  const [edit, setEdit] = useState<{ kind: Tab; item: any } | null>(null);

  return (
    <>
      <PageHeader title="Subjects and learning competencies" description="Curriculum configuration used by the question bank, TOS and analytics. Administrators manage subjects, grade levels and curriculum versions." />
      <Tabs value={tab} onChange={setTab} tabs={[
        { value: "competencies", label: "Learning competencies" },
        { value: "subjects", label: "Subjects", count: subjects.data?.length },
        { value: "grades", label: "Grade levels", count: grades.data?.length },
        { value: "versions", label: "Curriculum versions", count: versions.data?.length },
      ]} />
      {tab === "competencies" && <CompetenciesTab />}
      {tab === "subjects" && (
        <QueryState query={subjects}>
          {(rows) => (
            <>
              {admin && <div className="mb-3 flex justify-end"><Button icon={Plus} onClick={() => setEdit({ kind: "subjects", item: null })}>New subject</Button></div>}
              <Table>
                <thead><tr><th>Code</th><th>Subject</th><th>Description</th><th>Status</th><th /></tr></thead>
                <tbody>{rows.map((s) => (
                  <tr key={s.id}><td className="font-mono text-xs">{s.code}</td><td className="font-medium">{s.name}</td><td className="text-slate-600">{s.description}</td>
                    <td>{s.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                    <td className="text-right">{admin && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEdit({ kind: "subjects", item: s })}>Edit</Button>}</td></tr>
                ))}</tbody>
              </Table>
            </>
          )}
        </QueryState>
      )}
      {tab === "grades" && (
        <QueryState query={grades}>
          {(rows) => (
            <>
              {admin && <div className="mb-3 flex justify-end"><Button icon={Plus} onClick={() => setEdit({ kind: "grades", item: null })}>New grade level</Button></div>}
              <Table>
                <thead><tr><th>Order</th><th>Code</th><th>Grade level</th><th>Key stage</th><th>Status</th><th /></tr></thead>
                <tbody>{rows.map((g) => (
                  <tr key={g.id}><td>{g.sort_order}</td><td className="font-mono text-xs">{g.code}</td><td className="font-medium">{g.name}</td><td>{g.key_stage}</td>
                    <td>{g.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                    <td className="text-right">{admin && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEdit({ kind: "grades", item: g })}>Edit</Button>}</td></tr>
                ))}</tbody>
              </Table>
            </>
          )}
        </QueryState>
      )}
      {tab === "versions" && (
        <QueryState query={versions}>
          {(rows) => (
            <>
              {admin && <div className="mb-3 flex justify-end"><Button icon={Plus} onClick={() => setEdit({ kind: "versions", item: null })}>New curriculum version</Button></div>}
              <Table>
                <thead><tr><th>Name</th><th>Effective S.Y.</th><th>Description</th><th>Status</th><th /></tr></thead>
                <tbody>{rows.map((v: CurriculumVersion) => (
                  <tr key={v.id}><td className="font-medium">{v.name}</td><td>{v.effective_school_year ?? "-"}</td><td className="text-slate-600">{v.description}</td>
                    <td>{v.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                    <td className="text-right">{admin && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEdit({ kind: "versions", item: v })}>Edit</Button>}</td></tr>
                ))}</tbody>
              </Table>
            </>
          )}
        </QueryState>
      )}
      {edit?.kind === "subjects" && <SimpleEditor title="subject" endpoint="/subjects" queryKey="subjects" item={edit.item} onClose={() => setEdit(null)}
        fields={[{ name: "code", label: "Code", required: true, hint: "Short code used in imports, e.g. MATH" }, { name: "name", label: "Name", required: true }, { name: "description", label: "Description", type: "textarea" }, { name: "is_active", label: "Active", type: "checkbox" }]} />}
      {edit?.kind === "grades" && <SimpleEditor title="grade level" endpoint="/grade-levels" queryKey="grade-levels" item={edit.item} onClose={() => setEdit(null)}
        fields={[{ name: "code", label: "Code", required: true, hint: "e.g. G7 or K" }, { name: "name", label: "Name", required: true }, { name: "key_stage", label: "Key stage" }, { name: "sort_order", label: "Sort order", type: "number" }, { name: "is_active", label: "Active", type: "checkbox" }]} />}
      {edit?.kind === "versions" && <SimpleEditor title="curriculum version" endpoint="/curriculum-versions" queryKey="curriculum-versions" item={edit.item} onClose={() => setEdit(null)}
        fields={[{ name: "name", label: "Name", required: true, hint: "e.g. the curriculum your school currently implements" }, { name: "effective_school_year", label: "Effective school year" }, { name: "description", label: "Description", type: "textarea" }, { name: "is_active", label: "Active", type: "checkbox" }]} />}
    </>
  );
}
