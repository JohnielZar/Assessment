import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Bell,
  BookOpenCheck,
  Bot,
  Building2,
  ClipboardCheck,
  ClipboardList,
  FileBarChart2,
  FileSpreadsheet,
  GraduationCap,
  LayoutDashboard,
  Library,
  LogOut,
  Menu,
  ScrollText,
  Settings,
  Sparkles,
  Table2,
  UserCircle2,
  Users,
  UsersRound,
  X,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { cn } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate } from "@/lib/format";
import type { Notification, User } from "@/lib/types";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  show: (u: User, can: (p: string) => boolean) => boolean;
}

const NAV: { heading: string; items: NavItem[] }[] = [
  {
    heading: "Overview",
    items: [
      { to: "/admin", label: "Admin Dashboard", icon: LayoutDashboard, show: (u) => u.role === "system_admin" },
      { to: "/school", label: "School Dashboard", icon: LayoutDashboard, show: (u) => u.role === "school_admin" || u.role === "system_admin" },
      { to: "/dashboard", label: "Teacher Dashboard", icon: LayoutDashboard, show: (u) => u.role === "teacher" },
      { to: "/student", label: "My Dashboard", icon: LayoutDashboard, show: (u) => u.role === "student" },
      { to: "/student/results", label: "My Results", icon: ClipboardCheck, show: (u) => u.role === "student" },
      { to: "/student/performance", label: "My Progress", icon: BarChart3, show: (u) => u.role === "student" },
    ],
  },
  {
    heading: "Classes",
    items: [
      { to: "/classes", label: "Classes & Sections", icon: UsersRound, show: (_u, can) => can("classes.manage") || can("sections.manage") },
      { to: "/learners", label: "Learners", icon: GraduationCap, show: (_u, can) => can("students.manage") },
      { to: "/curriculum", label: "Subjects & Competencies", icon: Library, show: (u, can) => u.role !== "student" && (can("curriculum.manage") || can("competencies.manage")) },
    ],
  },
  {
    heading: "Assessment",
    items: [
      { to: "/questions", label: "Question Bank", icon: BookOpenCheck, show: (u, can) => u.role !== "system_admin" && can("questions.manage") },
      { to: "/generator", label: "AI Assessment Generator", icon: Sparkles, show: (u, can) => u.role !== "system_admin" && can("ai.use") },
      { to: "/tos", label: "TOS Generator", icon: Table2, show: (u, can) => u.role !== "system_admin" && can("tos.manage") },
      { to: "/assessments", label: "Assessments", icon: ClipboardList, show: (u, can) => can("assessments.manage") || u.role === "school_admin" },
      { to: "/grading", label: "Grading", icon: ClipboardCheck, show: (u, can) => u.role !== "system_admin" && can("grading.manage") },
    ],
  },
  {
    heading: "Insights",
    items: [
      { to: "/item-analysis", label: "Item Analysis", icon: BarChart3, show: (u, can) => u.role !== "system_admin" && can("analytics.view") },
      { to: "/analytics", label: "Learning Analytics", icon: FileBarChart2, show: (_u, can) => can("analytics.view") || can("analytics.school") },
      { to: "/reports", label: "Reports", icon: FileSpreadsheet, show: (_u, can) => can("reports.generate") || can("reports.school") },
      { to: "/assistant", label: "AI Teaching Assistant", icon: Bot, show: (u, can) => u.role !== "system_admin" && can("ai.use") },
    ],
  },
  {
    heading: "Administration",
    items: [
      { to: "/users", label: "User Management", icon: Users, show: (_u, can) => can("users.manage") || can("users.manage_school") },
      { to: "/schools", label: "Schools", icon: Building2, show: (_u, can) => can("schools.manage") },
      { to: "/settings", label: "System Settings", icon: Settings, show: (_u, can) => can("settings.manage") },
      { to: "/audit", label: "Audit Log", icon: ScrollText, show: (_u, can) => can("audit.view") },
    ],
  },
];

function NotificationsMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const q = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api.get<{ items: Notification[]; unread: number }>("/notifications", { limit: 15 }),
    refetchInterval: 60_000,
  });
  const readAll = useMutation({ mutationFn: () => api.post("/notifications/read-all"), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  const readOne = useMutation({ mutationFn: (id: number) => api.post(`/notifications/${id}/read`), onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }) });
  useEffect(() => {
    const close = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const unread = q.data?.unread ?? 0;
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="relative rounded-lg p-2 text-slate-600 hover:bg-slate-100" aria-label={`Notifications (${unread} unread)`} onClick={() => setOpen((o) => !o)}>
        <Bell className="size-5" />
        {unread > 0 && <span className="absolute top-1 right-1 min-w-4 rounded-full bg-red-600 px-1 text-[10px] font-semibold text-white">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-80 rounded-xl border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <p className="text-sm font-semibold">Notifications</p>
            {unread > 0 && <button type="button" className="text-xs font-medium text-brand-800 hover:underline" onClick={() => readAll.mutate()}>Mark all read</button>}
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {(q.data?.items ?? []).length === 0 && <li className="px-4 py-6 text-center text-sm text-slate-500">No notifications yet.</li>}
            {(q.data?.items ?? []).map((n) => (
              <li key={n.id}>
                <button type="button" className={cn("block w-full px-4 py-2.5 text-left hover:bg-slate-50", !n.is_read && "bg-brand-50/50")}
                  onClick={() => { readOne.mutate(n.id); setOpen(false); if (n.link) navigate(n.link); }}>
                  <p className="text-sm font-medium text-slate-800">{n.title}</p>
                  {n.message && <p className="text-xs text-slate-500">{n.message}</p>}
                  <p className="mt-0.5 text-[11px] text-slate-400">{fmtDate(n.created_at, true)}</p>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function AppLayout() {
  const { user, logout, can } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  useEffect(() => setMobileOpen(false), [location.pathname]);
  if (!user) return null;

  const sections = NAV.map((s) => ({ ...s, items: s.items.filter((i) => i.show(user, can)) })).filter((s) => s.items.length);

  const sidebar = (
    <nav className="flex h-full flex-col" aria-label="Main navigation">
      <Link to="/" className="flex items-center gap-2.5 px-5 py-5">
        <img src="/favicon.svg" alt="" className="size-8" />
        <div>
          <p className="text-base font-bold tracking-tight text-white">ASSESSIFY</p>
          <p className="text-[10px] tracking-wide text-brand-200 uppercase">Assessment & Learning Analytics</p>
        </div>
      </Link>
      <div className="flex-1 overflow-y-auto px-3 pb-4">
        {sections.map((s) => (
          <div key={s.heading} className="mt-4">
            <p className="px-2 pb-1 text-[10px] font-semibold tracking-widest text-brand-300 uppercase">{s.heading}</p>
            {s.items.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.to === "/student"}
                className={({ isActive }) => cn("flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition",
                  isActive ? "bg-white/15 font-medium text-white" : "text-brand-100 hover:bg-white/10 hover:text-white")}>
                <item.icon className="size-4 shrink-0" aria-hidden />
                {item.label}
              </NavLink>
            ))}
          </div>
        ))}
      </div>
      <div className="border-t border-white/10 p-3">
        <NavLink to="/profile" className={({ isActive }) => cn("flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm", isActive ? "bg-white/15 text-white" : "text-brand-100 hover:bg-white/10")}>
          <UserCircle2 className="size-4" aria-hidden /> Profile & Account
        </NavLink>
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="no-print fixed inset-y-0 left-0 z-30 hidden w-64 bg-brand-950 lg:block">{sidebar}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-brand-950 shadow-xl">
            <button type="button" className="absolute top-4 right-3 rounded-md p-1 text-brand-100 hover:bg-white/10" onClick={() => setMobileOpen(false)} aria-label="Close menu">
              <X className="size-5" />
            </button>
            {sidebar}
          </aside>
        </div>
      )}
      <header className="no-print sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
        <div className="flex items-center gap-2">
          <button type="button" className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu className="size-5" />
          </button>
          <p className="hidden truncate text-sm text-slate-500 sm:block">{user.school?.name ?? "All schools"}</p>
        </div>
        <div className="flex items-center gap-1">
          <NotificationsMenu />
          <div className="mx-2 hidden text-right sm:block">
            <p className="text-sm leading-tight font-medium text-slate-800">{user.full_name}</p>
            <p className="text-xs leading-tight text-slate-500">{user.role_name}</p>
          </div>
          <button type="button" className="rounded-lg p-2 text-slate-600 hover:bg-slate-100" aria-label="Sign out" title="Sign out"
            onClick={async () => { await logout(); navigate("/login"); }}>
            <LogOut className="size-5" />
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6">
        <ErrorBoundary resetKey={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  );
}
