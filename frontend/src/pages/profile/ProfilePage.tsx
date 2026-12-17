import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, LogOut, Save } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, Input, PageHeader, QueryState, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import { validateNewPassword } from "@/pages/auth/password";

interface SessionRow { id: number; created_at: string; last_seen_at: string; expires_at: string; ip_address: string | null; user_agent: string | null; current: boolean }

function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}

export default function ProfilePage() {
  const { user, refresh } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [profile, setProfile] = useState({ full_name: user?.full_name ?? "", email: user?.email ?? "" });
  const [pErr, setPErr] = useState<Record<string, string>>({});
  const [pw, setPw] = useState({ current: "", next: "", confirm: "" });
  const [pwErr, setPwErr] = useState<Record<string, string>>({});

  const saveProfile = useMutation({
    mutationFn: () => api.put("/auth/profile", { full_name: profile.full_name.trim(), email: profile.email.trim() || null }),
    onSuccess: async () => { await refresh(); toast.success("Profile updated."); },
    onError: (e) => { if (e instanceof ApiError) setPErr(e.fieldErrors); toast.error(e); },
  });
  const changePw = useMutation({
    mutationFn: () => api.post("/auth/change-password", { current_password: pw.current, new_password: pw.next }),
    onSuccess: () => { setPw({ current: "", next: "", confirm: "" }); qc.invalidateQueries({ queryKey: ["sessions"] }); toast.success("Password changed. Your other sessions were signed out."); },
    onError: (e) => { if (e instanceof ApiError && e.status === 400) setPwErr({ current: e.message }); toast.error(e); },
  });
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<SessionRow[]>("/auth/sessions") });
  const revoke = useMutation({
    mutationFn: (id: number) => api.del(`/auth/sessions/${id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["sessions"] }); toast.success("Session signed out."); },
    onError: (e) => toast.error(e),
  });

  function submitProfile() {
    const e: Record<string, string> = {};
    if (profile.full_name.trim().length < 2) e.full_name = "Enter your full name.";
    if (profile.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(profile.email.trim())) e.email = "Enter a valid e-mail address.";
    setPErr(e);
    if (!Object.keys(e).length) saveProfile.mutate();
  }
  function submitPassword() {
    const e: Record<string, string> = {};
    if (!pw.current) e.current = "Enter your current password.";
    const problems = validateNewPassword(pw.next, pw.confirm);
    if (problems.password) e.next = problems.password;
    if (problems.confirm) e.confirm = problems.confirm;
    if (!problems.password && pw.next && pw.next === pw.current) e.next = "Choose a password different from the current one.";
    setPwErr(e);
    if (!Object.keys(e).length) changePw.mutate();
  }

  if (!user) return null;
  return (
    <>
      <PageHeader title="Profile and account" description="Your personal details, password and active sign-in sessions." />
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Profile" actions={<Button icon={Save} loading={saveProfile.isPending} onClick={submitProfile}>Save</Button>}>
          <div className="space-y-3">
            <dl className="grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3 text-sm">
              <dt className="text-slate-500">Username</dt><dd className="font-medium">{user.username}</dd>
              <dt className="text-slate-500">Role</dt><dd className="font-medium">{user.role_name}</dd>
              <dt className="text-slate-500">School</dt><dd className="font-medium">{user.school?.name ?? "-"}</dd>
              <dt className="text-slate-500">Last sign-in</dt><dd className="font-medium">{fmtDate(user.last_login_at, true)}</dd>
            </dl>
            <Input label="Full name" required value={profile.full_name} error={pErr.full_name} onChange={(e) => setProfile({ ...profile, full_name: e.target.value })} />
            <Input label="E-mail" type="email" value={profile.email} error={pErr.email} hint="Used for password recovery." onChange={(e) => setProfile({ ...profile, email: e.target.value })} />
          </div>
        </Card>
        <Card title="Change password" actions={<Button loading={changePw.isPending} onClick={submitPassword}>Change password</Button>}>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submitPassword(); }}>
            <input type="text" autoComplete="username" value={user.username} readOnly hidden />
            <Input label="Current password" type="password" autoComplete="current-password" value={pw.current} error={pwErr.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
            <Input label="New password" type="password" autoComplete="new-password" value={pw.next} error={pwErr.next} hint="8–128 characters with letters and numbers." onChange={(e) => setPw({ ...pw, next: e.target.value })} />
            <Input label="Confirm new password" type="password" autoComplete="new-password" value={pw.confirm} error={pwErr.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            <button type="submit" hidden />
          </form>
        </Card>
      </div>
      <Card className="mt-5" title="Active sessions" description="Sign out of devices you no longer use. Changing your password signs out all other sessions.">
        <QueryState query={sessions}>
          {(rows) => (
            <ul className="divide-y divide-slate-100">
              {rows.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div className="flex items-start gap-3">
                    <Laptop className="mt-0.5 size-5 text-slate-400" />
                    <div>
                      <p className="text-sm font-medium text-slate-900">{describeAgent(s.user_agent)} {s.current && <Badge tone="green">This device</Badge>}</p>
                      <p className="text-xs text-slate-500">{s.ip_address ?? "Unknown IP"} · signed in {fmtDate(s.created_at, true)} · last active {fmtDate(s.last_seen_at, true)}</p>
                    </div>
                  </div>
                  {!s.current && <Button size="sm" variant="outline" icon={LogOut} loading={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id)}>Sign out</Button>}
                </li>
              ))}
            </ul>
          )}
        </QueryState>
      </Card>
    </>
  );
}
