import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { AnswerReviewItem, type ReviewQuestion } from "@/components/exam/AnswerReview";
import { Alert, Badge, Card, PageHeader, ProgressBar, QueryState } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, fmtPct } from "@/lib/format";

interface ResultDetail {
  attempt_id: number;
  title: string;
  status: string;
  submitted_at: string | null;
  result: { total_score: number; max_score: number; percentage: number; passed: boolean; pending_items: number; is_final: boolean; teacher_feedback: string | null } | null;
  competencies: { competency_id: number | null; description: string; score: number; max_score: number; percentage: number; items: number }[];
  questions: ReviewQuestion[];
  visible: boolean;
}

export default function StudentResultDetail() {
  const { attemptId } = useParams();
  const q = useQuery({ queryKey: ["student", "result", attemptId], queryFn: () => api.get<ResultDetail>(`/student/results/${attemptId}`) });
  return (
    <QueryState query={q}>
      {(d) => (
        <>
          <PageHeader title={d.title} description={`Submitted ${fmtDate(d.submitted_at, true)}`}
            back={<Link to="/student/results" className="mb-2 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> My results</Link>} />
          {d.result && (
            <div className="grid gap-4 md:grid-cols-3">
              <Card title="Score">
                <p className="text-3xl font-semibold text-slate-900 tabular-nums">{d.result.total_score} / {d.result.max_score}</p>
                <p className="text-sm text-slate-600">{fmtPct(d.result.percentage)}</p>
                <div className="mt-2">{d.result.passed ? <Badge tone="green">Passed</Badge> : <Badge tone="orange">Below passing score</Badge>}</div>
                {!d.result.is_final && <Alert className="mt-3" tone="warning">{d.result.pending_items} item(s) are still being checked by your teacher. Your score may change.</Alert>}
              </Card>
              <Card title="Teacher feedback" className="md:col-span-2">
                <p className="text-sm whitespace-pre-line text-slate-700">{d.result.teacher_feedback || "No overall feedback was given for this examination."}</p>
              </Card>
            </div>
          )}
          {d.competencies.length > 0 && (
            <Card className="mt-4" title="Performance by learning competency">
              <ul className="space-y-3">
                {d.competencies.map((c) => (
                  <li key={c.competency_id ?? c.description}>
                    <div className="mb-1 flex justify-between gap-2 text-sm"><span className="text-slate-700">{c.description}</span><span className="shrink-0 tabular-nums text-slate-600">{c.score}/{c.max_score} · {fmtPct(c.percentage)}</span></div>
                    <ProgressBar value={c.percentage} tone={c.percentage >= 75 ? "green" : c.percentage >= 50 ? "amber" : "orange"} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <h2 className="mt-6 mb-3 text-sm font-semibold text-slate-900">Answer review</h2>
          <ol className="space-y-3">{d.questions.map((x) => <AnswerReviewItem key={x.question_id} q={x} />)}</ol>
        </>
      )}
    </QueryState>
  );
}
