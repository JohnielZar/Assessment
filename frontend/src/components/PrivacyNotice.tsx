import { useQuery } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/components/ui";

interface Notice {
  platform_name: string;
  data_privacy_notice: string;
}

/** The school's data-privacy notice (System settings → General). Renders nothing if it is empty or unavailable. */
export function PrivacyNotice({ className }: { className?: string }) {
  const q = useQuery({
    queryKey: ["privacy-notice"],
    queryFn: () => api.get<Notice>("/settings/notice"),
    staleTime: 10 * 60_000,
    retry: false,
  });
  const text = q.data?.data_privacy_notice?.trim();
  if (!text) return null;
  return (
    <p className={cn("flex items-start gap-1.5 text-xs leading-relaxed text-slate-500", className)} data-testid="privacy-notice">
      <ShieldCheck aria-hidden className="mt-0.5 size-3.5 shrink-0 text-brand-700" />
      <span><span className="font-medium text-slate-600">Data privacy: </span>{text}</span>
    </p>
  );
}
