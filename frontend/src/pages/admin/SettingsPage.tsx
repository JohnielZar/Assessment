import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, KeyRound, PlugZap, Save, ShieldCheck, Trash2, XCircle } from "lucide-react";
import { useState } from "react";
import { Alert, Badge, Button, Card, Checkbox, Input, Modal, PageHeader, QueryState, Select, Tabs, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { titleCase } from "@/lib/format";

type FieldType = "text" | "longtext" | "number" | "bool";
interface FieldDef { key: string; label: string; type: FieldType; hint?: string; step?: number; min?: number; max?: number }

const GROUPS: Record<string, { title: string; fields: FieldDef[] }> = {
  general: {
    title: "General",
    fields: [
      { key: "platform_name", label: "Platform name", type: "text" },
      { key: "current_school_year", label: "Current school year", type: "text", hint: "Format: 2026-2027" },
      { key: "default_passing_percentage", label: "Default passing percentage", type: "number", min: 0, max: 100, step: 1 },
      { key: "data_privacy_notice", label: "Data privacy notice", type: "longtext", hint: "Shown on sign-in and learner pages." },
    ],
  },
  item_analysis: {
    title: "Item analysis",
    fields: [
      { key: "group_fraction", label: "Upper/lower group fraction", type: "number", step: 0.01, min: 0.1, max: 0.5, hint: "Kelley's 27% method uses 0.27. The top and bottom fractions of examinees by total score form the groups." },
      { key: "difficulty_easy_min", label: "Easy if p ≥", type: "number", step: 0.01, min: 0, max: 1 },
      { key: "difficulty_difficult_max", label: "Difficult if p ≤", type: "number", step: 0.01, min: 0, max: 1, hint: "Items in between are Moderate." },
      { key: "discrimination_very_good_min", label: "Very good discrimination if D ≥", type: "number", step: 0.01, min: -1, max: 1 },
      { key: "discrimination_good_min", label: "Good discrimination if D ≥", type: "number", step: 0.01, min: -1, max: 1 },
      { key: "discrimination_fair_min", label: "Fair discrimination if D ≥", type: "number", step: 0.01, min: -1, max: 1, hint: "Below this the item is Poor." },
      { key: "min_examinees_any", label: "Minimum examinees for any statistics", type: "number", step: 1, min: 2 },
      { key: "min_examinees_reliable", label: "Examinees for reliable statistics", type: "number", step: 1, min: 2, hint: "Below this, results are shown with a small-sample warning." },
      { key: "nonfunctional_distractor_pct", label: "Non-functioning distractor below (% of examinees)", type: "number", step: 0.5, min: 0, max: 50 },
      { key: "count_omitted_as_incorrect", label: "Count omitted answers as incorrect", type: "bool" },
    ],
  },
  analytics: {
    title: "Learning analytics",
    fields: [
      { key: "mastery_threshold", label: "Mastered at (%)", type: "number", step: 1, min: 1, max: 100 },
      { key: "developing_threshold", label: "Developing at (%)", type: "number", step: 1, min: 1, max: 100, hint: "Below this, the learner may need additional support." },
      { key: "enrichment_threshold", label: "Suggest enrichment at (%)", type: "number", step: 1, min: 1, max: 100 },
      { key: "class_reinforcement_threshold", label: "Suggest whole-class reinforcement below (%)", type: "number", step: 1, min: 1, max: 100 },
      { key: "min_items_per_competency", label: "Minimum items before judging a competency", type: "number", step: 1, min: 1, max: 20 },
    ],
  },
  security: {
    title: "Security",
    fields: [
      { key: "max_failed_logins", label: "Failed sign-ins before lockout", type: "number", step: 1, min: 3, max: 20 },
      { key: "lockout_minutes", label: "Lockout duration (minutes)", type: "number", step: 1, min: 1, max: 1440 },
      { key: "session_ttl_hours", label: "Session lifetime (hours)", type: "number", step: 1, min: 1, max: 72 },
    ],
  },
};

function SettingsGroup({ group, value, description }: { group: string; value: Record<string, unknown>; description?: string }) {
  const def = GROUPS[group];
  const [draft, setDraft] = useState<Record<string, unknown>>(value);
  const [error, setError] = useState<string>();
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const out: Record<string, unknown> = {};
      for (const f of def.fields) {
        const v = draft[f.key];
        out[f.key] = f.type === "number" ? Number(v) : v;
      }
      return api.put(`/settings/${group}`, out);
    },
    onSuccess: () => { toast.success(`${def.title} settings saved.`); setError(undefined); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e) => { setError(e instanceof Error ? e.message : String(e)); toast.error(e); },
  });
  function submit() {
    for (const f of def.fields) {
      if (f.type === "number") {
        const n = Number(draft[f.key]);
        if (draft[f.key] === "" || !Number.isFinite(n)) return setError(`${f.label}: enter a number.`);
        if ((f.min !== undefined && n < f.min) || (f.max !== undefined && n > f.max)) return setError(`${f.label}: must be between ${f.min} and ${f.max}.`);
      }
      if (f.type === "text" && !String(draft[f.key] ?? "").trim()) return setError(`${f.label} is required.`);
    }
    save.mutate();
  }
  return (
    <Card title={def.title} description={description} actions={<Button icon={Save} loading={save.isPending} onClick={submit}>Save</Button>}>
      {error && <Alert tone="error" className="mb-3">{error}</Alert>}
      <div className="grid gap-4 md:grid-cols-2">
        {def.fields.map((f) => f.type === "bool" ? (
          <div key={f.key} className="md:col-span-2"><Checkbox label={f.label} hint={f.hint} checked={!!draft[f.key]} onChange={(v) => setDraft({ ...draft, [f.key]: v })} /></div>
        ) : f.type === "longtext" ? (
          <Textarea key={f.key} wrapperClassName="md:col-span-2" label={f.label} hint={f.hint} rows={3} value={String(draft[f.key] ?? "")} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
        ) : (
          <Input key={f.key} label={f.label} hint={f.hint} type={f.type === "number" ? "number" : "text"} step={f.step} min={f.min} max={f.max}
            value={String(draft[f.key] ?? "")} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} />
        ))}
      </div>
    </Card>
  );
}

