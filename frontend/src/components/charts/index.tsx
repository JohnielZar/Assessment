import { BarChart3, Table2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { cn } from "@/components/ui";

/** Validated categorical palette (fixed order) and reserved status colours. */
export const SERIES = ["#257de0", "#f47230", "#00b894"] as const;
export const STATUS = { good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d", neutral: "#94a3b8" } as const;
const GRID = "#e2e8f0";
const AXIS = { fontSize: 11, fill: "#64748b" };

export function levelColor(level: string | null | undefined): string {
  if (level === "Mastered") return STATUS.good;
  if (level === "Developing") return STATUS.warning;
  if (level === "Needs additional support") return STATUS.serious;
  return STATUS.neutral;
}

function TipBox({ title, rows }: { title?: ReactNode; rows: [string, ReactNode][] }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      {title && <p className="mb-1 max-w-64 font-medium text-slate-900">{title}</p>}
      {rows.map(([k, v]) => (
        <p key={k} className="text-slate-600">
          {k}: <span className="font-medium text-slate-900 tabular-nums">{v}</span>
        </p>
      ))}
    </div>
  );
}

/** Chart container with a chart/table toggle so every chart has an accessible table view. */
export function ChartFrame({ title, description, table, children, height = 240, actions }: {
  title: string; description?: ReactNode; table: ReactNode; children: ReactNode; height?: number; actions?: ReactNode;
}) {
  const [view, setView] = useState<"chart" | "table">("chart");
  return (
    <section className="card">
      <header className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
        </div>
        <div className="flex items-center gap-2 no-print">
          {actions}
          <div className="flex rounded-lg border border-slate-200 p-0.5" role="group" aria-label="Display mode">
            {(["chart", "table"] as const).map((v) => (
              <button key={v} type="button" onClick={() => setView(v)} aria-pressed={view === v} title={v === "chart" ? "Chart view" : "Table view"}
                className={cn("rounded-md p-1 text-slate-500", view === v && "bg-brand-50 text-brand-900")}>
                {v === "chart" ? <BarChart3 className="size-4" /> : <Table2 className="size-4" />}
                <span className="sr-only">{v} view</span>
              </button>
            ))}
          </div>
        </div>
      </header>
      <div className="p-4">{view === "chart" ? <div style={{ height }}>{children}</div> : table}</div>
    </section>
  );
}

export function SimpleTable({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  return (
    <div className="max-h-72 overflow-auto">
      <table className="table-base">
        <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

/** Vertical bars for one series (counts per bin/category). */
export function Bars({ data, x, y, yLabel = "Count", colors, yMax }: {
  data: Record<string, any>[]; x: string; y: string; yLabel?: string; colors?: string[]; yMax?: number;
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="18%">
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey={x} tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} interval={0} />
        <YAxis tick={AXIS} tickLine={false} axisLine={false} allowDecimals={false} domain={yMax ? [0, yMax] : undefined} />
        <Tooltip cursor={{ fill: "#f1f5f9" }} content={({ active, payload }) =>
          active && payload?.length ? <TipBox title={String(payload[0].payload[x])} rows={[[yLabel, payload[0].value as number]]} /> : null} />
        <Bar dataKey={y} radius={[4, 4, 0, 0]} maxBarSize={56} fill={SERIES[0]}>
          {colors && data.map((_, i) => <Cell key={i} fill={colors[i] ?? SERIES[0]} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Horizontal percentage bars (e.g. competency mastery), coloured by status with a threshold line. */
export function PercentBars({ data, label, value, threshold, colorOf }: {
  data: Record<string, any>[]; label: string; value: string; threshold?: number; colorOf?: (row: Record<string, any>) => string;
}) {
  const h = Math.max(120, data.length * 34 + 30);
  return (
    <div style={{ height: h }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 24, left: 4, bottom: 0 }} barCategoryGap="22%">
          <CartesianGrid horizontal={false} stroke={GRID} />
          <XAxis type="number" domain={[0, 100]} tick={AXIS} tickLine={false} axisLine={false} unit="%" />
          <YAxis type="category" dataKey={label} width={170} tick={{ ...AXIS, width: 165 } as any} tickLine={false} axisLine={false}
            tickFormatter={(v: string) => (v.length > 28 ? `${v.slice(0, 27)}…` : v)} />
          <Tooltip cursor={{ fill: "#f1f5f9" }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const row = payload[0].payload;
            return <TipBox title={row[label]} rows={[["Mean score", `${Number(row[value]).toFixed(1)}%`], ...(row.level ? [["Level", row.level] as [string, string]] : [])]} />;
          }} />
          {threshold !== undefined && <ReferenceLine x={threshold} stroke="#475569" strokeDasharray="4 3" label={{ value: `${threshold}%`, fontSize: 10, fill: "#475569", position: "top" }} />}
          <Bar dataKey={value} radius={[0, 4, 4, 0]} maxBarSize={20}>
            {data.map((row, i) => <Cell key={i} fill={colorOf ? colorOf(row) : SERIES[0]} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Single-series trend line over time (percentages). */
export function TrendLine({ data, x, y, threshold }: { data: Record<string, any>[]; x: string; y: string; threshold?: number }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey={x} tick={AXIS} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis domain={[0, 100]} tick={AXIS} tickLine={false} axisLine={false} unit="%" />
        {threshold !== undefined && <ReferenceLine y={threshold} stroke="#475569" strokeDasharray="4 3" />}
        <Tooltip content={({ active, payload }) => {
          if (!active || !payload?.length) return null;
          const row = payload[0].payload;
          return <TipBox title={row.title ?? row[x]} rows={[["Score", `${Number(row[y]).toFixed(1)}%`]]} />;
        }} />
        <Line type="monotone" dataKey={y} stroke={SERIES[0]} strokeWidth={2} dot={{ r: 4, fill: SERIES[0], stroke: "#fff", strokeWidth: 2 }} activeDot={{ r: 5 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}

const REC_COLORS: Record<string, string> = { retain: STATUS.good, revise: STATUS.warning, reject: STATUS.critical, insufficient_data: STATUS.neutral };

/** Item map: difficulty index (x) vs discrimination index (y), coloured by recommendation. */
export function ItemMap({ items }: { items: { order: number; difficulty_index: number | null; discrimination_index: number | null; recommendation: string; stem: string }[] }) {
  const pts = items.filter((i) => i.difficulty_index !== null && i.discrimination_index !== null);
  const groups = ["retain", "revise", "reject"].map((r) => ({ r, data: pts.filter((p) => p.recommendation === r) }));
  return (
    <div className="flex h-full flex-col">
      <div className="mb-1 flex flex-wrap gap-3 text-xs text-slate-600">
        {groups.map((g) => (
          <span key={g.r} className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-full" style={{ background: REC_COLORS[g.r] }} aria-hidden />
            {g.r.charAt(0).toUpperCase() + g.r.slice(1)} ({g.data.length})
          </span>
        ))}
      </div>
      <div className="min-h-0 flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 8, right: 16, left: -8, bottom: 14 }}>
            <CartesianGrid stroke={GRID} />
            <XAxis type="number" dataKey="difficulty_index" name="Difficulty" domain={[0, 1]} tick={AXIS} tickLine={false}
              label={{ value: "Difficulty index (p)", position: "insideBottom", offset: -8, fontSize: 11, fill: "#64748b" }} />
            <YAxis type="number" dataKey="discrimination_index" name="Discrimination" domain={[-1, 1]} tick={AXIS} tickLine={false}
              label={{ value: "Discrimination (D)", angle: -90, position: "insideLeft", offset: 18, fontSize: 11, fill: "#64748b" }} />
            <ZAxis range={[70, 70]} />
            <ReferenceLine y={0.2} stroke="#94a3b8" strokeDasharray="4 3" />
            <ReferenceLine y={0} stroke="#475569" />
            <Tooltip cursor={{ strokeDasharray: "3 3" }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload;
              return <TipBox title={`Item ${p.order}: ${p.stem.slice(0, 80)}`} rows={[["p", p.difficulty_index.toFixed(2)], ["D", p.discrimination_index.toFixed(2)], ["Decision", p.recommendation]]} />;
            }} />
            {groups.map((g) => (
              <Scatter key={g.r} data={g.data} fill={REC_COLORS[g.r]} stroke="#fff" strokeWidth={2} />
            ))}
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
