import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Pencil, Plus, UsersRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Checkbox, EmptyState, Input, Modal, PageHeader, QueryState, Select, Table, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { opts, useGradeLevels, useSubjects, useTeachers } from "@/lib/hooks";
import type { SchoolClass, Section } from "@/lib/types";

function useSchoolYear() {
  const q = useQuery({ queryKey: ["settings-public"], queryFn: () => api.get<{ general: { current_school_year: string } }>("/settings/public"), staleTime: 600000 });
  return q.data?.general.current_school_year ?? "";
}

function useSchools(enabled: boolean) {
  return useQuery({ queryKey: ["schools"], queryFn: () => api.get<{ id: number; name: string }[]>("/schools"), enabled });
}

// ---------------------------------------------------------------- section form
function SectionModal({ open, onClose, section }: { open: boolean; onClose: () => void; section?: Section | null }) {
  const { user } = useAuth();
  const isSys = user?.role === "system_admin";
  const sy = useSchoolYear();
  const grades = useGradeLevels();
  const teachers = useTeachers();
  const schools = useSchools(isSys);
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState(() => ({
    grade_level_id: section?.grade_level_id ? String(section.grade_level_id) : "",
    name: section?.name ?? "",
    school_year: section?.school_year ?? "",
    adviser_id: section?.adviser_id ? String(section.adviser_id) : "",
    school_id: section?.school_id ? String(section.school_id) : "",
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => section ? api.put(`/sections/${section.id}`, body) : api.post("/sections", body),
    onSuccess: () => {
      toast.success(section ? "Section updated." : "Section created.");
      qc.invalidateQueries({ queryKey: ["sections"] });
      qc.invalidateQueries({ queryKey: ["classes"] });
      onClose();
    },
    onError: (e) => toast.error(e),
  });
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const year = form.school_year || sy;
    const err: Record<string, string> = {};
    if (!form.grade_level_id) err.grade_level_id = "Select a grade level.";
    if (!form.name.trim()) err.name = "Enter the section name.";
    if (!/^\d{4}-\d{4}$/.test(year)) err.school_year = "Use the format 2026-2027.";
    if (isSys && !section && !form.school_id) err.school_id = "Select a school.";
    setErrors(err);
    if (Object.keys(err).length) return;
    save.mutate({
      grade_level_id: Number(form.grade_level_id), name: form.name.trim(), school_year: year,
      adviser_id: form.adviser_id ? Number(form.adviser_id) : null, school_id: form.school_id ? Number(form.school_id) : undefined,
    });
  }
  return (
    <Modal open={open} onClose={onClose} title={section ? "Edit section" : "New section"} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="section-form" loading={save.isPending}>Save</Button></>}>
      <form id="section-form" className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit} noValidate>
        {isSys && !section && <Select wrapperClassName="sm:col-span-2" label="School" required placeholder="Select school" options={opts(schools.data, (s) => s.name)} value={form.school_id} onChange={(e) => setForm({ ...form, school_id: e.target.value })} error={errors.school_id} />}
        <Select label="Grade level" required placeholder="Select grade" options={opts(grades.data, (g) => g.name)} value={form.grade_level_id} onChange={(e) => setForm({ ...form, grade_level_id: e.target.value })} error={errors.grade_level_id} />
        <Input label="Section name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} error={errors.name} placeholder="e.g. Sampaguita" />
        <Input label="School year" value={form.school_year} placeholder={sy || "2026-2027"} onChange={(e) => setForm({ ...form, school_year: e.target.value })} error={errors.school_year} hint="Leave blank for the current school year." />
        <Select label="Adviser (optional)" placeholder="None" options={opts(teachers.data, (t) => t.full_name)} value={form.adviser_id} onChange={(e) => setForm({ ...form, adviser_id: e.target.value })} />
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- class form
export function ClassModal({ open, onClose, klass }: { open: boolean; onClose: () => void; klass?: SchoolClass | null }) {
  const { user } = useAuth();
  const isTeacher = user?.role === "teacher";
  const sections = useQuery({ queryKey: ["sections"], queryFn: () => api.get<Section[]>("/sections") });
  const subjects = useSubjects();
  const teachers = useTeachers();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState(() => ({
    section_id: klass ? String(klass.section_id) : "",
    subject_id: klass ? String(klass.subject_id) : "",
    teacher_id: klass ? String(klass.teacher_id) : "",
    name: klass?.name ?? "",
    description: klass?.description ?? "",
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => klass ? api.put(`/classes/${klass.id}`, body) : api.post<SchoolClass>("/classes", body),
    onSuccess: () => {
      toast.success(klass ? "Class updated." : "Class created.");
      qc.invalidateQueries({ queryKey: ["classes"] });
      qc.invalidateQueries({ queryKey: ["class"] });
      qc.invalidateQueries({ queryKey: ["dashboard"] });
      onClose();
    },
    onError: (e) => toast.error(e),
  });
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const err: Record<string, string> = {};
    if (!form.section_id) err.section_id = "Select a section.";
    if (!form.subject_id) err.subject_id = "Select a subject.";
    if (!isTeacher && !form.teacher_id) err.teacher_id = "Assign a teacher.";
    setErrors(err);
    if (Object.keys(err).length) return;
    const section = sections.data?.find((s) => s.id === Number(form.section_id));
    save.mutate({
      section_id: Number(form.section_id), subject_id: Number(form.subject_id),
      teacher_id: form.teacher_id ? Number(form.teacher_id) : null, school_year: section?.school_year,
      name: form.name.trim() || null, description: form.description,
    });
  }
  const sectionOptions = (sections.data ?? []).filter((s) => !s.is_archived).map((s) => ({ value: s.id, label: `${s.grade_level} – ${s.name} (${s.school_year})` }));
  return (
    <Modal open={open} onClose={onClose} title={klass ? "Edit class" : "New class"} footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="class-form" loading={save.isPending}>Save</Button></>}>
      <form id="class-form" className="grid gap-4 sm:grid-cols-2" onSubmit={onSubmit} noValidate>
        <Select label="Section" required placeholder="Select section" options={sectionOptions} value={form.section_id} onChange={(e) => setForm({ ...form, section_id: e.target.value })} error={errors.section_id} disabled={!!klass}
          hint={!sectionOptions.length ? "Create a section first (Sections tab)." : undefined} />
        <Select label="Subject" required placeholder="Select subject" options={opts(subjects.data?.filter((s) => s.is_active), (s) => s.name)} value={form.subject_id} onChange={(e) => setForm({ ...form, subject_id: e.target.value })} error={errors.subject_id} disabled={!!klass} />
        {!isTeacher && <Select label="Teacher" required placeholder="Select teacher" options={opts(teachers.data, (t) => t.full_name)} value={form.teacher_id} onChange={(e) => setForm({ ...form, teacher_id: e.target.value })} error={errors.teacher_id} />}
        <Input label="Class name (optional)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} hint="Defaults to “Subject – Section”." />
        <Textarea wrapperClassName="sm:col-span-2" label="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
      </form>
    </Modal>
  );
}

