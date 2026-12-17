import { useQuery } from "@tanstack/react-query";
import { BarChart3, ChevronDown, ChevronRight, Download, Info } from "lucide-react";
import { Fragment, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Bars, ChartFrame, ItemMap, levelColor, PercentBars, SimpleTable, STATUS } from "@/components/charts";
import { Alert, Badge, Card, EmptyState, PageHeader, QueryState, Select, StatCard, useToast, Button } from "@/components/ui";
import { api, download } from "@/lib/api";
import { fmtDate, fmtNum, fmtPct, QUESTION_TYPES, titleCase } from "@/lib/format";
import type { Assessment } from "@/lib/types";

interface Distractor { option_id: number; label: string; text: string; is_correct: boolean; count: number; percent: number; upper: number; lower: number; flags: string[] }
interface ItemRow {
  order: number; question_id: number; question_type: string; stem: string; competency: string | null; cognitive_level: string; intended_difficulty: string;
  n_examinees: number; n_correct: number; n_omitted: number; n_pending: number; difficulty_index: number | null; difficulty_label: string | null;
  discrimination_index: number | null; discrimination_label: string | null; upper_group_size: number; lower_group_size: number; upper_correct: number; lower_correct: number;
  distractors: Distractor[] | null; flags: string[]; recommendation: string;
}
interface Analysis {
  assessment_id: number; title: string; computed_at: string;
  summary: {
    n_examinees: number; group_size: number; group_fraction: number; max_score: number;
    raw_scores: { mean: number; median: number; max: number; min: number; sd: number } | null; percent_scores: { mean: number; median: number; max: number; min: number; sd: number } | null;
    mps: number | null; passing_percentage: number; passed: number; pass_rate: number | null; score_distribution: { range: string; count: number }[];
    difficulty_distribution: Record<string, number>; discrimination_distribution: Record<string, number>; distractor_effectiveness: number | null; kr20: number | null; kr20_note?: string; reliable: boolean;
  };
  items: ItemRow[]; warnings: string[]; thresholds: Record<string, number | boolean>; method: string;
}
interface CompetencyResult { competencies: { competency_id: number; description: string; code: string | null; learners: number; percentage: number; level: string }[] }

const FLAG_LABELS: Record<string, string> = {
  negative_discrimination: "Negative discrimination – check the key",
  very_easy: "Very easy (p ≥ 0.95)",
  very_difficult: "Very difficult (p ≤ 0.10)",
  pending_grading: "Some responses still being graded",
  score_based: "Partial-credit item: p uses mean proportion of points",
  no_responses: "No responses",
};
const DIST_FLAG: Record<string, string> = { non_functioning: "Non-functioning", attracts_upper_group: "Attracts upper group", most_common_incorrect: "Most common wrong answer", chosen_as_often_as_key: "Chosen as often as the key" };
const REC_TONE = { retain: "green", revise: "amber", reject: "red", insufficient_data: "slate" } as const;
const DIFF_COLORS: Record<string, string> = { Easy: STATUS.good, Moderate: "#257de0", Difficult: STATUS.serious, "Not computed": STATUS.neutral };
const DISC_COLORS: Record<string, string> = { "Very good": STATUS.good, Good: "#58b96a", Fair: STATUS.warning, Poor: STATUS.serious, Negative: STATUS.critical, "Not computed": STATUS.neutral };

