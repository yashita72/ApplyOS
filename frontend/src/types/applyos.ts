export type ApplicationStatus = "saved" | "applied" | "interviewing" | "offer" | "rejected";

export interface ExperienceItem {
  id: string;
  company: string;
  title: string;
  location: string;
  start_date: string;
  end_date: string;
  bullets: string[];
}

export interface EducationItem {
  id: string;
  institution: string;
  degree: string;
  field_of_study: string;
  start_date: string;
  end_date: string;
  gpa: string;
}

export interface ProjectItem {
  id: string;
  name: string;
  description: string;
  url: string;
  technologies: string[];
}

export interface CustomQAItem {
  id: string;
  question: string;
  answer: string;
  keywords: string[];
}

export interface UserProfile {
  id: number;
  first_name: string;
  last_name: string;
  full_name: string;
  email: string;
  phone: string;
  location: string;
  city: string;
  state: string;
  country: string;
  postal_code: string;
  linkedin_url: string;
  github_url: string;
  portfolio_url: string;
  headline: string;
  summary: string;
  work_authorization: string;
  requires_sponsorship: boolean;
  willing_to_relocate: boolean;
  desired_salary: string;
  notice_period: string;
  years_of_experience: number;
  experiences: ExperienceItem[];
  education: EducationItem[];
  skills: string[];
  projects: ProjectItem[];
  custom_qa: CustomQAItem[];
  updated_at: string;
}

export type SkillMatchType = "exact" | "canonical_equivalence" | "no_profile_evidence";

export type ScoreSource = "gemini" | "deterministic_fallback";

export interface SkillMatchEvidence {
  canonical_id: string;
  canonical_name: string;
  detected_jd_terms: string[];
  profile_evidence: string | null;
  profile_aliases?: string[];
  match_type: SkillMatchType;
  guidance: string | null;
}

export interface SkillGapAnalysis {
  detected_skill_count: number;
  matched_skill_count: number;
  missing_skill_count: number;
  deterministic_coverage_pct: number;
  has_evidence: boolean;
  score_source: ScoreSource;
  items: SkillMatchEvidence[];
}

export interface TailoredResumeResult {
  ai_mode: "gemini" | "template_fallback";
  match_score: number;
  matched_keywords: string[];
  missing_keywords: string[];
  tailored_headline: string;
  tailored_summary: string;
  highlighted_skills: string[];
  tailored_experiences: ExperienceItem[];
  recommendations: string[];
  skill_gap_analysis?: SkillGapAnalysis | null;
}

export interface JobApplication {
  id: number;
  company: string;
  role_title: string;
  job_url: string;
  location: string;
  work_mode: string;
  salary_range: string;
  status: ApplicationStatus;
  job_description: string;
  match_score: number | null;
  missing_keywords: string[];
  tailored_resume: TailoredResumeResult | null;
  cover_letter_text: string;
  notes: string;
  applied_at: string | null;
  created_at: string;
  updated_at: string;
}

export type JobWorkMode = "remote" | "hybrid" | "onsite";
export type JobRoleType = "internship" | "full-time" | "fresher";

export interface JobLead {
  id: number;
  title: string;
  company: string;
  location: string;
  work_mode: JobWorkMode;
  role_type: JobRoleType;
  skills_tags: string[];
  source: string;
  apply_url: string | null;
  description: string;
  recruiter_email: string;
  posted_at: string;
  is_active: boolean;
}

export interface JobMatch extends JobLead {
  match_reason: string;
  match_score: number;
}

export interface JobChatResponse {
  reply: string;
  jobs: JobMatch[];
}

export interface HiringPost {
  id: number;
  title: string;
  author_or_company: string;
  snippet: string;
  post_url: string;
  extracted_email: string;
  location: string;
  role_type: string;
  source: string;
}

export interface PostDiscoveryResponse {
  reply: string;
  posts: HiringPost[];
  search_mode: "search_api" | "database_fallback";
  warning: string;
}

export interface ResumeUploadResult {
  file_name: string;
  extracted_skills: string[];
}

export interface AnalyticsSummary {
  total_applications: number;
  by_status: Record<ApplicationStatus, number>;
  response_rate: number;
  avg_match_score: number | null;
  recent_applications: JobApplication[];
}

export interface HealthStatus {
  status: string;
  database: string;
  redis: string;
  gemini_configured: boolean;
}

export type OutreachStatus = "draft" | "verified" | "sent" | "failed";

export interface ColdEmailResult {
  ai_mode: "gemini" | "template_fallback";
  subject: string;
  body: string;
  draft_id: number | null;
}

export interface OutreachEmail {
  id: number;
  application_id: number | null;
  company: string;
  role_title: string;
  recipient_name: string;
  recipient_email: string;
  subject: string;
  body: string;
  tone: string;
  status: OutreachStatus;
  gmail_message_id: string;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface GmailStatus {
  oauth_configured: boolean;
  connected: boolean;
  email: string;
  synced_count: number;
}

export interface SyncedJobEmail {
  id: number;
  gmail_message_id: string;
  sender: string;
  subject: string;
  snippet: string;
  category: string;
  received_at: string;
  created_at: string;
}