// ---------------------------------------------------------------- page
export default function ClassesPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState<"classes" | "sections">("classes");
  const [archived, setArchived] = useState(false);
  const classes = useQuery({ queryKey: ["classes", archived], queryFn: () => api.get<SchoolClass[]>("/classes", { include_archived: archived }) });
  const sections = useQuery({ queryKey: ["sections", archived], queryFn: () => api.get<Section[]>("/sections", { include_archived: archived }) });
  const [classModal, setClassModal] = useState<{ open: boolean; klass?: SchoolClass | null }>({ open: false });
  const [sectionModal, setSectionModal] = useState<{ open: boolean; section?: Section | null }>({ open: false });
  const qc = useQueryClient();
  const toast = useToast();
  const archive = useMutation({
    mutationFn: ({ kind, id, value }: { kind: "classes" | "sections"; id: number; value: boolean }) => api.post(`/${kind}/${id}/archive`, undefined, { archived: value }),
    onSuccess: (_d, v) => {
      toast.success(v.value ? "Archived." : "Restored.");
      qc.invalidateQueries({ queryKey: ["classes"] });
      qc.invalidateQueries({ queryKey: ["sections"] });
    },
    onError: (e) => toast.error(e),
  });
  const canManage = can("classes.manage") || can("sections.manage");

  return (
    <>
      <PageHeader title="Classes and sections" description="Organize learners by section and subject class. Archived records are kept for reports."
        actions={canManage && (tab === "classes"
          ? <Button icon={Plus} onClick={() => setClassModal({ open: true, klass: null })}>New class</Button>
          : <Button icon={Plus} onClick={() => setSectionModal({ open: true, section: null })}>New section</Button>)} />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={tab} onChange={setTab} tabs={[{ value: "classes", label: "Classes", count: classes.data?.length }, { value: "sections", label: "Sections", count: sections.data?.length }]} />
        <Checkbox label="Show archived" checked={archived} onChange={setArchived} />
      </div>
      {tab === "classes" ? (
        <QueryState query={classes}>
          {(rows) => rows.length ? (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {rows.map((c) => (
                <Card key={c.id} className={c.is_archived ? "opacity-70" : undefined}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <Link to={`/classes/${c.id}`} className="font-semibold text-slate-900 hover:text-brand-800">{c.name}</Link>
                      <p className="text-xs text-slate-500">{c.grade_level} · {c.section} · S.Y. {c.school_year}</p>
                    </div>
                    {c.is_archived ? <Badge tone="orange">Archived</Badge> : <Badge tone="blue">{c.subject}</Badge>}
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
                    <div><dt className="text-slate-500">Learners</dt><dd className="text-sm font-semibold">{c.learner_count ?? 0}</dd></div>
                    <div><dt className="text-slate-500">Teacher</dt><dd className="truncate text-sm">{c.teacher_name}</dd></div>
                  </dl>
                  <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                    <Link to={`/classes/${c.id}`}><Button size="sm" variant="secondary" icon={UsersRound}>Open</Button></Link>
                    {canManage && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setClassModal({ open: true, klass: c })}>Edit</Button>}
                    {canManage && <Button size="sm" variant="ghost" icon={c.is_archived ? ArchiveRestore : Archive} onClick={() => archive.mutate({ kind: "classes", id: c.id, value: !c.is_archived })}>{c.is_archived ? "Restore" : "Archive"}</Button>}
                  </div>
                </Card>
              ))}
            </div>
          ) : <EmptyState icon={UsersRound} title="No classes yet" action={canManage && <Button icon={Plus} onClick={() => setClassModal({ open: true, klass: null })}>Create a class</Button>}>A class links a section to a subject and its teacher.</EmptyState>}
        </QueryState>
      ) : (
        <QueryState query={sections}>
          {(rows) => rows.length ? (
            <Table>
              <thead><tr><th>Section</th><th>Grade level</th><th>School year</th><th>Adviser</th><th>Classes</th><th /></tr></thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id}>
                    <td className="font-medium">{s.name} {s.is_archived && <Badge tone="orange">Archived</Badge>}</td>
                    <td>{s.grade_level}</td><td>{s.school_year}</td><td>{s.adviser_name ?? "-"}</td><td>{s.class_count ?? 0}</td>
                    <td className="text-right whitespace-nowrap">
                      {canManage && <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setSectionModal({ open: true, section: s })}>Edit</Button>}
                      {canManage && <Button size="sm" variant="ghost" icon={s.is_archived ? ArchiveRestore : Archive} onClick={() => archive.mutate({ kind: "sections", id: s.id, value: !s.is_archived })}>{s.is_archived ? "Restore" : "Archive"}</Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : <EmptyState title="No sections yet" action={canManage && <Button icon={Plus} onClick={() => setSectionModal({ open: true, section: null })}>Create a section</Button>} />}
        </QueryState>
      )}
      {classModal.open && <ClassModal open onClose={() => setClassModal({ open: false })} klass={classModal.klass} />}
      {sectionModal.open && <SectionModal open onClose={() => setSectionModal({ open: false })} section={sectionModal.section} />}
    </>
  );
}
