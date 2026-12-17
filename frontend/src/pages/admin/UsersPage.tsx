import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Pencil, Plus, Power, Search, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { CredentialsDialog, type Credential } from "@/components/CredentialsDialog";
import { Badge, Button, ConfirmDialog, EmptyState, Input, Modal, PageHeader, Pagination, QueryState, Select, Table, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { opts } from "@/lib/hooks";
import type { Page, Role, SchoolBrief, User } from "@/lib/types";
import { passwordProblems } from "@/pages/auth/password";

interface UserDetail extends User { teacher_profile: { employee_number: string | null; position: string | null; department: string | null } | null }

const ROLE_LABEL: Record<Role, string> = { system_admin: "System administrator", school_admin: "School administrator", teacher: "Teacher", student: "Student" };
const ROLE_TONE = { system_admin: "violet", school_admin: "blue", teacher: "green", student: "slate" } as const;

export function validateUser(f: { username: string; full_name: string; email: string; role: string; school_id: string; password: string }, creating: boolean, needsSchool: boolean) {
  const e: Record<string, string> = {};
  if (creating && !/^[A-Za-z0-9._@-]{3,80}$/.test(f.username.trim())) e.username = "3–80 characters: letters, numbers, dot, underscore, @ or hyphen.";
  if (f.full_name.trim().length < 2) e.full_name = "Enter the full name.";
  if (f.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) e.email = "Enter a valid e-mail address.";
  if (!f.role) e.role = "Select a role.";
  if (needsSchool && f.role !== "system_admin" && !f.school_id) e.school_id = "Select the school.";
  if (creating && f.password) {
    const p = passwordProblems(f.password);
    if (p.length) e.password = `Password needs ${p.join(", ")}.`;
  }
  return e;
}

function UserModal({ user, onClose, onCreated }: { user: UserDetail | null; onClose: () => void; onCreated: (c: Credential) => void }) {
  const { user: me, is } = useAuth();
  const sys = is("system_admin");
  const schools = useQuery({ queryKey: ["schools"], queryFn: () => api.get<SchoolBrief[]>("/schools"), enabled: sys });
  const creating = !user;
  const [f, setF] = useState({
    username: user?.username ?? "", full_name: user?.full_name ?? "", email: user?.email ?? "", role: (user?.role ?? "teacher") as string,
    school_id: user?.school?.id ? String(user.school.id) : sys ? "" : String(me?.school?.id ?? ""), password: "",
    employee_number: user?.teacher_profile?.employee_number ?? "", position: user?.teacher_profile?.position ?? "", department: user?.teacher_profile?.department ?? "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const qc = useQueryClient();
  const toast = useToast();
  const roles: Role[] = sys ? ["teacher", "school_admin", "system_admin", "student"] : ["teacher"];
  const teacherish = f.role === "teacher" || f.role === "school_admin";
  const save = useMutation({
    mutationFn: async () => {
      const profile = teacherish ? { employee_number: f.employee_number.trim() || null, position: f.position.trim() || null, department: f.department.trim() || null } : null;
      const common = { full_name: f.full_name.trim(), email: f.email.trim() || null, school_id: f.role === "system_admin" ? null : f.school_id ? Number(f.school_id) : null, teacher_profile: profile };
      if (creating) return api.post<{ user: UserDetail; temporary_password: string | null }>("/users", { ...common, username: f.username.trim(), role: f.role, password: f.password || null });
      return api.put<UserDetail>(`/users/${user.id}`, { ...common, role: sys ? f.role : null });
    },
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["teachers"] });
      if (creating && "temporary_password" in r && r.temporary_password) onCreated({ name: r.user.full_name, username: r.user.username, temporary_password: r.temporary_password });
      else toast.success(creating ? "Account created. Share the password you set securely." : "Account updated.");
      onClose();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.fieldErrors && Object.keys(e.fieldErrors).length) setErrors(e.fieldErrors);
      toast.error(e);
    },
  });
  function submit() {
    const e = validateUser(f, creating, sys);
    setErrors(e);
    if (!Object.keys(e).length) save.mutate();
  }
  return (
    <Modal open onClose={onClose} title={creating ? "Create account" : `Edit ${user.full_name}`} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>{creating ? "Create account" : "Save changes"}</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label="Username" required disabled={!creating} value={f.username} error={errors.username} autoComplete="off" onChange={(e) => setF({ ...f, username: e.target.value })} />
        <Input label="Full name" required value={f.full_name} error={errors.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
        <Input label="E-mail" type="email" value={f.email} error={errors.email} hint="Used for password recovery." onChange={(e) => setF({ ...f, email: e.target.value })} />
        <Select label="Role" required value={f.role} error={errors.role} disabled={!sys || user?.id === me?.id} options={roles.map((r) => ({ value: r, label: ROLE_LABEL[r] }))} onChange={(e) => setF({ ...f, role: e.target.value })} />
        {sys && f.role !== "system_admin" && (
          <Select label="School" required placeholder="Select school" value={f.school_id} error={errors.school_id} options={opts(schools.data, (s) => s.name)} onChange={(e) => setF({ ...f, school_id: e.target.value })} />
        )}
        {creating && (
          <Input label="Initial password (optional)" type="password" autoComplete="new-password" value={f.password} error={errors.password}
            hint="Leave blank to generate a temporary password. The user must change it at first sign-in." onChange={(e) => setF({ ...f, password: e.target.value })} />
        )}
        {teacherish && (
          <>
            <Input label="Employee number" value={f.employee_number} onChange={(e) => setF({ ...f, employee_number: e.target.value })} />
            <Input label="Position" placeholder="e.g. Teacher III" value={f.position} onChange={(e) => setF({ ...f, position: e.target.value })} />
            <Input label="Department" value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })} />
          </>
        )}
      </div>
      {f.role === "student" && creating && <p className="mt-3 text-xs text-slate-500">Tip: learner accounts are usually created from the learner's profile so they stay linked to the learner record and LRN.</p>}
    </Modal>
  );
}

