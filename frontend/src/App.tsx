import { lazy, Suspense, type ReactNode } from "react";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import { Spinner } from "@/components/ui";
import { homePath, useAuth } from "@/lib/auth";
import type { Role } from "@/lib/types";
import LoginPage from "@/pages/auth/LoginPage";

const ForgotPasswordPage = lazy(() => import("@/pages/auth/ForgotPasswordPage"));
const ResetPasswordPage = lazy(() => import("@/pages/auth/ResetPasswordPage"));
const ForceChangePasswordPage = lazy(() => import("@/pages/auth/ForceChangePasswordPage"));
const TeacherDashboard = lazy(() => import("@/pages/dashboard/TeacherDashboard"));
const SchoolDashboard = lazy(() => import("@/pages/dashboard/SchoolDashboard"));
const AdminDashboard = lazy(() => import("@/pages/dashboard/AdminDashboard"));
const StudentDashboard = lazy(() => import("@/pages/student/StudentDashboard"));
const ExamPage = lazy(() => import("@/pages/student/ExamPage"));
const StudentResultsPage = lazy(() => import("@/pages/student/StudentResultsPage"));
const StudentResultDetail = lazy(() => import("@/pages/student/StudentResultDetail"));
const StudentPerformancePage = lazy(() => import("@/pages/student/StudentPerformancePage"));
const ClassesPage = lazy(() => import("@/pages/classes/ClassesPage"));
const ClassDetailPage = lazy(() => import("@/pages/classes/ClassDetailPage"));
const LearnersPage = lazy(() => import("@/pages/learners/LearnersPage"));
const LearnerProfilePage = lazy(() => import("@/pages/learners/LearnerProfilePage"));
const CurriculumPage = lazy(() => import("@/pages/curriculum/CurriculumPage"));
const QuestionBankPage = lazy(() => import("@/pages/questions/QuestionBankPage"));
const GeneratorPage = lazy(() => import("@/pages/ai/GeneratorPage"));
const AssistantPage = lazy(() => import("@/pages/ai/AssistantPage"));
const TosListPage = lazy(() => import("@/pages/tos/TosListPage"));
const TosEditorPage = lazy(() => import("@/pages/tos/TosEditorPage"));
const AssessmentsPage = lazy(() => import("@/pages/assessments/AssessmentsPage"));
const AssessmentDetailPage = lazy(() => import("@/pages/assessments/AssessmentDetailPage"));
const AssessmentPreviewPage = lazy(() => import("@/pages/assessments/AssessmentPreviewPage"));
const GradingQueuePage = lazy(() => import("@/pages/grading/GradingQueuePage"));
const GradeAttemptPage = lazy(() => import("@/pages/grading/GradeAttemptPage"));
const ItemAnalysisPage = lazy(() => import("@/pages/analytics/ItemAnalysisPage"));
const LearningAnalyticsPage = lazy(() => import("@/pages/analytics/LearningAnalyticsPage"));
const ReportsPage = lazy(() => import("@/pages/reports/ReportsPage"));
const ReportViewPage = lazy(() => import("@/pages/reports/ReportViewPage"));
const UsersPage = lazy(() => import("@/pages/admin/UsersPage"));
const SchoolsPage = lazy(() => import("@/pages/admin/SchoolsPage"));
const SettingsPage = lazy(() => import("@/pages/admin/SettingsPage"));
const AuditLogPage = lazy(() => import("@/pages/admin/AuditLogPage"));
const ProfilePage = lazy(() => import("@/pages/profile/ProfilePage"));
const NotFoundPage = lazy(() => import("@/pages/NotFoundPage"));

function RequireAuth({ children, roles }: { children: ReactNode; roles?: Role[] }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Spinner label="Checking your session..." />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  if (user.must_change_password && location.pathname !== "/change-password") return <Navigate to="/change-password" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to={homePath(user)} replace />;
  return <>{children}</>;
}

function Home() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  return <Navigate to={homePath(user)} replace />;
}

const STAFF: Role[] = ["system_admin", "school_admin", "teacher"];
const TEACHING: Role[] = ["school_admin", "teacher", "system_admin"];