export default function ItemAnalysisPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const assessments = useQuery({ queryKey: ["assessments", "analysable"], queryFn: () => api.get<Assessment[]>("/assessments") });
  const choices = (assessments.data ?? []).filter((a) => a.attempt_count > 0);
  const q = useQuery({ queryKey: ["item-analysis", id], queryFn: () => api.get<Analysis>(`/analytics/item-analysis/${id}`), enabled: !!id });
  const comp = useQuery({ queryKey: ["item-analysis", id, "competencies"], queryFn: () => api.get<CompetencyResult>(`/analytics/assessments/${id}/competencies`), enabled: !!id });
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState("");

  return (
    <>
      <PageHeader title="Item analysis" description="Psychometric quality of each item: difficulty index, discrimination index and distractor analysis, with overall test statistics."
        actions={<>
          <Select aria-label="Assessment" placeholder={choices.length ? "Select an assessment" : "No assessments with submissions"} options={choices.map((a) => ({ value: a.id, label: `${a.title} (${a.attempt_count})` }))}
            value={id ?? ""} onChange={(e) => navigate(e.target.value ? `/item-analysis/${e.target.value}` : "/item-analysis")} />
          {id && (["pdf", "xlsx", "csv"] as const).map((f) => <Button key={f} variant="outline" size="sm" icon={Download} onClick={() => download(`/reports/item_analysis/${id}`, { format: f }, `item-analysis.${f}`).catch(toast.error)}>{f.toUpperCase()}</Button>)}
        </>} />
      {!id ? (
        <EmptyState icon={BarChart3} title="Choose an assessment to analyse">Item analysis needs submitted attempts. Statistics become more trustworthy with at least 30 examinees.</EmptyState>
      ) : (
        <QueryState query={q}>
          {(d) => {
            const s = d.summary;
            const items = d.items.filter((i) => !filter || i.recommendation === filter);
            return (
              <div className="space-y-5">
                {d.warnings.length > 0 && (
                  <Alert tone="warning" title={s.reliable ? "Read these results with care" : "Interpret with caution: results are not reliable"}>
                    <ul className="list-disc pl-5">{d.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
                  </Alert>
                )}
                <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
                  <StatCard label="Examinees" value={s.n_examinees} hint={`Upper/lower groups: ${s.group_size} each (${Math.round(s.group_fraction * 100)}%)`} />
                  <StatCard label="Mean (MPS)" value={fmtPct(s.mps)} tone="violet" hint={s.raw_scores ? `Raw mean ${fmtNum(s.raw_scores.mean)} / ${s.max_score}` : undefined} />
                  <StatCard label="Median" value={s.percent_scores ? fmtPct(s.percent_scores.median) : "-"} tone="slate" hint={s.raw_scores ? `Raw ${fmtNum(s.raw_scores.median)}` : undefined} />
                  <StatCard label="Std. deviation" value={s.percent_scores ? fmtNum(s.percent_scores.sd, 1) : "-"} tone="slate" hint={s.raw_scores ? `Raw ${fmtNum(s.raw_scores.sd)}` : undefined} />
                  <StatCard label="Highest / lowest" value={s.percent_scores ? `${fmtNum(s.percent_scores.max, 0)} / ${fmtNum(s.percent_scores.min, 0)}` : "-"} tone="slate" hint="Percent scores" />
                  <StatCard label="Passing rate" value={fmtPct(s.pass_rate)} tone="green" hint={`${s.passed} passed at ${s.passing_percentage}%`} />
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="card flex items-start gap-3 p-4 text-sm">
                    <Info className="mt-0.5 size-4 shrink-0 text-brand-700" />
                    <div>
                      <p><strong>Reliability (KR-20):</strong> {s.kr20 !== null ? fmtNum(s.kr20, 2) : "not computed"}</p>
                      {s.kr20_note && <p className="text-xs text-slate-500">{s.kr20_note}</p>}
                      <p className="mt-1"><strong>Distractor effectiveness:</strong> {s.distractor_effectiveness !== null ? `${fmtNum(s.distractor_effectiveness, 1)}% of distractors are functioning` : s.n_examinees < Number(d.thresholds.min_examinees_any) ? "not computed (too few examinees)" : "no multiple-choice items"}</p>
                    </div>
                  </div>
                  <div className="card p-4 text-xs text-slate-600">
                    <p className="font-medium text-slate-800">Method</p>
                    <p className="mt-1">{d.method}</p>
                    <p className="mt-1">Difficulty p = correct ÷ valid responses (Easy ≥ {d.thresholds.difficulty_easy_min}, Difficult ≤ {d.thresholds.difficulty_difficult_max}). Discrimination D = p(upper) − p(lower) (Very good ≥ {d.thresholds.discrimination_very_good_min}, Good ≥ {d.thresholds.discrimination_good_min}, Fair ≥ {d.thresholds.discrimination_fair_min}). Computed {fmtDate(d.computed_at, true)}.</p>
                  </div>
                </div>

                <div className="grid gap-5 lg:grid-cols-2">
                  <ChartFrame title="Score distribution" description="Number of examinees per percent-score band" table={<SimpleTable head={["Range", "Examinees"]} rows={s.score_distribution.map((r) => [r.range, r.count])} />}>
                    <Bars data={s.score_distribution} x="range" y="count" yLabel="Examinees" />
                  </ChartFrame>
                  <ChartFrame title="Item map" description="Each dot is an item. Good items sit in the middle band of difficulty with D above the dashed 0.20 line." height={280}
                    table={<SimpleTable head={["Item", "p", "D", "Decision"]} rows={d.items.map((i) => [i.order, fmtNum(i.difficulty_index), fmtNum(i.discrimination_index), i.recommendation])} />}>
                    <ItemMap items={d.items} />
                  </ChartFrame>
                  <ChartFrame title="Item difficulty distribution" table={<SimpleTable head={["Difficulty", "Items"]} rows={Object.entries(s.difficulty_distribution).map(([k, v]) => [k, v])} />}>
                    <Bars data={Object.entries(s.difficulty_distribution).map(([k, v]) => ({ k, v }))} x="k" y="v" yLabel="Items" colors={Object.keys(s.difficulty_distribution).map((k) => DIFF_COLORS[k] ?? STATUS.neutral)} />
                  </ChartFrame>
                  <ChartFrame title="Item discrimination distribution" table={<SimpleTable head={["Discrimination", "Items"]} rows={Object.entries(s.discrimination_distribution).map(([k, v]) => [k, v])} />}>
                    <Bars data={Object.entries(s.discrimination_distribution).map(([k, v]) => ({ k, v }))} x="k" y="v" yLabel="Items" colors={Object.keys(s.discrimination_distribution).map((k) => DISC_COLORS[k] ?? STATUS.neutral)} />
                  </ChartFrame>
                </div>

                {comp.data && comp.data.competencies.length > 0 && (
                  <ChartFrame title="Competency performance on this assessment" height={Math.max(140, comp.data.competencies.length * 34 + 30)}
                    table={<SimpleTable head={["Competency", "Learners", "Mean %", "Level"]} rows={comp.data.competencies.map((c) => [c.code ? `${c.code} – ${c.description}` : c.description, c.learners, fmtPct(c.percentage), c.level])} />}>
                    <PercentBars data={comp.data.competencies} label="description" value="percentage" threshold={75} colorOf={(r) => levelColor(r.level)} />
                  </ChartFrame>
                )}

                <Card title="Item statistics" description="Click a multiple-choice item to see its distractor analysis."
                  actions={<Select aria-label="Filter by decision" placeholder="All decisions" options={["retain", "revise", "reject", "insufficient_data"].map((r) => ({ value: r, label: titleCase(r) }))} value={filter} onChange={(e) => setFilter(e.target.value)} />}>
                  <div className="overflow-x-auto">
                    <table className="table-base">
                      <thead><tr><th>#</th><th>Item</th><th>N</th><th>Correct</th><th>p</th><th>Difficulty</th><th>D</th><th>Discrimination</th><th>Decision</th></tr></thead>
                      <tbody>
                        {items.map((i) => {
                          const expandable = (i.distractors?.length ?? 0) > 0;
                          const isOpen = open.has(i.question_id);
                          return (
                            <Fragment key={i.question_id}>
                              <tr className={expandable ? "cursor-pointer" : undefined} onClick={() => { if (!expandable) return; const n = new Set(open); if (isOpen) n.delete(i.question_id); else n.add(i.question_id); setOpen(n); }}>
                                <td className="text-slate-500">{expandable ? (isOpen ? <ChevronDown className="inline size-4" /> : <ChevronRight className="inline size-4" />) : null}{i.order}</td>
                                <td className="max-w-md">
                                  <p className="line-clamp-2 text-sm">{i.stem}</p>
                                  <p className="text-xs text-slate-500">{QUESTION_TYPES[i.question_type]} · {titleCase(i.cognitive_level)} · intended {i.intended_difficulty}{i.competency ? ` · ${i.competency}` : ""}</p>
                                  {i.flags.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{i.flags.map((f) => <Badge key={f} tone={f === "negative_discrimination" ? "red" : "amber"}>{FLAG_LABELS[f] ?? titleCase(f)}</Badge>)}</div>}
                                </td>
                                <td className="tabular-nums">{i.n_examinees}{i.n_pending ? <span className="block text-xs text-amber-700">{i.n_pending} pending</span> : null}</td>
                                <td className="tabular-nums">{i.n_correct}</td>
                                <td className="font-semibold tabular-nums">{fmtNum(i.difficulty_index)}</td>
                                <td>{i.difficulty_label ?? "-"}</td>
                                <td className="font-semibold tabular-nums">{fmtNum(i.discrimination_index)}<span className="block text-[10px] font-normal text-slate-500">U {i.upper_correct}/{i.upper_group_size} · L {i.lower_correct}/{i.lower_group_size}</span></td>
                                <td>{i.discrimination_label ?? "-"}</td>
                                <td><Badge tone={REC_TONE[i.recommendation as keyof typeof REC_TONE] ?? "slate"}>{titleCase(i.recommendation)}</Badge></td>
                              </tr>
                              {isOpen && (
                                <tr>
                                  <td />
                                  <td colSpan={8} className="bg-slate-50">
                                    <table className="w-full text-xs">
                                      <thead><tr className="text-left text-slate-500"><th className="py-1">Option</th><th>Chosen</th><th>%</th><th>Upper</th><th>Lower</th><th className="w-40">Share</th><th>Notes</th></tr></thead>
                                      <tbody>
                                        {(i.distractors ?? []).map((o) => (
                                          <tr key={o.option_id} className={o.is_correct ? "font-semibold text-emerald-800" : ""}>
                                            <td className="py-1 pr-2">{o.label}. {o.text}{o.is_correct && " (key)"}</td>
                                            <td className="tabular-nums">{o.count}</td>
                                            <td className="tabular-nums">{fmtNum(o.percent, 1)}</td>
                                            <td className="tabular-nums">{o.upper}</td>
                                            <td className="tabular-nums">{o.lower}</td>
                                            <td><div className="h-2 rounded-full bg-slate-200"><div className="h-2 rounded-full" style={{ width: `${Math.min(100, o.percent)}%`, background: o.is_correct ? STATUS.good : o.flags.includes("non_functioning") ? STATUS.neutral : "#257de0" }} /></div></td>
                                            <td className="space-x-1">{o.flags.map((f) => <Badge key={f} tone={f === "attracts_upper_group" || f === "chosen_as_often_as_key" ? "red" : "amber"}>{DIST_FLAG[f] ?? f}</Badge>)}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                    <p className="mt-1 text-[11px] text-slate-500">A distractor chosen by fewer than {String(d.thresholds.nonfunctional_distractor_pct)}% of examinees is non-functioning; one chosen more by the upper group than the lower group may be ambiguous or a second correct answer.</p>
                                  </td>
                                </tr>
                              )}
                            </Fragment>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <p className="mt-3 text-xs text-slate-500">Decisions are suggestions for teacher judgment: <strong>retain</strong> items that work well, <strong>revise</strong> items with weak discrimination or poor distractors, and <strong>reject</strong> or re-key items with negative discrimination.</p>
                </Card>
              </div>
            );
          }}
        </QueryState>
      )}
    </>
  );
}
