import hashlib
import json
import logging
import math
import re
from collections import Counter
from typing import Any

from google import genai
from google.genai import types

from app.config import get_settings
from app.models import UserProfile
from app.redis_client import cache_client
from app.services.skill_matching import (
    COMMON_TECH_KEYWORDS,
    analyze_skill_keywords,
    analyze_skill_keywords_with_evidence,
    detect_canonical_skills_in_text,
    normalize_skills,
    skill_term_in_text,
)

logger = logging.getLogger(__name__)


def _profile_to_dict(profile: UserProfile) -> dict[str, Any]:
    return {
        "full_name": profile.full_name or f"{profile.first_name} {profile.last_name}".strip(),
        "email": profile.email,
        "phone": profile.phone,
        "location": profile.location,
        "headline": profile.headline,
        "summary": profile.summary,
        "work_authorization": profile.work_authorization,
        "years_of_experience": profile.years_of_experience,
        "experiences": profile.experiences or [],
        "education": profile.education or [],
        "skills": profile.skills or [],
        "projects": profile.projects or [],
        "custom_qa": profile.custom_qa or [],
    }


def _reject_non_finite_constant(value: str) -> Any:
    raise ValueError(f"Non-standard JSON constant is not allowed: {value}")


def _parse_finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"Non-finite JSON float value is not allowed: {value}")
    return parsed


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, val in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key is not allowed: {key!r}")
        result[key] = val
    return result


_STRICT_JSON_DECODER = json.JSONDecoder(
    parse_constant=_reject_non_finite_constant,
    parse_float=_parse_finite_float,
    object_pairs_hook=_reject_duplicate_keys,
)


def _decode_single_json_object(text: str, start_idx: int) -> tuple[dict[str, Any], int]:
    """Decode a single JSON object at start_idx using strict JSON rules."""
    obj, end_idx = _STRICT_JSON_DECODER.raw_decode(text, start_idx)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object root, got {type(obj).__name__}")
    return obj, end_idx


def _extract_json_block(text: str) -> dict[str, Any]:
    if not isinstance(text, str):
        raise ValueError("Response text must be a string")
    cleaned = text.strip().lstrip("\ufeff").strip()
    if not cleaned:
        raise ValueError("Response text is empty")

    # 1. Fast path: entire response is valid JSON.
    try:
        parsed = _STRICT_JSON_DECODER.decode(cleaned)
    except json.JSONDecodeError:
        parsed = None
    else:
        if not isinstance(parsed, dict):
            raise ValueError(f"Expected JSON object root, got {type(parsed).__name__}")
        return parsed

    # Reject if the response begins with a valid non-object JSON value (e.g. `123 {...}` or `[{"a": 1}]`).
    try:
        leading_val, _ = _STRICT_JSON_DECODER.raw_decode(cleaned, 0)
    except json.JSONDecodeError:
        pass
    else:
        if not isinstance(leading_val, dict):
            raise ValueError(f"Expected JSON object root, got {type(leading_val).__name__}")

    # 2. Markdown-fenced JSON block (with optional surrounding prose).
    first_brace = cleaned.find("{")
    first_bracket = cleaned.find("[")
    first_delim_candidates = [idx for idx in (first_brace, first_bracket) if idx != -1]
    first_delim = min(first_delim_candidates) if first_delim_candidates else -1

    any_fence_match = re.search(r"```([^\r\n]*)", cleaned)
    if any_fence_match and (first_delim == -1 or any_fence_match.start() < first_delim):
        fence_lang = any_fence_match.group(1).strip().lower()
        if fence_lang and fence_lang != "json":
            raise ValueError(f"Unsupported Markdown fence language: {fence_lang!r}")
        after_fence = any_fence_match.end()
        brace_idx = cleaned.find("{", after_fence)
        bracket_idx = cleaned.find("[", after_fence)
        if bracket_idx != -1 and (brace_idx == -1 or bracket_idx < brace_idx):
            try:
                arr_obj, _ = _STRICT_JSON_DECODER.raw_decode(cleaned, bracket_idx)
                if not isinstance(arr_obj, dict):
                    raise ValueError(f"Expected JSON object root, got {type(arr_obj).__name__}")
            except json.JSONDecodeError:
                pass
        if brace_idx == -1:
            raise ValueError("No JSON object found inside Markdown fence")
        obj, end_idx = _decode_single_json_object(cleaned, brace_idx)
        trailing = cleaned[end_idx:].lstrip()
        if not trailing.startswith("```"):
            raise ValueError("Unclosed Markdown fence in response")
        trailing = trailing[3:]
        if "{" in trailing:
            raise ValueError("Unexpected trailing JSON object syntax after Markdown fence")
        return obj

    # 3. Single unambiguous JSON object surrounded by ordinary prose.
    if first_bracket != -1 and (first_brace == -1 or first_bracket < first_brace):
        try:
            arr_obj, _ = _STRICT_JSON_DECODER.raw_decode(cleaned, first_bracket)
            if not isinstance(arr_obj, dict):
                raise ValueError(f"Expected JSON object root, got {type(arr_obj).__name__}")
        except json.JSONDecodeError:
            pass

    if first_brace == -1:
        raise ValueError("No JSON object found in response")

    obj, end_idx = _decode_single_json_object(cleaned, first_brace)
    trailing = cleaned[end_idx:]
    if "{" in trailing:
        raise ValueError("Unexpected trailing JSON object syntax in response")
    return obj