export default function App() {
  return (
    <ErrorBoundary>
    <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/change-password" element={<RequireAuth><ForceChangePasswordPage /></RequireAuth>} />
        <Route path="/student/exam/:attemptId" element={<RequireAuth roles={["student"]}><ExamPage /></RequireAuth>} />
        <Route path="/reports/view/:report/:targetId" element={<RequireAuth roles={STAFF}><ReportViewPage /></RequireAuth>} />
        <Route path="/assessments/:id/preview" element={<RequireAuth roles={STAFF}><AssessmentPreviewPage /></RequireAuth>} />
        <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route index element={<Home />} />
          <Route path="dashboard" element={<RequireAuth roles={TEACHING}><TeacherDashboard /></RequireAuth>} />
          <Route path="school" element={<RequireAuth roles={["school_admin", "system_admin"]}><SchoolDashboard /></RequireAuth>} />
          <Route path="admin" element={<RequireAuth roles={["system_admin"]}><AdminDashboard /></RequireAuth>} />
          <Route path="student" element={<RequireAuth roles={["student"]}><StudentDashboard /></RequireAuth>} />
          <Route path="student/results" element={<RequireAuth roles={["student"]}><StudentResultsPage /></RequireAuth>} />
          <Route path="student/results/:attemptId" element={<RequireAuth roles={["student"]}><StudentResultDetail /></RequireAuth>} />
          <Route path="student/performance" element={<RequireAuth roles={["student"]}><StudentPerformancePage /></RequireAuth>} />
          <Route path="classes" element={<RequireAuth roles={STAFF}><ClassesPage /></RequireAuth>} />
          <Route path="classes/:id" element={<RequireAuth roles={STAFF}><ClassDetailPage /></RequireAuth>} />
          <Route path="learners" element={<RequireAuth roles={STAFF}><LearnersPage /></RequireAuth>} />
          <Route path="learners/:id" element={<RequireAuth roles={STAFF}><LearnerProfilePage /></RequireAuth>} />
          <Route path="curriculum" element={<RequireAuth roles={STAFF}><CurriculumPage /></RequireAuth>} />
          <Route path="questions" element={<RequireAuth roles={STAFF}><QuestionBankPage /></RequireAuth>} />
          <Route path="generator" element={<RequireAuth roles={STAFF}><GeneratorPage /></RequireAuth>} />
          <Route path="assistant" element={<RequireAuth roles={STAFF}><AssistantPage /></RequireAuth>} />
          <Route path="tos" element={<RequireAuth roles={STAFF}><TosListPage /></RequireAuth>} />
          <Route path="tos/new" element={<RequireAuth roles={STAFF}><TosEditorPage /></RequireAuth>} />
          <Route path="tos/:id" element={<RequireAuth roles={STAFF}><TosEditorPage /></RequireAuth>} />
          <Route path="assessments" element={<RequireAuth roles={STAFF}><AssessmentsPage /></RequireAuth>} />
          <Route path="assessments/:id" element={<RequireAuth roles={STAFF}><AssessmentDetailPage /></RequireAuth>} />
          <Route path="grading" element={<RequireAuth roles={STAFF}><GradingQueuePage /></RequireAuth>} />
          <Route path="grading/:attemptId" element={<RequireAuth roles={STAFF}><GradeAttemptPage /></RequireAuth>} />
          <Route path="item-analysis" element={<RequireAuth roles={STAFF}><ItemAnalysisPage /></RequireAuth>} />
          <Route path="item-analysis/:id" element={<RequireAuth roles={STAFF}><ItemAnalysisPage /></RequireAuth>} />
          <Route path="analytics" element={<RequireAuth roles={STAFF}><LearningAnalyticsPage /></RequireAuth>} />
          <Route path="reports" element={<RequireAuth roles={STAFF}><ReportsPage /></RequireAuth>} />
          <Route path="users" element={<RequireAuth roles={["system_admin", "school_admin"]}><UsersPage /></RequireAuth>} />
          <Route path="schools" element={<RequireAuth roles={["system_admin"]}><SchoolsPage /></RequireAuth>} />
          <Route path="settings" element={<RequireAuth roles={["system_admin"]}><SettingsPage /></RequireAuth>} />
          <Route path="audit" element={<RequireAuth roles={["system_admin", "school_admin"]}><AuditLogPage /></RequireAuth>} />
          <Route path="profile" element={<ProfilePage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </Suspense>
    </ErrorBoundary>
  );
}
