import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Checkbox, EmptyState, Input, Modal, PageHeader, QueryState, Table, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface School {
  id: number; name: string; school_code: string | null; region: string | null; division: string | null; district: string | null;
  address: string | null; contact_email: string | null; head_name: string | null; is_active: boolean; teacher_count: number; learner_count: number;
}

const EMPTY = { name: "", school_code: "", region: "", division: "", district: "", address: "", contact_email: "", head_name: "", is_active: true };

export function validateSchool(f: typeof EMPTY) {
  const e: Record<string, string> = {};
  if (f.name.trim().length < 3) e.name = "Enter the school name.";
  if (f.school_code && !/^[0-9A-Za-z-]{3,20}$/.test(f.school_code.trim())) e.school_code = "3–20 letters, numbers or hyphens (DepEd School ID).";
  if (f.contact_email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.contact_email.trim())) e.contact_email = "Enter a valid e-mail address.";
  return e;
}

function SchoolModal({ school, onClose }: { school: School | null; onClose: () => void }) {
  const [f, setF] = useState(() => school ? Object.fromEntries(Object.keys(EMPTY).map((k) => [k, (school as any)[k] ?? (k === "is_active" ? true : "")])) as typeof EMPTY : EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = Object.fromEntries(Object.entries(f).map(([k, v]) => [k, typeof v === "string" ? v.trim() || null : v]));
      return school ? api.put(`/schools/${school.id}`, body) : api.post("/schools", body);
    },
    onSuccess: () => { toast.success(school ? "School updated." : "School created."); qc.invalidateQueries({ queryKey: ["schools"] }); onClose(); },
    onError: (e) => { if (e instanceof ApiError) setErrors(e.fieldErrors); toast.error(e); },
  });
  const field = (k: keyof typeof EMPTY, label: string, extra: Record<string, unknown> = {}) => (
    <Input label={label} value={String(f[k] ?? "")} error={errors[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...extra} />
  );
  return (
    <Modal open onClose={onClose} title={school ? `Edit ${school.name}` : "New school"} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={() => { const e = validateSchool(f); setErrors(e); if (!Object.keys(e).length) save.mutate(); }}>Save</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {field("name", "School name", { required: true, wrapperClassName: "sm:col-span-2" })}
        {field("school_code", "School ID", { hint: "DepEd School ID, e.g. 300123" })}
        {field("head_name", "School head")}
        {field("region", "Region")}
        {field("division", "Schools division")}
        {field("district", "District")}
        {field("contact_email", "Contact e-mail", { type: "email" })}
        {field("address", "Address", { wrapperClassName: "sm:col-span-2" })}
        <div className="sm:col-span-2"><Checkbox label="Active" checked={f.is_active} onChange={(v) => setF({ ...f, is_active: v })} hint="Inactive schools are kept for records." /></div>
      </div>
    </Modal>
  );
}

export default function SchoolsPage() {
  const { can } = useAuth();
  const schools = useQuery({ queryKey: ["schools"], queryFn: () => api.get<School[]>("/schools") });
  const [editing, setEditing] = useState<School | null | undefined>(undefined);
  const manage = can("schools.manage");
  return (
    <>
      <PageHeader title="Schools" description="Schools and organizational details used on reports." actions={manage && <Button icon={Plus} onClick={() => setEditing(null)}>New school</Button>} />
      <QueryState query={schools}>
        {(rows) => rows.length ? (
          <Table>
            <thead><tr><th>School</th><th>Division / district</th><th>School head</th><th className="text-right">Teachers</th><th className="text-right">Learners</th><th>Status</th><th /></tr></thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id}>
                  <td><p className="font-medium text-slate-900">{s.name}</p><p className="text-xs text-slate-500">{s.school_code ? `School ID ${s.school_code}` : "No School ID"}{s.region ? ` · ${s.region}` : ""}</p></td>
                  <td className="text-sm">{[s.division, s.district].filter(Boolean).join(" · ") || "-"}</td>
                  <td className="text-sm">{s.head_name ?? "-"}</td>
                  <td className="text-right tabular-nums">{s.teacher_count}</td>
                  <td className="text-right tabular-nums">{s.learner_count}</td>
                  <td>{s.is_active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                  <td className="text-right">{manage && <Button size="sm" variant="ghost" icon={Pencil} aria-label={`Edit ${s.name}`} onClick={() => setEditing(s)} />}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : <EmptyState icon={Building2} title="No schools yet" action={manage && <Button icon={Plus} onClick={() => setEditing(null)}>New school</Button>} />}
      </QueryState>
      {editing !== undefined && <SchoolModal school={editing} onClose={() => setEditing(undefined)} />}
    </>
  );
}
