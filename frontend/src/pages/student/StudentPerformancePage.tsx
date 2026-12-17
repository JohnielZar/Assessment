import { useQuery } from "@tanstack/react-query";
import { PerformanceView, type Performance } from "@/components/analytics/PerformanceView";
import { PageHeader, QueryState } from "@/components/ui";
import { api } from "@/lib/api";

export default function StudentPerformancePage() {
  const q = useQuery({ queryKey: ["student", "performance"], queryFn: () => api.get<Performance>("/student/performance") });
  return (
    <>
      <PageHeader title="My performance" description="Your progress across released examinations and learning competencies." />
      <QueryState query={q}>{(d) => <PerformanceView data={d} audience="student" />}</QueryState>
    </>
  );
}
