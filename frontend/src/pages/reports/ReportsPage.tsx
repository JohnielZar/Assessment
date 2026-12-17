import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Eye, FileBarChart, FileDown, FileSpreadsheet, FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ReportDocument, type ReportData } from "@/components/reports/ReportDocument";
import { Alert, Button, Card, EmptyState, Input, PageHeader, QueryState, Select, Spinner, cn, useToast } from "@/components/ui";
import { api, download, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { opts, useBlueprints, useClasses } from "@/lib/hooks";
import type { Assessment, Learner, Page, SchoolBrief } from "@/lib/types";

interface ReportType { code: string; name: string; target: "assessment" | "blueprint" | "class" | "student" | "school"; description: string }

const TARGET_LABEL: Record<ReportType["target"], string> = {
  assessment: "Assessment", blueprint: "Table of specifications", class: "Class", student: "Learner", school: "School",
};

function LearnerPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => { const t = setTimeout(() => setDebounced(q), 300); return () => clearTimeout(t); }, [q]);
  const learners = useQuery({ queryKey: ["learners", "picker", debounced], queryFn: () => api.get<Page<Learner>>("/learners", { q: debounced || undefined, page_size: 50 }) });
  return (
    <div className="space-y-2">
      <Input label="Search learner" placeholder="Name or LRN" value={q} onChange={(e) => setQ(e.target.value)} />
      <Select label="Learner" required placeholder={learners.isPending ? "Loading…" : "Select a learner"} value={value} onChange={(e) => onChange(e.target.value)}
        options={(learners.data?.items ?? []).map((l) => ({ value: l.id, label: `${l.last_name}, ${l.first_name} (${l.lrn})` }))} />
    </div>
  );
}

function TargetPicker({ type, value, onChange }: { type: ReportType; value: string; onChange: (id: string) => void }) {
  const { user } = useAuth();
  const classes = useClasses();
  const blueprints = useBlueprints();
  const assessments = useQuery({ queryKey: ["assessments", "all"], queryFn: () => api.get<Assessment[]>("/assessments"), enabled: type.target === "assessment" });
  const schools = useQuery({ queryKey: ["schools"], queryFn: () => api.get<SchoolBrief[]>("/schools"), enabled: type.target === "school" });

  if (type.target === "student") return <LearnerPicker value={value} onChange={onChange} />;
  let options: { value: number; label: string }[] = [];
  let loading = false;
  if (type.target === "assessment") {
    loading = assessments.isPending;
    options = (assessments.data ?? []).filter((a) => type.code === "assessment_summary" || a.attempt_count > 0)
      .map((a) => ({ value: a.id, label: `${a.title}${a.subject ? ` · ${a.subject}` : ""}${a.status === "draft" ? " (draft)" : ""}` }));
  } else if (type.target === "blueprint") {
    loading = blueprints.isPending;
    options = opts(blueprints.data, (b) => `${b.title}${b.quarter ? ` · Q${b.quarter}` : ""}`);
  } else if (type.target === "class") {
    loading = classes.isPending;
    options = opts(classes.data, (c) => `${c.name} · ${c.subject}`);
  } else if (type.target === "school") {
    loading = schools.isPending;
    options = opts(schools.data, (s) => s.name);
    if (!schools.data && user?.school) options = [{ value: user.school.id, label: user.school.name }];
  }
  const empty = !loading && options.length === 0;
  return (
    <>
      <Select label={TARGET_LABEL[type.target]} required placeholder={loading ? "Loading…" : `Select ${TARGET_LABEL[type.target].toLowerCase()}`}
        options={options} value={value} onChange={(e) => onChange(e.target.value)} />
      {empty && <p className="mt-1 text-xs text-slate-500">
        {type.target === "assessment" && type.code !== "assessment_summary" ? "No assessment has submitted attempts yet." : `No ${TARGET_LABEL[type.target].toLowerCase()} available.`}
      </p>}
    </>
  );
}

