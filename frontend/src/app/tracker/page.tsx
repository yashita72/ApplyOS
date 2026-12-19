"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Download, ExternalLink, Mail, RefreshCw, Sparkles } from "lucide-react";
import { StatusBadge } from "@/components/StatusBadge";
import { api, downloadPdf } from "@/lib/api";
import type { ApplicationStatus, JobApplication, OutreachEmail } from "@/types/applyos";

const STATUSES: ApplicationStatus[] = [
  "saved",
  "applied",
  "interviewing",
  "offer",
  "rejected",
];

export default function TrackerPage() {
  const [applications, setApplications] = useState<JobApplication[]>([]);
  const [drafts, setDrafts] = useState<OutreachEmail[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [message, setMessage] = useState("");

  const loadTracker = useCallback(async () => {
    setLoading(true);
    setMessage("");
    try {
      const [applicationList, outreachList] = await Promise.all([
        api.listApplications(),
        api.listOutreachDrafts(),
      ]);
      setApplications(applicationList);
      setDrafts(outreachList);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not load the application tracker.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadTracker();
  }, [loadTracker]);

  const handleStatusChange = async (id: number, status: ApplicationStatus) => {
    setBusyId(id);
    setMessage("");
    try {
      const updated = await api.updateApplication(id, { status });
      setApplications((current) => current.map((app) => app.id === id ? updated : app));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not update application status.");
    } finally {
      setBusyId(null);
    }
  };

  const handleResumeDownload = async (app: JobApplication) => {
    setBusyId(app.id);
    setMessage("");
    try {
      await downloadPdf(`/api/pdf/resume/${app.id}`, `resume-${app.company}.pdf`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not download the tailored resume.");
    } finally {
      setBusyId(null);
    }
  };

  const sortedApplications = [...applications].sort(
    (first, second) => Date.parse(second.updated_at) - Date.parse(first.updated_at)
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Application Tracker</h1>
          <p className="mt-1 text-sm text-slate-600">Update application stages and return to tailored resumes or outreach drafts.</p>
        </div>
        <button type="button" onClick={() => void loadTracker()} disabled={loading} className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /> Refresh
        </button>
      </div>

      {message && (
        <div role="alert" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{message}</div>
      )}

      <div className="space-y-3">
        {loading && (
          <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">Loading tracked applications...</div>
        )}
        {!loading && sortedApplications.length === 0 && (
          <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
            <p className="font-semibold text-slate-800">No jobs in your tracker yet.</p>
            <Link href="/hunt" className="mt-2 inline-flex items-center gap-1 text-sm font-semibold text-blue-700 hover:text-blue-800">Discover jobs <ExternalLink className="h-3.5 w-3.5" /></Link>
          </div>
        )}
        {sortedApplications.map((app) => {
          const draft = drafts.find((item) => item.application_id === app.id);
          return (
            <article key={app.id} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-bold text-slate-900">{app.role_title}</h2>
                    <StatusBadge status={app.status} />
                    {app.match_score != null && <span className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700">{app.match_score}% match</span>}
                  </div>
                  <p className="mt-1 text-sm font-medium text-slate-700">{app.company}</p>
                  <p className="mt-1 text-xs text-slate-500">{app.location || "Location not listed"} · {app.work_mode}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={`Status for ${app.role_title} at ${app.company}`}
                    value={app.status}
                    disabled={busyId === app.id}
                    onChange={(event) => void handleStatusChange(app.id, event.target.value as ApplicationStatus)}
                    className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700"
                  >
                    {STATUSES.map((status) => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
                  </select>
                  <Link href={`/studio?appId=${app.id}`} className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700">
                    <Sparkles className="h-3.5 w-3.5" /> Tailor resume
                  </Link>
                  {app.tailored_resume && (
                    <button type="button" onClick={() => void handleResumeDownload(app)} disabled={busyId === app.id} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                      <Download className="h-3.5 w-3.5" /> Resume PDF
                    </button>
                  )}
                  {draft && (
                    <Link href={`/outreach?draftId=${draft.id}`} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                      <Mail className="h-3.5 w-3.5" /> Outreach draft
                    </Link>
                  )}
                  {app.job_url && (
                    <a href={app.job_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                      <ExternalLink className="h-3.5 w-3.5" /> Apply
                    </a>
                  )}
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
