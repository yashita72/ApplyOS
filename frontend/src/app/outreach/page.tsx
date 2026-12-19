"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  Inbox,
  Mail,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  Unplug,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  GmailStatus,
  JobApplication,
  OutreachEmail,
  OutreachStatus,
  SyncedJobEmail,
} from "@/types/applyos";

const OUTREACH_BADGE: Record<OutreachStatus, string> = {
  draft: "bg-slate-100 text-slate-700 border-slate-200",
  verified: "bg-blue-50 text-blue-700 border-blue-200",
  sent: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
};

const EMAIL_CATEGORY_BADGE: Record<string, string> = {
  interview: "bg-indigo-50 text-indigo-700 border-indigo-200",
  offer: "bg-emerald-50 text-emerald-700 border-emerald-200",
  recruiter: "bg-blue-50 text-blue-700 border-blue-200",
  application_update: "bg-slate-100 text-slate-700 border-slate-200",
};

function OutreachContent() {
  const searchParams = useSearchParams();
  const gmailQueryState = searchParams.get("gmail");
  const requestedDraftId = Number(searchParams.get("draftId")) || null;

  const [gmailStatus, setGmailStatus] = useState<GmailStatus | null>(null);
  const [drafts, setDrafts] = useState<OutreachEmail[]>([]);
  const [apps, setApps] = useState<JobApplication[]>([]);
  const [syncedEmails, setSyncedEmails] = useState<SyncedJobEmail[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [recipientName, setRecipientName] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");

  const [syncing, setSyncing] = useState(false);
  const [sending, setSending] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState("");

  const selectDraft = useCallback((item: OutreachEmail | null) => {
    if (!item) {
      setSelectedId(null);
      setRecipientName("");
      setRecipientEmail("");
      setSubject("");
      setBody("");
      return;
    }
    setSelectedId(item.id);
    setRecipientName(item.recipient_name || "");
    setRecipientEmail(item.recipient_email || "");
    setSubject(item.subject || "");
    setBody(item.body || "");
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [statusData, draftList, appList, emailList] = await Promise.all([
        api.getGmailStatus(),
        api.listOutreachDrafts(),
        api.listApplications(),
        api.listSyncedEmails(),
      ]);
      setGmailStatus(statusData);
      setDrafts(draftList);
      setApps(appList);
      setSyncedEmails(emailList);
      if (draftList.length > 0) {
        setSelectedId((prev) => {
          const match =
            draftList.find((d) => d.id === requestedDraftId) ||
            draftList.find((d) => d.id === prev) ||
            draftList[0];
          setRecipientName(match.recipient_name || "");
          setRecipientEmail(match.recipient_email || "");
          setSubject(match.subject || "");
          setBody(match.body || "");
          return match.id;
        });
      }
    } catch {
      // handled gracefully in UI
    }
  }, [requestedDraftId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (gmailQueryState === "connected") {
      setNotice("Gmail account connected successfully via Google OAuth2.");
    } else if (gmailQueryState === "error") {
      setNotice("Google OAuth2 callback failed or was cancelled. Check OAuth credentials.");
    }
  }, [gmailQueryState]);

  const selectedDraft = drafts.find((d) => d.id === selectedId) || null;
  const linkedApp =
    selectedDraft?.application_id != null
      ? apps.find((a) => a.id === selectedDraft.application_id) || null
      : null;

  const handleConnectGmail = async () => {
    setNotice("");
    try {
      const { auth_url } = await api.getGmailAuthUrl();
      window.location.href = auth_url;
    } catch (err) {
      setNotice(
        err instanceof Error
          ? err.message
          : "Configure GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to connect Gmail."
      );
    }
  };

  const handleDisconnectGmail = async () => {
    await api.disconnectGmail();
    setNotice("Gmail disconnected.");
    loadAll();
  };

  const handleSyncEmails = async () => {
    setSyncing(true);
    setNotice("");
    try {
      const list = await api.syncGmailEmails();
      setSyncedEmails(list);
      setNotice(`Synced ${list.length} job-related email(s) from Gmail.`);
      loadAll();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to sync Gmail inbox.");
    } finally {
      setSyncing(false);
    }
  };

  const handleSaveDraft = async (nextStatus?: OutreachStatus) => {
    if (!selectedDraft) return;
    setSaving(true);
    setNotice("");
    try {
      const updated = await api.updateOutreachDraft(selectedDraft.id, {
        recipient_name: recipientName,
        recipient_email: recipientEmail,
        subject,
        body,
        ...(nextStatus ? { status: nextStatus } : {}),
      });
      setDrafts((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
      setNotice(
        nextStatus === "verified"
          ? "Draft marked as verified and ready to send."
          : "Outreach draft saved."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleVerifyAndSend = async () => {
    if (!selectedDraft) return;
    if (!recipientEmail.trim()) {
      setNotice("Please enter a recipient email address before sending.");
      return;
    }
    setSending(true);
    setNotice("");
    try {
      const sent = await api.sendVerifiedEmail({
        draft_id: selectedDraft.id,
        application_id: selectedDraft.application_id,
        company: selectedDraft.company,
        role_title: selectedDraft.role_title,
        recipient_name: recipientName,
        recipient_email: recipientEmail.trim(),
        subject: subject.trim(),
        body: body.trim(),
      });
      setDrafts((prev) => prev.map((d) => (d.id === sent.id ? sent : d)));
      setNotice(`Cold email verified and sent via Gmail (ID: ${sent.gmail_message_id}).`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to send email via Gmail.");
      loadAll();
    } finally {
      setSending(false);
    }
  };

  const handleDeleteDraft = async (id: number) => {
    await api.deleteOutreachDraft(id);
    const remaining = drafts.filter((d) => d.id !== id);
    setDrafts(remaining);
    if (selectedId === id) {
      selectDraft(remaining[0] || null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Outreach Verification Queue &amp; Gmail
          </h1>
          <p className="text-sm text-slate-600 mt-1">
            Review tailored documents side-by-side with cold emails, verify recipients, and send via Gmail.
          </p>
        </div>
        <Link
          href="/studio"
          className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 transition-colors"
        >
          <Sparkles className="h-4 w-4" />
          Generate Cold Email in Studio
        </Link>
      </div>

      {notice && (
        <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-sm text-blue-800">
          {notice}
        </div>
      )}

      {/* Gmail OAuth2 Integration Banner */}
      <div className="rounded-2xl bg-white border border-slate-200 p-5 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-3.5">
          <div className="rounded-xl bg-blue-50 p-2.5 text-blue-600">
            <Mail className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-base font-bold text-slate-900">Gmail Integration</h2>
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                  gmailStatus?.connected
                    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                    : "bg-slate-100 text-slate-600 border-slate-200"
                }`}
              >
                {gmailStatus?.connected ? `Connected: ${gmailStatus.email}` : "Not Connected"}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              {gmailStatus?.oauth_configured
                ? "Google OAuth2 is configured. Connect your Gmail to send cold emails and sync job replies."
                : "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable live Google OAuth2."}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {gmailStatus?.connected ? (
            <>
              <button
                type="button"
                onClick={handleSyncEmails}
                disabled={syncing}
                className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
                {syncing ? "Syncing..." : "Sync Job Emails"}
              </button>
              <button
                type="button"
                onClick={handleDisconnectGmail}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Unplug className="h-3.5 w-3.5" />
                Disconnect
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={handleConnectGmail}
              className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 transition-colors"
            >
              <Mail className="h-3.5 w-3.5" />
              Connect Gmail (OAuth2)
            </button>
          )}
        </div>
      </div>

      {/* Verification Queue + Side-by-Side Review */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Queue List */}
        <div className="lg:col-span-4 rounded-2xl bg-white border border-slate-200 p-4 shadow-xs space-y-3">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-sm font-bold text-slate-900">
              Verification Queue ({drafts.length})
            </h2>
          </div>

          {drafts.length === 0 ? (
            <p className="text-xs text-slate-500 p-4 text-center">
              No outreach emails queued yet. Generate one in AI Resume Studio.
            </p>
          ) : (
            <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
              {drafts.map((item) => {
                const active = item.id === selectedId;
                return (
                  <div
                    key={item.id}
                    onClick={() => selectDraft(item)}
                    className={`cursor-pointer rounded-xl border p-3 transition-colors ${
                      active
                        ? "border-blue-400 bg-blue-50/70"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="text-xs font-bold text-slate-900 truncate">
                          {item.company || "Target Company"} — {item.role_title || "Role"}
                        </div>
                        <div className="text-[11px] text-slate-500 truncate mt-0.5">
                          To: {item.recipient_email || item.recipient_name || "Add recipient email"}
                        </div>
                      </div>
                      <span
                        className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          OUTREACH_BADGE[item.status]
                        }`}
                      >
                        {item.status}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs text-slate-700 line-clamp-1 font-medium">
                      {item.subject}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Side-by-Side Reviewer */}
        <div className="lg:col-span-8 rounded-2xl bg-white border border-slate-200 p-6 shadow-xs">
          {!selectedDraft ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select an item from the Verification Queue to inspect and send.
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <h2 className="text-base font-bold text-slate-900">
                    {selectedDraft.company || "Outreach"} — {selectedDraft.role_title || "Role"}
                  </h2>
                  <p className="text-xs text-slate-500">
                    Side-by-side verification before sending via Gmail
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => handleDeleteDraft(selectedDraft.id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete
                </button>
              </div>

              {/* Side-by-side Application Materials Summary */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-700">Tailored Resume</span>
                    {linkedApp?.match_score != null && (
                      <span className="rounded-full bg-blue-100 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                        {linkedApp.match_score}% ATS
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-600 line-clamp-4">
                    {linkedApp?.tailored_resume?.tailored_summary ||
                      "Linked application resume uses your Profile Vault summary (open AI Resume Studio to customize)."}
                  </p>
                </div>

                <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-1.5">
                  <span className="text-xs font-bold text-slate-700 block">Cover Letter</span>
                  <p className="text-xs text-slate-600 line-clamp-4">
                    {linkedApp?.cover_letter_text ||
                      "No cover letter drafted yet for this role."}
                  </p>
                </div>
              </div>

              {/* Editable Cold Email */}
              <div className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Recipient Name
                    </label>
                    <input
                      value={recipientName}
                      onChange={(e) => setRecipientName(e.target.value)}
                      placeholder="e.g. Jordan Lee"
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Recipient Email *
                    </label>
                    <input
                      type="email"
                      value={recipientEmail}
                      onChange={(e) => setRecipientEmail(e.target.value)}
                      placeholder="recruiter@company.com"
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Email Subject
                  </label>
                  <input
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium focus:border-blue-500 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Cold Email Body
                  </label>
                  <textarea
                    rows={7}
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm leading-relaxed focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => handleSaveDraft()}
                  disabled={saving}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  {saving ? "Saving..." : "Save Draft"}
                </button>
                <button
                  type="button"
                  onClick={() => handleSaveDraft("verified")}
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-blue-200 bg-blue-50 px-4 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Mark Verified
                </button>
                <button
                  type="button"
                  onClick={handleVerifyAndSend}
                  disabled={sending || selectedDraft.status === "sent"}
                  className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-5 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {selectedDraft.status === "sent" ? (
                    <>
                      <CheckCircle2 className="h-4 w-4" />
                      Sent via Gmail
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" />
                      {sending ? "Sending..." : "Verify & Send"}
                    </>
                  )}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Synced Job Emails Feed */}
      <div className="rounded-2xl bg-white border border-slate-200 shadow-xs overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200">
          <div className="flex items-center gap-2">
            <Inbox className="h-4 w-4 text-blue-600" />
            <h2 className="text-base font-bold text-slate-900">
              Synced Job Inbox Feed ({syncedEmails.length})
            </h2>
          </div>
          <span className="text-xs text-slate-500">
            Interviews, recruiter outreach &amp; application updates
          </span>
        </div>

        <div className="divide-y divide-slate-100">
          {syncedEmails.length === 0 ? (
            <div className="px-6 py-8 text-center text-sm text-slate-500">
              No synced Gmail messages yet. Connect Gmail and click <strong>Sync Job Emails</strong>.
            </div>
          ) : (
            syncedEmails.map((mail) => (
              <div key={mail.id} className="px-6 py-4 hover:bg-slate-50/70 transition-colors">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                        EMAIL_CATEGORY_BADGE[mail.category] ||
                        EMAIL_CATEGORY_BADGE.application_update
                      }`}
                    >
                      {mail.category.replace("_", " ")}
                    </span>
                    <span className="text-sm font-bold text-slate-900">{mail.subject}</span>
                  </div>
                  <span className="text-xs text-slate-400">{mail.received_at}</span>
                </div>
                <div className="mt-1 text-xs font-medium text-slate-600">{mail.sender}</div>
                <p className="mt-1 text-xs text-slate-500">{mail.snippet}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

export default function OutreachPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-2xl bg-white border border-slate-200 p-8 text-sm text-slate-500">
          Loading Outreach Verification Queue...
        </div>
      }
    >
      <OutreachContent />
    </Suspense>
  );
}
