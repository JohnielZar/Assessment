import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileDown, Printer } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ReportDocument, type ReportData } from "@/components/reports/ReportDocument";
import { Button, QueryState, useToast } from "@/components/ui";
import { api, download } from "@/lib/api";

export default function ReportViewPage() {
  const { report = "", targetId = "" } = useParams();
  const toast = useToast();
  const q = useQuery({ queryKey: ["report", report, targetId], queryFn: () => api.get<ReportData>(`/reports/${report}/${targetId}`, { format: "json" }) });
  const get = (fmt: string) => download(`/reports/${report}/${targetId}`, { format: fmt }, `${report}.${fmt}`).catch((e) => toast.error(e));
  return (
    <div className="min-h-screen bg-slate-100 print:bg-white">
      <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2 print:hidden">
        <Link to={`/reports?report=${report}&target=${targetId}`} className="inline-flex items-center gap-1 text-sm text-brand-800 hover:underline"><ArrowLeft className="size-4" /> Back to reports</Link>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" icon={FileDown} onClick={() => get("pdf")}>PDF</Button>
          <Button variant="outline" size="sm" icon={FileDown} onClick={() => get("xlsx")}>Excel</Button>
          <Button variant="outline" size="sm" icon={FileDown} onClick={() => get("csv")}>CSV</Button>
          <Button size="sm" icon={Printer} onClick={() => window.print()}>Print</Button>
        </div>
      </div>
      <main className="mx-auto my-6 max-w-5xl rounded-lg bg-white p-6 shadow-sm sm:p-10 print:m-0 print:max-w-none print:p-0 print:shadow-none">
        <QueryState query={q} loadingLabel="Preparing report…">{(r) => <ReportDocument report={r} />}</QueryState>
      </main>
    </div>
  );
}
