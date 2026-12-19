"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowUpRight,
  BriefcaseBusiness,
  LoaderCircle,
  Mail,
  Plus,
  RefreshCw,
  Send,
  Sparkles,
  Bookmark,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import type { ApplicationStatus, JobApplication, JobMatch, JobWorkMode } from "@/types/applyos";

type ChatEntry = {
  id: string;
  role: "user" | "assistant";
  content: string;
  jobs?: JobMatch[];
};

const QUICK_PROMPTS = [
  "Remote AI/ML Interns",
  "Noida / Delhi NCR Freshers",
  "SDE Internships (Python/Java)",
];

const STATUS_LABELS: Record<ApplicationStatus, string> = {
  saved: "Saved",
  applied: "Applied",
  interviewing: "Interviewing",
  offer: "Offer",
  rejected: "Rejected",
};

function trackedApplication(apps: JobApplication[], job: JobMatch) {
  return apps.find(
    (app) =>
      (job.apply_url && app.job_url === job.apply_url) ||
      (app.company.toLowerCase() === job.company.toLowerCase() &&
        app.role_title.toLowerCase() === job.title.toLowerCase())
  );
}

export default function JobHunterPage() {
  const router = useRouter();
  const [messages, setMessages] = useState<ChatEntry[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [apps, setApps] = useState<JobApplication[]>([]);
  const [loadingChat, setLoadingChat] = useState(false);
  const [busyJobId, setBusyJobId] = useState<number | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState("");
  const [manualOpen, setManualOpen] = useState(false);
  const [outreachJob, setOutreachJob] = useState<JobMatch | null>(null);
  const [recipientEmail, setRecipientEmail] = useState("");

  const [manualTitle, setManualTitle] = useState("");
  const [manualCompany, setManualCompany] = useState("");
  const [manualLocation, setManualLocation] = useState("");
  const [manualMode, setManualMode] = useState<JobWorkMode>("onsite");
  const [manualRoleType, setManualRoleType] = useState<"internship" | "full-time" | "fresher">("internship");
  const [manualUrl, setManualUrl] = useState("");
  const [manualSkills, setManualSkills] = useState("");
  const [manualDescription, setManualDescription] = useState("");
  const [manualRecruiterEmail, setManualRecruiterEmail] = useState("");
  const [savingManual, setSavingManual] = useState(false);

  useEffect(() => {
    api.listApplications().then(setApps).catch(() => setApps([]));
  }, []);

  const sendMessage = useCallback(async (value: string) => {
    const message = value.trim();
    if (!message || loadingChat) return;
    const history = messages.map(({ role, content }) => ({ role, content }));
    setMessages((current) => [
      ...current,
      { id: `user-${Date.now()}`, role: "user", content: message },
    ]);
    setChatInput("");
    setLoadingChat(true);
    setNotice("");
    try {
      const result = await api.chatJobs({ message, history });
      setMessages((current) => [
        ...current,
        {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: result.reply,
          jobs: result.jobs,
        },
      ]);
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          id: `error-${Date.now()}`,
          role: "assistant",
          content: error instanceof Error ? error.message : "Could not search jobs. Please try again.",
        },
      ]);
    } finally {
      setLoadingChat(false);
    }
  }, [loadingChat, messages]);

  const ensureTracked = async (job: JobMatch) => {
    const existing = trackedApplication(apps, job);
    if (existing) return existing;
    const created = await api.createApplication({
      company: job.company,
      role_title: job.title,
      job_url: job.apply_url || "",
      location: job.location,
      work_mode: job.work_mode,
      status: "saved",
      job_description: job.description,
      notes: `Discovered via ${job.source}.`,
    });
    setApps((current) => [created, ...current]);
    return created;
  };

  const handleSave = async (job: JobMatch) => {
    setBusyJobId(job.id);
    setNotice("");
    try {
      const application = await ensureTracked(job);
      setNotice(`${job.title} at ${job.company} is in your tracker as ${STATUS_LABELS[application.status]}.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not save this job.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleTailor = async (job: JobMatch) => {
    setBusyJobId(job.id);
    setNotice("");
    try {
      const application = await ensureTracked(job);
      router.push(`/studio?appId=${application.id}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not open resume tailoring.");
      setBusyJobId(null);
    }
  };

  const createOutreachDraft = async (job: JobMatch, email: string) => {
    setBusyJobId(job.id);
    setNotice("");
    try {
      const application = await ensureTracked(job);
      const draft = await api.generateColdEmail({
        application_id: application.id,
        company: job.company,
        role_title: job.title,
        job_description: job.description,
        recipient_email: email,
        save_draft: true,
      });
      setOutreachJob(null);
      router.push(`/outreach?draftId=${draft.draft_id || ""}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not create an outreach draft.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleOutreach = (job: JobMatch) => {
    if (job.recruiter_email) {
      void createOutreachDraft(job, job.recruiter_email);
      return;
    }
    setOutreachJob(job);
    setRecipientEmail("");
  };

  const handleOutreachSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (outreachJob && recipientEmail.trim()) {
      await createOutreachDraft(outreachJob, recipientEmail.trim());
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    setNotice("");
    try {
      const result = await api.ingestJobs();
      const warning = result.source_errors.length ? ` ${result.source_errors.join(" ")}` : "";
      setNotice(`Added ${result.added} job lead(s); ${result.skipped} duplicate(s) skipped.${warning}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Job feed refresh failed.");
    } finally {
      setRefreshing(false);
    }
  };

  const handleManualSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSavingManual(true);
    setNotice("");
    try {
      await api.addManualJob({
        title: manualTitle.trim(),
        company: manualCompany.trim(),
        location: manualLocation.trim(),
        work_mode: manualMode,
        role_type: manualRoleType,
        skills_tags: manualSkills.split(",").map((skill) => skill.trim()).filter(Boolean),
        apply_url: manualUrl.trim() || null,
        description: manualDescription.trim(),
        recruiter_email: manualRecruiterEmail.trim(),
      });
      setNotice("Curated job lead added. Search for it in the chat.");
      setManualOpen(false);
      setManualTitle("");
      setManualCompany("");
      setManualUrl("");
      setManualDescription("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not add this job lead.");
    } finally {
      setSavingManual(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm font-semibold text-blue-700">
            <Sparkles className="h-4 w-4" />
            Conversational job discovery
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">Job Hunter</h1>
          <p className="mt-1 text-sm text-slate-600">
            Find relevant roles, tailor your application, and track next steps in one place.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setManualOpen((open) => !open)}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Plus className="h-4 w-4" /> Add curated lead
          </button>
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-3.5 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
          >
            {refreshing ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
            {refreshing ? "Refreshing..." : "Refresh job feed"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          {notice}
        </div>
      )}

      {manualOpen && (
        <form onSubmit={handleManualSubmit} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">Add an off-campus or curated lead</h2>
            <button type="button" onClick={() => setManualOpen(false)} aria-label="Close lead form" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <input required value={manualTitle} onChange={(event) => setManualTitle(event.target.value)} placeholder="Job title" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
            <input required value={manualCompany} onChange={(event) => setManualCompany(event.target.value)} placeholder="Company" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
            <input value={manualLocation} onChange={(event) => setManualLocation(event.target.value)} placeholder="Location" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
            <select value={manualMode} onChange={(event) => setManualMode(event.target.value as JobWorkMode)} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm">
              <option value="remote">Remote</option><option value="hybrid">Hybrid</option><option value="onsite">Onsite</option>
            </select>
            <select value={manualRoleType} onChange={(event) => setManualRoleType(event.target.value as typeof manualRoleType)} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm">
              <option value="internship">Internship</option><option value="full-time">Full-time</option><option value="fresher">Fresher</option>
            </select>
            <input type="url" value={manualUrl} onChange={(event) => setManualUrl(event.target.value)} placeholder="Apply URL" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
            <input value={manualSkills} onChange={(event) => setManualSkills(event.target.value)} placeholder="Skills (comma separated)" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
            <input type="email" value={manualRecruiterEmail} onChange={(event) => setManualRecruiterEmail(event.target.value)} placeholder="Recruiter email (optional)" className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
          </div>
          <textarea rows={3} value={manualDescription} onChange={(event) => setManualDescription(event.target.value)} placeholder="Job description (optional)" className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none" />
          <div className="flex justify-end">
            <button disabled={savingManual} className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
              {savingManual ? "Adding..." : "Add job lead"}
            </button>
          </div>
        </form>
      )}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        <div className="border-b border-slate-200 px-5 py-4">
          <h2 className="font-semibold text-slate-900">What roles are you looking for?</h2>
          <p className="mt-1 text-xs text-slate-500">Ask naturally. Gemini can extract filters when configured; a local filter fallback is always available.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={loadingChat}
                onClick={() => void sendMessage(prompt)}
                className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50"
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>

        <div className="max-h-[55vh] min-h-64 space-y-4 overflow-y-auto bg-slate-50/70 p-4 sm:p-5">
          {messages.length === 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-600">
              Tell me your preferred role, skills, location, or work mode. Add a curated lead or refresh the public feed if your search has no matches.
            </div>
          )}
          {messages.map((entry) => (
            <div key={entry.id} className={entry.role === "user" ? "ml-auto max-w-2xl" : "mr-auto max-w-full"}>
              <div className={`rounded-2xl px-4 py-3 text-sm ${entry.role === "user" ? "bg-blue-600 text-white" : "max-w-2xl border border-slate-200 bg-white text-slate-700"}`}>
                {entry.content}
              </div>
              {entry.jobs && entry.jobs.length > 0 && (
                <div className="mt-3 grid gap-3 xl:grid-cols-2">
                  {entry.jobs.map((job, index) => {
                    const tracked = trackedApplication(apps, job);
                    return (
                      <article key={`${entry.id}-${job.id}-${index}`} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <h3 className="font-bold text-slate-900">{job.title}</h3>
                            <p className="mt-0.5 text-sm font-semibold text-slate-700">{job.company}</p>
                            <p className="mt-1 text-xs text-slate-500">{job.location || "Location not listed"} · {job.work_mode} · {job.role_type}</p>
                          </div>
                          <div className="shrink-0 rounded-xl border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-bold text-emerald-700">
                            {job.match_score}% match
                          </div>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-slate-600">{job.source}</span>
                          {job.skills_tags.slice(0, 6).map((skill) => (
                            <span key={skill} className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">{skill}</span>
                          ))}
                        </div>
                        <p className="mt-3 text-xs leading-5 text-slate-600">{job.match_reason}</p>
                        <div className="mt-4 flex flex-wrap gap-2">
                          <button type="button" onClick={() => void handleTailor(job)} disabled={busyJobId === job.id} className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
                            <Sparkles className="h-3.5 w-3.5" /> Tailor Resume
                          </button>
                          <button type="button" onClick={() => handleOutreach(job)} disabled={busyJobId === job.id} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                            <Mail className="h-3.5 w-3.5" /> Draft Outreach
                          </button>
                          <button type="button" onClick={() => void handleSave(job)} disabled={busyJobId === job.id} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                            <Bookmark className="h-3.5 w-3.5" /> {tracked ? STATUS_LABELS[tracked.status] : "Save / Track"}
                          </button>
                          {job.apply_url && (
                            <a href={job.apply_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                              <ArrowUpRight className="h-3.5 w-3.5" /> Open Apply Link
                            </a>
                          )}
                        </div>
                        {tracked && (
                          <Link href="/tracker" className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:text-blue-800">
                            <BriefcaseBusiness className="h-3.5 w-3.5" /> Tracked in Application Tracker
                          </Link>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </div>
          ))}
          {loadingChat && (
            <div className="flex items-center gap-2 text-sm text-slate-500">
              <LoaderCircle className="h-4 w-4 animate-spin" /> Searching job leads...
            </div>
          )}
        </div>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void sendMessage(chatInput);
          }}
          className="flex gap-2 border-t border-slate-200 bg-white p-3 sm:p-4"
        >
          <input
            value={chatInput}
            onChange={(event) => setChatInput(event.target.value)}
            placeholder="e.g. Noida ya remote mein Python intern roles dikhao"
            className="min-w-0 flex-1 rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:border-blue-500 focus:outline-none"
          />
          <button type="submit" disabled={!chatInput.trim() || loadingChat} className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50">
            <Send className="h-4 w-4" /> Search
          </button>
        </form>
      </section>

      {outreachJob && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form onSubmit={handleOutreachSubmit} className="w-full max-w-md space-y-4 rounded-2xl bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-bold text-slate-900">Draft a recruiter email</h2>
                <p className="mt-1 text-xs text-slate-500">{outreachJob.title} at {outreachJob.company}</p>
              </div>
              <button type="button" onClick={() => setOutreachJob(null)} aria-label="Close outreach form" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
                <X className="h-4 w-4" />
              </button>
            </div>
            <label className="block text-xs font-semibold text-slate-700">
              Recruiter email
              <input required type="email" value={recipientEmail} onChange={(event) => setRecipientEmail(event.target.value)} placeholder="recruiter@company.com" className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-normal focus:border-blue-500 focus:outline-none" />
            </label>
            <p className="text-xs text-slate-500">The draft will be added to your existing Outreach verification queue. It will not be sent automatically.</p>
            <button type="submit" disabled={busyJobId === outreachJob.id} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
              <Mail className="h-4 w-4" /> Create draft
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