export default function UsersPage() {
  const { user: me, is } = useAuth();
  const sys = is("system_admin");
  const [filters, setFilters] = useState({ q: "", role: "", school_id: "", active: "" });
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => { const t = setTimeout(() => { setFilters((f) => ({ ...f, q })); setPage(1); }, 300); return () => clearTimeout(t); }, [q]);
  const schools = useQuery({ queryKey: ["schools"], queryFn: () => api.get<SchoolBrief[]>("/schools"), enabled: sys });
  const users = useQuery({
    queryKey: ["users", filters, page],
    queryFn: () => api.get<Page<UserDetail>>("/users", { q: filters.q || undefined, role: filters.role || undefined, school_id: filters.school_id || undefined, active: filters.active || undefined, page, page_size: 25 }),
    placeholderData: keepPreviousData,
  });
  const [editing, setEditing] = useState<UserDetail | null | undefined>(undefined);
  const [confirm, setConfirm] = useState<{ kind: "toggle" | "reset"; user: UserDetail } | null>(null);
  const [creds, setCreds] = useState<Credential[] | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const act = useMutation({
    mutationFn: async ({ kind, user }: { kind: "toggle" | "reset"; user: UserDetail }) => {
      if (kind === "reset") return api.post<{ temporary_password: string }>(`/users/${user.id}/reset-password`);
      return api.post(`/users/${user.id}/${user.is_active ? "deactivate" : "activate"}`);
    },
    onSuccess: (r, { kind, user }) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      if (kind === "reset") setCreds([{ name: user.full_name, username: user.username, temporary_password: (r as { temporary_password: string }).temporary_password }]);
      else toast.success(user.is_active ? "Account deactivated. Active sessions were signed out." : "Account reactivated.");
      setConfirm(null);
    },
    onError: (e) => toast.error(e),
  });
  const set = (k: keyof typeof filters, v: string) => { setFilters({ ...filters, [k]: v }); setPage(1); };

  return (
    <>
      <PageHeader title="User management" description={sys ? "Accounts for administrators, teachers and learners across all schools." : `Teacher and learner accounts of ${me?.school?.name ?? "your school"}.`}
        actions={<Button icon={Plus} onClick={() => setEditing(null)}>{sys ? "New account" : "New teacher"}</Button>} />
      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-slate-400" />
          <input className="input pl-9" placeholder="Search name, username or e-mail" aria-label="Search users" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <Select aria-label="Role" placeholder="All roles" value={filters.role} options={(Object.keys(ROLE_LABEL) as Role[]).filter((r) => sys || r !== "system_admin").map((r) => ({ value: r, label: ROLE_LABEL[r] }))} onChange={(e) => set("role", e.target.value)} />
        {sys && <Select aria-label="School" placeholder="All schools" value={filters.school_id} options={opts(schools.data, (s) => s.name)} onChange={(e) => set("school_id", e.target.value)} />}
        <Select aria-label="Status" placeholder="Active and inactive" value={filters.active} options={[{ value: "true", label: "Active" }, { value: "false", label: "Deactivated" }]} onChange={(e) => set("active", e.target.value)} />
      </div>
      <QueryState query={users}>
        {(d) => d.items.length ? (
          <>
            <Table>
              <thead><tr><th>Name</th><th>Role</th><th>School</th><th>Last sign-in</th><th>Status</th><th className="text-right">Actions</th></tr></thead>
              <tbody>
                {d.items.map((u) => {
                  const self = u.id === me?.id;
                  const manageable = sys || (u.role === "teacher" || u.role === "student");
                  return (
                    <tr key={u.id}>
                      <td><p className="font-medium text-slate-900">{u.full_name}{self && <span className="ml-1 text-xs text-slate-500">(you)</span>}</p><p className="text-xs text-slate-500">{u.username}{u.email ? ` · ${u.email}` : ""}</p></td>
                      <td><Badge tone={ROLE_TONE[u.role]}>{ROLE_LABEL[u.role]}</Badge></td>
                      <td className="text-sm">{u.school?.name ?? "-"}</td>
                      <td className="text-xs">{u.last_login_at ? fmtDate(u.last_login_at, true) : "Never"}</td>
                      <td>
                        {u.is_active ? <Badge tone="green">Active</Badge> : <Badge tone="slate">Deactivated</Badge>}
                        {u.must_change_password && <Badge className="ml-1" tone="amber">Must change password</Badge>}
                      </td>
                      <td>
                        {manageable && (
                          <div className="flex justify-end gap-1">
                            <Button size="sm" variant="ghost" icon={Pencil} aria-label={`Edit ${u.full_name}`} onClick={() => setEditing(u)} />
                            {!self && <Button size="sm" variant="ghost" icon={KeyRound} aria-label={`Reset password of ${u.full_name}`} onClick={() => setConfirm({ kind: "reset", user: u })} />}
                            {!self && <Button size="sm" variant="ghost" icon={Power} aria-label={`${u.is_active ? "Deactivate" : "Activate"} ${u.full_name}`} className={u.is_active ? "text-red-700" : "text-emerald-700"} onClick={() => setConfirm({ kind: "toggle", user: u })} />}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
            <Pagination page={d.page} pageSize={d.page_size} total={d.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={Users} title="No accounts match these filters" />}
      </QueryState>
      {editing !== undefined && <UserModal user={editing} onClose={() => setEditing(undefined)} onCreated={(c) => setCreds([c])} />}
      {confirm && (
        <ConfirmDialog open title={confirm.kind === "reset" ? "Reset password?" : confirm.user.is_active ? "Deactivate account?" : "Reactivate account?"}
          message={confirm.kind === "reset" ? `A new temporary password will be issued to ${confirm.user.full_name}. Their current password and sessions stop working.`
            : confirm.user.is_active ? `${confirm.user.full_name} will be signed out and cannot sign in until the account is reactivated. Their records are kept.` : `${confirm.user.full_name} will be able to sign in again.`}
          confirmLabel={confirm.kind === "reset" ? "Reset password" : confirm.user.is_active ? "Deactivate" : "Reactivate"} danger={confirm.kind === "toggle" && confirm.user.is_active}
          loading={act.isPending} onConfirm={() => act.mutate(confirm)} onClose={() => setConfirm(null)} />
      )}
      {creds && <CredentialsDialog rows={creds} onClose={() => setCreds(null)} />}
    </>
  );
}
