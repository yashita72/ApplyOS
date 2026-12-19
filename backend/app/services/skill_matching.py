from dataclasses import dataclass
from functools import lru_cache
import re


@dataclass(frozen=True)
class CanonicalSkillSpec:
    """Canonical skill definition with curated equivalent aliases."""

    canonical: str
    aliases: tuple[str, ...]
    in_common_keywords: bool = True


# Conservative, high-precision equivalence groups.
# Related technologies (e.g., Python/Django, Docker/Kubernetes, React/React Native,
# SQL/MySQL, AWS/Azure, Git/GitHub, HTML/HTML5) are intentionally kept separate.
CANONICAL_SKILL_SPECS: tuple[CanonicalSkillSpec, ...] = (
    CanonicalSkillSpec("Python", ("Python",)),
    CanonicalSkillSpec("TypeScript", ("TypeScript", "TS")),
    CanonicalSkillSpec("JavaScript", ("JavaScript", "JS")),
    CanonicalSkillSpec("Next.js", ("Next.js",)),
    CanonicalSkillSpec("React", ("React", "React.js", "ReactJS")),
    CanonicalSkillSpec("React Native", ("React Native", "React-Native"), in_common_keywords=False),
    CanonicalSkillSpec("Tailwind CSS", ("Tailwind CSS",)),
    CanonicalSkillSpec("FastAPI", ("FastAPI",)),
    CanonicalSkillSpec("Django", ("Django",)),
    CanonicalSkillSpec("Node.js", ("Node.js", "NodeJS")),
    CanonicalSkillSpec("PostgreSQL", ("PostgreSQL", "Postgres")),
    CanonicalSkillSpec("Redis", ("Redis",)),
    CanonicalSkillSpec("Docker", ("Docker",)),
    CanonicalSkillSpec("Kubernetes", ("Kubernetes", "K8s")),
    CanonicalSkillSpec("AWS", ("AWS", "Amazon Web Services")),
    CanonicalSkillSpec("GCP", ("GCP", "Google Cloud Platform")),
    CanonicalSkillSpec("GraphQL", ("GraphQL",)),
    CanonicalSkillSpec("REST APIs", ("REST APIs", "REST API", "RESTful API", "RESTful APIs")),
    CanonicalSkillSpec(
        "CI/CD",
        (
            "CI/CD",
            "Continuous Integration and Continuous Delivery",
            "Continuous Integration / Continuous Delivery",
        ),
    ),
    CanonicalSkillSpec("Go", ("Go", "Golang")),
    CanonicalSkillSpec("Java", ("Java",)),
    CanonicalSkillSpec("LLM", ("LLM",)),
    CanonicalSkillSpec("Gemini", ("Gemini",)),
    CanonicalSkillSpec("Machine Learning", ("Machine Learning", "ML")),
    CanonicalSkillSpec("Natural Language Processing", ("Natural Language Processing", "NLP"), in_common_keywords=False),
    CanonicalSkillSpec("System Design", ("System Design",)),
    CanonicalSkillSpec("SQL", ("SQL",)),
    CanonicalSkillSpec("Git", ("Git",)),
)

COMMON_TECH_KEYWORDS: list[str] = [
    spec.canonical for spec in CANONICAL_SKILL_SPECS if spec.in_common_keywords
]

_ALIAS_TO_CANONICAL: dict[str, str] = {}
_CANONICAL_TO_SPEC: dict[str, CanonicalSkillSpec] = {}
for _spec in CANONICAL_SKILL_SPECS:
    _CANONICAL_TO_SPEC[_spec.canonical.lower()] = _spec
    for _alias in _spec.aliases:
        _ALIAS_TO_CANONICAL[_alias.lower()] = _spec.canonical

# Short acronyms that require exact uppercase matching to avoid ordinary-word
# or measurement-unit collisions (e.g., "500 mL" vs "ML").
_CASE_SENSITIVE_UPPER_ALIASES = frozenset({"js", "ts", "ml", "nlp", "aws", "gcp", "llm"})

_GO_ENGLISH_CONTINUATIONS = re.compile(
    r"^\s+(?:above|beyond|through|ahead|forward|back|wrong|well|live|home|on|out|up|down|into|over|far|fast|to|for\s+(?:a|it)\b)",
    re.IGNORECASE,
)