def _call_gemini_json(prompt: str) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.has_gemini_key:
        return None
    try:
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=15_000),
        )
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json",
            ),
        )
        response_text = getattr(response, "text", None)
        if not isinstance(response_text, str) or not response_text.strip():
            logger.warning(
                "Gemini JSON generation returned no text (model=%s); using template fallback.",
                settings.gemini_model,
            )
            return None
        return _extract_json_block(response_text)
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        logger.warning(
            "Gemini JSON generation returned invalid JSON (%s; model=%s); using template fallback.",
            exc,
            settings.gemini_model,
        )
    except Exception:
        logger.exception(
            "Gemini JSON generation failed (model=%s); using template fallback.",
            settings.gemini_model,
        )
    return None


def extract_job_search_filters(
    message: str,
    history: list[dict[str, str]],
) -> dict[str, Any] | None:
    """Extract structured discovery filters, or defer to the router's local fallback."""
    prompt = f"""
Extract job-search filters from the latest user request. Use recent conversation only
to resolve references such as "those" or "near me". Return only a JSON object with:
{{
  "keywords": ["relevant role, technology, or skill keywords"],
  "location": "requested city or region, or an empty string",
  "work_mode": "remote, hybrid, onsite, or an empty string",
  "role_type": "internship, full-time, fresher, or an empty string"
}}

Recent conversation:
{json.dumps(history[-8:], ensure_ascii=True)}

Latest request:
{message}
""".strip()
    result = _call_gemini_json(prompt)
    return result if isinstance(result, dict) else None


def _call_gemini_text(prompt: str) -> str | None:
    settings = get_settings()
    if not settings.has_gemini_key:
        return None
    try:
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=15_000),
        )
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.45),
        )
        response_text = getattr(response, "text", None)
        if not isinstance(response_text, str) or not response_text.strip():
            logger.warning(
                "Gemini text generation returned no text (model=%s); using template fallback.",
                settings.gemini_model,
            )
            return None
        return response_text.strip()
    except Exception:
        logger.exception(
            "Gemini text generation failed (model=%s); using template fallback.",
            settings.gemini_model,
        )
    return None


def _keyword_analysis(profile_skills: list[str], job_description: str) -> tuple[list[str], list[str], int]:
    """Analyze canonical skill overlap between normalized profile skills and a job description."""
    return analyze_skill_keywords(profile_skills, job_description)


