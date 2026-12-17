import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Button, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { homePath, useAuth } from "@/lib/auth";
import { AuthShell } from "./AuthShell";
import { validateNewPassword } from "./password";

/** Shown after sign-in when the account was issued a temporary password. */
export default function ForceChangePasswordPage() {
  const { user, refresh, logout } = useAuth();
  const navigate = useNavigate();
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ current?: string; password?: string; confirm?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const next = { ...validateNewPassword(password, confirm), ...(current ? {} : { current: "Enter your temporary password." }) };
    if (!next.password && password === current) next.password = "Choose a password different from the temporary one.";
    setErrors(next);
    if (Object.keys(next).length) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/change-password", { current_password: current, new_password: password });
      await refresh();
      navigate(homePath(user), { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell title="Change your password" subtitle={`Welcome, ${user?.full_name ?? ""}. Your account uses a temporary password; please set your own to continue.`}>
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {error && <Alert tone="error">{error}</Alert>}
        <Input label="Temporary password" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} error={errors.current} />
        <Input label="New password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password}
          hint="At least 8 characters with letters and numbers." />
        <Input label="Confirm new password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={errors.confirm} />
        <Button type="submit" className="w-full" loading={busy}>Save and continue</Button>
        <Button variant="ghost" className="w-full" onClick={() => logout().then(() => navigate("/login"))}>Sign out</Button>
      </form>
    </AuthShell>
  );
}
