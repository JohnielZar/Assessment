import { COGNITIVE_LEVELS } from "@/lib/format";
import type { TosEntry } from "@/lib/types";

export type Level = (typeof COGNITIVE_LEVELS)[number];

export function levelSum(e: Pick<TosEntry, Level>): number {
  return COGNITIVE_LEVELS.reduce((s, l) => s + (Number(e[l]) || 0), 0);
}

/** Client-side reconciliation checks shown live while editing; the server re-validates on save. */
export function reconcile(entries: TosEntry[], totalItems: number, weights: Record<string, number>): string[] {
  const problems: string[] = [];
  const itemSum = entries.reduce((s, e) => s + (Number(e.total_items) || 0), 0);
  if (itemSum !== totalItems) problems.push(`Competency items add up to ${itemSum}, but the examination has ${totalItems} items.`);
  entries.forEach((e, i) => {
    const ls = levelSum(e);
    if (ls !== Number(e.total_items)) problems.push(`Row ${i + 1}: cognitive-level items add up to ${ls}, not ${e.total_items}.`);
    if (!e.competency_text.trim()) problems.push(`Row ${i + 1}: enter the learning competency.`);
  });
  const wsum = COGNITIVE_LEVELS.reduce((s, l) => s + (Number(weights[l]) || 0), 0);
  if (Math.abs(wsum - 100) > 0.01) problems.push(`Cognitive level weights add up to ${wsum}%, not 100%.`);
  const hours = entries.reduce((s, e) => s + (Number(e.instructional_hours) || 0), 0);
  if (hours <= 0) problems.push("Enter instructional hours so competency weights can be computed.");
  return problems;
}

export function placements(entries: TosEntry[]): string[] {
  let start = 1;
  return entries.map((e) => {
    const n = Number(e.total_items) || 0;
    const s = n ? (n === 1 ? `${start}` : `${start}-${start + n - 1}`) : "";
    start += n;
    return s;
  });
}
