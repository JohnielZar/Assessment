export type Role = "system_admin" | "school_admin" | "teacher" | "student";

export interface SchoolBrief {
  id: number;
  name: string;
  school_code?: string | null;
}

export interface User {
  id: number;
  username: string;
  email: string | null;
  full_name: string;
  role: Role;
  role_name: string;
  school: SchoolBrief | null;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string;
  permissions?: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Option {
  id: number;
  label: string;
  text: string;
  is_correct: boolean;
}

export interface Question {
  id: number;
  question_type: string;
  stem: string;
  options: Option[];
  answer_key: Record<string, any>;
  explanation: string;
  learning_objective: string;
  difficulty: string;
  cognitive_level: string;
  points: number;
  language: string;
  subject_id: number | null;
  subject: string | null;
  grade_level_id: number | null;
  grade_level: string | null;
  quarter: number | null;
  competency_id: number | null;
  competency: string | null;
  competency_verified: boolean | null;
  image_attachment_id: number | null;
  image_url: string | null;
  rubric_id: number | null;
  rubric: any[] | null;
  tags: string[];
  visibility: string;
  source: string;
  ai_provider: string | null;
  review_status: string;
  is_archived: boolean;
  owner_id: number;
  owner_name: string;
  usage_count?: number;
  can_edit?: boolean;
  created_at: string;
}

export interface Subject {
  id: number;
  code: string;
  name: string;
  description: string;
  is_active: boolean;
}

export interface GradeLevel {
  id: number;
  code: string;
  name: string;
  key_stage: string;
  sort_order: number;
  is_active: boolean;
}

export interface Competency {
  id: number;
  curriculum_version_id: number;
  curriculum_version: string;
  subject_id: number;
  subject: string;
  grade_level_id: number;
  grade_level: string;
  quarter: number;
  code: string | null;
  description: string;
  source_reference: string | null;
  is_illustrative: boolean;
  is_verified: boolean;
  is_active: boolean;
  question_count?: number;
}

export interface CurriculumVersion {
  id: number;
  name: string;
  description: string;
  effective_school_year: string | null;
  is_active: boolean;
}

export interface Section {
  id: number;
  school_id: number;
  grade_level_id: number;
  grade_level: string;
  name: string;
  school_year: string;
  adviser_id: number | null;
  adviser_name: string | null;
  is_archived: boolean;
  class_count?: number;
}

export interface SchoolClass {
  id: number;
  school_id: number;
  name: string;
  description: string;
  school_year: string;
  section_id: number;
  section: string;
  grade_level_id: number;
  grade_level: string;
  subject_id: number;
  subject: string;
  teacher_id: number;
  teacher_name: string;
  is_archived: boolean;
  learner_count?: number;
}

export interface Learner {
  id: number;
  school_id: number;
  lrn: string;
  first_name: string;
  middle_name: string | null;
  last_name: string;
  full_name: string;
  sex: string | null;
  grade_level_id: number | null;
  grade_level: string | null;
  is_archived: boolean;
  has_account: boolean;
  user_id?: number | null;
  username: string | null;
  account_active: boolean | null;
  created_at: string;
  classes?: { class_id: number; name: string; status: string }[];
}

export interface Assessment {
  id: number;
  title: string;
  description: string;
  instructions: string;
  assessment_type: string;
  subject_id: number | null;
  subject: string | null;
  grade_level_id: number | null;
  grade_level: string | null;
  quarter: number | null;
  language: string;
  duration_minutes: number | null;
  passing_percentage: number;
  randomize_questions: boolean;
  randomize_options: boolean;
  max_attempts: number;
  results_release: string;
  results_released_at: string | null;
  blueprint_id: number | null;
  status: "draft" | "published" | "archived";
  published_at: string | null;
  owner_id: number;
  owner_name: string;
  item_count: number;
  total_points: number;
  assignment_count: number;
  attempt_count: number;
  pending_review: number;
  created_at: string;
  updated_at: string;
}

export interface TosEntry {
  competency_id: number | null;
  competency_text: string;
  instructional_hours: number;
  weight_percent: number;
  total_items: number;
  remember: number;
  understand: number;
  apply: number;
  analyze: number;
  evaluate: number;
  create: number;
  item_placement?: string | null;
}

export interface Blueprint {
  id: number;
  title: string;
  subject_id: number | null;
  subject: string | null;
  grade_level_id: number | null;
  grade_level: string | null;
  quarter: number | null;
  school_year: string | null;
  total_items: number;
  total_hours: number;
  cognitive_weights: Record<string, number>;
  notes: string;
  entries: TosEntry[];
  level_totals: Record<string, number>;
  errors: string[];
  linked_assessments?: number;
  created_at: string;
}

export interface Notification {
  id: number;
  title: string;
  message: string;
  link: string | null;
  is_read: boolean;
  created_at: string;
}

export interface Recommendation {
  id: number;
  rec_type: "remediation" | "reinforcement" | "enrichment";
  status: "pending_review" | "approved" | "dismissed" | "completed";
  evidence: string;
  recommendation: string;
  activities: string[];
  teacher_notes: string | null;
  generated_by: string;
  created_at: string;
  reviewed_at: string | null;
  student_id: number | null;
  student_name: string | null;
  class_id: number | null;
  class_name: string | null;
  competency_id: number | null;
  competency: string | null;
  /** Learner-facing heading (student endpoints only). */
  label?: string;
}
