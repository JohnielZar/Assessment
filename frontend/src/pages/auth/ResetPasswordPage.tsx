import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Button, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { AuthShell } from "./AuthShell";
import { validateNewPassword } from "./password";

export default function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<{ token?: string; password?: string; confirm?: string }>({});
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const next = { ...validateNewPassword(password, confirm), ...(token.trim() ? {} : { token: "Paste the reset token you received." }) };
    setErrors(next);
    if (Object.keys(next).length) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/reset-password", { token: token.trim(), new_password: password });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell title="Set a new password" subtitle="Reset tokens expire after a short time and can be used once.">
      {done ? (
        <div className="space-y-4">
          <Alert tone="success" title="Password updated">You can now sign in with your new password. Other sessions were signed out.</Alert>
          <Link to="/login" className="block text-sm font-medium text-brand-800 hover:underline">Go to sign in</Link>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {error && <Alert tone="error">{error}</Alert>}
          <Input label="Reset token" value={token} onChange={(e) => setToken(e.target.value)} error={errors.token} />
          <Input label="New password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} error={errors.password}
            hint="At least 8 characters with letters and numbers." />
          <Input label="Confirm new password" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} error={errors.confirm} />
          <Button type="submit" className="w-full" loading={busy}>Update password</Button>
          <Link to="/login" className="block text-center text-sm font-medium text-brand-800 hover:underline">Back to sign in</Link>
        </form>
      )}
    </AuthShell>
  );
}
