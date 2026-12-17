import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Alert, Button, Input } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { AuthShell } from "./AuthShell";

export default function ForgotPasswordPage() {
  const [identifier, setIdentifier] = useState("");
  const [fieldError, setFieldError] = useState<string>();
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!identifier.trim()) return setFieldError("Enter your username or email.");
    setFieldError(undefined);
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<{ message: string }>("/auth/forgot-password", { identifier: identifier.trim() });
      setDone(res.message);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell title="Forgot password" subtitle="We will send reset instructions if the account has an email address on file.">
      {done ? (
        <div className="space-y-4">
          <Alert tone="success" title="Request received">{done}</Alert>
          <Alert tone="info">
            Students and accounts without an email address: ask your teacher or school administrator to reset your password from User Management.
          </Alert>
          <Link to="/reset-password" className="block text-sm font-medium text-brand-800 hover:underline">I have a reset token</Link>
          <Link to="/login" className="block text-sm font-medium text-brand-800 hover:underline">Back to sign in</Link>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="space-y-4" noValidate>
          {error && <Alert tone="error">{error}</Alert>}
          <Input label="Username or email" value={identifier} onChange={(e) => setIdentifier(e.target.value)} error={fieldError} autoFocus />
          <Button type="submit" className="w-full" loading={busy}>Send reset instructions</Button>
          <Link to="/login" className="block text-center text-sm font-medium text-brand-800 hover:underline">Back to sign in</Link>
        </form>
      )}
    </AuthShell>
  );
}