_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)


def normalize_skills(skills: list[str]) -> list[str]:
    """Strip whitespace, drop empty entries, and deduplicate case-insensitively."""
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in skills:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            normalized.append(cleaned)
    return normalized


def canonicalize_skill(skill: str) -> str:
    """Return the canonical skill name for a known alias, or the stripped skill."""
    cleaned = skill.strip()
    if not cleaned:
        return ""
    return _ALIAS_TO_CANONICAL.get(cleaned.lower(), cleaned)


@lru_cache(maxsize=512)
def _build_boundary_pattern(term: str, *, case_sensitive: bool = False) -> re.Pattern[str]:
    left = r"(?<![\w.@])" if (term[0].isalnum() or term[0] == "_") else r"(?<!\w)"
    right = r"(?![\w+#]|\.\w)"
    if term.lower() in {"react", "react.js", "reactjs"}:
        right = r"(?![\s\-]+native\b)" + right
    escaped = re.escape(term).replace(r"\ ", r"\s+")
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(f"{left}{escaped}{right}", flags)


def _extract_url_spans(text: str) -> tuple[tuple[int, int], ...]:
    """Return (start, end) character spans for all HTTP(S) URLs in text."""
    if "http" not in text.lower():
        return ()
    return tuple((m.start(), m.end()) for m in _URL_PATTERN.finditer(text))


def _is_inside_url(
    text: str,
    start_idx: int,
    end_idx: int,
    url_spans: tuple[tuple[int, int], ...] | None = None,
) -> bool:
    """Return True if [start_idx, end_idx) falls inside an http(s) URL."""
    spans = _extract_url_spans(text) if url_spans is None else url_spans
    for url_start, url_end in spans:
        if url_start <= start_idx and end_idx <= url_end:
            return True
    return False


def _is_non_technical_ts_match(text: str, start_idx: int) -> bool:
    """Return True when 'TS' clearly stands for 'Technical Support' rather than TypeScript."""
    prefix = text[max(0, start_idx - 40) : start_idx]
    return bool(re.search(r"\btechnical\s+support\s*(?:\(\s*)?$", prefix, re.IGNORECASE))


def _is_measurement_ml_match(text: str, start_idx: int) -> bool:
    """Return True when 'ML' appears as a unit after a numeric quantity (e.g. '500 ML')."""
    prefix = text[:start_idx].rstrip()
    if not prefix:
        return False
    return bool(re.search(r"(?:^|[\s(/\-])\d+(?:[.,]\d+)?$", prefix))


def _is_valid_go_match(text: str, start_idx: int, end_idx: int) -> bool:
    """Distinguish Go programming language from ordinary English uses of 'go'."""
    matched_text = text[start_idx:end_idx]
    if matched_text != "Go":
        return False
    suffix = text[end_idx:]
    if _GO_ENGLISH_CONTINUATIONS.match(suffix):
        return False
    return True


def _is_valid_r_match(text: str, start_idx: int, end_idx: int) -> bool:
    """Distinguish R language from non-technical occurrences like 'Toys R Us' or 'R&D'."""
    if text[start_idx:end_idx] != "R":
        return False
    prefix = text[:start_idx]
    suffix = text[end_idx:]
    if re.match(r"^\s*&\s*D\b", suffix, re.IGNORECASE):
        return False
    if re.search(r"\bToys\s+$", prefix, re.IGNORECASE):
        return False

    has_tech_prefix = bool(re.search(r"(?:[,/(]|\b(?:and|or|with|in|using))\s*$", prefix, re.IGNORECASE))
    has_tech_suffix = bool(
        re.match(
            r"^(?:\s*[,/)]|\s+(?:programming|language|studio|shiny|packages?|scripts?|statistics|statistical)\b)",
            suffix,
            re.IGNORECASE,
        )
    )
    return has_tech_prefix or has_tech_suffix


