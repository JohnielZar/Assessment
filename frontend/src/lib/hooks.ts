import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Blueprint, Competency, CurriculumVersion, GradeLevel, SchoolClass, Section, Subject } from "./types";

const LONG = 5 * 60 * 1000;

export const useSubjects = () => useQuery({ queryKey: ["subjects"], queryFn: () => api.get<Subject[]>("/subjects"), staleTime: LONG });
export const useGradeLevels = () => useQuery({ queryKey: ["grade-levels"], queryFn: () => api.get<GradeLevel[]>("/grade-levels"), staleTime: LONG });
export const useCurriculumVersions = () => useQuery({ queryKey: ["curriculum-versions"], queryFn: () => api.get<CurriculumVersion[]>("/curriculum-versions"), staleTime: LONG });
export const useClasses = (includeArchived = false) =>
  useQuery({ queryKey: ["classes", includeArchived], queryFn: () => api.get<SchoolClass[]>("/classes", { include_archived: includeArchived }) });
export const useSections = () => useQuery({ queryKey: ["sections"], queryFn: () => api.get<Section[]>("/sections") });
export const useBlueprints = () => useQuery({ queryKey: ["tos"], queryFn: () => api.get<Blueprint[]>("/tos") });
export const useTeachers = () => useQuery({ queryKey: ["teachers"], queryFn: () => api.get<{ id: number; full_name: string }[]>("/teachers"), staleTime: LONG });

export function useCompetencies(filters: { subject_id?: number | string | null; grade_level_id?: number | string | null; quarter?: number | string | null; q?: string }) {
  return useQuery({
    queryKey: ["competencies", filters],
    queryFn: () => api.get<Competency[]>("/competencies", {
      subject_id: filters.subject_id || undefined,
      grade_level_id: filters.grade_level_id || undefined,
      quarter: filters.quarter || undefined,
      q: filters.q || undefined,
    }),
  });
}

export function opts<T extends { id: number }>(rows: T[] | undefined, label: (r: T) => string) {
  return (rows ?? []).map((r) => ({ value: r.id, label: label(r) }));
}
