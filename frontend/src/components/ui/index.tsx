import type { UseQueryResult } from "@tanstack/react-query";
import { clsx, type ClassValue } from "clsx";
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle, type LucideIcon } from "lucide-react";
import {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { twMerge } from "tailwind-merge";
import { errorMessage } from "@/lib/api";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// ---------------------------------------------------------------- buttons
type Variant = "primary" | "secondary" | "ghost" | "danger" | "outline";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-brand-900 text-white hover:bg-brand-800 shadow-sm",
  secondary: "bg-brand-50 text-brand-900 hover:bg-brand-100",
  outline: "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 shadow-sm",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
  danger: "bg-red-600 text-white hover:bg-red-700 shadow-sm",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md";
  loading?: boolean;
  icon?: LucideIcon;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading, icon: Icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-60",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        VARIANTS[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : Icon ? <Icon className="size-4" aria-hidden /> : null}
      {children}
    </button>
  );
});

// ---------------------------------------------------------------- form controls
export function Field({ label, error, hint, children, required, htmlFor, className }: {
  label?: string; error?: string; hint?: string; children: ReactNode; required?: boolean; htmlFor?: string; className?: string;
}) {
  return (
    <div className={className}>
      {label && (
        <label className="label" htmlFor={htmlFor}>
          {label}
          {required && <span className="text-red-600"> *</span>}
        </label>
      )}
      {children}
      {hint && !error && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
      {error && <p className="mt-1 text-xs text-red-600" role="alert">{error}</p>}
    </div>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { label?: string; error?: string; hint?: string; wrapperClassName?: string }>(
  function Input({ label, error, hint, className, wrapperClassName, id, required, ...rest }, ref) {
    const auto = useId();
    const inputId = id ?? auto;
    return (
      <Field label={label} error={error} hint={hint} required={required} htmlFor={inputId} className={wrapperClassName}>
        <input ref={ref} id={inputId} required={required} aria-invalid={!!error} className={cn("input", error && "border-red-400", className)} {...rest} />
      </Field>
    );
  },
);

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string; error?: string; hint?: string; wrapperClassName?: string }>(
  function Textarea({ label, error, hint, className, wrapperClassName, id, required, rows = 3, ...rest }, ref) {
    const auto = useId();
    const inputId = id ?? auto;
    return (
      <Field label={label} error={error} hint={hint} required={required} htmlFor={inputId} className={wrapperClassName}>
        <textarea ref={ref} id={inputId} rows={rows} required={required} aria-invalid={!!error} className={cn("input", error && "border-red-400", className)} {...rest} />
      </Field>
    );
  },
);

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement> & {
  label?: string; error?: string; hint?: string; options: { value: string | number; label: string }[]; placeholder?: string; wrapperClassName?: string;
}>(function Select({ label, error, hint, options, placeholder, className, wrapperClassName, id, required, ...rest }, ref) {
  const auto = useId();
  const inputId = id ?? auto;
  return (
    <Field label={label} error={error} hint={hint} required={required} htmlFor={inputId} className={wrapperClassName}>
      <select ref={ref} id={inputId} required={required} aria-invalid={!!error} className={cn("input pr-8", className)} {...rest}>
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </Field>
  );
});

export function Checkbox({ label, checked, onChange, disabled, hint }: {
  label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: string;
}) {
  const id = useId();
  return (
    <div className="flex items-start gap-2">
      <input id={id} type="checkbox" className="mt-0.5 size-4 rounded border-slate-300 text-brand-900 focus:ring-brand-600" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <label htmlFor={id} className="text-sm text-slate-700">
        {label}
        {hint && <span className="block text-xs text-slate-500">{hint}</span>}
      </label>
    </div>
  );
}

// ---------------------------------------------------------------- display
export function Card({ children, className, title, actions, description }: {
  children: ReactNode; className?: string; title?: ReactNode; actions?: ReactNode; description?: ReactNode;
}) {
  return (
    <section className={cn("card", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <div>
            {title && <h2 className="text-sm font-semibold text-slate-900">{title}</h2>}
            {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

const BADGE: Record<string, string> = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  blue: "bg-brand-50 text-brand-800 ring-brand-200",
  green: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  orange: "bg-orange-50 text-orange-800 ring-orange-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  violet: "bg-violet-50 text-violet-800 ring-violet-200",
};

export function Badge({ children, tone = "slate", className }: { children: ReactNode; tone?: keyof typeof BADGE; className?: string }) {
  return <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap", BADGE[tone], className)}>{children}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  const tone: Record<string, keyof typeof BADGE> = {
    draft: "slate", published: "green", archived: "orange", in_progress: "blue", submitted: "blue", needs_review: "amber",
    graded: "green", pending_review: "amber", approved: "green", dismissed: "slate", completed: "blue", available: "green",
    upcoming: "blue", missed: "red", active: "green", inactive: "red", not_started: "slate",
  };
  const label: Record<string, string> = { needs_review: "Needs review", pending_review: "Pending review", in_progress: "In progress", not_started: "Not started" };
  return <Badge tone={tone[status] ?? "slate"}>{label[status] ?? status.charAt(0).toUpperCase() + status.slice(1).replace(/_/g, " ")}</Badge>;
}

const ALERT = {
  info: { cls: "border-brand-200 bg-brand-50 text-brand-900", icon: Info },
  success: { cls: "border-emerald-200 bg-emerald-50 text-emerald-900", icon: CheckCircle2 },
  warning: { cls: "border-amber-200 bg-amber-50 text-amber-900", icon: AlertTriangle },
  error: { cls: "border-red-200 bg-red-50 text-red-800", icon: XCircle },
};

export function Alert({ tone = "info", title, children, className }: { tone?: keyof typeof ALERT; title?: string; children?: ReactNode; className?: string }) {
  const { cls, icon: Icon } = ALERT[tone];
  return (
    <div className={cn("flex gap-2.5 rounded-lg border px-3 py-2.5 text-sm", cls, className)} role={tone === "error" ? "alert" : "status"}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className={cn(title && "mt-0.5", "text-[13px] leading-relaxed")}>{children}</div>}
      </div>
    </div>
  );
}

export function Spinner({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-500" role="status">
      <Loader2 className="size-5 animate-spin text-brand-700" aria-hidden />
      {label}
    </div>
  );
}

export function EmptyState({ icon: Icon = Info, title, children, action }: { icon?: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      <Icon className="size-8 text-slate-400" aria-hidden />
      <p className="mt-2 text-sm font-medium text-slate-800">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-slate-500">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <Alert tone="error" title="Could not load this information">
      <p>{errorMessage(error)}</p>
      {retry && <button type="button" className="mt-1 font-medium underline" onClick={retry}>Try again</button>}
    </Alert>
  );
}

/** Render loading / error states for a query, then the content. */
export function QueryState<T>({ query, children, loadingLabel }: { query: UseQueryResult<T>; children: (data: T) => ReactNode; loadingLabel?: string }) {
  if (query.isPending) return <Spinner label={loadingLabel} />;
  if (query.isError) return <ErrorState error={query.error} retry={() => query.refetch()} />;
  return <>{children(query.data as T)}</>;
}

export function PageHeader({ title, description, actions, back }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; back?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {back}
        <h1 className="text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-slate-500">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({ label, value, icon: Icon, hint, tone = "blue" }: { label: string; value: ReactNode; icon?: LucideIcon; hint?: ReactNode; tone?: "blue" | "green" | "amber" | "violet" | "slate" }) {
  const tones = { blue: "bg-brand-50 text-brand-800", green: "bg-emerald-50 text-emerald-700", amber: "bg-amber-50 text-amber-700", violet: "bg-violet-50 text-violet-700", slate: "bg-slate-100 text-slate-600" };
  return (
    <div className="card flex items-start gap-3 p-4">
      {Icon && (
        <span className={cn("rounded-lg p-2", tones[tone])}>
          <Icon className="size-5" aria-hidden />
        </span>
      )}
      <div className="min-w-0">
        <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">{label}</p>
        <p className="mt-0.5 text-2xl font-semibold text-slate-900 tabular-nums">{value}</p>
        {hint && <p className="mt-0.5 text-xs text-slate-500">{hint}</p>}
      </div>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { value: T; label: string; count?: number }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.value}
          type="button"
          role="tab"
          aria-selected={value === t.value}
          onClick={() => onChange(t.value)}
          className={cn(
            "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap transition",
            value === t.value ? "border-brand-900 text-brand-900" : "border-transparent text-slate-500 hover:text-slate-800",
          )}
        >
          {t.label}
          {t.count !== undefined && <span className="ml-1.5 rounded-full bg-slate-100 px-1.5 text-xs text-slate-600">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize) return <p className="mt-3 text-xs text-slate-500">{total} record(s)</p>;
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span className="text-xs">Page {page} of {pages} · {total} records</span>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</Button>
        <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</Button>
      </div>
    </div>
  );
}

export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-x-auto rounded-lg border border-slate-200 bg-white", className)}>
      <table className="table-base">{children}</table>
    </div>
  );
}

// ---------------------------------------------------------------- modal
export function Modal({ open, onClose, title, children, footer, size = "md" }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; size?: "sm" | "md" | "lg" | "xl";
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.querySelector<HTMLElement>("input,select,textarea,button")?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  const widths = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" };
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/40 p-0 sm:items-center sm:p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} className={cn("flex max-h-[92vh] w-full flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-2xl", widths[size])}>
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          <button type="button" onClick={onClose} className="rounded-md p-1 text-slate-500 hover:bg-slate-100" aria-label="Close">
            <X className="size-5" />
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "Confirm", danger, loading, onConfirm, onClose }: {
  open: boolean; title: string; message: ReactNode; confirmLabel?: string; danger?: boolean; loading?: boolean; onConfirm: () => void; onClose: () => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title} size="sm" footer={
      <>
        <Button variant="outline" onClick={onClose}>Cancel</Button>
        <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>{confirmLabel}</Button>
      </>
    }>
      <div className="text-sm text-slate-600">{message}</div>
    </Modal>
  );
}

