import { useMutation, useQuery } from "@tanstack/react-query";
import { Bot, ClipboardCopy, ListChecks, Send, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Markdown } from "@/components/Markdown";
import { Alert, Badge, Button, Card, Checkbox, EmptyState, Input, PageHeader, Select, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { titleCase } from "@/lib/format";
import { opts, useClasses, useCompetencies, useGradeLevels, useSubjects } from "@/lib/hooks";
import type { Assessment, Page, Question } from "@/lib/types";
import { handOffToGenerator, type GenItem } from "./generatorStore";

type Need = "competency" | "question" | "assessment" | "class" | "message" | "points" | "count";
/** Which context each assistant task uses. The first entry is required. */
const NEEDS: Record<string, { needs: Need[]; required?: Need; hint: string }> = {
  generate_quiz: { needs: ["competency", "count", "message"], hint: "Choose a competency (or describe it in the request) and how many items to draft." },
  generate_exam: { needs: ["competency", "count", "message"], hint: "Drafts a mixed examination: multiple choice, true or false, identification and essay." },
  hots_questions: { needs: ["competency", "count", "message"], hint: "Drafts higher-order (analyze, evaluate, create) and situational items." },
  question_variations: { needs: ["question", "count"], required: "question", hint: "Creates parallel versions of a question from your bank." },
  improve_question: { needs: ["question", "message"], required: "question", hint: "Reviews an item against item-writing guidelines and suggests fixes." },
  create_distractors: { needs: ["question"], required: "question", hint: "Suggests plausible distractors based on common misconceptions." },
  answer_explanation: { needs: ["question"], required: "question", hint: "Writes a learner-friendly explanation of the correct answer." },
  remediation_activities: { needs: ["competency", "class", "message"], hint: "Suggests remediation activities for a competency or for your class's weakest competencies." },
  enrichment_activities: { needs: ["competency", "class", "message"], hint: "Suggests enrichment activities for learners who have mastered a competency." },
  create_rubric: { needs: ["message", "points"], hint: "Describe the task (essay, problem solving, performance task) and the total points." },
  analyze_results: { needs: ["assessment", "message"], required: "assessment", hint: "Summarizes test quality and learner results using item analysis." },
  suggest_interventions: { needs: ["class", "message"], required: "class", hint: "Suggests competency-based interventions from your class's mastery data." },
  ask: { needs: ["message", "competency", "class"], required: "message", hint: "Ask any assessment or teaching question." },
};

interface AssistantResult {
  task: string; title: string; content?: string; items?: GenItem[]; rubric?: { name: string; max_points: number }[];
  used_ai: boolean; provider: string; privacy_note: string;
}
interface Turn { id: number; request: string; taskLabel: string; context: Record<string, number | null>; result: AssistantResult }

const HISTORY = "assessify-assistant";

export default function AssistantPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const classes = useClasses();
  const [task, setTask] = useState(params.get("task") ?? "generate_quiz");
  const [ctx, setCtx] = useState({
    subject_id: "", grade_level_id: "", competency_id: "", class_id: params.get("class") ?? "", assessment_id: params.get("assessment") ?? "",
    question_id: params.get("question") ?? "", count: "5", points: "10",
  });
  const [message, setMessage] = useState("");
  const [qSearch, setQSearch] = useState("");
  const [templateOnly, setTemplateOnly] = useState(false);
  const [error, setError] = useState<string>();
  const [history, setHistory] = useState<Turn[]>(() => { try { return JSON.parse(sessionStorage.getItem(HISTORY) ?? "[]"); } catch { return []; } });
  useEffect(() => { sessionStorage.setItem(HISTORY, JSON.stringify(history.slice(0, 10))); }, [history]);

  const tasks = useQuery({
    queryKey: ["assistant-tasks", ctx.assessment_id, ctx.class_id],
    queryFn: () => api.get<{ tasks: { task: string; label: string }[]; suggestions: { task: string; label: string }[] }>("/ai/assistant/tasks", { assessment_id: ctx.assessment_id || undefined, class_id: ctx.class_id || undefined }),
  });
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<{ provider: string; ai_available: boolean; message: string }>("/ai/status") });
  const comps = useCompetencies({ subject_id: ctx.subject_id, grade_level_id: ctx.grade_level_id });
  const assessments = useQuery({ queryKey: ["assessments", "all"], queryFn: () => api.get<Assessment[]>("/assessments") });
  const questions = useQuery({
    queryKey: ["questions", "assistant", qSearch, ctx.subject_id],
    queryFn: () => api.get<Page<Question>>("/questions", { q: qSearch || undefined, subject_id: ctx.subject_id || undefined, page_size: 50 }),
    enabled: NEEDS[task]?.needs.includes("question"),
  });

  const spec = NEEDS[task] ?? NEEDS.ask;
  const taskLabel = tasks.data?.tasks.find((t) => t.task === task)?.label ?? titleCase(task);
  const has = (n: Need) => spec.needs.includes(n);
  const num = (v: string) => (v ? Number(v) : null);

  const run = useMutation({
    mutationFn: () => api.post<AssistantResult>("/ai/assistant", {
      task, message: message.trim(),
      question_id: has("question") ? num(ctx.question_id) : null,
      assessment_id: has("assessment") ? num(ctx.assessment_id) : null,
      class_id: has("class") ? num(ctx.class_id) : null,
      competency_id: has("competency") ? num(ctx.competency_id) : null,
      subject_id: num(ctx.subject_id), grade_level_id: num(ctx.grade_level_id),
      count: Math.min(20, Math.max(1, Number(ctx.count) || 5)), points: Math.min(100, Math.max(1, Number(ctx.points) || 10)),
      provider: templateOnly ? "template" : null,
    }),
    onSuccess: (result) => {
      setHistory((h) => [{ id: Date.now(), request: message.trim(), taskLabel, result,
        context: { subject_id: num(ctx.subject_id), grade_level_id: num(ctx.grade_level_id), competency_id: num(ctx.competency_id) } }, ...h].slice(0, 10));
      setMessage("");
    },
    onError: (e) => toast.error(e),
  });

  function submit() {
    const req = spec.required;
    const missing =
      req === "question" && !ctx.question_id ? "Select a question from your bank." :
      req === "assessment" && !ctx.assessment_id ? "Select an assessment." :
      req === "class" && !ctx.class_id ? "Select a class." :
      req === "message" && message.trim().length < 3 ? "Type your question or request." :
      ["generate_quiz", "generate_exam", "hots_questions"].includes(task) && !ctx.competency_id && message.trim().length < 5 ? "Select a learning competency or describe it in your request." :
      task === "create_rubric" && message.trim().length < 3 ? "Describe the task the rubric is for." : undefined;
    setError(missing);
    if (!missing) run.mutate();
  }

  function review(turn: Turn) {
    const items = turn.result.items ?? [];
    handOffToGenerator(items, {
      title: turn.result.title.replace(/ draft \(.*\)$/, ""), subject_id: turn.context.subject_id, grade_level_id: turn.context.grade_level_id,
      competency_id: turn.context.competency_id, competency_text: turn.request, provider: turn.result.provider,
    });
    navigate("/generator");
  }

  const copy = (text: string) => navigator.clipboard.writeText(text).then(() => toast.success("Copied to clipboard."), () => toast.error("Copy failed."));

  return (
    <>
      <PageHeader title="AI teaching assistant" description="Drafts quizzes, HOTS items, rubrics, explanations and remediation plans. Review everything before you use it with learners." />
      {status.data && !status.data.ai_available && <Alert tone="info" className="mb-4" title="Built-in template engine">{status.data.message}</Alert>}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,24rem)_1fr]">
        <Card title="Request" className="h-fit">
          <div className="space-y-3">
            <Select label="What do you need?" value={task} onChange={(e) => { setTask(e.target.value); setError(undefined); }}
              options={(tasks.data?.tasks ?? Object.keys(NEEDS).map((t) => ({ task: t, label: titleCase(t) }))).map((t) => ({ value: t.task, label: t.label }))} />
            <p className="text-xs text-slate-500">{spec.hint}</p>
            {(has("competency") || has("question")) && (
              <div className="grid grid-cols-2 gap-2">
                <Select label="Subject" placeholder="Any" options={opts(subjects.data, (s) => s.name)} value={ctx.subject_id} onChange={(e) => setCtx({ ...ctx, subject_id: e.target.value, competency_id: "" })} />
                <Select label="Grade level" placeholder="Any" options={opts(grades.data, (g) => g.name)} value={ctx.grade_level_id} onChange={(e) => setCtx({ ...ctx, grade_level_id: e.target.value, competency_id: "" })} />
              </div>
            )}
            {has("competency") && (
              <Select label="Learning competency" placeholder={ctx.subject_id ? "None / describe below" : "Choose a subject first, or describe below"} value={ctx.competency_id}
                options={(comps.data ?? []).map((c) => ({ value: c.id, label: `${c.quarter ? `Q${c.quarter} · ` : ""}${c.description.slice(0, 90)}${c.is_illustrative ? " (illustrative)" : ""}` }))}
                onChange={(e) => setCtx({ ...ctx, competency_id: e.target.value })} />
            )}
            {has("question") && (
              <>
                <Input label="Find a question" placeholder="Search your question bank" value={qSearch} onChange={(e) => setQSearch(e.target.value)} />
                <Select label="Question" required={spec.required === "question"} placeholder={questions.isPending ? "Loading…" : "Select a question"} value={ctx.question_id}
                  options={(questions.data?.items ?? []).map((q) => ({ value: q.id, label: `#${q.id} · ${q.stem.slice(0, 80)}` }))}
                  onChange={(e) => setCtx({ ...ctx, question_id: e.target.value })} />
              </>
            )}
            {has("assessment") && (
              <Select label="Assessment" required={spec.required === "assessment"} placeholder="Select an assessment" value={ctx.assessment_id}
                options={(assessments.data ?? []).map((a) => ({ value: a.id, label: `${a.title}${a.attempt_count ? ` (${a.attempt_count} attempts)` : ""}` }))}
                onChange={(e) => setCtx({ ...ctx, assessment_id: e.target.value })} />
            )}
            {has("class") && (
              <Select label="Class" required={spec.required === "class"} placeholder={spec.required === "class" ? "Select a class" : "Optional"} value={ctx.class_id}
                options={opts(classes.data, (c) => `${c.name} · ${c.subject}`)} onChange={(e) => setCtx({ ...ctx, class_id: e.target.value })} />
            )}
            {(has("count") || has("points")) && (
              <div className="grid grid-cols-2 gap-2">
                {has("count") && <Input label="Number of items" type="number" min={1} max={20} value={ctx.count} onChange={(e) => setCtx({ ...ctx, count: e.target.value })} />}
                {has("points") && <Input label="Total points" type="number" min={1} max={100} value={ctx.points} onChange={(e) => setCtx({ ...ctx, points: e.target.value })} />}
              </div>
            )}
            {has("message") && (
              <Textarea label={spec.required === "message" || task === "create_rubric" ? "Your request" : "Additional instructions (optional)"} rows={4} value={message} maxLength={4000}
                placeholder={task === "create_rubric" ? "e.g. Essay explaining how pollution affects a local river ecosystem" : task === "ask" ? "e.g. How can I write better distractors for fractions items?" : "e.g. Focus on word problems about market prices"}
                onChange={(e) => setMessage(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit(); }} />
            )}
            <Checkbox label="Use the built-in template engine only" checked={templateOnly} onChange={setTemplateOnly} hint="No data leaves the server." />
            {error && <p className="text-sm text-red-600" role="alert">{error}</p>}
            <Button className="w-full" icon={Send} loading={run.isPending} onClick={submit}>Ask the assistant</Button>
            <p className="flex items-start gap-1.5 text-xs text-slate-500"><ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-brand-700" />Only aggregate statistics, question text and the material you provide are sent to an AI provider: no learner names, LRNs or answers.</p>
          </div>
          {tasks.data?.suggestions.length ? (
            <div className="mt-4 border-t border-slate-100 pt-3">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Suggestions</p>
              <div className="flex flex-wrap gap-1.5">
                {tasks.data.suggestions.map((s) => (
                  <button key={s.label} type="button" onClick={() => setTask(s.task)} className="rounded-full border border-brand-200 bg-brand-50 px-2.5 py-1 text-xs text-brand-900 hover:bg-brand-100">{s.label}</button>
                ))}
              </div>
            </div>
          ) : null}
        </Card>

        <div className="min-w-0 space-y-4">
          {history.length === 0 && !run.isPending && (
            <EmptyState icon={Bot} title="How can I help with your assessments?">Pick a task on the left. Drafted questions open in the generator for review before anything is saved.</EmptyState>
          )}
          {run.isPending && <Card><p className="flex items-center gap-2 text-sm text-slate-600"><Sparkles className="size-4 animate-pulse text-brand-700" /> Working on “{taskLabel}”…</p></Card>}
          {history.map((t) => (
            <Card key={t.id}
              title={<span className="flex flex-wrap items-center gap-2">{t.result.title || t.taskLabel}<Badge tone={t.result.used_ai ? "violet" : "slate"}>{t.result.used_ai ? `AI · ${t.result.provider}` : "Template engine"}</Badge></span>}
              description={<span>{t.taskLabel}{t.request ? ` · “${t.request.slice(0, 140)}”` : ""}</span>}
              actions={<>
                {t.result.content && <Button size="sm" variant="ghost" icon={ClipboardCopy} onClick={() => copy(t.result.content ?? "")}>Copy</Button>}
                <Button size="sm" variant="ghost" icon={Trash2} aria-label="Remove from history" onClick={() => setHistory((h) => h.filter((x) => x.id !== t.id))} />
              </>}>
              {t.result.content && <Markdown text={t.result.content} />}
              {t.result.items && t.result.items.length > 0 && (
                <div className="mt-3 space-y-2">
                  <ol className="space-y-2">
                    {t.result.items.map((it, i) => (
                      <li key={it.temp_id ?? i} className="rounded-lg border border-slate-200 p-3 text-sm">
                        <div className="mb-1 flex flex-wrap gap-1.5"><Badge tone="blue">{titleCase(it.question_type)}</Badge><Badge>{titleCase(it.difficulty)}</Badge><Badge>{titleCase(it.cognitive_level)}</Badge>{it.needs_completion && <Badge tone="amber">Needs completion</Badge>}</div>
                        <p className="whitespace-pre-wrap text-slate-800">{i + 1}. {it.stem}</p>
                        {it.options?.length > 0 && <ul className="mt-1 space-y-0.5 pl-5 text-slate-600">{it.options.map((o, j) => <li key={j} className={o.is_correct ? "font-medium text-emerald-700" : ""}>{String.fromCharCode(65 + j)}. {o.text}{o.is_correct ? " ✓" : ""}</li>)}</ul>}
                      </li>
                    ))}
                  </ol>
                  <Button icon={ListChecks} onClick={() => review(t)}>Review and save in the generator</Button>
                </div>
              )}
              <p className="mt-3 text-[11px] text-slate-400">{t.result.privacy_note} AI-generated content is a draft: check accuracy and alignment with official curriculum guides before use.</p>
            </Card>
          ))}
        </div>
      </div>
    </>
  );
}
