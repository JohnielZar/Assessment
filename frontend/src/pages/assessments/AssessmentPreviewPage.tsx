import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { describeKey } from "@/components/exam/AnswerReview";
import { ResponseInput, type ExamQuestion } from "@/components/exam/ResponseInput";
import { Alert, Badge, Button, Checkbox, QueryState } from "@/components/ui";
import { api } from "@/lib/api";
import { ASSESSMENT_TYPES, QUESTION_TYPES, titleCase } from "@/lib/format";
import type { Assessment } from "@/lib/types";

type PreviewQuestion = ExamQuestion & { number: number; answer_key: Record<string, any>; explanation: string; correct_option_ids: number[]; competency: string | null; difficulty: string; cognitive_level: string };
interface Preview { assessment: Assessment; questions: PreviewQuestion[]; publish_problems: string[] }

/** Learner-view preview and print-friendly test paper. */
export default function AssessmentPreviewPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["assessment", id, "preview"], queryFn: () => api.get<Preview>(`/assessments/${id}/preview`) });
  const [showKey, setShowKey] = useState(false);
  const [answers, setAnswers] = useState<Record<number, unknown>>({});
  return (
    <div className="min-h-screen bg-slate-50 print:bg-white">
      <QueryState query={q}>
        {(d) => (
          <div className="mx-auto max-w-3xl p-4 print:max-w-none print:p-0">
            <div className="no-print mb-4 flex flex-wrap items-center justify-between gap-2">
              <Link to={`/assessments/${id}`} className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" /> Back to assessment</Link>
              <div className="flex items-center gap-3">
                <Checkbox label="Show answer key" checked={showKey} onChange={setShowKey} />
                <Button variant="outline" icon={Printer} onClick={() => window.print()}>Print</Button>
              </div>
            </div>
            {d.publish_problems.length > 0 && (
              <Alert className="no-print mb-4" tone="warning" title="Fix these before publishing">
                <ul className="list-disc pl-5">{d.publish_problems.map((p) => <li key={p}>{p}</li>)}</ul>
              </Alert>
            )}
            <div className="card p-6 print:border-0 print:shadow-none">
              <header className="border-b border-slate-200 pb-4 text-center">
                <p className="text-xs tracking-wide text-slate-500 uppercase">{ASSESSMENT_TYPES[d.assessment.assessment_type] ?? d.assessment.assessment_type}</p>
                <h1 className="mt-1 text-xl font-semibold text-slate-900">{d.assessment.title}</h1>
                <p className="text-sm text-slate-600">{[d.assessment.subject, d.assessment.grade_level, d.assessment.quarter ? `Quarter ${d.assessment.quarter}` : null].filter(Boolean).join(" · ")}</p>
                <p className="text-xs text-slate-500">{d.questions.length} items · {d.assessment.total_points} points{d.assessment.duration_minutes ? ` · ${d.assessment.duration_minutes} minutes` : ""}</p>
                <div className="mt-4 hidden grid-cols-2 gap-4 text-left text-sm print:grid">
                  <p>Name: ________________________________</p><p>Date: ____________________</p>
                  <p>Grade &amp; Section: _______________________</p><p>Score: ________ / {d.assessment.total_points}</p>
                </div>
              </header>
              {d.assessment.instructions && <p className="mt-4 text-sm whitespace-pre-line text-slate-700"><strong>Instructions:</strong> {d.assessment.instructions}</p>}
              <ol className="mt-5 space-y-6">
                {d.questions.map((x) => {
                  const options = x.options?.map((o, i) => ({ ...o, label: String.fromCharCode(65 + i), is_correct: x.correct_option_ids.includes(o.id) }));
                  const key = describeKey({ options, answer_key: x.answer_key, question_type: x.question_type });
                  return (
                    <li key={x.id} className="break-inside-avoid">
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-sm text-slate-900"><span className="font-semibold">{x.number}.</span> <span className="whitespace-pre-line">{x.stem}</span></p>
                        <span className="shrink-0 text-xs text-slate-500">({x.points} pt{x.points === 1 ? "" : "s"})</span>
                      </div>
                      {x.image_url && <img src={x.image_url} alt="" className="mt-2 max-h-60 rounded border border-slate-200" />}
                      <div className="mt-2 print:hidden"><ResponseInput q={{ ...x, options }} value={answers[x.id] ?? null} onChange={(v) => setAnswers({ ...answers, [x.id]: v })} /></div>
                      <div className="mt-2 hidden text-sm print:block">
                        {options?.length ? <ol className="space-y-1 pl-4">{options.map((o) => <li key={o.id}>{o.label}. {o.text}</li>)}</ol>
                          : x.response_kind === "matching" ? <table><tbody>{(x.left_items ?? []).map((l, i) => <tr key={i}><td className="pr-6">____ {i + 1}. {l}</td><td>{String.fromCharCode(97 + i)}. {x.right_choices?.[i]}</td></tr>)}{(x.right_choices ?? []).slice((x.left_items ?? []).length).map((r, i) => <tr key={`x${i}`}><td /><td>{String.fromCharCode(97 + (x.left_items ?? []).length + i)}. {r}</td></tr>)}</tbody></table>
                          : x.response_kind === "true_false" ? <p>________ True / False</p>
                          : x.response_kind === "long_text" ? <div className="h-32 border-b border-slate-300" /> : <p>Answer: ______________________________</p>}
                      </div>
                      {showKey && (
                        <div className="mt-2 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-900">
                          <p><strong>Key:</strong> {key ?? "Scored with rubric"}</p>
                          {x.explanation && <p className="mt-1 text-emerald-800">{x.explanation}</p>}
                          <p className="mt-1 flex flex-wrap gap-1 print:hidden">
                            <Badge>{QUESTION_TYPES[x.question_type]}</Badge><Badge>{titleCase(x.difficulty)}</Badge><Badge>{titleCase(x.cognitive_level)}</Badge>{x.competency && <Badge tone="blue">{x.competency}</Badge>}
                          </p>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        )}
      </QueryState>
    </div>
  );
}
