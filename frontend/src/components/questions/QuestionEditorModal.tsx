import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Alert, Button, Modal, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import type { Question } from "@/lib/types";
import { emptyDraft, fromQuestion, toPayload, validateDraft, withTypeDefaults, type QuestionDraft } from "./draft";
import { QuestionForm } from "./QuestionForm";

export function initialDraft(q: Question | null, defaults?: Partial<QuestionDraft>): QuestionDraft {
  if (!q) return emptyDraft("multiple_choice", defaults);
  const d = withTypeDefaults(fromQuestion(q));
  if (q.question_type === "essay" && !q.answer_key?.rubric) delete d.answer_key.rubric;
  return d;
}

export function QuestionEditorModal({ question, defaults, onClose, onSaved }: {
  question: Question | null; defaults?: Partial<QuestionDraft>; onClose: () => void; onSaved?: (q: Question) => void;
}) {
  const [draft, setDraft] = useState<QuestionDraft>(() => initialDraft(question, defaults));
  const [errors, setErrors] = useState<string[]>([]);
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => question ? api.put<Question>(`/questions/${question.id}`, toPayload(draft)) : api.post<Question>("/questions", toPayload(draft)),
    onSuccess: (q) => {
      toast.success(question ? "Question updated." : "Question added to your bank.");
      qc.invalidateQueries({ queryKey: ["questions"] });
      qc.invalidateQueries({ queryKey: ["assessment"] });
      onSaved?.(q);
      onClose();
    },
    onError: (e) => toast.error(e),
  });
  function submit() {
    const e = validateDraft(draft);
    setErrors(e);
    if (!e.length) save.mutate();
  }
  return (
    <Modal open onClose={onClose} title={question ? "Edit question" : "New question"} size="lg"
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>Save question</Button></>}>
      {errors.length > 0 && <Alert tone="error" title="Please fix the following" className="mb-4"><ul className="list-disc pl-5">{errors.map((e) => <li key={e}>{e}</li>)}</ul></Alert>}
      <QuestionForm value={draft} onChange={setDraft} />
    </Modal>
  );
}
