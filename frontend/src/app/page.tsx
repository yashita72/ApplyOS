"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowUpRight,
  BriefcaseBusiness,
  Check,
  FileUp,
  LoaderCircle,
  Mail,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  ApplicationStatus,
  HiringPost,
  JobApplication,
  ResumeUploadResult,
} from "@/types/applyos";

type OnboardingStep = "job-type" | "locations" | "roles" | "resume" | "results";
type Onboarding = {
  step: OnboardingStep;
  jobType: "internship" | "full-time" | "";
  currentLocation: string;
  preferredLocations: string[];
  targetRoles: string[];
  resumeChoice: "uploaded" | "skipped" | "";
  resumeFileName: string;
  resumeSkills: string[];
};

const STORAGE_KEY = "applyos.home-job-hunter.v1";
const INITIAL_ONBOARDING: Onboarding = {
  step: "job-type",
  jobType: "",
  currentLocation: "",
  preferredLocations: [],
  targetRoles: [],
  resumeChoice: "",
  resumeFileName: "",
  resumeSkills: [],
};
const LOCATION_SUGGESTIONS = ["Noida", "Delhi NCR", "Bangalore", "Remote"];
const ROLE_SUGGESTIONS = ["AI/ML Engineer", "Python Developer", "SDE Intern"];

function splitValues(value: string): string[] {
  return [...new Set(value.split(/[,;\n]/).map((part) => part.trim()).filter(Boolean))].slice(0, 8);
}

function describeLocations(onboarding: Onboarding): string {
  const base = onboarding.currentLocation || "Not specified";
  const preferred = onboarding.preferredLocations.join(", ") || "No preference";
  return `Current base: ${base}. Preferred: ${preferred}.`;
}

function ChatBubble({
  role,
  children,
}: {
  role: "assistant" | "user";
  children: React.ReactNode;
}) {
  return (
    <div className={`flex ${role === "user" ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm leading-6 ${
          role === "user"
            ? "bg-blue-600 text-white"
            : "border border-slate-200 bg-white text-slate-700 shadow-xs"
        }`}
      >
        {children}
      </div>
    </div>
  );
}

