export interface ReportData {
  title: string;
  meta: Record<string, string | number | null>;
  notes: string[];
  sections: { heading: string; columns: string[]; rows: (string | number | boolean | null)[][]; note: string | null }[];
}

function cell(v: string | number | boolean | null): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "number" && !Number.isInteger(v)) return String(Math.round(v * 1000) / 1000);
  return String(v);
}

/** Print-friendly rendering of a report returned by GET /reports/{code}/{id}?format=json. */
export function ReportDocument({ report, maxRows }: { report: ReportData; maxRows?: number }) {
  const meta = Object.entries(report.meta).filter(([, v]) => v !== null && v !== "");
  return (
    <article className="report-doc text-slate-900">
      <header className="border-b-2 border-brand-900 pb-3">
        <p className="text-xs font-semibold uppercase tracking-wide text-brand-800">ASSESSIFY · Assessment and Learning Analytics</p>
        <h2 className="mt-1 text-xl font-semibold">{report.title}</h2>
        {meta.length > 0 && (
          <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
            {meta.map(([k, v]) => (
              <div key={k} className="flex gap-2"><dt className="min-w-32 text-slate-500">{k}</dt><dd className="font-medium">{cell(v)}</dd></div>
            ))}
          </dl>
        )}
      </header>
      {report.sections.map((s) => {
        const rows = maxRows ? s.rows.slice(0, maxRows) : s.rows;
        return (
          <section key={s.heading} className="mt-5 break-inside-avoid-page">
            <h3 className="mb-2 text-sm font-semibold text-brand-900">{s.heading}</h3>
            {s.rows.length ? (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-xs">
                  <thead>
                    <tr>{s.columns.map((c) => <th key={c} className="border border-slate-300 bg-slate-100 px-2 py-1 text-left font-semibold">{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} className="even:bg-slate-50">{r.map((v, j) => <td key={j} className="border border-slate-300 px-2 py-1 align-top">{cell(v)}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="text-sm text-slate-500">No data.</p>}
            {maxRows && s.rows.length > maxRows && <p className="mt-1 text-xs text-slate-500">Showing {maxRows} of {s.rows.length} rows. Download or open the print view for the full report.</p>}
            {s.note && <p className="mt-1 text-xs text-slate-600">{s.note}</p>}
          </section>
        );
      })}
      {report.notes.length > 0 && (
        <footer className="mt-6 border-t border-slate-300 pt-2 text-xs text-slate-600">
          {report.notes.map((n) => <p key={n} className="mt-1">{n}</p>)}
        </footer>
      )}
    </article>
  );
}
