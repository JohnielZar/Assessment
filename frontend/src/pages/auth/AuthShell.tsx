import { GraduationCap } from "lucide-react";
import type { ReactNode } from "react";

/** Split-screen frame shared by the sign-in, forgot-password and reset-password pages. */
export function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between overflow-hidden bg-brand-950 p-10 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="rounded-xl bg-white/10 p-2"><GraduationCap className="size-6" /></span>
          <span className="text-lg font-semibold tracking-tight">ASSESSIFY</span>
        </div>
        <div className="max-w-md">
          <h2 className="text-3xl leading-tight font-semibold">Assessment and learning analytics for DepEd teachers.</h2>
          <ul className="mt-6 space-y-3 text-sm text-brand-100">
            <li>• Build balanced examinations from a Table of Specifications</li>
            <li>• Administer online examinations with automatic checking</li>
            <li>• Review item difficulty, discrimination and distractors</li>
            <li>• See competency mastery and plan teacher-reviewed interventions</li>
          </ul>
        </div>
        <p className="text-xs text-brand-200">Learner data is processed under the Data Privacy Act of 2012 (RA 10173). Use only for authorized school purposes.</p>
        <div className="pointer-events-none absolute -right-24 -bottom-24 size-96 rounded-full bg-brand-800/40" aria-hidden />
      </aside>
      <main className="flex items-center justify-center bg-slate-50 px-4 py-10">
        <div className="w-full max-w-sm">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <span className="rounded-lg bg-brand-900 p-1.5 text-white"><GraduationCap className="size-5" /></span>
            <span className="text-lg font-semibold text-brand-950">ASSESSIFY</span>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
          <div className="mt-6">{children}</div>
        </div>
      </main>
    </div>
  );
}
