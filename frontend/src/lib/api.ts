import type {
  AnalyticsSummary,
  ApplicationStatus,
  ColdEmailResult,
  GmailStatus,
  HealthStatus,
  JobChatResponse,
  JobLead,
  JobMatch,
  JobApplication,
  OutreachEmail,
  PostDiscoveryResponse,
  ResumeUploadResult,
  SyncedJobEmail,
  TailoredResumeResult,
  UserProfile,
} from "@/types/applyos";

const configuredApiBaseUrl =
  process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_BASE_URL;

export const API_BASE_URL = (
  configuredApiBaseUrl ||
  (process.env.NODE_ENV === "production"
    ? "https://applyos-backend-rr8a.onrender.com"
    : "http://localhost:8000")
).replace(/\/$/, "");

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed (${res.status})`);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthStatus>("/health"),

  getProfile: () => request<UserProfile>("/api/profile"),
  updateProfile: (payload: Omit<UserProfile, "id" | "updated_at">) =>
    request<UserProfile>("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getAnalytics: () => request<AnalyticsSummary>("/api/applications/analytics"),
  listJobs: (params?: {
    query?: string;
    location?: string;
    role_type?: string;
    work_mode?: string;
  }) => {
    const query = new URLSearchParams();
    if (params?.query) query.set("query", params.query);
    if (params?.location) query.set("location", params.location);
    if (params?.role_type) query.set("role_type", params.role_type);
    if (params?.work_mode) query.set("work_mode", params.work_mode);
    const qs = query.toString();
    return request<JobLead[]>(`/jobs${qs ? `?${qs}` : ""}`);
  },
  ingestJobs: (payload: {
    refresh_source?: boolean;
    leads?: Array<Omit<JobLead, "id" | "posted_at" | "is_active"> & {
      posted_at?: string;
      is_active?: boolean;
    }>;
  } = {}) =>
    request<{
      added: number;
      skipped: number;
      total: number;
      source_errors: string[];
      sources: Record<string, number>;
    }>("/jobs/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  addManualJob: (
    payload: Omit<JobLead, "id" | "source" | "posted_at" | "is_active"> & {
      source?: string;
      posted_at?: string;
      is_active?: boolean;
    }
  ) =>
    request<JobLead>("/jobs/manual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  chatJobs: (payload: {
    message: string;
    history?: Array<{ role: "user" | "assistant"; content: string }>;
  }) =>
    request<JobChatResponse>("/chat/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  discoverPosts: (
    payload: {
      job_type: "internship" | "full-time";
      current_location: string;
      preferred_locations: string[];
      target_roles: string[];
    },
    signal?: AbortSignal
  ) =>
    request<PostDiscoveryResponse>("/chat/discover-posts", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }),
  uploadResume: async (file: File): Promise<ResumeUploadResult> => {
    const formData = new FormData();
    formData.append("file", file);
    const response = await fetch(`${API_BASE_URL}/api/profile/resume`, {
      method: "POST",
      body: formData,
      cache: "no-store",
    });
    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || `Resume upload failed (${response.status})`);
    }
    return response.json() as Promise<ResumeUploadResult>;
  },

  listApplications: (params?: { status?: string; q?: string }) => {
    const query = new URLSearchParams();
    if (params?.status && params.status !== "all") query.set("status", params.status);
    if (params?.q) query.set("q", params.q);
    const qs = query.toString();
    return request<JobApplication[]>(`/api/applications${qs ? `?${qs}` : ""}`);
  },
  getApplication: (id: number) => request<JobApplication>(`/api/applications/${id}`),
  createApplication: (payload: {
    company: string;
    role_title: string;
    job_url?: string;
    location?: string;
    work_mode?: string;
    salary_range?: string;
    status?: ApplicationStatus;
    job_description?: string;
    notes?: string;
  }) =>
    request<JobApplication>("/api/applications", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateApplication: (id: number, payload: Partial<JobApplication>) =>
    request<JobApplication>(`/api/applications/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteApplication: (id: number) =>
    request<void>(`/api/applications/${id}`, { method: "DELETE" }),

  tailorResume: (payload: {
    application_id?: number;
    company?: string;
    role_title?: string;
    job_description?: string;
  }) =>
    request<TailoredResumeResult>("/api/ai/tailor-resume", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateCoverLetter: (payload: {
    application_id?: number;
    company?: string;
    role_title?: string;
    job_description?: string;
    tone?: "professional" | "enthusiastic" | "concise";
  }) =>
    request<{ ai_mode: string; cover_letter_text: string }>("/api/ai/cover-letter", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  parseJob: (payload: { raw_text: string; job_url?: string }) =>
    request<{
      ai_mode: string;
      company: string;
      role_title: string;
      location: string;
      work_mode: string;
      salary_range: string;
      key_skills: string[];
    }>("/api/ai/parse-job", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  answerQuestion: (payload: {
    question: string;
    company?: string;
    role_title?: string;
    job_description?: string;
  }) =>
    request<{ ai_mode: string; answer: string }>("/api/ai/answer-question", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAutofillPayload: () => request<Record<string, unknown>>("/api/extension/autofill-payload"),

  generateColdEmail: (payload: {
    application_id?: number;
    company?: string;
    role_title?: string;
    job_description?: string;
    recipient_name?: string;
    recipient_email?: string;
    tone?: "concise" | "warm" | "direct";
    save_draft?: boolean;
  }) =>
    request<ColdEmailResult>("/api/ai/generate-cold-email", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getGmailStatus: () => request<GmailStatus>("/api/outreach/gmail/status"),
  getGmailAuthUrl: () => request<{ auth_url: string }>("/api/outreach/gmail/auth-url"),
  disconnectGmail: () =>
    request<{ disconnected: boolean }>("/api/outreach/gmail/disconnect", { method: "POST" }),
  listSyncedEmails: () => request<SyncedJobEmail[]>("/api/outreach/gmail/emails"),
  syncGmailEmails: () =>
    request<SyncedJobEmail[]>("/api/outreach/gmail/sync", { method: "POST" }),

  listOutreachDrafts: (params?: { status?: string; application_id?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set("status", params.status);
    if (params?.application_id !== undefined) {
      query.set("application_id", String(params.application_id));
    }
    const qs = query.toString();
    return request<OutreachEmail[]>(`/api/outreach/drafts${qs ? `?${qs}` : ""}`);
  },
  createOutreachDraft: (payload: {
    application_id?: number | null;
    company?: string;
    role_title?: string;
    recipient_name?: string;
    recipient_email?: string;
    subject: string;
    body: string;
    tone?: string;
    status?: string;
  }) =>
    request<OutreachEmail>("/api/outreach/drafts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateOutreachDraft: (id: number, payload: Partial<OutreachEmail>) =>
    request<OutreachEmail>(`/api/outreach/drafts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteOutreachDraft: (id: number) =>
    request<void>(`/api/outreach/drafts/${id}`, { method: "DELETE" }),
  sendVerifiedEmail: (payload: {
    draft_id?: number | null;
    application_id?: number | null;
    company?: string;
    role_title?: string;
    recipient_name?: string;
    recipient_email: string;
    subject: string;
    body: string;
  }) =>
    request<OutreachEmail>("/api/outreach/send-email", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};

export async function downloadPdf(url: string, filename: string, body?: object): Promise<void> {
  const res = await fetch(`${API_BASE_URL}${url}`, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    throw new Error(`PDF download failed (${res.status})`);
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}
