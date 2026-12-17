import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BarChart3, FileBarChart, FileUp, Pencil, Plus, UserMinus, UserPlus } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CredentialsDialog, type Credential } from "@/components/CredentialsDialog";
import { ImportDialog } from "@/components/ImportDialog";
import { Badge, Button, Card, Checkbox, ConfirmDialog, EmptyState, Input, Modal, PageHeader, QueryState, Select, Table, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import type { Learner, Page, SchoolClass } from "@/lib/types";
import { LearnerFormModal } from "../learners/LearnerFormModal";
import { ClassModal } from "./ClassesPage";

interface RosterEntry { enrollment_id: number; student_id: number; lrn: string; name: string; sex: string | null; status: string; has_account: boolean; enrolled_at: string }

function EnrollModal({ classId, enrolled, onClose }: { classId: number; enrolled: Set<number>; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const learners = useQuery({ queryKey: ["learners", "enroll", q], queryFn: () => api.get<Page<Learner>>("/learners", { q: q.trim() || undefined, page_size: 100 }) });
  const qc = useQueryClient();
  const toast = useToast();
  const enroll = useMutation({
    mutationFn: () => api.post<{ enrolled: number }>(`/classes/${classId}/students`, { student_ids: [...picked] }),
    onSuccess: () => { toast.success(`${picked.size} learner(s) enrolled.`); qc.invalidateQueries({ queryKey: ["roster", classId] }); qc.invalidateQueries({ queryKey: ["classes"] }); onClose(); },
    onError: (e) => toast.error(e),
  });
  const rows = (learners.data?.items ?? []).filter((l) => !enrolled.has(l.id));
  return (
    <Modal open onClose={onClose} title="Enroll existing learners" size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={!picked.size} loading={enroll.isPending} onClick={() => enroll.mutate()}>Enroll {picked.size || ""}</Button></>}>
      <Input aria-label="Search learners" placeholder="Search by name or LRN" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="mt-3 max-h-80 space-y-1 overflow-auto">
        {rows.map((l) => (
          <Checkbox key={l.id} label={`${l.full_name} · ${l.lrn}`} hint={l.grade_level ?? undefined} checked={picked.has(l.id)}
            onChange={(v) => { const next = new Set(picked); if (v) next.add(l.id); else next.delete(l.id); setPicked(next); }} />
        ))}
        {!rows.length && <p className="py-6 text-center text-sm text-slate-500">{learners.isPending ? "Loading..." : "No unenrolled learners match."}</p>}
      </div>
    </Modal>
  );
}

export default function ClassDetailPage() {
  const { id } = useParams();
  const classId = Number(id);
  const { can } = useAuth();
  const klass = useQuery({ queryKey: ["class", classId], queryFn: () => api.get<SchoolClass>(`/classes/${classId}`) });
  const roster = useQuery({ queryKey: ["roster", classId], queryFn: () => api.get<RosterEntry[]>(`/classes/${classId}/students`) });
  const [editing, setEditing] = useState(false);
  const [enrollOpen, setEnrollOpen] = useState(false);
  const [newLearner, setNewLearner] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [creds, setCreds] = useState<Credential[]>([]);
  const [removing, setRemoving] = useState<RosterEntry | null>(null);
  const [removeStatus, setRemoveStatus] = useState("dropped");
  const qc = useQueryClient();
  const toast = useToast();
  const manage = can("classes.manage");
  const remove = useMutation({
    mutationFn: (r: RosterEntry) => api.del(`/classes/${classId}/students/${r.student_id}`, { status_value: removeStatus }),
    onSuccess: () => { toast.success("Enrollment updated."); qc.invalidateQueries({ queryKey: ["roster", classId] }); setRemoving(null); },
    onError: (e) => toast.error(e),
  });

  return (
    <QueryState query={klass}>
      {(c) => {
        const active = (roster.data ?? []).filter((r) => r.status === "active");
        const inactive = (roster.data ?? []).filter((r) => r.status !== "active");
        return (
          <>
            <PageHeader
              back={<Link to="/classes" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Classes</Link>}
              title={c.name}
              description={`${c.subject} · ${c.grade_level} – ${c.section} · S.Y. ${c.school_year} · Teacher: ${c.teacher_name}`}
              actions={<>
                <Link to={`/analytics?class=${c.id}`}><Button variant="outline" icon={BarChart3}>Analytics</Button></Link>
                <Link to={`/reports?report=class_performance&target=${c.id}`}><Button variant="outline" icon={FileBarChart}>Report</Button></Link>
                {manage && <Button variant="outline" icon={Pencil} onClick={() => setEditing(true)}>Edit</Button>}
              </>} />
            {c.is_archived && <Badge tone="orange" className="mb-3">Archived class</Badge>}
            {c.description && <p className="mb-4 text-sm text-slate-600">{c.description}</p>}
            <Card title={`Class roster (${active.length} active)`}
              actions={manage && <>
                <Button size="sm" variant="outline" icon={FileUp} onClick={() => setImportOpen(true)}>Import list</Button>
                <Button size="sm" variant="secondary" icon={UserPlus} onClick={() => setEnrollOpen(true)}>Enroll existing</Button>
                <Button size="sm" icon={Plus} onClick={() => setNewLearner(true)}>New learner</Button>
              </>}>
              <QueryState query={roster}>
                {() => active.length ? (
                  <Table className="border-0">
                    <thead><tr><th>#</th><th>Learner</th><th>LRN</th><th>Sex</th><th>Portal</th><th>Enrolled</th><th /></tr></thead>
                    <tbody>
                      {active.map((r, i) => (
                        <tr key={r.enrollment_id}>
                          <td className="text-slate-500">{i + 1}</td>
                          <td><Link className="font-medium text-brand-900 hover:underline" to={`/learners/${r.student_id}`}>{r.name}</Link></td>
                          <td className="font-mono text-xs">{r.lrn}</td>
                          <td>{r.sex ?? "-"}</td>
                          <td>{r.has_account ? <Badge tone="green">Yes</Badge> : <Badge>No</Badge>}</td>
                          <td className="text-xs text-slate-500">{fmtDate(r.enrolled_at)}</td>
                          <td className="text-right">{manage && <Button size="sm" variant="ghost" icon={UserMinus} onClick={() => setRemoving(r)}>Remove</Button>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                ) : <EmptyState title="No learners enrolled" action={manage && <Button icon={UserPlus} onClick={() => setEnrollOpen(true)}>Enroll learners</Button>} />}
              </QueryState>
              {inactive.length > 0 && (
                <p className="mt-3 text-xs text-slate-500">Former enrollments: {inactive.map((r) => `${r.name} (${r.status})`).join(", ")}</p>
              )}
            </Card>
            {editing && <ClassModal open klass={c} onClose={() => setEditing(false)} />}
            {enrollOpen && <EnrollModal classId={classId} enrolled={new Set(active.map((r) => r.student_id))} onClose={() => setEnrollOpen(false)} />}
            {newLearner && <LearnerFormModal open classId={classId} onClose={() => setNewLearner(false)} onCredentials={setCreds} />}
            <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} title={`Import learners into ${c.name}`} endpoint="/learners/import" accept=".csv,.xlsx"
              fields={{ class_id: classId }}
              extraOptions={[{ name: "create_accounts", label: "Create student portal accounts", hint: "Temporary passwords are shown once after import." }]}
              help={<>Columns: <code>lrn, last_name, first_name, middle_name, sex, grade_code</code>. Learners are created or updated, then enrolled in this class.</>}
              onDone={(res) => {
                toast.success(res.message ?? "Import complete.");
                qc.invalidateQueries({ queryKey: ["roster", classId] });
                qc.invalidateQueries({ queryKey: ["learners"] });
                if (res.accounts?.length) setCreds(res.accounts);
                setImportOpen(false);
              }} />
            <CredentialsDialog rows={creds} onClose={() => setCreds([])} />
            <ConfirmDialog open={!!removing} onClose={() => setRemoving(null)} title="Remove from class?" confirmLabel="Remove" danger loading={remove.isPending}
              onConfirm={() => removing && remove.mutate(removing)}
              message={<div className="space-y-3"><p>{removing?.name} will no longer receive new examinations for this class. Past results are kept.</p>
                <Select label="Reason" options={[{ value: "dropped", label: "Dropped" }, { value: "transferred", label: "Transferred" }]} value={removeStatus} onChange={(e) => setRemoveStatus(e.target.value)} /></div>} />
          </>
        );
      }}
    </QueryState>
  );
}