export default function ReportsPage() {
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const types = useQuery({ queryKey: ["report-types"], queryFn: () => api.get<ReportType[]>("/reports/types"), staleTime: Infinity });
  const code = params.get("report") ?? "";
  const target = params.get("target") ?? "";
  const type = types.data?.find((t) => t.code === code);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const ready = !!type && !!target;
  const previewQ = useQuery({
    queryKey: ["report", code, target],
    queryFn: () => api.get<ReportData>(`/reports/${code}/${target}`, { format: "json" }),
    enabled: ready && preview,
  });

  const select = (c: string) => { setPreview(false); setParams({ report: c }); };
  const setTarget = (id: string) => { setPreview(false); setParams(id ? { report: code, target: id } : { report: code }); };
  const get = async (fmt: "pdf" | "xlsx" | "csv") => {
    setBusy(fmt);
    try {
      await download(`/reports/${code}/${target}`, { format: fmt }, `${code}.${fmt}`);
      toast.success("Report downloaded.");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };

  const grouped = (types.data ?? []).reduce<Record<string, ReportType[]>>((acc, t) => ((acc[t.target] ??= []).push(t), acc), {});

  return (
    <>
      <PageHeader title="Reports" description="Generate print-friendly reports with school, teacher, class and reporting-period details. Download as PDF, Excel or CSV." />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,20rem)_1fr]">
        <Card title="Report type" className="h-fit">
          <QueryState query={types}>
            {() => (
              <div className="space-y-4">
                {Object.entries(grouped).map(([tgt, list]) => (
                  <div key={tgt}>
                    <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{TARGET_LABEL[tgt as ReportType["target"]]}</p>
                    <ul className="space-y-1">
                      {list.map((t) => (
                        <li key={t.code}>
                          <button type="button" onClick={() => select(t.code)} aria-pressed={t.code === code}
                            className={cn("w-full rounded-lg px-3 py-2 text-left text-sm transition", t.code === code ? "bg-brand-50 text-brand-900 ring-1 ring-brand-200" : "hover:bg-slate-50")}>
                            <span className="font-medium">{t.name}</span>
                            <span className="mt-0.5 block text-xs text-slate-500">{t.description}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </QueryState>
        </Card>

        <div className="min-w-0 space-y-5">
          {!type ? (
            <EmptyState icon={FileBarChart} title="Choose a report">Select a report type on the left, then choose what it is about.</EmptyState>
          ) : (
            <>
              <Card title={type.name} description={type.description}>
                <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
                  <TargetPicker key={type.target} type={type} value={target} onChange={setTarget} />
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" icon={Eye} disabled={!ready} onClick={() => setPreview(true)}>Preview</Button>
                    <Button variant="outline" icon={FileText} disabled={!ready} loading={busy === "pdf"} onClick={() => get("pdf")}>PDF</Button>
                    <Button variant="outline" icon={FileSpreadsheet} disabled={!ready} loading={busy === "xlsx"} onClick={() => get("xlsx")}>Excel</Button>
                    <Button variant="outline" icon={FileDown} disabled={!ready} loading={busy === "csv"} onClick={() => get("csv")}>CSV</Button>
                    {ready && <Link to={`/reports/view/${code}/${target}`} target="_blank" rel="noopener"><Button icon={ExternalLink}>Print view</Button></Link>}
                  </div>
                </div>
                {type.code === "learner" && <Alert tone="info" className="mt-4">Learner reports contain personal information. Share them only with the learner, their parent or guardian, and authorised school personnel (Data Privacy Act of 2012).</Alert>}
              </Card>
              {preview && ready && (
                <Card title="Preview">
                  {previewQ.isPending ? <Spinner label="Preparing report…" /> : previewQ.isError ? <Alert tone="error" title="Could not build the report">{errorMessage(previewQ.error)}</Alert>
                    : previewQ.data && <ReportDocument report={previewQ.data} maxRows={25} />}
                </Card>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
