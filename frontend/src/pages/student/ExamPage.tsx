import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Clock, CloudOff, Flag, Loader2, Send } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { isAnswered, ResponseInput, type ExamQuestion } from "@/components/exam/ResponseInput";
import { Alert, Button, cn, ConfirmDialog, ErrorState, Spinner, useToast } from "@/components/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import { fmtDuration, fmtPct } from "@/lib/format";

interface AttemptPayload {
  attempt_id: number;
  assessment_id: number;
  title: string;
  instructions?: string;
  status: string;
  attempt_number?: number;
  max_attempts?: number;
  deadline_at?: string | null;
  remaining_seconds?: number | null;
  server_time?: string;
  total_points?: number;
  questions?: ExamQuestion[];
  answers?: Record<string, { response: unknown; flagged: boolean; saved_at: string | null }>;
  auto_submitted?: boolean;
}

interface SubmitResult {
  status: string;
  already_submitted: boolean;
  result_visible: boolean;
  result: { score: number; max_score: number; percentage: number; passed: boolean } | null;
  message: string;
}

type Entry = { response: unknown; flagged: boolean };
const backupKey = (id: number) => `assessify-exam-${id}`;

export default function ExamPage() {
  const { attemptId } = useParams();
  const id = Number(attemptId);
  const navigate = useNavigate();
  const [data, setData] = useState<AttemptPayload | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [entries, setEntries] = useState<Record<number, Entry>>({});
  const [index, setIndex] = useState(0);
  const [started, setStarted] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "offline">("idle");
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [finished, setFinished] = useState<SubmitResult | { message: string; status: string; auto?: boolean } | null>(null);
  const dirty = useRef<Set<number>>(new Set());
  const clockOffset = useRef(0);
  const deadline = useRef<number | null>(null);
  const submittingRef = useRef(false);
  const lastAutoTry = useRef(0);
  const toast = useToast();

  // ---------------------------------------------------------------- load / resume
  useEffect(() => {
    let cancelled = false;
    api.get<AttemptPayload>(`/student/attempts/${id}`)
      .then((p) => {
        if (cancelled) return;
        setData(p);
        if (p.status !== "in_progress") {
          localStorage.removeItem(backupKey(id));
          setFinished({ status: p.status, message: p.auto_submitted ? "Time ran out and your answers were submitted automatically." : "This examination has already been submitted.", auto: p.auto_submitted });
          return;
        }
        const initial: Record<number, Entry> = {};
        for (const [qid, a] of Object.entries(p.answers ?? {})) initial[Number(qid)] = { response: a.response, flagged: a.flagged };
        // Restore answers kept on this device that may not have reached the server (refresh / connection loss).
        try {
          const backup = JSON.parse(localStorage.getItem(backupKey(id)) ?? "{}") as Record<string, Entry>;
          for (const [qid, e] of Object.entries(backup)) {
            initial[Number(qid)] = e;
            dirty.current.add(Number(qid));
          }
        } catch { /* ignore corrupt backup */ }
        setEntries(initial);
        setStarted(Object.keys(p.answers ?? {}).length > 0 || dirty.current.size > 0);
        if (p.server_time) clockOffset.current = new Date(p.server_time).getTime() - Date.now();
        deadline.current = p.deadline_at ? new Date(p.deadline_at).getTime() : null;
        setRemaining(p.remaining_seconds ?? null);
      })
      .catch((e) => !cancelled && setLoadError(e));
    return () => { cancelled = true; };
  }, [id]);

  const questions = useMemo(() => data?.questions ?? [], [data]);

  const writeBackup = useCallback((next: Record<number, Entry>) => {
    const pending: Record<number, Entry> = {};
    dirty.current.forEach((qid) => { if (next[qid]) pending[qid] = next[qid]; });
    if (Object.keys(pending).length) localStorage.setItem(backupKey(id), JSON.stringify(pending));
    else localStorage.removeItem(backupKey(id));
  }, [id]);

  // ---------------------------------------------------------------- saving
  const entriesRef = useRef(entries);
  entriesRef.current = entries;

  const flush = useCallback(async (): Promise<boolean> => {
    if (!dirty.current.size || submittingRef.current) return true;
    const ids = [...dirty.current];
    const payload = ids.map((qid) => ({ question_id: qid, response: entriesRef.current[qid]?.response ?? null, flagged: entriesRef.current[qid]?.flagged ?? false }));
    setSaveState("saving");
    try {
      const res = await api.put<{ saved_at: string; remaining_seconds: number | null }>(`/student/attempts/${id}/answers`, { answers: payload });
      ids.forEach((qid) => dirty.current.delete(qid));
      writeBackup(entriesRef.current);
      setSaveState("saved");
      setSavedAt(new Date(res.saved_at));
      if (res.remaining_seconds !== null && res.remaining_seconds !== undefined) {
        deadline.current = Date.now() + clockOffset.current + res.remaining_seconds * 1000;
      }
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        localStorage.removeItem(backupKey(id));
        setFinished({ status: "submitted", message: err.message, auto: true });
        return false;
      }
      setSaveState("offline");
      return false;
    }
  }, [id, writeBackup]);

  function update(qid: number, patch: Partial<Entry>) {
    setEntries((prev) => {
      const next = { ...prev, [qid]: { response: prev[qid]?.response ?? null, flagged: prev[qid]?.flagged ?? false, ...patch } };
      dirty.current.add(qid);
      writeBackup(next);
      return next;
    });
  }

  // Debounced autosave plus a periodic retry while offline.
  useEffect(() => {
    if (!started || finished) return;
    const t = setTimeout(() => { void flush(); }, 1200);
    return () => clearTimeout(t);
  }, [entries, started, finished, flush]);

  useEffect(() => {
    if (!started || finished) return;
    const t = setInterval(() => { void flush(); }, 15000);
    const onOnline = () => void flush();
    const onHide = () => document.visibilityState === "hidden" && void flush();
    const onUnload = (e: BeforeUnloadEvent) => { if (dirty.current.size) { e.preventDefault(); } };
    window.addEventListener("online", onOnline);
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      clearInterval(t);
      window.removeEventListener("online", onOnline);
      document.removeEventListener("visibilitychange", onHide);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [started, finished, flush]);

  // ---------------------------------------------------------------- submit
  const submit = useCallback(async (auto = false) => {
    if (submittingRef.current) return;
    submittingRef.current = true;
    setSubmitting(true);
    const pending = [...dirty.current].map((qid) => ({ question_id: qid, response: entriesRef.current[qid]?.response ?? null, flagged: entriesRef.current[qid]?.flagged ?? false }));
    try {
      const res = await api.post<SubmitResult>(`/student/attempts/${id}/submit`, { answers: pending });
      dirty.current.clear();
      localStorage.removeItem(backupKey(id));
      setFinished(auto ? { ...res, message: `Time is up. ${res.message}` } : res);
    } catch (err) {
      submittingRef.current = false;
      setSaveState("offline");
      setFinished(null);
      toast.error(`Your examination could not be submitted: ${errorMessage(err)} Your answers are kept on this device; check your connection and try again.`);
    } finally {
      setSubmitting(false);
      setConfirmOpen(false);
    }
  }, [id, toast]);

  // ---------------------------------------------------------------- timer (server-anchored)
  useEffect(() => {
    if (!started || finished || deadline.current === null) return;
    const tick = () => {
      const left = Math.max(0, Math.round((deadline.current! - (Date.now() + clockOffset.current)) / 1000));
      setRemaining(left);
      if (left <= 0 && Date.now() - lastAutoTry.current > 10000) {
        lastAutoTry.current = Date.now();
        void submit(true);
      }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [started, finished, submit]);

  // ---------------------------------------------------------------- render
  if (loadError) return <div className="mx-auto max-w-xl p-6"><ErrorState error={loadError} /><Link className="mt-4 block text-sm text-brand-800 underline" to="/student">Back to my examinations</Link></div>;
  if (!data) return <Spinner label="Loading your examination..." />;

  if (finished) {
    const r = "result" in finished ? finished.result : null;
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
        <div className="card w-full max-w-md p-6 text-center">
          <CheckCircle2 className="mx-auto size-12 text-status-good" aria-hidden />
          <h1 className="mt-3 text-xl font-semibold text-slate-900">Examination submitted</h1>
          <p className="mt-1 text-sm text-slate-600">{data.title}</p>
          <p className="mt-3 text-sm text-slate-600">{finished.message}</p>
          {r && (
            <div className="mt-4 rounded-lg bg-slate-50 p-4">
              <p className="text-3xl font-semibold text-slate-900 tabular-nums">{r.score} / {r.max_score}</p>
              <p className="text-sm text-slate-600">{fmtPct(r.percentage)} · {r.passed ? "Passed" : "Did not reach the passing score"}</p>
            </div>
          )}
          <div className="mt-6 flex justify-center gap-2">
            <Button variant="outline" onClick={() => navigate("/student")}>My examinations</Button>
            {r && <Button onClick={() => navigate(`/student/results/${id}`)}>Review answers</Button>}
          </div>
        </div>
      </div>
    );
  }

  const q = questions[index];
  const answeredCount = questions.filter((x) => isAnswered(x, entries[x.id]?.response)).length;
  const flaggedCount = questions.filter((x) => entries[x.id]?.flagged).length;
  const lowTime = remaining !== null && remaining <= 300;

  if (!started) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
        <div className="card w-full max-w-2xl p-6">
          <p className="text-xs font-medium tracking-wide text-brand-800 uppercase">Examination</p>
          <h1 className="mt-1 text-2xl font-semibold text-slate-900">{data.title}</h1>
          <dl className="mt-4 grid grid-cols-3 gap-3 text-sm">
            <div className="rounded-lg bg-slate-50 p-3"><dt className="text-xs text-slate-500">Questions</dt><dd className="font-semibold">{questions.length}</dd></div>
            <div className="rounded-lg bg-slate-50 p-3"><dt className="text-xs text-slate-500">Total points</dt><dd className="font-semibold">{data.total_points}</dd></div>
            <div className="rounded-lg bg-slate-50 p-3"><dt className="text-xs text-slate-500">Time remaining</dt><dd className="font-semibold">{fmtDuration(remaining ?? null)}</dd></div>
          </dl>
          <h2 className="mt-5 text-sm font-semibold text-slate-900">Instructions</h2>
          <p className="mt-1 text-sm whitespace-pre-line text-slate-700">{data.instructions || "Answer all questions. Your answers are saved automatically."}</p>
          <Alert className="mt-4" tone="info">
            The timer runs on the server and continues even if you close this page. Your answers save automatically; when time runs out, the examination is submitted for you.
          </Alert>
          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" onClick={() => navigate("/student")}>Back</Button>
            <Button onClick={() => setStarted(true)}>Begin examination</Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2.5">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-slate-900">{data.title}</p>
            <p className="text-xs text-slate-500">{answeredCount} of {questions.length} answered{flaggedCount ? ` · ${flaggedCount} flagged` : ""}</p>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden items-center gap-1 text-xs text-slate-500 sm:flex" aria-live="polite">
              {saveState === "saving" && <><Loader2 className="size-3.5 animate-spin" /> Saving…</>}
              {saveState === "saved" && savedAt && <><CheckCircle2 className="size-3.5 text-status-good" /> Saved {savedAt.toLocaleTimeString()}</>}
              {saveState === "offline" && <><CloudOff className="size-3.5 text-status-serious" /> Offline – answers kept on this device</>}
            </span>
            {remaining !== null && (
              <span className={cn("inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-mono text-sm font-semibold tabular-nums",
                lowTime ? "bg-red-50 text-red-700" : "bg-brand-50 text-brand-900")} role="timer" aria-label="Time remaining">
                <Clock className="size-4" /> {fmtDuration(remaining)}
              </span>
            )}
            <Button size="sm" icon={Send} onClick={() => setConfirmOpen(true)}>Submit</Button>
          </div>
        </div>
        {saveState === "offline" && (
          <div className="bg-amber-50 px-4 py-1.5 text-center text-xs text-amber-900 sm:hidden">Connection lost – answers are kept on this device and will sync automatically.</div>
        )}
      </header>

      <div className="mx-auto grid w-full max-w-6xl flex-1 gap-4 p-4 lg:grid-cols-[1fr_16rem]">
        <main>
          {q && (
            <article className="card p-5" aria-labelledby="question-heading">
              <div className="mb-3 flex items-center justify-between gap-2">
                <h2 id="question-heading" className="text-sm font-semibold text-brand-900">Question {index + 1} of {questions.length}</h2>
                <span className="text-xs text-slate-500">{q.points} point{q.points === 1 ? "" : "s"}</span>
              </div>
              <p className="text-base leading-relaxed whitespace-pre-line text-slate-900">{q.stem}</p>
              {q.image_url && <img src={q.image_url} alt="Question illustration" className="mt-3 max-h-80 rounded-lg border border-slate-200" />}
              <div className="mt-5">
                <ResponseInput q={q} value={entries[q.id]?.response ?? null} onChange={(v) => update(q.id, { response: v })} />
              </div>
              <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
                <Button variant={entries[q.id]?.flagged ? "secondary" : "ghost"} size="sm" icon={Flag} aria-pressed={!!entries[q.id]?.flagged}
                  onClick={() => update(q.id, { flagged: !entries[q.id]?.flagged })}>
                  {entries[q.id]?.flagged ? "Flagged for review" : "Flag for review"}
                </Button>
                <div className="flex gap-2">
                  <Button variant="outline" icon={ChevronLeft} disabled={index === 0} onClick={() => setIndex(index - 1)}>Previous</Button>
                  {index < questions.length - 1
                    ? <Button onClick={() => setIndex(index + 1)}>Next <ChevronRight className="size-4" /></Button>
                    : <Button icon={Send} onClick={() => setConfirmOpen(true)}>Review and submit</Button>}
                </div>
              </div>
            </article>
          )}
        </main>
        <aside className="card h-fit p-4 lg:sticky lg:top-20" aria-label="Question navigation">
          <p className="mb-2 text-xs font-medium tracking-wide text-slate-500 uppercase">Questions</p>
          <div className="grid grid-cols-6 gap-1.5 lg:grid-cols-5">
            {questions.map((x, i) => {
              const ans = isAnswered(x, entries[x.id]?.response);
              const fl = entries[x.id]?.flagged;
              return (
                <button key={x.id} type="button" onClick={() => setIndex(i)} aria-current={i === index}
                  aria-label={`Question ${i + 1}${ans ? ", answered" : ", not answered"}${fl ? ", flagged" : ""}`}
                  className={cn("relative h-9 rounded-md border text-xs font-semibold tabular-nums transition",
                    i === index ? "border-brand-900 ring-2 ring-brand-900/30" : "border-slate-200",
                    ans ? "bg-brand-900 text-white" : "bg-white text-slate-700 hover:bg-slate-50")}>
                  {i + 1}
                  {fl && <Flag className="absolute -top-1.5 -right-1.5 size-3.5 fill-amber-400 text-amber-500" aria-hidden />}
                </button>
              );
            })}
          </div>
          <ul className="mt-3 space-y-1 text-xs text-slate-500">
            <li className="flex items-center gap-2"><span className="size-3 rounded-sm bg-brand-900" /> Answered</li>
            <li className="flex items-center gap-2"><span className="size-3 rounded-sm border border-slate-300 bg-white" /> Not answered</li>
            <li className="flex items-center gap-2"><Flag className="size-3 fill-amber-400 text-amber-500" /> Flagged for review</li>
          </ul>
        </aside>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => !submitting && setConfirmOpen(false)}
        title="Submit examination?"
        confirmLabel="Submit now"
        loading={submitting}
        onConfirm={() => submit(false)}
        message={
          <div className="space-y-2">
            <p>You answered <strong>{answeredCount}</strong> of <strong>{questions.length}</strong> questions.</p>
            {questions.length - answeredCount > 0 && <p className="flex items-center gap-1.5 text-amber-800"><AlertTriangle className="size-4" /> {questions.length - answeredCount} question(s) have no answer.</p>}
            {flaggedCount > 0 && <p className="flex items-center gap-1.5 text-amber-800"><Flag className="size-4" /> {flaggedCount} question(s) are flagged for review.</p>}
            <p>After submitting, you cannot change your answers.</p>
          </div>
        }
      />
    </div>
  );
}
