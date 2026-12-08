"use client";

import { AlertCircle, CheckCircle2, Info, Sparkles } from "lucide-react";
import type { SkillGapAnalysis, SkillMatchEvidence } from "@/types/applyos";

interface SkillGapBreakdownProps {
  matchScore: number;
  analysis?: SkillGapAnalysis | null;
}

const MATCH_TYPE_BADGE: Record<
  SkillMatchEvidence["match_type"],
  { label: string; className: string }
> = {
  exact: {
    label: "Exact",
    className: "bg-emerald-50 text-emerald-700 border-emerald-200",
  },
  canonical_equivalence: {
    label: "Alias match",
    className: "bg-blue-50 text-blue-700 border-blue-200",
  },
  no_profile_evidence: {
    label: "No profile evidence",
    className: "bg-amber-50 text-amber-800 border-amber-200",
  },
};

export function SkillGapBreakdown({ matchScore, analysis }: SkillGapBreakdownProps) {
  if (!analysis) {
    return (
      <section
        aria-label="Skill Gap Breakdown"
        className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs text-slate-600"
      >
        Detailed skill-gap evidence is not available for this saved result. Re-run{" "}
        <span className="font-semibold text-slate-800">Tailor Resume</span> to generate a
        canonical skill breakdown.
      </section>
    );
  }

  const isGeminiScore = analysis.score_source === "gemini";

  return (
    <section
      aria-label="Explainable Skill Gap Analysis"
      className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-4"
    >
      {/* Header + Provenance */}
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 border-b border-slate-200/80 pb-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800">
              Evidence-Based Skill Breakdown
            </h3>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                isGeminiScore
                  ? "bg-indigo-50 text-indigo-700 border-indigo-200"
                  : "bg-slate-100 text-slate-700 border-slate-300"
              }`}
            >
              {isGeminiScore && <Sparkles className="h-3 w-3" aria-hidden="true" />}
              {isGeminiScore ? "Gemini-generated match score" : "Deterministic fallback score"}
            </span>
          </div>
          <p className="text-xs text-slate-600">
            {isGeminiScore ? (
              <>
                Displayed ATS Match (<span className="font-semibold text-slate-800">{matchScore}%</span>)
                is a Gemini-generated match score. Deterministic skill coverage below reflects
                canonical keyword overlap only.
              </>
            ) : (
              <>
                Displayed ATS Match (<span className="font-semibold text-slate-800">{matchScore}%</span>)
                uses deterministic skill coverage from recognized job-description keywords.
              </>
            )}
          </p>
        </div>

        {/* Deterministic Coverage Summary */}
        <div className="shrink-0 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-left sm:text-right">
          <div className="text-[11px] font-medium text-slate-500">
            Deterministic Skill Coverage
          </div>
          {analysis.has_evidence ? (
            <>
              <div className="text-lg font-extrabold text-slate-900">
                {analysis.deterministic_coverage_pct}%
              </div>
              <div className="text-[11px] text-slate-500">
                {analysis.matched_skill_count} / {analysis.detected_skill_count} detected skills
                {analysis.missing_skill_count > 0
                  ? ` (${analysis.missing_skill_count} missing)`
                  : ""}
              </div>
            </>
          ) : (
            <div className="text-xs font-semibold text-slate-700 mt-0.5">
              Insufficient evidence
            </div>
          )}
        </div>
      </div>

      {/* Zero-evidence vs Itemized Breakdown */}
      {!analysis.has_evidence ? (
        <div className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs text-slate-700 flex items-start gap-2.5">
          <Info className="h-4 w-4 text-slate-500 shrink-0 mt-0.5" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold text-slate-900">
              Insufficient recognizable skill evidence to calculate meaningful coverage.
            </p>
            <p className="text-slate-600">
              No canonical technical skills or matching listed profile skills were detected in this
              job description. A 0% deterministic value here reflects missing keyword evidence, not
              overall job suitability.
            </p>
          </div>
        </div>
      ) : (
        <div className="space-y-2">
          {analysis.items.map((item) => {
            const badge = MATCH_TYPE_BADGE[item.match_type];
            const isMatch = item.match_type !== "no_profile_evidence";
            const aliases =
              item.profile_aliases && item.profile_aliases.length > 0
                ? item.profile_aliases
                : item.profile_evidence
                  ? [item.profile_evidence]
                  : [];
            const jdKeys = new Set(
              item.detected_jd_terms.map((t) => t.trim().replace(/\s+/g, " ").toLowerCase())
            );
            const exactAlias =
              item.match_type === "exact"
                ? aliases.find((a) => jdKeys.has(a.trim().replace(/\s+/g, " ").toLowerCase())) ||
                  item.profile_evidence
                : item.profile_evidence;
            const otherAliases = aliases.filter((a) => a !== exactAlias);

            return (
              <div
                key={item.canonical_id}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {isMatch ? (
                      <CheckCircle2
                        className="h-3.5 w-3.5 text-emerald-600 shrink-0"
                        aria-hidden="true"
                      />
                    ) : (
                      <AlertCircle
                        className="h-3.5 w-3.5 text-amber-600 shrink-0"
                        aria-hidden="true"
                      />
                    )}
                    <span className="text-xs font-bold text-slate-900 break-words">
                      {item.canonical_name}
                    </span>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badge.className}`}
                    >
                      {badge.label}
                    </span>
                  </div>

                  <div className="text-xs text-slate-600 break-words pl-5 space-y-0.5">
                    <div>
                      <span className="font-medium text-slate-700">JD terms:</span>{" "}
                      {item.detected_jd_terms.join(", ")}
                    </div>
                    {isMatch && exactAlias ? (
                      <div>
                        <span className="font-medium text-slate-700">Profile evidence:</span>{" "}
                        {exactAlias}
                        {otherAliases.length > 0 && (
                          <span className="text-slate-500">
                            {" "}
                            (also listed: {otherAliases.join(", ")})
                          </span>
                        )}
                      </div>
                    ) : (
                      item.guidance && <div className="text-amber-800">{item.guidance}</div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Limitations Note */}
      <p className="text-[11px] text-slate-500 leading-relaxed">
        Scope note: Deterministic analysis checks your listed profile skills against representative
        recognized terms (first accepted mention per alias) in the job description, independent of
        the tailoring keyword lists above. It does not evaluate unlisted experience bullets, and
        keyword mentions do not distinguish mandatory, optional, or negated requirements.
      </p>
    </section>
  );
}
