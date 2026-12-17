import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Checkbox, Input, Modal, Select, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { ASSESSMENT_TYPES } from "@/lib/format";
import { opts, useBlueprints, useGradeLevels, useSubjects } from "@/lib/hooks";
import type { Assessment } from "@/lib/types";

export function validateAssessment(f: { title: string; duration_minutes: string | number; passing_percentage: string | number; max_attempts: string | number }) {
  const err: Record<string, string> = {};
  if (f.title.trim().length < 3) err.title = "Title must have at least 3 characters.";
  if (f.duration_minutes !== "" && (Number(f.duration_minutes) < 1 || Number(f.duration_minutes) > 600)) err.duration_minutes = "Use 1 to 600 minutes, or leave blank for no limit.";
  if (Number(f.passing_percentage) < 0 || Number(f.passing_percentage) > 100 || f.passing_percentage === "") err.passing_percentage = "Use 0 to 100.";
  if (!(Number(f.max_attempts) >= 1 && Number(f.max_attempts) <= 10)) err.max_attempts = "Allow 1 to 10 attempts.";
  return err;
}

export function AssessmentFormModal({ assessment, onClose, locked }: { assessment: Assessment | null; onClose: () => void; locked?: boolean }) {
  const subjects = useSubjects();
  const grades = useGradeLevels();
  const blueprints = useBlueprints();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const a = assessment;
  const [f, setF] = useState({
    title: a?.title ?? "", description: a?.description ?? "", instructions: a?.instructions ?? "Read each question carefully. Choose or write the best answer.",
    assessment_type: a?.assessment_type ?? "quiz", subject_id: a?.subject_id ? String(a.subject_id) : "", grade_level_id: a?.grade_level_id ? String(a.grade_level_id) : "",
    quarter: a?.quarter ? String(a.quarter) : "", language: a?.language ?? "English", duration_minutes: a?.duration_minutes ? String(a.duration_minutes) : "",
    passing_percentage: String(a?.passing_percentage ?? 75), randomize_questions: a?.randomize_questions ?? false, randomize_options: a?.randomize_options ?? false,
    max_attempts: String(a?.max_attempts ?? 1), results_release: a?.results_release ?? "manual", blueprint_id: a?.blueprint_id ? String(a.blueprint_id) : "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => a ? api.put<Assessment>(`/assessments/${a.id}`, body) : api.post<Assessment>("/assessments", body),
    onSuccess: (res) => {
      toast.success(a ? "Assessment settings saved." : "Assessment created. Add questions next.");
      qc.invalidateQueries({ queryKey: ["assessments"] });
      qc.invalidateQueries({ queryKey: ["assessment", String(res.id)] });
      onClose();
      if (!a) navigate(`/assessments/${res.id}`);
    },
    onError: (e) => toast.error(e),
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    const err = validateAssessment(f);
    setErrors(err);
    if (Object.keys(err).length) return;
    const n = (v: string) => (v ? Number(v) : null);
    save.mutate({ ...f, title: f.title.trim(), subject_id: n(f.subject_id), grade_level_id: n(f.grade_level_id), quarter: n(f.quarter), duration_minutes: n(f.duration_minutes),
      passing_percentage: Number(f.passing_percentage), max_attempts: Number(f.max_attempts), blueprint_id: n(f.blueprint_id) });
  }
  return (
    <Modal open onClose={onClose} title={a ? "Assessment settings" : "New assessment"} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="assessment-form" loading={save.isPending}>Save</Button></>}>
      <form id="assessment-form" className="grid gap-4 sm:grid-cols-2" onSubmit={submit} noValidate>
        <Input wrapperClassName="sm:col-span-2" label="Title" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} error={errors.title} />
        <Select label="Assessment type" options={Object.entries(ASSESSMENT_TYPES).map(([v, l]) => ({ value: v, label: l }))} value={f.assessment_type} onChange={(e) => setF({ ...f, assessment_type: e.target.value })} />
        <Select label="Table of Specifications (optional)" placeholder="None" options={opts(blueprints.data, (b) => b.title)} value={f.blueprint_id} onChange={(e) => setF({ ...f, blueprint_id: e.target.value })} />
        <Select label="Subject" placeholder="None" options={opts(subjects.data, (s) => s.name)} value={f.subject_id} onChange={(e) => setF({ ...f, subject_id: e.target.value })} />
        <Select label="Grade level" placeholder="None" options={opts(grades.data, (g) => g.name)} value={f.grade_level_id} onChange={(e) => setF({ ...f, grade_level_id: e.target.value })} />
        <Select label="Quarter" placeholder="None" options={[1, 2, 3, 4].map((q) => ({ value: q, label: `Quarter ${q}` }))} value={f.quarter} onChange={(e) => setF({ ...f, quarter: e.target.value })} />
        <Select label="Language" options={["English", "Filipino"].map((x) => ({ value: x, label: x }))} value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })} />
        <Textarea wrapperClassName="sm:col-span-2" label="Instructions for learners" rows={3} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} />
        <Input label="Time limit (minutes)" type="number" min={1} max={600} value={f.duration_minutes} onChange={(e) => setF({ ...f, duration_minutes: e.target.value })} error={errors.duration_minutes} hint="Blank = no limit (the availability window still applies)." />
        <Input label="Passing percentage" type="number" min={0} max={100} value={f.passing_percentage} onChange={(e) => setF({ ...f, passing_percentage: e.target.value })} error={errors.passing_percentage} />
        <Input label="Attempts allowed" type="number" min={1} max={10} value={f.max_attempts} onChange={(e) => setF({ ...f, max_attempts: e.target.value })} error={errors.max_attempts} hint="The latest graded attempt counts." />
        <Select label="Release of results" options={[{ value: "manual", label: "After I release them" }, { value: "immediate", label: "Immediately after submission" }]} value={f.results_release} onChange={(e) => setF({ ...f, results_release: e.target.value })} />
        <div className="space-y-2 sm:col-span-2">
          <Checkbox label="Randomize question order for each learner" checked={f.randomize_questions} onChange={(v) => setF({ ...f, randomize_questions: v })} disabled={locked} />
          <Checkbox label="Randomize multiple-choice option order" checked={f.randomize_options} onChange={(v) => setF({ ...f, randomize_options: v })} disabled={locked} />
          {locked && <p className="text-xs text-slate-500">Randomization cannot change after learners have started.</p>}
        </div>
        <Textarea wrapperClassName="sm:col-span-2" label="Description (teacher notes, not shown to learners)" rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
      </form>
    </Modal>
  );
}
