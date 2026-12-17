import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Alert, Button, Checkbox, Input, Modal, Select, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { opts, useClasses, useGradeLevels } from "@/lib/hooks";
import type { Learner } from "@/lib/types";
import type { Credential } from "@/components/CredentialsDialog";

export function validateLearner(f: { lrn: string; first_name: string; last_name: string }) {
  const err: Record<string, string> = {};
  if (!/^\d{12}$/.test(f.lrn.trim())) err.lrn = "LRN must be exactly 12 digits.";
  if (!f.first_name.trim()) err.first_name = "First name is required.";
  if (!f.last_name.trim()) err.last_name = "Last name is required.";
  return err;
}

export function LearnerFormModal({ open, onClose, learner, classId, onCredentials }: {
  open: boolean; onClose: () => void; learner?: Learner | null; classId?: number; onCredentials?: (c: Credential[]) => void;
}) {
  const grades = useGradeLevels();
  const classes = useClasses();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState(() => ({
    lrn: learner?.lrn ?? "", first_name: learner?.first_name ?? "", middle_name: learner?.middle_name ?? "", last_name: learner?.last_name ?? "",
    sex: learner?.sex ?? "", grade_level_id: learner?.grade_level_id ? String(learner.grade_level_id) : "",
    class_id: classId ? String(classId) : "", create_account: !learner,
  }));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => learner ? api.put<Learner>(`/learners/${learner.id}`, body)
      : api.post<{ learner: Learner; username: string | null; temporary_password: string | null }>("/learners", body),
    onSuccess: (res: any) => {
      toast.success(learner ? "Learner updated." : "Learner registered.");
      qc.invalidateQueries({ queryKey: ["learners"] });
      qc.invalidateQueries({ queryKey: ["learner"] });
      qc.invalidateQueries({ queryKey: ["roster"] });
      qc.invalidateQueries({ queryKey: ["classes"] });
      if (!learner && res?.temporary_password) {
        onCredentials?.([{ name: res.learner.full_name, username: res.username, temporary_password: res.temporary_password, lrn: res.learner.lrn }]);
      }
      onClose();
    },
    onError: (e) => toast.error(e),
  });
  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const err = validateLearner(form);
    setErrors(err);
    if (Object.keys(err).length) return;
    save.mutate({
      lrn: form.lrn.trim(), first_name: form.first_name.trim(), middle_name: form.middle_name.trim() || null, last_name: form.last_name.trim(),
      sex: form.sex || null, grade_level_id: form.grade_level_id ? Number(form.grade_level_id) : null,
      class_id: !learner && form.class_id ? Number(form.class_id) : null, create_account: !learner && form.create_account,
    });
  }
  return (
    <Modal open={open} onClose={onClose} title={learner ? "Edit learner" : "Register learner"}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" form="learner-form" loading={save.isPending}>Save</Button></>}>
      <form id="learner-form" onSubmit={onSubmit} className="grid gap-4 sm:grid-cols-2" noValidate>
        <Alert tone="info" className="sm:col-span-2">Collect only what is needed for assessment (Data Privacy Act of 2012). Contact details and addresses are not stored.</Alert>
        <Input label="Learner Reference Number (LRN)" required inputMode="numeric" maxLength={12} value={form.lrn} onChange={(e) => setForm({ ...form, lrn: e.target.value.replace(/\D/g, "") })} error={errors.lrn} />
        <Select label="Sex" placeholder="Not specified" options={[{ value: "M", label: "Male" }, { value: "F", label: "Female" }]} value={form.sex} onChange={(e) => setForm({ ...form, sex: e.target.value })} />
        <Input label="Last name" required value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} error={errors.last_name} />
        <Input label="First name" required value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} error={errors.first_name} />
        <Input label="Middle name" value={form.middle_name} onChange={(e) => setForm({ ...form, middle_name: e.target.value })} />
        <Select label="Grade level" placeholder="Select grade" options={opts(grades.data, (g) => g.name)} value={form.grade_level_id} onChange={(e) => setForm({ ...form, grade_level_id: e.target.value })} />
        {!learner && (
          <>
            <Select wrapperClassName="sm:col-span-2" label="Enroll in class (optional)" placeholder="Do not enroll yet" options={opts(classes.data, (c) => c.name)} value={form.class_id} onChange={(e) => setForm({ ...form, class_id: e.target.value })} />
            <div className="sm:col-span-2"><Checkbox label="Create a student portal account" hint="The username is the LRN. A temporary password is shown once after saving." checked={form.create_account} onChange={(v) => setForm({ ...form, create_account: v })} /></div>
          </>
        )}
      </form>
    </Modal>
  );
}
