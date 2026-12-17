import { FileUp } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Alert, Button, Checkbox, Modal } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";

type RowError = string | { row: number; lrn?: string; errors: string[] };
export interface ImportResponse {
  dry_run: boolean;
  valid?: number;
  created?: number;
  updated?: number;
  errors: RowError[];
  preview?: { row: number; name?: string; lrn?: string; action?: string; stem?: string }[];
  saved?: boolean;
  message?: string;
  accounts?: { lrn: string; name: string; username: string; temporary_password: string }[];
}

/** Two-step file import: validate (dry run) first, then save. Nothing is written until the teacher confirms. */
export function ImportDialog({ open, onClose, title, endpoint, accept, help, fields, extraOptions, onDone }: {
  open: boolean; onClose: () => void; title: string; endpoint: string; accept: string; help: ReactNode;
  fields?: Record<string, string | number | boolean | null | undefined>;
  extraOptions?: { name: string; label: string; hint?: string }[];
  onDone: (res: ImportResponse) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [flags, setFlags] = useState<Record<string, boolean>>({});
  const [result, setResult] = useState<ImportResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(dryRun: boolean) {
    if (!file) return setError("Choose a file to import.");
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", String(dryRun));
    for (const [k, v] of Object.entries({ ...fields, ...flags })) if (v !== null && v !== undefined && v !== "") form.append(k, String(v));
    try {
      const res = await api.upload<ImportResponse>(endpoint, form);
      if (dryRun) setResult(res);
      else {
        onDone(res);
        reset();
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setFile(null);
    setResult(null);
    setError(null);
  }

  const errors = result?.errors ?? [];
  return (
    <Modal open={open} onClose={() => { reset(); onClose(); }} title={title} size="lg"
      footer={<>
        <Button variant="outline" onClick={() => { reset(); onClose(); }}>Cancel</Button>
        {result && !errors.length ? <Button loading={busy} onClick={() => send(false)}>Import {result.valid ?? ""} record(s)</Button>
          : <Button loading={busy} icon={FileUp} onClick={() => send(true)}>Validate file</Button>}
      </>}>
      <div className="space-y-4 text-sm">
        <div className="text-slate-600">{help}</div>
        <input type="file" accept={accept} aria-label="Import file" className="block w-full text-sm file:mr-3 file:rounded-lg file:border-0 file:bg-brand-50 file:px-3 file:py-2 file:text-sm file:font-medium file:text-brand-900"
          onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
        {extraOptions?.map((o) => <Checkbox key={o.name} label={o.label} hint={o.hint} checked={!!flags[o.name]} onChange={(v) => setFlags({ ...flags, [o.name]: v })} />)}
        {error && <Alert tone="error">{error}</Alert>}
        {result && (
          errors.length ? (
            <Alert tone="error" title={`${errors.length} row(s) need correction. Nothing was saved.`}>
              <ul className="mt-1 max-h-48 list-disc overflow-auto pl-5">
                {errors.map((e, i) => <li key={i}>{typeof e === "string" ? e : `Row ${e.row}${e.lrn ? ` (LRN ${e.lrn})` : ""}: ${e.errors.join(", ")}`}</li>)}
              </ul>
            </Alert>
          ) : (
            <Alert tone="success" title={`Validation passed: ${result.valid ?? 0} record(s) ready to import.`}>
              {result.preview && result.preview.length > 0 && (
                <ul className="mt-1 max-h-48 list-disc overflow-auto pl-5">
                  {result.preview.slice(0, 50).map((p) => <li key={p.row}>Row {p.row}: {p.name ?? p.stem}{p.lrn ? ` (${p.lrn})` : ""}{p.action ? ` – ${p.action}` : ""}</li>)}
                </ul>
              )}
            </Alert>
          )
        )}
      </div>
    </Modal>
  );
}
