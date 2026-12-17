import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Calculator, CheckCircle2, Download, Plus, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Alert, Button, Card, cn, Input, PageHeader, Select, Spinner, Textarea, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";
import { COGNITIVE_LEVELS, titleCase } from "@/lib/format";
import { opts, useCompetencies, useGradeLevels, useSubjects } from "@/lib/hooks";
import type { Blueprint, TosEntry } from "@/lib/types";
import { levelSum, placements, reconcile, type Level } from "./tosMath";

const DEFAULT_WEIGHTS: Record<string, number> = { remember: 20, understand: 25, apply: 25, analyze: 15, evaluate: 10, create: 5 };
const blankEntry = (): TosEntry => ({ competency_id: null, competency_text: "", instructional_hours: 1, weight_percent: 0, total_items: 0, remember: 0, understand: 0, apply: 0, analyze: 0, evaluate: 0, create: 0 });

export default function TosEditorPage() {
  const { id } = useParams();
  const isNew = !id;
  const navigate = useNavigate();
  const toast = useToast();
  const qc = useQueryClient();
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const existing = useQuery({ queryKey: ["tos", id], queryFn: () => api.get<Blueprint>(`/tos/${id}`), enabled: !isNew });
  const [head, setHead] = useState({ title: "", subject_id: "", grade_level_id: "", quarter: "1", school_year: "", total_items: 40, notes: "" });
  const [weights, setWeights] = useState<Record<string, number>>(DEFAULT_WEIGHTS);
  const [entries, setEntries] = useState<TosEntry[]>([blankEntry()]);
  const [loaded, setLoaded] = useState(isNew);
  const [serverErrors, setServerErrors] = useState<string[]>([]);
  const comps = useCompetencies({ subject_id: head.subject_id, grade_level_id: head.grade_level_id, quarter: head.quarter });

  useEffect(() => {
    const b = existing.data;
    if (!b || loaded) return;
    setHead({ title: b.title, subject_id: b.subject_id ? String(b.subject_id) : "", grade_level_id: b.grade_level_id ? String(b.grade_level_id) : "", quarter: b.quarter ? String(b.quarter) : "", school_year: b.school_year ?? "", total_items: b.total_items, notes: b.notes });
    setWeights({ ...DEFAULT_WEIGHTS, ...b.cognitive_weights });
    setEntries(b.entries.map((e) => ({ ...e })));
    setLoaded(true);
  }, [existing.data, loaded]);

  const compute = useMutation({
    mutationFn: (mode: "hours" | "manual") => api.post<{ entries: TosEntry[]; errors: string[] }>("/tos/compute", {
      entries: entries.map((e) => stripEntry(e, entries)), total_items: Number(head.total_items), cognitive_weights: weights, mode,
    }),
    onSuccess: (r) => { setEntries(r.entries); setServerErrors(r.errors); toast.success("Distribution computed. Adjust any cell as needed."); },
    onError: (e) => toast.error(e),
  });

  const save = useMutation({
    mutationFn: () => {
      const body = { ...head, subject_id: head.subject_id ? Number(head.subject_id) : null, grade_level_id: head.grade_level_id ? Number(head.grade_level_id) : null,
        quarter: head.quarter ? Number(head.quarter) : null, school_year: head.school_year.trim() || null, total_items: Number(head.total_items), title: head.title.trim(),
        cognitive_weights: weights, entries: entries.map((e, i) => ({ ...stripEntry(e, entries), item_placement: placements(entries)[i] })) };
      return isNew ? api.post<Blueprint>("/tos", body) : api.put<Blueprint>(`/tos/${id}`, body);
    },
    onSuccess: (b) => {
      qc.invalidateQueries({ queryKey: ["tos"] });
      setServerErrors(b.errors);
      toast.success(b.errors.length ? "Saved with reconciliation issues – review the warnings." : "TOS saved.");
      if (isNew) navigate(`/tos/${b.id}`, { replace: true });
    },
    onError: (e) => toast.error(e),
  });

  if (!isNew && !loaded) return <Spinner />;

  const problems = reconcile(entries, Number(head.total_items), weights);
  const setEntry = (i: number, patch: Partial<TosEntry>) => setEntries(entries.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  const totalHours = entries.reduce((s, e) => s + (Number(e.instructional_hours) || 0), 0);
  const place = placements(entries);
  const colTotals = Object.fromEntries(COGNITIVE_LEVELS.map((l) => [l, entries.reduce((s, e) => s + (Number(e[l]) || 0), 0)]));
  const itemTotal = entries.reduce((s, e) => s + (Number(e.total_items) || 0), 0);

  function addCompetency(cid: string) {
    const c = comps.data?.find((x) => x.id === Number(cid));
    if (!c) return;
    const row = { ...blankEntry(), competency_id: c.id, competency_text: c.description };
    setEntries(entries.length === 1 && !entries[0].competency_text.trim() ? [row] : [...entries, row]);
  }

  function validateHead() {
    if (head.title.trim().length < 3) return "Enter a title (at least 3 characters).";
    if (!(Number(head.total_items) > 0)) return "Total items must be greater than zero.";
    if (head.school_year && !/^\d{4}-\d{4}$/.test(head.school_year)) return "School year must look like 2026-2027.";
    return null;
  }

  return (
    <>
      <PageHeader title={isNew ? "New Table of Specifications" : head.title}
        back={<Link to="/tos" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Tables of Specifications</Link>}
        actions={<>
          {!isNew && <Button variant="outline" icon={Download} onClick={() => download(`/reports/tos/${id}`, { format: "pdf" }, "tos.pdf").catch(toast.error)}>PDF</Button>}
          {!isNew && <Button variant="outline" icon={Download} onClick={() => download(`/reports/tos/${id}`, { format: "xlsx" }, "tos.xlsx").catch(toast.error)}>Excel</Button>}
          <Button icon={Save} loading={save.isPending} onClick={() => { const e = validateHead(); if (e) toast.error(e); else save.mutate(); }}>Save TOS</Button>
        </>} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Examination details" className="lg:col-span-2">
          <div className="grid gap-3 sm:grid-cols-3">
            <Input wrapperClassName="sm:col-span-3" label="Title" required value={head.title} onChange={(e) => setHead({ ...head, title: e.target.value })} />
            <Select label="Subject" placeholder="Select" options={opts(subjects.data, (s) => s.name)} value={head.subject_id} onChange={(e) => setHead({ ...head, subject_id: e.target.value })} />
            <Select label="Grade level" placeholder="Select" options={opts(grades.data, (g) => g.name)} value={head.grade_level_id} onChange={(e) => setHead({ ...head, grade_level_id: e.target.value })} />
            <Select label="Quarter" placeholder="None" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Quarter ${q}` }))} value={head.quarter} onChange={(e) => setHead({ ...head, quarter: e.target.value })} />
            <Input label="Total examination items" type="number" min={1} max={500} value={head.total_items} onChange={(e) => setHead({ ...head, total_items: Number(e.target.value) })} />
            <Input label="School year" placeholder="2026-2027" value={head.school_year} onChange={(e) => setHead({ ...head, school_year: e.target.value })} />
          </div>
          <Textarea className="mt-3" label="Notes" rows={2} value={head.notes} onChange={(e) => setHead({ ...head, notes: e.target.value })} />
        </Card>
        <Card title="Cognitive level weights (%)" description="Revised Bloom's taxonomy. Must total 100%.">
          <div className="grid grid-cols-2 gap-2">
            {COGNITIVE_LEVELS.map((l) => (
              <Input key={l} label={titleCase(l)} type="number" min={0} max={100} value={weights[l]} onChange={(e) => setWeights({ ...weights, [l]: Number(e.target.value) || 0 })} />
            ))}
          </div>
          <p className={cn("mt-2 text-xs", Math.abs(Object.values(weights).reduce((a, b) => a + b, 0) - 100) > 0.01 ? "text-red-600" : "text-slate-500")}>Total: {Object.values(weights).reduce((a, b) => a + b, 0)}%</p>
        </Card>
      </div>

      <Card className="mt-4" title="Distribution of items"
        description="Enter instructional hours per competency, then compute. Items per competency = hours ÷ total hours × total items (largest-remainder rounding); each row is then split across cognitive levels by the weights above. Every cell can be edited."
        actions={<>
          <Select aria-label="Add competency" placeholder={comps.data?.length ? "Add saved competency…" : "No saved competencies"} options={opts(comps.data, (c) => `${c.code ? `${c.code} – ` : ""}${c.description.slice(0, 70)}`)} value="" onChange={(e) => addCompetency(e.target.value)} />
          <Button size="sm" variant="outline" icon={Plus} onClick={() => setEntries([...entries, blankEntry()])}>Add row</Button>
          <Button size="sm" variant="secondary" icon={Calculator} loading={compute.isPending && compute.variables === "hours"} onClick={() => compute.mutate("hours")}>Compute from hours</Button>
          <Button size="sm" variant="ghost" loading={compute.isPending && compute.variables === "manual"} onClick={() => compute.mutate("manual")} title="Keep my item counts per competency; only split them across cognitive levels">Split my item counts</Button>
        </>}>
        <div className="overflow-x-auto">
          <table className="table-base min-w-[960px]">
            <thead>
              <tr>
                <th className="w-80">Learning competency</th><th>Hours</th><th>Weight %</th><th>Items</th>
                {COGNITIVE_LEVELS.map((l) => <th key={l} className="text-center">{titleCase(l)}</th>)}
                <th>Placement</th><th />
              </tr>
            </thead>
            <tbody>
              {entries.map((e, i) => {
                const mismatch = levelSum(e) !== Number(e.total_items);
                return (
                  <tr key={i}>
                    <td><textarea className="input min-h-14 text-xs" aria-label={`Competency ${i + 1}`} value={e.competency_text} onChange={(ev) => setEntry(i, { competency_text: ev.target.value, competency_id: e.competency_id })} /></td>
                    <td><input className="input w-20" type="number" min={0} step={0.5} aria-label={`Hours ${i + 1}`} value={e.instructional_hours} onChange={(ev) => setEntry(i, { instructional_hours: Number(ev.target.value) })} /></td>
                    <td className="tabular-nums text-slate-600">{totalHours ? ((Number(e.instructional_hours) / totalHours) * 100).toFixed(1) : "0.0"}</td>
                    <td><input className={cn("input w-16", mismatch && "border-amber-400")} type="number" min={0} aria-label={`Items ${i + 1}`} value={e.total_items} onChange={(ev) => setEntry(i, { total_items: Number(ev.target.value) })} /></td>
                    {COGNITIVE_LEVELS.map((l) => (
                      <td key={l} className="text-center"><input className="input w-14 text-center" type="number" min={0} aria-label={`${l} ${i + 1}`} value={e[l as Level]} onChange={(ev) => setEntry(i, { [l]: Number(ev.target.value) } as Partial<TosEntry>)} /></td>
                    ))}
                    <td className="text-xs whitespace-nowrap text-slate-600">{place[i]}</td>
                    <td><Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove row" disabled={entries.length <= 1} onClick={() => setEntries(entries.filter((_, j) => j !== i))} /></td>
                  </tr>
                );
              })}
              <tr className="bg-slate-50 font-semibold">
                <td>TOTAL</td><td className="tabular-nums">{totalHours}</td><td>100</td>
                <td className={cn("tabular-nums", itemTotal !== Number(head.total_items) && "text-red-600")}>{itemTotal} / {head.total_items}</td>
                {COGNITIVE_LEVELS.map((l) => <td key={l} className="text-center tabular-nums">{colTotals[l]}<span className="block text-[10px] font-normal text-slate-500">{itemTotal ? ((colTotals[l] / itemTotal) * 100).toFixed(0) : 0}% (target {weights[l]}%)</span></td>)}
                <td colSpan={2} />
              </tr>
            </tbody>
          </table>
        </div>
        <div className="mt-3">
          {problems.length || serverErrors.length ? (
            <Alert tone="warning" title="Reconciliation">
              <ul className="list-disc pl-5">{[...new Set([...problems, ...serverErrors])].map((p) => <li key={p}>{p}</li>)}</ul>
            </Alert>
          ) : <Alert tone="success"><span className="inline-flex items-center gap-1"><CheckCircle2 className="size-4" /> Percentages and item counts reconcile.</span></Alert>}
        </div>
      </Card>
    </>
  );
}

function stripEntry(e: TosEntry, all: TosEntry[]) {
  const hours = all.reduce((s, x) => s + (Number(x.instructional_hours) || 0), 0);
  return {
    competency_id: e.competency_id, competency_text: e.competency_text, instructional_hours: Number(e.instructional_hours) || 0,
    weight_percent: hours ? Math.round(((Number(e.instructional_hours) || 0) / hours) * 10000) / 100 : null, total_items: Number(e.total_items) || 0,
    remember: Number(e.remember) || 0, understand: Number(e.understand) || 0, apply: Number(e.apply) || 0, analyze: Number(e.analyze) || 0, evaluate: Number(e.evaluate) || 0, create: Number(e.create) || 0,
  };
}
