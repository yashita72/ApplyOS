"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  Download,
  FileText,
  Mail,
  Send,
  Sparkles,
  AlertCircle,
} from "lucide-react";
import { api, downloadPdf } from "@/lib/api";
import { SkillGapBreakdown } from "@/components/SkillGapBreakdown";
import type { GmailStatus, JobApplication, TailoredResumeResult } from "@/types/applyos";

function StudioContent() {
  const searchParams = useSearchParams();
  const initialAppId = searchParams.get("appId");

  const [apps, setApps] = useState<JobApplication[]>([]);
  const [selectedAppId, setSelectedAppId] = useState<string>(initialAppId || "");
  const [company, setCompany] = useState("");
  const [roleTitle, setRoleTitle] = useState("");
  const [jobDescription, setJobDescription] = useState("");
  const [tone, setTone] = useState<"professional" | "enthusiastic" | "concise">("professional");

  const [tailored, setTailored] = useState<TailoredResumeResult | null>(null);
  const [coverLetter, setCoverLetter] = useState("");
  const [busyResume, setBusyResume] = useState(false);
  const [busyCover, setBusyCover] = useState(false);
  const [busyCold, setBusyCold] = useState(false);
  const [sendingCold, setSendingCold] = useState(false);
  const [message, setMessage] = useState("");

  // Phase 2: Cold Email & Verification Queue state
  const [recipientName, setRecipientName] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [coldTone, setColdTone] = useState<"concise" | "warm" | "direct">("concise");
  const [coldSubject, setColdSubject] = useState("");
  const [coldBody, setColdBody] = useState("");
  const [coldDraftId, setColdDraftId] = useState<number | null>(null);
  const [gmailStatus, setGmailStatus] = useState<GmailStatus | null>(null);

  useEffect(() => {
    api.getGmailStatus().then(setGmailStatus).catch(() => setGmailStatus(null));
    api.listApplications().then((list) => {
      setApps(list);
      const target =
        list.find((a) => String(a.id) === initialAppId) || list[0] || null;
      if (target) {
        setSelectedAppId(String(target.id));
        setCompany(target.company);
        setRoleTitle(target.role_title);
        setJobDescription(target.job_description);
        setTailored(target.tailored_resume);
        setCoverLetter(target.cover_letter_text || "");
      }
    });
  }, [initialAppId]);

  const handleSelectApp = (appId: string) => {
    setSelectedAppId(appId);
    setMessage("");
    const found = apps.find((a) => String(a.id) === appId);
    if (found) {
      setCompany(found.company);
      setRoleTitle(found.role_title);
      setJobDescription(found.job_description);
      setTailored(found.tailored_resume);
      setCoverLetter(found.cover_letter_text || "");
    } else {
      setCompany("");
      setRoleTitle("");
      setJobDescription("");
      setTailored(null);
      setCoverLetter("");
    }
  };

  const handleTailorResume = async () => {
    if (!jobDescription.trim()) {
      setMessage("Please enter a job description first.");
      return;
    }
    setBusyResume(true);
    setMessage("");
    try {
      const result = await api.tailorResume({
        application_id: selectedAppId ? Number(selectedAppId) : undefined,
        company,
        role_title: roleTitle,
        job_description: jobDescription,
      });
      setTailored(result);
      setMessage(
        result.ai_mode === "gemini"
          ? "Resume tailored with Gemini AI."
          : "Resume tailored using template mode (set GEMINI_API_KEY for live Gemini rewriting)."
      );
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to tailor resume");
    } finally {
      setBusyResume(false);
    }
  };

  const handleGenerateCoverLetter = async () => {
    setBusyCover(true);
    setMessage("");
    try {
      const result = await api.generateCoverLetter({
        application_id: selectedAppId ? Number(selectedAppId) : undefined,
        company,
        role_title: roleTitle,
        job_description: jobDescription,
        tone,
      });
      setCoverLetter(result.cover_letter_text);
      setMessage("Cover letter generated and ready for PDF export.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to generate cover letter");
    } finally {
      setBusyCover(false);
    }
  };

  const handleDownloadResumePdf = async () => {
    await downloadPdf("/api/pdf/resume", `resume-${company || "tailored"}.pdf`, {
      application_id: selectedAppId ? Number(selectedAppId) : undefined,
      tailored_resume: tailored,
    });
  };

  const handleDownloadCoverPdf = async () => {
    if (!coverLetter.trim()) return;
    await downloadPdf("/api/pdf/cover-letter", `cover-letter-${company || "applyos"}.pdf`, {
      application_id: selectedAppId ? Number(selectedAppId) : undefined,
      company,
      role_title: roleTitle,
      cover_letter_text: coverLetter,
    });
  };

  const handleGenerateColdEmail = async () => {
    setBusyCold(true);
    setMessage("");
    try {
      const res = await api.generateColdEmail({
        application_id: selectedAppId ? Number(selectedAppId) : undefined,
        company,
        role_title: roleTitle,
        job_description: jobDescription,
        recipient_name: recipientName,
        recipient_email: recipientEmail,
        tone: coldTone,
        save_draft: true,
      });
      setColdSubject(res.subject);
      setColdBody(res.body);
      setColdDraftId(res.draft_id);
      setMessage(
        "Cold email generated and added to your Outreach Verification Queue."
      );
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to generate cold email");
    } finally {
      setBusyCold(false);
    }
  };

  const handleVerifyAndSendColdEmail = async () => {
    if (!recipientEmail.trim() || !coldSubject.trim() || !coldBody.trim()) {
      setMessage("Recipient email, subject, and body are required to send.");
      return;
    }
    setSendingCold(true);
    setMessage("");
    try {
      const sent = await api.sendVerifiedEmail({
        draft_id: coldDraftId,
        application_id: selectedAppId ? Number(selectedAppId) : undefined,
        company,
        role_title: roleTitle,
        recipient_name: recipientName,
        recipient_email: recipientEmail.trim(),
        subject: coldSubject.trim(),
        body: coldBody.trim(),
      });
      setColdDraftId(sent.id);
      setMessage(`Verified cold email sent via Gmail (ID: ${sent.gmail_message_id}).`);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to send via Gmail");
    } finally {
      setSendingCold(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            AI Resume & Cover Letter Studio
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Tailor your Profile Vault to any job description with Gemini AI and export clean ATS-ready PDFs.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleDownloadResumePdf}
            className="inline-flex items-center gap-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-2 text-sm font-semibold text-blue-700 hover:bg-blue-100 transition-colors"
          >
            <Download className="h-4 w-4" />
            Resume PDF
          </button>
          <button
            type="button"
            onClick={handleDownloadCoverPdf}
            disabled={!coverLetter.trim()}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50 transition-colors"
          >
            <Download className="h-4 w-4" />
            Cover Letter PDF
          </button>
        </div>
      </div>

      {message && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          {message}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left column: Target Job Input */}
        <div className="lg:col-span-5 space-y-4">
          <div className="rounded-2xl bg-white border border-slate-200 p-5 shadow-xs space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                Load Tracked Application
              </label>
              <select
                value={selectedAppId}
                onChange={(e) => handleSelectApp(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm focus:border-blue-500 focus:bg-white focus:outline-none"
              >
                <option value="">Custom / Ad-hoc Job Posting</option>
                {apps.map((app) => (
                  <option key={app.id} value={String(app.id)}>
                    {app.company} — {app.role_title}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Company
                </label>
                <input
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  placeholder="Company name"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Role Title
                </label>
                <input
                  value={roleTitle}
                  onChange={(e) => setRoleTitle(e.target.value)}
                  placeholder="Role title"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Job Description
              </label>
              <textarea
                rows={10}
                value={jobDescription}
                onChange={(e) => setJobDescription(e.target.value)}
                placeholder="Paste the job description to compute ATS keyword match and tailor your resume..."
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-blue-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-col sm:flex-row gap-2.5">
              <button
                type="button"
                onClick={handleTailorResume}
                disabled={busyResume}
                className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60 transition-colors"
              >
                <Sparkles className="h-4 w-4" />
                {busyResume ? "Tailoring..." : "Tailor Resume"}
              </button>
              <button
                type="button"
                onClick={handleGenerateCoverLetter}
                disabled={busyCover}
                className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-60 transition-colors"
              >
                <FileText className="h-4 w-4" />
                {busyCover ? "Writing..." : "Write Cover Letter"}
              </button>
            </div>

            <div className="flex items-center justify-between pt-1">
              <span className="text-xs font-medium text-slate-500">Cover Letter Tone</span>
              <select
                value={tone}
                onChange={(e) =>
                  setTone(e.target.value as "professional" | "enthusiastic" | "concise")
                }
                className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700"
              >
                <option value="professional">Professional</option>
                <option value="enthusiastic">Enthusiastic</option>
                <option value="concise">Concise</option>
              </select>
            </div>
          </div>
        </div>

        {/* Right column: Tailored Output + Cover Letter */}
        <div className="lg:col-span-7 space-y-6">
          {/* ATS Match Card */}
          <div className="rounded-2xl bg-white border border-slate-200 p-6 shadow-xs">
            <div className="flex items-center justify-between border-b border-slate-100 pb-4">
              <div>
                <h2 className="text-base font-bold text-slate-900">Tailored Resume Preview</h2>
                <p className="text-xs text-slate-500">
                  ATS alignment and reframed summary grounded in your Profile Vault
                </p>
              </div>
              {tailored && (
                <div className="flex items-center gap-2 rounded-2xl bg-blue-50 border border-blue-200 px-4 py-2">
                  <span className="text-xs font-semibold text-blue-700">ATS Match</span>
                  <span className="text-xl font-extrabold text-blue-700">
                    {tailored.match_score}%
                  </span>
                </div>
              )}
            </div>

            {!tailored ? (
              <div className="py-10 text-center text-sm text-slate-500">
                Click <strong>Tailor Resume</strong> to analyze keyword alignment and generate your
                tailored resume preview.
              </div>
            ) : (
              <div className="mt-5 space-y-5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="rounded-xl bg-emerald-50/70 border border-emerald-200 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-800 mb-2">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Tailoring Matched Keywords
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {tailored.matched_keywords.length > 0 ? (
                        tailored.matched_keywords.map((kw) => (
                          <span
                            key={kw}
                            className="rounded-lg bg-white px-2 py-0.5 text-xs font-medium text-emerald-700 border border-emerald-200"
                          >
                            {kw}
                          </span>
                        ))
                      ) : (
                        <span className="text-xs text-emerald-700">
                          {tailored.skill_gap_analysis && !tailored.skill_gap_analysis.has_evidence
                            ? "Insufficient skill evidence"
                            : "No matched keywords"}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="rounded-xl bg-amber-50/70 border border-amber-200 p-3.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-800 mb-2">
                      <AlertCircle className="h-3.5 w-3.5" />
                      Tailoring Gap Keywords
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {tailored.missing_keywords.length > 0 ? (
                        tailored.missing_keywords.map((kw) => (
                          <span
                            key={kw}
                            className="rounded-lg bg-white px-2 py-0.5 text-xs font-medium text-amber-700 border border-amber-200"
                          >
                            {kw}
                          </span>
                        ))
                      ) : (
                        <span className="text-xs text-amber-700">
                          {tailored.skill_gap_analysis && !tailored.skill_gap_analysis.has_evidence
                            ? "No recognizable skills detected"
                            : "No missing keywords detected"}
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <SkillGapBreakdown
                  matchScore={tailored.match_score}
                  analysis={tailored.skill_gap_analysis}
                />

                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-blue-600">
                    Tailored Headline
                  </div>
                  <p className="mt-1 text-sm font-bold text-slate-900">
                    {tailored.tailored_headline}
                  </p>
                </div>

                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-blue-600">
                    Professional Summary
                  </div>
                  <p className="mt-1 text-sm text-slate-700 leading-relaxed">
                    {tailored.tailored_summary}
                  </p>
                </div>

                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-blue-600 mb-2">
                    Prioritized Skills
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {tailored.highlighted_skills.map((skill) => (
                      <span
                        key={skill}
                        className="rounded-lg bg-blue-50 border border-blue-200 px-2.5 py-1 text-xs font-medium text-blue-700"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>

                {tailored.recommendations.length > 0 && (
                  <div className="rounded-xl bg-slate-50 border border-slate-200 p-4">
                    <div className="text-xs font-semibold text-slate-800 mb-1.5">
                      Optimization Tips
                    </div>
                    <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
                      {tailored.recommendations.map((tip, i) => (
                        <li key={i}>{tip}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Cover Letter Editor */}
          <div className="rounded-2xl bg-white border border-slate-200 p-6 shadow-xs space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-bold text-slate-900">Cover Letter</h2>
                <p className="text-xs text-slate-500">
                  Edit directly and export as a matching White/Blue PDF
                </p>
              </div>
            </div>
            <textarea
              rows={10}
              value={coverLetter}
              onChange={(e) => setCoverLetter(e.target.value)}
              placeholder="Click 'Write Cover Letter' to draft a tailored letter..."
              className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm text-slate-800 leading-relaxed focus:border-blue-500 focus:outline-none"
            />
          </div>

          {/* Phase 2: Cold Email & Verification Queue */}
          <div className="rounded-2xl bg-white border border-slate-200 p-6 shadow-xs space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  Cold Email &amp; Verification Queue
                </h2>
                <p className="text-xs text-slate-500">
                  Generate recruiter outreach, review alongside your resume &amp; cover letter, and send via Gmail
                </p>
              </div>
              <Link
                href="/outreach"
                className="text-xs font-semibold text-blue-600 hover:text-blue-700"
              >
                Open Full Queue →
              </Link>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input
                value={recipientName}
                onChange={(e) => setRecipientName(e.target.value)}
                placeholder="Recruiter / Manager name"
                className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              <input
                type="email"
                value={recipientEmail}
                onChange={(e) => setRecipientEmail(e.target.value)}
                placeholder="Recipient email"
                className="rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              <div className="flex gap-2">
                <select
                  value={coldTone}
                  onChange={(e) =>
                    setColdTone(e.target.value as "concise" | "warm" | "direct")
                  }
                  className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-700"
                >
                  <option value="concise">Concise</option>
                  <option value="warm">Warm</option>
                  <option value="direct">Direct</option>
                </select>
                <button
                  type="button"
                  onClick={handleGenerateColdEmail}
                  disabled={busyCold}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  <Mail className="h-3.5 w-3.5" />
                  {busyCold ? "Drafting..." : "Draft Email"}
                </button>
              </div>
            </div>

            <div className="space-y-3">
              <input
                value={coldSubject}
                onChange={(e) => setColdSubject(e.target.value)}
                placeholder="Cold email subject line..."
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm font-medium focus:border-blue-500 focus:outline-none"
              />
              <textarea
                rows={6}
                value={coldBody}
                onChange={(e) => setColdBody(e.target.value)}
                placeholder="Click 'Draft Email' to generate a tailored cold outreach message..."
                className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm text-slate-800 leading-relaxed focus:border-blue-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-slate-500">
                {gmailStatus?.connected
                  ? `Gmail connected: ${gmailStatus.email}`
                  : "Connect Gmail in Outreach & Gmail to send directly"}
              </span>
              <button
                type="button"
                onClick={handleVerifyAndSendColdEmail}
                disabled={sendingCold || !coldBody.trim()}
                className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                {sendingCold ? "Sending..." : "Verify & Send"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function StudioPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-2xl bg-white border border-slate-200 p-8 text-sm text-slate-500">
          Loading AI Resume Studio...
        </div>
      }
    >
      <StudioContent />
    </Suspense>
  );
}
