import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Button, Checkbox, Input, Modal, Textarea, useToast } from "@/components/ui";
import { api } from "@/lib/api";

export interface ReferenceMaterial { id: number; title: string; filename: string | null; created_at: string; characters: number; preview: string }

/** Pick or add teacher-provided reference material (lesson notes, curriculum excerpts) used to ground generation. */
export function ReferencePicker({ selected, onChange }: { selected: number[]; onChange: (ids: number[]) => void }) {
  const refs = useQuery({ queryKey: ["reference-materials"], queryFn: () => api.get<ReferenceMaterial[]>("/reference-materials") });
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const add = useMutation({
    mutationFn: async () => {
      if (file) {
        const form = new FormData();
        form.append("file", file);
        form.append("title", title);
        return api.upload<ReferenceMaterial>("/reference-materials/upload", form);
      }
      return api.post<ReferenceMaterial>("/reference-materials", { title: title.trim(), text_content: text });
    },
    onSuccess: (r) => {
      toast.success("Reference material saved.");
      qc.invalidateQueries({ queryKey: ["reference-materials"] });
      onChange([...selected, r.id]);
      setAdding(false); setTitle(""); setText(""); setFile(null);
    },
    onError: (e) => toast.error(e),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.del(`/reference-materials/${id}`),
    onSuccess: (_d, id) => { qc.invalidateQueries({ queryKey: ["reference-materials"] }); onChange(selected.filter((x) => x !== id)); },
    onError: (e) => toast.error(e),
  });
  return (
    <div>
      <div className="space-y-2">
        {(refs.data ?? []).map((r) => (
          <div key={r.id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 p-2">
            <Checkbox label={r.title} hint={`${r.characters.toLocaleString()} characters · ${r.preview.slice(0, 90)}…`} checked={selected.includes(r.id)}
              onChange={(v) => onChange(v ? [...selected, r.id] : selected.filter((x) => x !== r.id))} />
            <Button size="sm" variant="ghost" icon={Trash2} aria-label={`Delete ${r.title}`} onClick={() => remove.mutate(r.id)} />
          </div>
        ))}
        {refs.data && !refs.data.length && <p className="text-xs text-slate-500">No reference materials yet.</p>}
      </div>
      <Button className="mt-2" size="sm" variant="outline" icon={FileText} onClick={() => setAdding(true)}>Add reference material</Button>
      <Modal open={adding} onClose={() => setAdding(false)} title="Add reference material" size="lg"
        footer={<><Button variant="outline" onClick={() => setAdding(false)}>Cancel</Button><Button loading={add.isPending} disabled={!title.trim() || (!file && text.trim().length < 20)} onClick={() => add.mutate()}>Save</Button></>}>
        <div className="space-y-3">
          <Input label="Title" required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Lesson notes: Integers" />
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <Upload className="size-4" />
            <input type="file" accept=".txt,.md,.pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-label="Reference file" />
          </label>
          <p className="text-xs text-slate-500">Upload a .txt, .md, .pdf or .docx file, or paste text below. Do not include learner names or other personal information.</p>
          {!file && <Textarea label="Or paste text" rows={8} value={text} onChange={(e) => setText(e.target.value)} />}
        </div>
      </Modal>
    </div>
  );
}