// ---------------------------------------------------------------- toasts
type Toast = { id: number; tone: "success" | "error" | "info"; message: string };
const ToastContext = createContext<{ push: (tone: Toast["tone"], message: string) => void } | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((tone: Toast["tone"], message: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tone, message }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 7000 : 4000);
  }, []);
  const ctxValue = useMemo(() => ({ push }), [push]);
  return (
    <ToastContext.Provider value={ctxValue}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-4 z-[60] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={cn("pointer-events-auto rounded-lg border px-4 py-3 text-sm shadow-lg",
            t.tone === "success" ? "border-emerald-200 bg-white text-emerald-800" : t.tone === "error" ? "border-red-200 bg-white text-red-700" : "border-slate-200 bg-white text-slate-700")}>
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  const push = ctx?.push;
  const api = useMemo(() => ({
    success: (m: string) => push?.("success", m),
    error: (e: unknown) => push?.("error", typeof e === "string" ? e : errorMessage(e)),
    info: (m: string) => push?.("info", m),
  }), [push]);
  if (!ctx) throw new Error("useToast must be used inside ToastProvider");
  return api;
}

export function ProgressBar({ value, max = 100, tone = "blue" }: { value: number | null | undefined; max?: number; tone?: "blue" | "green" | "amber" | "orange" }) {
  const pct = value === null || value === undefined ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  const colors = { blue: "bg-series-1", green: "bg-status-good", amber: "bg-status-warning", orange: "bg-status-serious" };
  return (
    <div className="h-2 w-full rounded-full bg-slate-100" role="progressbar" aria-valuenow={value ?? 0} aria-valuemin={0} aria-valuemax={max}>
      <div className={cn("h-2 rounded-full", colors[tone])} style={{ width: `${pct}%` }} />
    </div>
  );
}
