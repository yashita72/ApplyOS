import hashlib
import json
import logging
import re
from typing import Any

from google import genai
from google.genai import types

from app.config import get_settings
from app.models import UserProfile
from app.redis_client import cache_client

logger = logging.getLogger(__name__)

COMMON_TECH_KEYWORDS = [
    "Python",
    "TypeScript",
    "JavaScript",
    "Next.js",
    "React",
    "Tailwind CSS",
    "FastAPI",
    "Django",
    "Node.js",
    "PostgreSQL",
    "Redis",
    "Docker",
    "Kubernetes",
    "AWS",
    "GCP",
    "GraphQL",
    "REST APIs",
    "CI/CD",
    "Go",
    "Java",
    "LLM",
    "Gemini",
    "Machine Learning",
    "System Design",
    "SQL",
    "Git",
]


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


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _call_gemini_json(prompt: str) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.has_gemini_key:
        return None
    try:
        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json",
            ),
        )
        if not response.text:
            logger.warning(
                "Gemini JSON generation returned no text (model=%s); using template fallback.",
                settings.gemini_model,
            )
            return None
        return _extract_json_block(response.text)
    except Exception:
        logger.exception(
            "Gemini JSON generation failed (model=%s); using template fallback.",
            settings.gemini_model,
        )
    return None


def _call_gemini_text(prompt: str) -> str | None:
    settings = get_settings()
    if not settings.has_gemini_key:
        return None
    try:
        client = genai.Client(api_key=settings.gemini_api_key)
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.45),
        )
        if not response.text:
            logger.warning(
                "Gemini text generation returned no text (model=%s); using template fallback.",
                settings.gemini_model,
            )
            return None
        return response.text.strip()
    except Exception:
        logger.exception(
            "Gemini text generation failed (model=%s); using template fallback.",
            settings.gemini_model,
        )
    return None


def extract_job_search_filters(message: str, history: list[dict[str, str]]) -> dict[str, Any] | None:
    """Extract optional job-search filters, returning None when Gemini is unavailable."""
    recent_history = history[-8:]
    prompt = f"""
Extract job-search filters from the latest user request. Use the recent conversation only
to resolve references such as "those" or "near me". Return only JSON with:
{{
  "keywords": ["relevant role or skill keywords"],
  "location": "requested city/region or empty string",
  "work_mode": "remote, hybrid, onsite, or empty string",
  "role_type": "internship, full-time, fresher, or empty string"
}}

Recent conversation:
{json.dumps(recent_history, ensure_ascii=True)}
Latest request: {message}
""".strip()
    result = _call_gemini_json(prompt)
    if not result:
        return None
    return result


def _keyword_analysis(profile_skills: list[str], job_description: str) -> tuple[list[str], list[str], int]:
    jd_lower = job_description.lower()
    profile_lower = {s.lower(): s for s in profile_skills}

    detected_in_jd: list[str] = []
    for kw in COMMON_TECH_KEYWORDS:
        if re.search(rf"(?<!\w){re.escape(kw.lower())}(?!\w)", jd_lower):
            detected_in_jd.append(kw)

    for skill in profile_skills:
        if skill not in detected_in_jd and skill.lower() in jd_lower:
            detected_in_jd.append(skill)

    matched: list[str] = []
    missing: list[str] = []
    for kw in detected_in_jd:
        if kw.lower() in profile_lower:
            matched.append(profile_lower[kw.lower()])
        else:
            missing.append(kw)

    if not detected_in_jd:
        return profile_skills[:6], [], 82

    ratio = len(matched) / max(len(detected_in_jd), 1)
    score = min(98, max(45, round(52 + ratio * 46)))
    return matched, missing, score


def tailor_resume(
    profile: UserProfile,
    company: str,
    role_title: str,
    job_description: str,
) -> dict[str, Any]:
    profile_data = _profile_to_dict(profile)
    cache_key = "tailor:" + hashlib.sha256(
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
    if cached:
        return cached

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
    if ai_result and "tailored_summary" in ai_result:
        result = {
            "ai_mode": "gemini",
            "match_score": int(ai_result.get("match_score", 80)),
            "matched_keywords": list(ai_result.get("matched_keywords", [])),
            "missing_keywords": list(ai_result.get("missing_keywords", [])),
            "tailored_headline": str(ai_result.get("tailored_headline", profile.headline)),
            "tailored_summary": str(ai_result.get("tailored_summary", profile.summary)),
            "highlighted_skills": list(ai_result.get("highlighted_skills", profile.skills or [])),
            "tailored_experiences": list(ai_result.get("tailored_experiences", profile.experiences or [])),
            "recommendations": list(ai_result.get("recommendations", [])),
        }
        cache_client.set_json(cache_key, result, ttl_seconds=1800)
        return result

    # Deterministic template fallback when GEMINI_API_KEY is not configured
    skills = profile.skills or []
    matched, missing, score = _keyword_analysis(skills, job_description)
    prioritized_skills = matched + [s for s in skills if s not in matched]
    target_label = f"{role_title} at {company}".strip() if company else (role_title or "this role")
    skill_snippet = ", ".join(prioritized_skills[:5]) if prioritized_skills else "modern software engineering"

    tailored_summary = (
        f"{profile.headline or 'Software Engineer'} targeting the {target_label} position. "
        f"{profile.summary} Brings hands-on strength in {skill_snippet}."
    ).strip()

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
        "tailored_headline": f"{role_title} | {' · '.join(prioritized_skills[:3])}"
        if role_title and prioritized_skills
        else (profile.headline or role_title),
        "tailored_summary": tailored_summary,
        "highlighted_skills": prioritized_skills[:12],
        "tailored_experiences": profile.experiences or [],
        "recommendations": recommendations,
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
    if ai_result and "role_title" in ai_result:
        return {
            "ai_mode": "gemini",
            "company": str(ai_result.get("company", "Unknown Company")),
            "role_title": str(ai_result.get("role_title", "Software Engineer")),
            "location": str(ai_result.get("location", "Remote")),
            "work_mode": str(ai_result.get("work_mode", "Hybrid")),
            "salary_range": str(ai_result.get("salary_range", "")),
            "key_skills": list(ai_result.get("key_skills", [])),
        }

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    role_title = lines[0][:100] if lines else "Software Engineer"
    company = "Target Company"
    company_match = re.search(r"(?:at|company[:\s]+)\s*([A-Z][A-Za-z0-9&\-. ]{1,40})", raw_text)
    if company_match:
        company = company_match.group(1).strip()

    salary_match = re.search(r"\$\d{2,3}[,\d]*\s*(?:-|to)\s*\$\d{2,3}[,\d]*", raw_text, re.I)
    work_mode = "Remote" if "remote" in raw_text.lower() else ("Hybrid" if "hybrid" in raw_text.lower() else "Onsite")
    skills_found = [
        kw for kw in COMMON_TECH_KEYWORDS if re.search(rf"(?<!\w){re.escape(kw.lower())}(?!\w)", raw_text.lower())
    ]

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
    if ai_result and ai_result.get("subject") and ai_result.get("body"):
        return {
            "ai_mode": "gemini",
            "subject": str(ai_result["subject"]).strip(),
            "body": str(ai_result["body"]).strip(),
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