def _iter_accepted_term_matches(
    term: str,
    text: str,
    url_spans: tuple[tuple[int, int], ...] | None = None,
):
    """Yield actual accepted substrings for term in text after boundary and ambiguity safeguards."""
    cleaned = term.strip()
    if not cleaned or not text:
        return

    term_lower = cleaned.lower()

    if term_lower in _CASE_SENSITIVE_UPPER_ALIASES:
        pattern = _build_boundary_pattern(cleaned.upper(), case_sensitive=True)
        for match in pattern.finditer(text):
            if _is_inside_url(text, match.start(), match.end(), url_spans):
                continue
            if term_lower == "ml" and _is_measurement_ml_match(text, match.start()):
                continue
            if term_lower == "ts" and _is_non_technical_ts_match(text, match.start()):
                continue
            yield text[match.start() : match.end()]
        return

    if term_lower == "go":
        pattern = _build_boundary_pattern("Go", case_sensitive=True)
        for match in pattern.finditer(text):
            if not _is_inside_url(text, match.start(), match.end(), url_spans) and _is_valid_go_match(
                text, match.start(), match.end()
            ):
                yield text[match.start() : match.end()]
        return

    if term_lower == "r":
        pattern = _build_boundary_pattern("R", case_sensitive=True)
        for match in pattern.finditer(text):
            if not _is_inside_url(text, match.start(), match.end(), url_spans) and _is_valid_r_match(
                text, match.start(), match.end()
            ):
                yield text[match.start() : match.end()]
        return

    pattern = _build_boundary_pattern(cleaned, case_sensitive=False)
    for match in pattern.finditer(text):
        if not _is_inside_url(text, match.start(), match.end(), url_spans):
            yield text[match.start() : match.end()]


def skill_term_in_text(
    term: str,
    text: str,
    url_spans: tuple[tuple[int, int], ...] | None = None,
) -> bool:
    """Match a single skill or alias in text with boundary and ambiguity safeguards."""
    return next(_iter_accepted_term_matches(term, text, url_spans=url_spans), None) is not None


def canonical_skill_in_text(canonical_or_skill: str, text: str) -> bool:
    """Return True if any curated alias of canonical_or_skill (or the custom skill) is in text."""
    url_spans = _extract_url_spans(text)
    spec = _CANONICAL_TO_SPEC.get(canonical_or_skill.strip().lower())
    if spec is None:
        return skill_term_in_text(canonical_or_skill, text, url_spans=url_spans)
    return any(skill_term_in_text(alias, text, url_spans=url_spans) for alias in spec.aliases)


def detect_canonical_skills_in_text(text: str) -> list[str]:
    """Return deduplicated canonical skill names detected in text."""
    if not text or not text.strip():
        return []
    url_spans = _extract_url_spans(text)
    detected: list[str] = []
    for spec in CANONICAL_SKILL_SPECS:
        if any(skill_term_in_text(alias, text, url_spans=url_spans) for alias in spec.aliases):
            detected.append(spec.canonical)
    return detected


def _normalize_term_key(term: str) -> str:
    """Normalize whitespace and case for exact term comparison."""
    return " ".join(term.split()).lower()


def _deduplicate_terms(terms: list[str]) -> list[str]:
    """Deduplicate matched substrings by normalized whitespace/case while preserving order."""
    deduped: list[str] = []
    seen: set[str] = set()
    for term in terms:
        key = _normalize_term_key(term)
        if key and key not in seen:
            seen.add(key)
            deduped.append(term)
    return deduped