def _keyword_analysis_with_evidence(
    profile_skills: list[str],
    job_description: str,
) -> tuple[list[str], list[str], int, dict[str, Any]]:
    """Analyze canonical skill overlap with structured matching evidence."""
    return analyze_skill_keywords_with_evidence(profile_skills, job_description)


def tailor_resume(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
) -> dict[str, Any]:
    return _tailor_resume(profile, company, role_title, job_description, "")


def tailor_resume_with_context(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
    resume_context: str,
) -> dict[str, Any]:
    return _tailor_resume(
        profile,
        company,
        role_title,
        job_description,
        resume_context,
    )


def _tailor_resume(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
    resume_context: str,
) -> dict[str, Any]:
    """Tailor a candidate profile for a target role with structural fact grounding.

    Note: Structural grounding guarantees that highlighted_skills and
    tailored_experiences metadata remain anchored to the candidate profile, but
    does not verify factual accuracy of free-text rewritten summaries,
    headlines, or experience bullets.
    """
    profile_skills = normalize_skills(
        [*(profile.skills or []), *detect_canonical_skills_in_text(resume_context)]
    )
    profile_data = _profile_to_dict(profile)
    profile_data["skills"] = profile_skills
    if resume_context.strip():
        profile_data["resume_context"] = resume_context[:12_000]
    cache_key = "tailor:v5:" + hashlib.sha256(
        json.dumps(
            {
                "profile": profile_data,
                "company": company,
                "role_title": role_title,
                "job_description": job_description,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    cached = cache_client.get_json(cache_key)
    if _is_usable_cached_tailor(cached):
        score_source = _extract_valid_cached_score_source(cached)
        grounded_skills = _ground_highlighted_skills(
            cached.get("highlighted_skills"),
            profile_skills,
        )
        grounded_experiences = _sanitize_tailored_experiences(
            cached.get("tailored_experiences"),
            profile.experiences or [],
        )
        validated_cached_score = _parse_valid_match_score(cached.get("match_score"))
        cached_matched = _parse_strict_str_list(cached.get("matched_keywords"))
        cached_missing = _parse_strict_str_list(cached.get("missing_keywords"))

        det_matched, det_missing, det_score, det_evidence = _keyword_analysis_with_evidence(
            profile_skills,
            job_description,
        )

        if score_source == "deterministic_fallback":
            final_score = det_score
        else:
            final_score = validated_cached_score if validated_cached_score is not None else det_score

        if validated_cached_score is None or cached_matched is None or cached_missing is None:
            final_matched = det_matched
            final_missing = det_missing
        else:
            final_matched = cached_matched
            final_missing = cached_missing

        cached_summary = (
            _require_non_empty_str(cached.get("tailored_summary")) or ""
            if cached.get("ai_mode") == "gemini"
            else cached.get("tailored_summary", "").strip()
        )

        return {
            **cached,
            "match_score": final_score,
            "matched_keywords": final_matched,
            "missing_keywords": final_missing,
            "tailored_headline": _coerce_str(cached.get("tailored_headline"), default=_coerce_str(profile.headline)),
            "tailored_summary": cached_summary,
            "highlighted_skills": grounded_skills,
            "tailored_experiences": grounded_experiences,
            "recommendations": _coerce_str_list(cached.get("recommendations")),
            "skill_gap_analysis": {
                **det_evidence,
                "score_source": score_source,
            },
        }

    prompt = f"""
You are an expert ATS resume strategist. Tailor the candidate's existing profile for the target role WITHOUT inventing any fake experience, degrees, companies, or skills they do not have.

Candidate Profile JSON:
{json.dumps(profile_data, indent=2)}

Target Company: {company or "Target Company"}
Target Role: {role_title or "Software Role"}
Job Description:
{job_description}

Return ONLY valid JSON with these exact keys:
{{
  "match_score": <integer 0-100>,
  "matched_keywords": [<strings from candidate skills/experience matching the JD>],
  "missing_keywords": [<important keywords in JD absent from candidate profile>],
  "tailored_headline": "<concise headline aligned to role>",
  "tailored_summary": "<3-4 sentence professional summary grounded in candidate facts>",
  "highlighted_skills": [<ordered list of candidate skills most relevant to the JD>],
  "tailored_experiences": [
    {{
      "id": "<id>",
      "company": "<company>",
      "title": "<title>",
      "location": "<location>",
      "start_date": "<start_date>",
      "end_date": "<end_date>",
      "bullets": ["<refined bullet points grounded in original bullets>"]
    }}
  ],
  "recommendations": ["<actionable resume improvement tips>"]
}}
""".strip()

    ai_result = _call_gemini_json(prompt)
    tailored_summary = _require_non_empty_str(ai_result.get("tailored_summary")) if isinstance(ai_result, dict) else None
    if isinstance(ai_result, dict) and tailored_summary is not None:
        validated_score = _parse_valid_match_score(ai_result.get("match_score"))
        ai_matched = _parse_strict_str_list(ai_result.get("matched_keywords"))
        ai_missing = _parse_strict_str_list(ai_result.get("missing_keywords"))

        det_matched, det_missing, det_score, det_evidence = _keyword_analysis_with_evidence(
            profile_skills,
            job_description,
        )

        if validated_score is None:
            final_score = det_score
            score_source = "deterministic_fallback"
        else:
            final_score = validated_score
            score_source = "gemini"

        if validated_score is None or ai_matched is None or ai_missing is None:
            matched_keywords = det_matched
            missing_keywords = det_missing
        else:
            matched_keywords = ai_matched
            missing_keywords = ai_missing

        result = {
            "ai_mode": "gemini",
            "match_score": final_score,
            "matched_keywords": matched_keywords,
            "missing_keywords": missing_keywords,
            "tailored_headline": _coerce_str(ai_result.get("tailored_headline"), default=_coerce_str(profile.headline)),
            "tailored_summary": tailored_summary,
            "highlighted_skills": _ground_highlighted_skills(
                ai_result.get("highlighted_skills"),
                profile_skills,
            ),
            "tailored_experiences": _sanitize_tailored_experiences(
                ai_result.get("tailored_experiences"),
                profile.experiences or [],
            ),
            "recommendations": _coerce_str_list(ai_result.get("recommendations")),
            "skill_gap_analysis": {
                **det_evidence,
                "score_source": score_source,
            },
        }
        cache_client.set_json(cache_key, result, ttl_seconds=1800)
        return result

    # Deterministic template fallback when GEMINI_API_KEY is not configured
    skills = profile_skills
    matched, missing, score, det_evidence = _keyword_analysis_with_evidence(skills, job_description)
    matched_lower = {s.lower() for s in matched}
    prioritized_skills = matched + [s for s in skills if s.lower() not in matched_lower]

    headline_clean = (profile.headline or "").strip()
    summary_clean = (profile.summary or "").strip()
    role_clean = role_title.strip()
    company_clean = company.strip()
    if role_clean and company_clean:
        target_label = f"{role_clean} at {company_clean}"
    elif role_clean:
        target_label = role_clean
    elif company_clean:
        target_label = f"role at {company_clean}"
    else:
        target_label = ""

    summary_parts: list[str] = []
    if headline_clean and target_label:
        summary_parts.append(f"{headline_clean} applying for {target_label}.")
    elif headline_clean:
        summary_parts.append(headline_clean if headline_clean.endswith(".") else f"{headline_clean}.")
    elif target_label:
        summary_parts.append(f"Applying for {target_label}.")

    if summary_clean:
        summary_parts.append(summary_clean if summary_clean.endswith(".") else f"{summary_clean}.")

    if prioritized_skills:
        summary_parts.append(f"Listed profile skills: {', '.join(prioritized_skills[:5])}.")

    tailored_summary = " ".join(summary_parts)

    if headline_clean and prioritized_skills:
        tailored_headline = f"{headline_clean} | {' · '.join(prioritized_skills[:3])}"
    elif headline_clean:
        tailored_headline = headline_clean
    elif prioritized_skills:
        tailored_headline = " · ".join(prioritized_skills[:3])
    elif role_clean:
        tailored_headline = f"Target Role: {role_clean}"
    else:
        tailored_headline = ""

    recommendations = []
    if missing:
        recommendations.append(
            f"Consider addressing or highlighting adjacent experience for: {', '.join(missing[:4])}."
        )
    recommendations.append(
        "Quantify impact metrics (latency, revenue, adoption) at the start of your top two bullets."
    )
    if not get_settings().has_gemini_key:
        recommendations.append(
            "Add GEMINI_API_KEY in .env to enable live Gemini AI rewriting and semantic keyword optimization."
        )

    return {
        "ai_mode": "template_fallback",
        "match_score": score,
        "matched_keywords": matched,
        "missing_keywords": missing,
        "tailored_headline": tailored_headline,
        "tailored_summary": tailored_summary,
        "highlighted_skills": prioritized_skills[:12],
        "tailored_experiences": _sanitize_tailored_experiences(None, profile.experiences or []),
        "recommendations": recommendations,
        "skill_gap_analysis": {
            **det_evidence,
            "score_source": "deterministic_fallback",
        },
    }


def generate_cover_letter(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
    tone: str = "professional",
) -> dict[str, str]:
    profile_data = _profile_to_dict(profile)
    prompt = f"""
Write a crisp, compelling, ATS-friendly cover letter in a {tone} tone.
Use ONLY facts from the candidate profile. Keep it to 3-4 concise paragraphs (under 320 words), ready to send.

Candidate Profile:
{json.dumps(profile_data, indent=2)}

Company: {company or "Hiring Team"}
Role: {role_title or "Open Position"}
Job Description:
{job_description}
""".strip()

    ai_text = _call_gemini_text(prompt)
    if ai_text:
        return {"ai_mode": "gemini", "cover_letter_text": ai_text}

    full_name = profile.full_name or f"{profile.first_name} {profile.last_name}".strip() or "Candidate"
    company_name = company or "your team"
    role_name = role_title or "the open role"
    top_exp = (profile.experiences or [{}])[0]
    exp_company = top_exp.get("company", "my previous organization")
    exp_title = top_exp.get("title", profile.headline or "Software Engineer")
    top_bullet = (top_exp.get("bullets") or ["delivering reliable, high-impact software systems"])[0]
    skills_line = ", ".join((profile.skills or ["full-stack engineering"])[:6])

    letter = (
        f"Dear {company_name} Hiring Team,\n\n"
        f"I am excited to apply for the {role_name} position at {company_name}. "
        f"With {profile.years_of_experience or 'several'} years of experience building scalable applications "
        f"and a strong foundation in {skills_line}, I am eager to contribute immediately to your engineering roadmap.\n\n"
        f"Most recently as {exp_title} at {exp_company}, I focused on high-leverage product and platform work—including "
        f"{top_bullet[0].lower() + top_bullet[1:] if len(top_bullet) > 1 else top_bullet} "
        f"This experience aligns closely with the priorities outlined in your job description.\n\n"
        f"Thank you for your time and consideration. I would welcome the opportunity to discuss how my background "
        f"can support {company_name}'s goals.\n\n"
        f"Sincerely,\n{full_name}\n{profile.email}\n{profile.phone}"
    ).strip()

    return {"ai_mode": "template_fallback", "cover_letter_text": letter}


def answer_application_question(
    profile: UserProfile,
    question: str,
    company: str = "",
    role_title: str = "",
    job_description: str = "",
    max_words: int = 120,
) -> dict[str, str]:
    q_lower = question.lower()
    # 1. Check saved Profile Vault Q&A matches first
    for item in profile.custom_qa or []:
        keywords = [k.lower() for k in item.get("keywords", []) if k]
        saved_q = str(item.get("question", "")).lower()
        if any(kw in q_lower for kw in keywords) or (saved_q and saved_q in q_lower):
            return {"ai_mode": "vault_match", "answer": str(item.get("answer", ""))}

    # 2. Check structured vault fields directly
    if any(k in q_lower for k in ("sponsor", "visa")):
        answer = (
            "Yes, I will require visa sponsorship."
            if profile.requires_sponsorship
            else "No, I do not require visa sponsorship now or in the future."
        )
        return {"ai_mode": "vault_match", "answer": answer}

    if any(k in q_lower for k in ("authorized", "authorization", "legally")):
        return {
            "ai_mode": "vault_match",
            "answer": profile.work_authorization or "Yes, I am authorized to work.",
        }

    if "relocat" in q_lower:
        return {
            "ai_mode": "vault_match",
            "answer": "Yes, I am open to relocation."
            if profile.willing_to_relocate
            else "I am currently seeking remote or local opportunities.",
        }

    if any(k in q_lower for k in ("salary", "compensation", "pay")):
        if profile.desired_salary:
            return {"ai_mode": "vault_match", "answer": profile.desired_salary}

    # 3. Call Gemini for open-ended questions
    profile_data = _profile_to_dict(profile)
    prompt = f"""
Answer the following job application question concisely (under {max_words} words) in the first person, grounded strictly in the candidate profile.

Question: {question}
Company: {company}
Role: {role_title}
Job Description Context: {job_description[:1500]}

Candidate Profile:
{json.dumps(profile_data, indent=2)}
""".strip()

    ai_answer = _call_gemini_text(prompt)
    if ai_answer:
        return {"ai_mode": "gemini", "answer": ai_answer}

    skills = ", ".join((profile.skills or [])[:5]) or "full-stack engineering"
    return {
        "ai_mode": "template_fallback",
        "answer": (
            f"With {profile.years_of_experience or 'multiple'} years of experience in {skills}, "
            f"I am excited about the {role_title or 'open'} role"
            f"{f' at {company}' if company else ''} and bring a track record of shipping reliable, "
            f"user-focused software systems."
        ),
    }


def parse_job_description(raw_text: str, job_url: str = "") -> dict[str, Any]:
    prompt = f"""
Extract structured metadata from this job posting text. Return ONLY valid JSON with keys:
{{
  "company": "<company name or Unknown Company>",
  "role_title": "<job title>",
  "location": "<city/state or Remote>",
  "work_mode": "<Remote | Hybrid | Onsite>",
  "salary_range": "<salary range if mentioned else empty string>",
  "key_skills": ["<top 5-10 technical skills>"]
}}

URL: {job_url}
Text:
{raw_text[:4000]}
""".strip()

    ai_result = _call_gemini_json(prompt)
    parsed_role_title = _require_non_empty_str(ai_result.get("role_title")) if isinstance(ai_result, dict) else None
    if isinstance(ai_result, dict) and parsed_role_title is not None:
        return {
            "ai_mode": "gemini",
            "company": _coerce_str(ai_result.get("company"), default="Unknown Company"),
            "role_title": parsed_role_title,
            "location": _coerce_str(ai_result.get("location"), default="Remote"),
            "work_mode": _coerce_str(ai_result.get("work_mode"), default="Hybrid"),
            "salary_range": _coerce_str(ai_result.get("salary_range"), default=""),
            "key_skills": _coerce_str_list(ai_result.get("key_skills")),
        }

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    role_title = lines[0][:100] if lines else "Software Engineer"
    company = "Target Company"
    company_match = re.search(r"(?:at|company[:\s]+)\s*([A-Z][A-Za-z0-9&\-. ]{1,40})", raw_text)
    if company_match:
        company = company_match.group(1).strip()

    salary_match = re.search(r"\$\d{2,3}[,\d]*\s*(?:-|to)\s*\$\d{2,3}[,\d]*", raw_text, re.I)
    work_mode = "Remote" if "remote" in raw_text.lower() else ("Hybrid" if "hybrid" in raw_text.lower() else "Onsite")
    skills_found = detect_canonical_skills_in_text(raw_text)

    return {
        "ai_mode": "template_fallback",
        "company": company,
        "role_title": role_title,
        "location": "Remote" if work_mode == "Remote" else "",
        "work_mode": work_mode,
        "salary_range": salary_match.group(0) if salary_match else "",
        "key_skills": skills_found[:8],
    }


def generate_cold_email(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
    recipient_name: str = "",
    tone: str = "concise",
) -> dict[str, str]:
    """Generate a high-converting cold email + subject line grounded in the user's Profile Vault."""
    profile_data = _profile_to_dict(profile)
    prompt = f"""
Write a crisp, high-converting cold outreach email to a recruiter or hiring manager in a {tone} tone.
Use ONLY real facts from the candidate profile—do not invent achievements or companies.
Keep the email body under 140 words with a clear value proposition and low-friction call to action.

Return ONLY valid JSON with exact keys:
{{
  "subject": "<compelling, specific subject line under 75 chars>",
  "body": "<ready-to-send email body with greeting and sign-off>"
}}

Recipient Name: {recipient_name or "Hiring Manager"}
Company: {company or "Target Company"}
Role Title: {role_title or "Open Role"}
Job Description:
{job_description[:2000]}

Candidate Profile:
{json.dumps(profile_data, indent=2)}
""".strip()

    ai_result = _call_gemini_json(prompt)
    if isinstance(ai_result, dict):
        subject = _require_non_empty_str(ai_result.get("subject"))
        body = _require_non_empty_str(ai_result.get("body"))
        if subject is not None and body is not None:
            return {
                "ai_mode": "gemini",
                "subject": subject,
                "body": body,
            }

    full_name = profile.full_name or f"{profile.first_name} {profile.last_name}".strip() or "Candidate"
    greeting_name = recipient_name.strip() if recipient_name.strip() else "there"
    company_name = company.strip() or "your team"
    role_name = role_title.strip() or "the open engineering role"

    top_exp = (profile.experiences or [{}])[0]
    exp_company = top_exp.get("company", "")
    exp_title = top_exp.get("title", profile.headline or "Software Engineer")
    top_bullet = (top_exp.get("bullets") or ["built reliable, scalable production software"])[0]
    matched_skills, _, _ = _keyword_analysis(profile.skills or [], job_description)
    highlight_skills = ", ".join((matched_skills or profile.skills or ["full-stack engineering"])[:4])

    subject = f"{role_name} @ {company_name} — {highlight_skills.split(',')[0].strip()} & {full_name}"
    if len(subject) > 78:
        subject = f"{role_name} @ {company_name} — {full_name}"

    proof_line = (
        f"Most recently as {exp_title} at {exp_company}, I {top_bullet[0].lower() + top_bullet[1:]}"
        if exp_company
        else f"With {profile.years_of_experience or 'several'} years in {highlight_skills}, I focus on shipping high-impact systems."
    )

    signoff_links = "\n".join(
        line for line in [profile.linkedin_url, profile.github_url or profile.portfolio_url] if line
    )

    body = (
        f"Hi {greeting_name},\n\n"
        f"I noticed {company_name} is hiring for a {role_name} and wanted to reach out directly. "
        f"{proof_line}\n\n"
        f"Given your focus on {highlight_skills}, I'd love to share a quick note on how my background "
        f"maps to what your team is building. Open to a brief 15-minute chat this week?\n\n"
        f"Best,\n{full_name}"
        + (f"\n{signoff_links}" if signoff_links else "")
    ).strip()

    return {
        "ai_mode": "template_fallback",
        "subject": subject,
        "body": body,
    }
