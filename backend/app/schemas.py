from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


ApplicationStatus = Literal["saved", "applied", "interviewing", "offer", "rejected"]
JobWorkMode = Literal["remote", "hybrid", "onsite"]
JobRoleType = Literal["internship", "full-time", "fresher"]


class JobLeadCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    company: str = Field(min_length=1, max_length=200)
    location: str = Field(default="", max_length=255)
    work_mode: JobWorkMode = "onsite"
    role_type: JobRoleType = "full-time"
    skills_tags: list[str] = Field(default_factory=list)
    source: str = Field(default="manual", max_length=80)
    apply_url: str | None = Field(default=None, max_length=1000)
    description: str = ""
    recruiter_email: str = Field(default="", max_length=255)
    posted_at: datetime | None = None
    is_active: bool = True


class JobLeadResponse(BaseModel):
    id: int
    title: str
    company: str
    location: str
    work_mode: str
    role_type: str
    skills_tags: list[str]
    source: str
    apply_url: str | None
    description: str
    recruiter_email: str
    posted_at: datetime
    is_active: bool

    model_config = {"from_attributes": True}


class JobIngestRequest(BaseModel):
    refresh_source: bool = True
    leads: list[JobLeadCreate] = Field(default_factory=list)


class JobIngestResponse(BaseModel):
    added: int
    skipped: int
    total: int
    source_errors: list[str] = Field(default_factory=list)
    sources: dict[str, int] = Field(default_factory=dict)


class JobChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1000)


class JobChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[JobChatMessage] = Field(default_factory=list)


class JobMatchResponse(JobLeadResponse):
    match_reason: str
    match_score: int = Field(ge=0, le=100)


class JobChatResponse(BaseModel):
    reply: str
    jobs: list[JobMatchResponse]


class ExperienceItem(BaseModel):
    id: str = ""
    company: str
    title: str
    location: str = ""
    start_date: str = ""
    end_date: str = "Present"
    bullets: list[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    id: str = ""
    institution: str
    degree: str
    field_of_study: str = ""
    start_date: str = ""
    end_date: str = ""
    gpa: str = ""


class ProjectItem(BaseModel):
    id: str = ""
    name: str
    description: str = ""
    url: str = ""
    technologies: list[str] = Field(default_factory=list)


class CustomQAItem(BaseModel):
    id: str = ""
    question: str
    answer: str
    keywords: list[str] = Field(default_factory=list)


class ProfileBase(BaseModel):
    first_name: str = ""
    last_name: str = ""
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    city: str = ""
    state: str = ""
    country: str = ""
    postal_code: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    headline: str = ""
    summary: str = ""
    work_authorization: str = "Authorized to work"
    requires_sponsorship: bool = False
    willing_to_relocate: bool = True
    desired_salary: str = ""
    notice_period: str = "2 weeks"
    years_of_experience: int = 0
    experiences: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    custom_qa: list[CustomQAItem] = Field(default_factory=list)


class ProfileResponse(ProfileBase):
    id: int
    updated_at: datetime

    model_config = {"from_attributes": True}


class ApplicationCreate(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    role_title: str = Field(min_length=1, max_length=255)
    job_url: str = ""
    location: str = ""
    work_mode: str = "Hybrid"
    salary_range: str = ""
    status: ApplicationStatus = "saved"
    job_description: str = ""
    notes: str = ""


class ApplicationUpdate(BaseModel):
    company: str | None = None
    role_title: str | None = None
    job_url: str | None = None
    location: str | None = None
    work_mode: str | None = None
    salary_range: str | None = None
    status: ApplicationStatus | None = None
    job_description: str | None = None
    match_score: int | None = None
    missing_keywords: list[str] | None = None
    tailored_resume: dict | None = None
    cover_letter_text: str | None = None
    notes: str | None = None


class ApplicationResponse(BaseModel):
    id: int
    company: str
    role_title: str
    job_url: str
    location: str
    work_mode: str
    salary_range: str
    status: ApplicationStatus
    job_description: str
    match_score: int | None = None
    missing_keywords: list[str] = Field(default_factory=list)
    tailored_resume: dict | None = None
    cover_letter_text: str = ""
    notes: str = ""
    applied_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AnalyticsResponse(BaseModel):
    total_applications: int
    by_status: dict[str, int]
    response_rate: float
    avg_match_score: float | None
    recent_applications: list[ApplicationResponse]


class TailorResumeRequest(BaseModel):
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    job_description: str = ""


class TailorResumeResponse(BaseModel):
    ai_mode: Literal["gemini", "template_fallback"]
    match_score: int
    matched_keywords: list[str]
    missing_keywords: list[str]
    tailored_headline: str
    tailored_summary: str
    highlighted_skills: list[str]
    tailored_experiences: list[ExperienceItem]
    recommendations: list[str]


class CoverLetterRequest(BaseModel):
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    job_description: str = ""
    tone: Literal["professional", "enthusiastic", "concise"] = "professional"


class CoverLetterResponse(BaseModel):
    ai_mode: Literal["gemini", "template_fallback"]
    cover_letter_text: str


class AnswerQuestionRequest(BaseModel):
    question: str = Field(min_length=1)
    company: str = ""
    role_title: str = ""
    job_description: str = ""
    max_words: int = 120


class AnswerQuestionResponse(BaseModel):
    ai_mode: Literal["gemini", "vault_match", "template_fallback"]
    answer: str


class ParseJobRequest(BaseModel):
    raw_text: str = Field(min_length=10)
    job_url: str = ""


class ParseJobResponse(BaseModel):
    ai_mode: Literal["gemini", "template_fallback"]
    company: str
    role_title: str
    location: str
    work_mode: str
    salary_range: str
    key_skills: list[str]


class ResumePdfRequest(BaseModel):
    application_id: int | None = None
    tailored_resume: dict | None = None


class CoverLetterPdfRequest(BaseModel):
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    cover_letter_text: str = ""


OutreachStatus = Literal["draft", "verified", "sent", "failed"]


class ColdEmailRequest(BaseModel):
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    job_description: str = ""
    recipient_name: str = ""
    recipient_email: str = ""
    tone: Literal["concise", "warm", "direct"] = "concise"
    save_draft: bool = True


class ColdEmailResponse(BaseModel):
    ai_mode: Literal["gemini", "template_fallback"]
    subject: str
    body: str
    draft_id: int | None = None


class OutreachCreate(BaseModel):
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    recipient_name: str = ""
    recipient_email: str = ""
    subject: str = ""
    body: str = ""
    tone: str = "concise"
    status: OutreachStatus = "draft"


class OutreachUpdate(BaseModel):
    recipient_name: str | None = None
    recipient_email: str | None = None
    subject: str | None = None
    body: str | None = None
    status: OutreachStatus | None = None


class OutreachResponse(BaseModel):
    id: int
    application_id: int | None = None
    company: str
    role_title: str
    recipient_name: str
    recipient_email: str
    subject: str
    body: str
    tone: str
    status: OutreachStatus
    gmail_message_id: str = ""
    sent_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SendEmailRequest(BaseModel):
    draft_id: int | None = None
    application_id: int | None = None
    company: str = ""
    role_title: str = ""
    recipient_name: str = ""
    recipient_email: str = Field(min_length=3)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


class GmailStatusResponse(BaseModel):
    oauth_configured: bool
    connected: bool
    email: str = ""
    synced_count: int = 0


class SyncedJobEmailResponse(BaseModel):
    id: int
    gmail_message_id: str
    sender: str
    subject: str
    snippet: str
    category: str
    received_at: str
    created_at: datetime

    model_config = {"from_attributes": True}