def analyze_skill_keywords_with_evidence(
    profile_skills: list[str],
    job_description: str,
) -> tuple[list[str], list[str], int, dict[str, object]]:
    """Analyze canonical skill overlap and return structured matching evidence.

    Returns (matched_keywords, missing_keywords, score, evidence_payload).
    """
    empty_evidence: dict[str, object] = {
        "detected_skill_count": 0,
        "matched_skill_count": 0,
        "missing_skill_count": 0,
        "deterministic_coverage_pct": 0,
        "has_evidence": False,
        "items": [],
    }
    if not job_description or not job_description.strip():
        return [], [], 0, empty_evidence

    normalized_skills = normalize_skills(profile_skills)

    # Map each canonical skill key to the candidate's first stored normalized label,
    # and track all normalized candidate labels for structured evidence.
    profile_by_canonical: dict[str, str] = {}
    profile_all_by_canonical: dict[str, list[str]] = {}
    custom_candidate_skills: list[str] = []
    for skill in normalized_skills:
        canonical = canonicalize_skill(skill)
        canonical_key = canonical.lower()
        if canonical_key not in profile_by_canonical:
            profile_by_canonical[canonical_key] = skill
            profile_all_by_canonical[canonical_key] = [skill]
        else:
            profile_all_by_canonical[canonical_key].append(skill)
        if canonical_key not in _CANONICAL_TO_SPEC:
            custom_candidate_skills.append(skill)

    url_spans = _extract_url_spans(job_description)
    detected_in_jd: list[tuple[str, str, list[str]]] = []
    seen_canonical: set[str] = set()

    for spec in CANONICAL_SKILL_SPECS:
        canonical_key = spec.canonical.lower()
        if canonical_key in seen_canonical:
            continue
        raw_matches: list[str] = []
        for alias in spec.aliases:
            first_match = next(
                _iter_accepted_term_matches(alias, job_description, url_spans=url_spans),
                None,
            )
            if first_match is not None:
                raw_matches.append(first_match)
        jd_terms = _deduplicate_terms(raw_matches)
        if jd_terms:
            seen_canonical.add(canonical_key)
            detected_in_jd.append((canonical_key, spec.canonical, jd_terms))

    for custom_skill in custom_candidate_skills:
        canonical_key = custom_skill.lower()
        if canonical_key in seen_canonical:
            continue
        first_match = next(
            _iter_accepted_term_matches(custom_skill, job_description, url_spans=url_spans),
            None,
        )
        jd_terms = [first_match] if first_match is not None else []
        if jd_terms:
            seen_canonical.add(canonical_key)
            detected_in_jd.append((canonical_key, custom_skill, jd_terms))

    if not detected_in_jd:
        return [], [], 0, empty_evidence

    matched: list[str] = []
    missing: list[str] = []
    items: list[dict[str, object]] = []

    for canonical_key, canonical_display, jd_terms in detected_in_jd:
        jd_term_keys = {_normalize_term_key(t) for t in jd_terms}
        if canonical_key in profile_by_canonical:
            profile_label = profile_by_canonical[canonical_key]
            profile_aliases = list(profile_all_by_canonical[canonical_key])
            matched.append(profile_label)
            match_type = (
                "exact"
                if any(_normalize_term_key(alias) in jd_term_keys for alias in profile_aliases)
                else "canonical_equivalence"
            )
            items.append(
                {
                    "canonical_id": canonical_key,
                    "canonical_name": canonical_display,
                    "detected_jd_terms": jd_terms,
                    "profile_evidence": profile_label,
                    "profile_aliases": profile_aliases,
                    "match_type": match_type,
                    "guidance": None,
                }
            )
        else:
            missing.append(canonical_display)
            items.append(
                {
                    "canonical_id": canonical_key,
                    "canonical_name": canonical_display,
                    "detected_jd_terms": jd_terms,
                    "profile_evidence": None,
                    "profile_aliases": [],
                    "match_type": "no_profile_evidence",
                    "guidance": f"No matching {canonical_display} skill was found in your profile's listed skills.",
                }
            )

    score = round(100 * len(matched) / len(detected_in_jd))
    evidence_payload: dict[str, object] = {
        "detected_skill_count": len(detected_in_jd),
        "matched_skill_count": len(matched),
        "missing_skill_count": len(missing),
        "deterministic_coverage_pct": score,
        "has_evidence": True,
        "items": items,
    }
    return matched, missing, score, evidence_payload


def analyze_skill_keywords(
    profile_skills: list[str],
    job_description: str,
) -> tuple[list[str], list[str], int]:
    """Analyze canonical skill overlap between normalized profile skills and a job description.

    Returns (matched_keywords, missing_keywords, score). When no keywords are
    detected in the job description (or the description is empty), returns
    ([], [], 0). Note: keyword mentions in a job description do not distinguish
    mandatory from optional requirements.
    """
    matched, missing, score, _ = analyze_skill_keywords_with_evidence(profile_skills, job_description)
    return matched, missing, score