export default function HomePage() {
  const router = useRouter();
  const [onboarding, setOnboarding] = useState<Onboarding | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [jobTypeInput, setJobTypeInput] = useState("");
  const [currentLocationInput, setCurrentLocationInput] = useState("");
  const [preferredLocationsInput, setPreferredLocationsInput] = useState("");
  const [roleInput, setRoleInput] = useState("");
  const [resumeBusy, setResumeBusy] = useState(false);
  const [searching, setSearching] = useState(false);
  const [posts, setPosts] = useState<HiringPost[]>([]);
  const [reply, setReply] = useState("");
  const [warning, setWarning] = useState("");
  const [notice, setNotice] = useState("");
  const [applications, setApplications] = useState<JobApplication[]>([]);
  const [busyPostId, setBusyPostId] = useState<number | null>(null);
  const [outreachPost, setOutreachPost] = useState<HiringPost | null>(null);
  const [recruiterEmail, setRecruiterEmail] = useState("");
  const restoredSearchStarted = useRef(false);
  const searchRequestId = useRef(0);
  const activeSearchController = useRef<AbortController | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as Partial<Onboarding>;
        if (parsed && typeof parsed === "object" && parsed.step) {
          setOnboarding({ ...INITIAL_ONBOARDING, ...parsed });
        } else {
          setOnboarding(INITIAL_ONBOARDING);
        }
      } else {
        setOnboarding(INITIAL_ONBOARDING);
      }
    } catch {
      setOnboarding(INITIAL_ONBOARDING);
    } finally {
      setHydrated(true);
    }
    api.listApplications().then(setApplications).catch(() => setApplications([]));
  }, []);

  useEffect(() => {
    if (!hydrated || !onboarding) return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(onboarding));
  }, [hydrated, onboarding]);

  const discoverPosts = useCallback(async (preferences: Onboarding) => {
    activeSearchController.current?.abort();
    const requestId = searchRequestId.current + 1;
    searchRequestId.current = requestId;
    setSearching(true);
    setPosts([]);
    setReply("");
    setWarning("");
    const controller = new AbortController();
    activeSearchController.current = controller;
    const timeoutId = window.setTimeout(() => controller.abort(), 18_000);
    try {
      const result = await api.discoverPosts(
        {
          job_type: preferences.jobType || "internship",
          current_location: preferences.currentLocation,
          preferred_locations: preferences.preferredLocations,
          target_roles: preferences.targetRoles,
        },
        controller.signal
      );
      setPosts(result.posts);
      setReply(result.reply);
      setWarning(result.warning);
    } catch (error) {
      if (controller.signal.aborted) {
        setReply("The search took too long. You can try again or adjust your preferences.");
      } else {
        setReply(error instanceof Error ? error.message : "Job-post search failed. Please try again.");
      }
    } finally {
      window.clearTimeout(timeoutId);
      if (requestId === searchRequestId.current) {
        activeSearchController.current = null;
        setSearching(false);
      }
    }
  }, []);

  useEffect(() => {
    if (
      hydrated &&
      onboarding?.step === "results" &&
      !restoredSearchStarted.current
    ) {
      restoredSearchStarted.current = true;
      void discoverPosts(onboarding);
    }
  }, [discoverPosts, hydrated, onboarding]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [onboarding?.step, posts.length, searching, reply]);

  const finishOnboarding = async (
    current: Onboarding,
    resumeResult?: ResumeUploadResult
  ) => {
    const next: Onboarding = {
      ...current,
      step: "results",
      resumeChoice: resumeResult ? "uploaded" : current.resumeChoice || "skipped",
      resumeFileName: resumeResult?.file_name || current.resumeFileName,
      resumeSkills: resumeResult?.extracted_skills || current.resumeSkills,
    };
    restoredSearchStarted.current = true;
    setOnboarding(next);
    setNotice("");
    await discoverPosts(next);
  };

  const selectJobType = (value: string) => {
    const normalized = value.toLowerCase();
    let jobType: Onboarding["jobType"] = "";
    if (normalized.includes("intern")) jobType = "internship";
    if (normalized.includes("full")) jobType = "full-time";
    if (!jobType || !onboarding) {
      setNotice("Choose Internship or Full-time to continue.");
      return;
    }
    setNotice("");
    setOnboarding({ ...onboarding, jobType, step: "locations" });
    setJobTypeInput("");
  };

  const submitLocations = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!onboarding) return;
    const preferred = splitValues(preferredLocationsInput);
    if (!currentLocationInput.trim() && preferred.length === 0) {
      setNotice("Add a base location or at least one preferred location.");
      return;
    }
    setNotice("");
    setOnboarding({
      ...onboarding,
      currentLocation: currentLocationInput.trim(),
      preferredLocations: preferred,
      step: "roles",
    });
  };

  const submitRoles = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!onboarding) return;
    const targetRoles = splitValues(roleInput);
    if (targetRoles.length === 0) {
      setNotice("Add at least one target role.");
      return;
    }
    setNotice("");
    setOnboarding({ ...onboarding, targetRoles, step: "resume" });
  };

  const toggleLocation = (place: string) => {
    const current = splitValues(preferredLocationsInput);
    const next = current.some((item) => item.toLowerCase() === place.toLowerCase())
      ? current.filter((item) => item.toLowerCase() !== place.toLowerCase())
      : [...current, place];
    setPreferredLocationsInput(next.join(", "));
  };

  const toggleRole = (role: string) => {
    const current = splitValues(roleInput);
    const next = current.some((item) => item.toLowerCase() === role.toLowerCase())
      ? current.filter((item) => item.toLowerCase() !== role.toLowerCase())
      : [...current, role];
    setRoleInput(next.join(", "));
  };

  const uploadResume = async (file: File | undefined) => {
    if (!file || !onboarding) return;
    setResumeBusy(true);
    setNotice("");
    try {
      const result = await api.uploadResume(file);
      await finishOnboarding(onboarding, result);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Resume upload failed. You can skip this step.");
    } finally {
      setResumeBusy(false);
    }
  };

  const resetPreferences = () => {
    searchRequestId.current += 1;
    activeSearchController.current?.abort();
    activeSearchController.current = null;
    setSearching(false);
    restoredSearchStarted.current = true;
    setOnboarding({
      ...INITIAL_ONBOARDING,
      resumeChoice: onboarding?.resumeChoice || "",
      resumeFileName: onboarding?.resumeFileName || "",
      resumeSkills: onboarding?.resumeSkills || [],
    });
    setCurrentLocationInput("");
    setPreferredLocationsInput("");
    setRoleInput("");
    setJobTypeInput("");
    setPosts([]);
    setReply("");
    setWarning("");
    setNotice("");
  };

  const findTracked = (post: HiringPost) =>
    applications.find(
      (application) =>
        (post.post_url && application.job_url === post.post_url) ||
        (application.company.toLowerCase() === post.author_or_company.toLowerCase() &&
          application.role_title.toLowerCase() === post.title.toLowerCase())
    );

  const ensureApplication = async (
    post: HiringPost,
    status: ApplicationStatus = "saved"
  ): Promise<JobApplication> => {
    const existing = findTracked(post);
    if (existing) return existing;
    const created = await api.createApplication({
      company: post.author_or_company || "LinkedIn hiring post",
      role_title: post.title,
      job_url: post.post_url,
      location: post.location,
      work_mode: post.location.toLowerCase() === "remote" ? "Remote" : "Onsite",
      status,
      job_description: post.snippet,
      notes: `Discovered from ${post.source === "linkedin_post" ? "LinkedIn Post" : post.source}.`,
    });
    setApplications((current) => [created, ...current]);
    return created;
  };

  const savePost = async (post: HiringPost) => {
    setBusyPostId(post.id);
    setNotice("");
    try {
      const saved = await ensureApplication(post);
      setNotice(`${saved.role_title} at ${saved.company} is saved in your tracker.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not save this post.");
    } finally {
      setBusyPostId(null);
    }
  };

  const tailorPost = async (post: HiringPost) => {
    setBusyPostId(post.id);
    setNotice("");
    try {
      const application = await ensureApplication(post);
      router.push(`/studio?appId=${application.id}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not open resume tailoring.");
      setBusyPostId(null);
    }
  };

  const createOutreachDraft = async (post: HiringPost, email: string) => {
    setBusyPostId(post.id);
    setNotice("");
    try {
      const application = await ensureApplication(post);
      const draft = await api.generateColdEmail({
        application_id: application.id,
        company: post.author_or_company,
        role_title: post.title,
        job_description: post.snippet,
        recipient_email: email,
        save_draft: true,
      });
      setOutreachPost(null);
      router.push(`/outreach?draftId=${draft.draft_id || ""}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not create an outreach draft.");
    } finally {
      setBusyPostId(null);
    }
  };

  const handleOutreach = (post: HiringPost) => {
    if (post.extracted_email) {
      void createOutreachDraft(post, post.extracted_email);
    } else {
      setOutreachPost(post);
      setRecruiterEmail("");
    }
  };

  const submitOutreach = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (outreachPost && recruiterEmail.trim()) {
      void createOutreachDraft(outreachPost, recruiterEmail.trim());
    }
  };

  if (!hydrated || !onboarding) {
    return (
      <div className="flex min-h-[65vh] items-center justify-center text-sm text-slate-500">
        <LoaderCircle className="mr-2 h-4 w-4 animate-spin" /> Preparing your job search...
      </div>
    );
  }

  return (
    <div className="mx-auto flex min-h-[calc(100vh-7rem)] w-full max-w-3xl flex-col py-4 sm:py-8">
      <header className="mb-5 flex items-start justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-sm font-semibold text-blue-700">
            <Sparkles className="h-4 w-4" /> ApplyOS Career Copilot
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">
            Find your next opportunity
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            A few quick details help me find hiring posts that fit you.
          </p>
        </div>
        <button
          type="button"
          onClick={resetPreferences}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
        >
          <RotateCcw className="h-3.5 w-3.5" /> Reset / Edit Preferences
        </button>
      </header>

      <section className="flex min-h-[30rem] flex-1 flex-col overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm">
        <div className="flex-1 space-y-4 overflow-y-auto bg-slate-50/60 p-4 sm:p-6">
          <ChatBubble role="assistant">
            Hi! I'll guide you through a few preferences, then search public hiring posts for matching opportunities.
          </ChatBubble>

          {onboarding.jobType && (
            <ChatBubble role="user">
              {onboarding.jobType === "internship" ? "Internship" : "Full-time"}
            </ChatBubble>
          )}
          {onboarding.step !== "job-type" && (
            <ChatBubble role="assistant">
              Where are you based, and where would you like to work?
            </ChatBubble>
          )}

          {["roles", "resume", "results"].includes(onboarding.step) && (
            <>
              <ChatBubble role="user">{describeLocations(onboarding)}</ChatBubble>
              <ChatBubble role="assistant">What roles are you targeting? Add one or more titles.</ChatBubble>
            </>
          )}

          {["resume", "results"].includes(onboarding.step) && (
            <>
              <ChatBubble role="user">{onboarding.targetRoles.join(", ")}</ChatBubble>
              <ChatBubble role="assistant">
                Upload a PDF resume so I can include its skills in your search and tailoring context, or skip for now.
              </ChatBubble>
            </>
          )}

          {onboarding.step === "results" && (
            <>
              <ChatBubble role="user">
                {onboarding.resumeChoice === "uploaded"
                  ? `Uploaded ${onboarding.resumeFileName}${onboarding.resumeSkills.length ? ` | Skills found: ${onboarding.resumeSkills.slice(0, 6).join(", ")}` : ""}`
                  : "Skip resume for now"}
              </ChatBubble>
              <ChatBubble role="assistant">
                {searching ? (
                  <span className="inline-flex items-center gap-2">
                    <LoaderCircle className="h-4 w-4 animate-spin" /> Searching public hiring posts and saved leads...
                  </span>
                ) : (
                  reply || "Your job-post search is ready."
                )}
              </ChatBubble>
            </>
          )}

          {warning && onboarding.step === "results" && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {warning}
            </div>
          )}

          {posts.map((post) => {
            const tracked = findTracked(post);
            return (
              <article key={post.id} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="font-bold text-slate-900">{post.title}</h2>
                    <p className="mt-0.5 text-sm font-semibold text-slate-700">{post.author_or_company}</p>
                    <p className="mt-1 text-xs text-slate-500">{post.location || "Location not listed"} | {post.role_type}</p>
                  </div>
                  <span className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">
                    {post.source === "linkedin_post" ? "LinkedIn Post" : post.source}
                  </span>
                </div>
                <p className="mt-3 whitespace-pre-line text-sm leading-6 text-slate-600">{post.snippet || "Public hiring post."}</p>
                {post.extracted_email && (
                  <p className="mt-2 text-xs text-slate-500">Contact: <span className="font-medium text-slate-700">{post.extracted_email}</span></p>
                )}
                <div className="mt-4 flex flex-wrap gap-2">
                  <button type="button" onClick={() => void tailorPost(post)} disabled={busyPostId === post.id} className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
                    <Sparkles className="h-3.5 w-3.5" /> Tailor Resume
                  </button>
                  <button type="button" onClick={() => handleOutreach(post)} disabled={busyPostId === post.id} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                    <Mail className="h-3.5 w-3.5" /> Draft Outreach
                  </button>
                  <button type="button" onClick={() => void savePost(post)} disabled={busyPostId === post.id} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60">
                    <Check className="h-3.5 w-3.5" /> {tracked ? "Saved" : "Save"}
                  </button>
                  {post.post_url && (
                    <a href={post.post_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                      <ArrowUpRight className="h-3.5 w-3.5" /> Open Post
                    </a>
                  )}
                  {tracked && (
                    <button type="button" onClick={() => router.push("/tracker")} className="inline-flex items-center gap-1.5 rounded-lg px-2 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-50">
                      <BriefcaseBusiness className="h-3.5 w-3.5" /> Tracked
                    </button>
                  )}
                </div>
              </article>
            );
          })}
          <div ref={chatEndRef} />
        </div>

        <div className="border-t border-slate-200 bg-white p-4 sm:p-5">
          {notice && (
            <div role="status" className="mb-3 rounded-xl border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800">{notice}</div>
          )}

          {onboarding.step === "job-type" && (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                selectJobType(jobTypeInput);
              }}
              className="space-y-3"
            >
              <div className="flex flex-wrap gap-2">
                {["Internship", "Full-time"].map((choice) => (
                  <button key={choice} type="button" onClick={() => selectJobType(choice)} className="rounded-full border border-blue-200 bg-blue-50 px-4 py-2 text-sm font-semibold text-blue-700 hover:bg-blue-100">{choice}</button>
                ))}
              </div>
              <div className="flex gap-2">
                <input value={jobTypeInput} onChange={(event) => setJobTypeInput(event.target.value)} placeholder="Or type Internship / Full-time" className="min-w-0 flex-1 rounded-xl border border-slate-200 px-4 py-3 text-sm focus:border-blue-500 focus:outline-none" />
                <button type="submit" className="rounded-xl bg-blue-600 px-4 text-white hover:bg-blue-700" aria-label="Continue"><Send className="h-4 w-4" /></button>
              </div>
            </form>
          )}

          {onboarding.step === "locations" && (
            <form onSubmit={submitLocations} className="space-y-3">
              <input value={currentLocationInput} onChange={(event) => setCurrentLocationInput(event.target.value)} placeholder="Current base location (e.g. Noida)" className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm focus:border-blue-500 focus:outline-none" />
              <input value={preferredLocationsInput} onChange={(event) => setPreferredLocationsInput(event.target.value)} placeholder="Preferred locations, separated by commas" className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm focus:border-blue-500 focus:outline-none" />
              <div className="flex flex-wrap gap-2">
                {LOCATION_SUGGESTIONS.map((place) => {
                  const selected = splitValues(preferredLocationsInput).some((item) => item.toLowerCase() === place.toLowerCase());
                  return <button key={place} type="button" onClick={() => toggleLocation(place)} className={`rounded-full border px-3 py-1.5 text-xs font-semibold ${selected ? "border-blue-300 bg-blue-100 text-blue-800" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}>{place}</button>;
                })}
              </div>
              <button type="submit" className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700">
                Continue <Send className="h-4 w-4" />
              </button>
            </form>
          )}

          {onboarding.step === "roles" && (
            <form onSubmit={submitRoles} className="space-y-3">
              <input value={roleInput} onChange={(event) => setRoleInput(event.target.value)} placeholder="Target roles, separated by commas" className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm focus:border-blue-500 focus:outline-none" />
              <div className="flex flex-wrap gap-2">
                {ROLE_SUGGESTIONS.map((role) => {
                  const selected = splitValues(roleInput).some((item) => item.toLowerCase() === role.toLowerCase());
                  return <button key={role} type="button" onClick={() => toggleRole(role)} className={`rounded-full border px-3 py-1.5 text-xs font-semibold ${selected ? "border-blue-300 bg-blue-100 text-blue-800" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}>{role}</button>;
                })}
              </div>
              <button type="submit" className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700">
                Continue <Send className="h-4 w-4" />
              </button>
            </form>
          )}

          {onboarding.step === "resume" && (
            <div className="space-y-3">
              <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-blue-300 bg-blue-50 px-4 py-4 text-sm font-semibold text-blue-700 hover:bg-blue-100">
                {resumeBusy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
                {resumeBusy ? "Reading resume and searching..." : "Upload PDF resume"}
                <input type="file" accept="application/pdf,.pdf" disabled={resumeBusy} className="sr-only" onChange={(event) => void uploadResume(event.target.files?.[0])} />
              </label>
              <button type="button" disabled={resumeBusy} onClick={() => void finishOnboarding({ ...onboarding, resumeChoice: "skipped" })} className="w-full rounded-xl border border-slate-200 px-4 py-3 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
                Skip and search jobs
              </button>
            </div>
          )}

          {onboarding.step === "results" && (
            <button type="button" disabled={searching} onClick={() => void discoverPosts(onboarding)} className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 px-4 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">
              {searching ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />}
              {searching ? "Searching..." : "Search again"}
            </button>
          )}
        </div>
      </section>

      {outreachPost && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <form onSubmit={submitOutreach} className="w-full max-w-md space-y-4 rounded-2xl bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-bold text-slate-900">Draft a recruiter email</h2>
                <p className="mt-1 text-xs text-slate-500">{outreachPost.title} | {outreachPost.author_or_company}</p>
              </div>
              <button type="button" onClick={() => setOutreachPost(null)} aria-label="Close outreach form" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button>
            </div>
            <label className="block text-xs font-semibold text-slate-700">
              Recruiter email
              <input required type="email" value={recruiterEmail} onChange={(event) => setRecruiterEmail(event.target.value)} placeholder="recruiter@company.com" className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-normal focus:border-blue-500 focus:outline-none" />
            </label>
            <p className="text-xs text-slate-500">The draft is saved to your Outreach verification queue and is not sent automatically.</p>
            <button type="submit" disabled={busyPostId === outreachPost.id} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
              <Mail className="h-4 w-4" /> Create draft
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