interface AIStatus {
  active_provider: string; active_ready: boolean; privacy: string;
  providers: { name: string; configured: boolean; key_source: string | null; key_hint: string | null; model: string }[];
  settings: Record<string, unknown>;
  usage_30d: { provider: string; status: string; count: number }[];
}

const PROVIDER_LABEL: Record<string, string> = { template: "Built-in template engine (no external AI)", openai: "OpenAI", anthropic: "Anthropic Claude", gemini: "Google Gemini" };

function AIProviders() {
  const status = useQuery({ queryKey: ["settings", "ai-status"], queryFn: () => api.get<AIStatus>("/settings/ai/status") });
  const [keyFor, setKeyFor] = useState<string | null>(null);
  const [key, setKey] = useState("");
  const [cfg, setCfg] = useState<Record<string, unknown> | null>(null);
  const [testResult, setTestResult] = useState<Record<string, { ok: boolean; message: string }>>({});
  const qc = useQueryClient();
  const toast = useToast();
  const current = cfg ?? status.data?.settings ?? {};
  const saveCfg = useMutation({
    mutationFn: () => api.put("/settings/ai", { ...current, temperature: Number(current.temperature) }),
    onSuccess: () => { toast.success("AI settings saved."); setCfg(null); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["ai-status"] }); },
    onError: (e) => toast.error(e),
  });
  const saveKey = useMutation({
    mutationFn: (v: { provider: string; api_key: string | null }) => api.put("/settings/ai/keys", v),
    onSuccess: (_r, v) => { toast.success(v.api_key ? "API key stored encrypted." : "API key removed."); setKeyFor(null); setKey(""); qc.invalidateQueries({ queryKey: ["settings", "ai-status"] }); },
    onError: (e) => toast.error(e),
  });
  const test = useMutation({
    mutationFn: (provider: string) => api.post<{ ok: boolean; message: string }>("/settings/ai/test", undefined, { provider }),
    onSuccess: (r, p) => setTestResult((t) => ({ ...t, [p]: r })),
    onError: (e) => toast.error(e),
  });
  return (
    <QueryState query={status}>
      {(s) => (
        <div className="space-y-4">
          <Alert tone="info" title="Data privacy">{s.privacy}</Alert>
          <Card title="Active provider" actions={<Button icon={Save} loading={saveCfg.isPending} disabled={!cfg} onClick={() => saveCfg.mutate()}>Save</Button>}>
            <div className="grid gap-4 md:grid-cols-2">
              <Select label="Provider for generation and the assistant" value={String(current.provider ?? "template")} onChange={(e) => setCfg({ ...current, provider: e.target.value })}
                options={["template", ...s.providers.map((p) => p.name)].map((p) => ({ value: p, label: PROVIDER_LABEL[p] ?? titleCase(p) }))}
                hint={s.active_ready ? undefined : "The active provider has no API key, so the template engine is used."} />
              <Input label="Temperature" type="number" step={0.1} min={0} max={1} value={String(current.temperature ?? 0.4)} onChange={(e) => setCfg({ ...current, temperature: e.target.value })} hint="Lower is more consistent." />
              {s.providers.map((p) => (
                <Input key={p.name} label={`${PROVIDER_LABEL[p.name]} model`} value={String(current[`${p.name}_model`] ?? "")} onChange={(e) => setCfg({ ...current, [`${p.name}_model`]: e.target.value })} />
              ))}
              <div className="md:col-span-2">
                <Checkbox label="Allow AI-assisted essay and short-answer scoring suggestions" checked={!!current.allow_ai_essay_assist} onChange={(v) => setCfg({ ...current, allow_ai_essay_assist: v })}
                  hint="Sends the anonymised answer text (never names or LRNs) to the provider. Teachers always confirm the final score." />
              </div>
            </div>
          </Card>
          <Card title="API keys" description="Keys are encrypted at rest and never shown again. A key in the server environment (.env) takes precedence over a stored key.">
            <div className="divide-y divide-slate-100">
              {s.providers.map((p) => (
                <div key={p.name} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div>
                    <p className="font-medium text-slate-900">{PROVIDER_LABEL[p.name]}</p>
                    <p className="text-xs text-slate-500">
                      {p.configured ? <><CheckCircle2 className="mr-1 inline size-3.5 text-emerald-600" />Configured {p.key_hint} ({p.key_source === "environment" ? "server environment" : "stored, encrypted"})</> : <><XCircle className="mr-1 inline size-3.5 text-slate-400" />No key</>}
                    </p>
                    {testResult[p.name] && <p className={`mt-1 text-xs ${testResult[p.name].ok ? "text-emerald-700" : "text-red-700"}`}>{testResult[p.name].message}</p>}
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" icon={PlugZap} disabled={!p.configured} loading={test.isPending && test.variables === p.name} onClick={() => test.mutate(p.name)}>Test</Button>
                    <Button size="sm" variant="outline" icon={KeyRound} onClick={() => { setKeyFor(p.name); setKey(""); }}>{p.configured ? "Replace key" : "Add key"}</Button>
                    {p.configured && p.key_source !== "environment" && <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Remove ${p.name} key`} onClick={() => saveKey.mutate({ provider: p.name, api_key: null })} />}
                  </div>
                </div>
              ))}
            </div>
          </Card>
          {s.usage_30d.length > 0 && (
            <Card title="Usage (last 30 days)">
              <div className="flex flex-wrap gap-2">{s.usage_30d.map((u) => <Badge key={`${u.provider}-${u.status}`} tone={u.status === "success" ? "green" : "orange"}>{PROVIDER_LABEL[u.provider] ?? u.provider}: {u.count} {u.status}</Badge>)}</div>
            </Card>
          )}
          {keyFor && (
            <Modal open onClose={() => setKeyFor(null)} title={`${PROVIDER_LABEL[keyFor]} API key`}
              footer={<><Button variant="outline" onClick={() => setKeyFor(null)}>Cancel</Button><Button loading={saveKey.isPending} disabled={key.trim().length < 16} onClick={() => saveKey.mutate({ provider: keyFor, api_key: key.trim() })}>Store key</Button></>}>
              <Input label="API key" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} hint="Stored encrypted with the server's secret key. It is never displayed or logged." />
            </Modal>
          )}
        </div>
      )}
    </QueryState>
  );
}

interface RoleRow { id: number; code: string; name: string; description: string; permissions: string[] }

function RolesPermissions() {
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<RoleRow[]>("/roles") });
  const perms = useQuery({ queryKey: ["permissions"], queryFn: () => api.get<{ id: number; code: string; description: string }[]>("/permissions") });
  const [edits, setEdits] = useState<Record<number, Set<string>>>({});
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: (role: RoleRow) => api.put(`/roles/${role.id}/permissions`, { permissions: [...(edits[role.id] ?? new Set(role.permissions))] }),
    onSuccess: (_r, role) => { toast.success(`${role.name} permissions saved.`); setEdits(({ [role.id]: _drop, ...rest }) => rest); qc.invalidateQueries({ queryKey: ["roles"] }); },
    onError: (e) => toast.error(e),
  });
  if (roles.isPending || perms.isPending) return <QueryState query={roles}>{() => null}</QueryState>;
  if (!roles.data || !perms.data) return <QueryState query={roles.data ? perms : roles}>{() => null}</QueryState>;
  const toggle = (role: RoleRow, code: string) => {
    const set = new Set(edits[role.id] ?? role.permissions);
    if (set.has(code)) set.delete(code); else set.add(code);
    setEdits({ ...edits, [role.id]: set });
  };
  return (
    <Card title="Roles and permissions" description="Permissions are enforced by the server on every request. The System Administrator role always keeps the permissions needed to manage users, roles and settings.">
      <div className="overflow-x-auto">
        <table className="table-base">
          <thead>
            <tr><th>Permission</th>{roles.data.map((r) => <th key={r.id} className="text-center">{r.name}</th>)}</tr>
          </thead>
          <tbody>
            {perms.data.map((p) => (
              <tr key={p.code}>
                <td><p className="font-mono text-xs text-slate-900">{p.code}</p><p className="text-xs text-slate-500">{p.description}</p></td>
                {roles.data.map((r) => (
                  <td key={r.id} className="text-center">
                    <input type="checkbox" aria-label={`${r.name}: ${p.code}`} className="size-4 accent-brand-700" checked={(edits[r.id] ?? new Set(r.permissions)).has(p.code)} onChange={() => toggle(r, p.code)} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr><td />{roles.data.map((r) => <td key={r.id} className="text-center">{edits[r.id] && <Button size="sm" loading={save.isPending && save.variables?.id === r.id} onClick={() => save.mutate(r)}>Save</Button>}</td>)}</tr>
          </tfoot>
        </table>
      </div>
    </Card>
  );
}

export default function SettingsPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState("general");
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api.get<{ settings: Record<string, Record<string, unknown>>; descriptions: Record<string, string> }>("/settings") });
  const tabs = [
    ...Object.entries(GROUPS).map(([k, g]) => ({ value: k, label: g.title })),
    ...(can("ai.configure") ? [{ value: "ai", label: "AI providers" }] : []),
    ...(can("roles.manage") ? [{ value: "roles", label: "Roles and permissions" }] : []),
  ];
  return (
    <>
      <PageHeader title="System settings" description="Platform configuration. Every change is recorded in the audit log." />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "ai" ? <AIProviders /> : tab === "roles" ? <RolesPermissions /> : (
        <QueryState query={settings}>
          {(d) => <SettingsGroup key={`${tab}-${JSON.stringify(d.settings[tab])}`} group={tab} value={d.settings[tab] ?? {}} description={d.descriptions[tab]} />}
        </QueryState>
      )}
      <p className="mt-6 flex items-center gap-1.5 text-xs text-slate-500"><ShieldCheck className="size-3.5" /> Secrets such as AI keys and the session secret are never returned by the API.</p>
    </>
  );
}
