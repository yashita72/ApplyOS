from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.schemas import ParseJobResponse, TailorResumeResponse
from app.services.skill_matching import (
    CANONICAL_SKILL_SPECS,
    COMMON_TECH_KEYWORDS,
    analyze_skill_keywords,
    canonicalize_skill,
    detect_canonical_skills_in_text,
    skill_term_in_text,
)


def _gs():
    from app.services import gemini_service

    return gemini_service


def _make_profile(**overrides):
    from app.models import UserProfile

    defaults = {
        "id": 1,
        "first_name": "Alex",
        "last_name": "Morgan",
        "full_name": "Alex Morgan",
        "email": "alex@example.com",
        "phone": "555-0100",
        "location": "San Francisco, CA",
        "headline": "Senior Software Engineer",
        "summary": "Built distributed systems.",
        "skills": ["Postgres", "JS", "K8s"],
        "experiences": [
            {
                "id": "exp-1",
                "company": "Acme Corp",
                "title": "Backend Engineer",
                "location": "Remote",
                "start_date": "2022-01",
                "end_date": "Present",
                "bullets": ["Scaled Postgres databases and K8s workloads."],
            }
        ],
        "education": [],
        "projects": [],
        "custom_qa": [],
        "years_of_experience": 5,
    }
    defaults.update(overrides)
    return UserProfile(**defaults)


# ---------------------------------------------------------------------------
# 1. Bidirectional curated alias equivalence
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("alias_a", "alias_b"),
    [
        ("JS", "JavaScript"),
        ("TS", "TypeScript"),
        ("Postgres", "PostgreSQL"),
        ("React.js", "React"),
        ("ReactJS", "React"),
        ("React.js", "ReactJS"),
        ("Node.js", "NodeJS"),
        ("K8s", "Kubernetes"),
        ("ML", "Machine Learning"),
        ("NLP", "Natural Language Processing"),
        ("REST API", "RESTful API"),
        ("REST APIs", "RESTful APIs"),
        ("CI/CD", "Continuous Integration and Continuous Delivery"),
        ("CI/CD", "Continuous Integration / Continuous Delivery"),
        ("AWS", "Amazon Web Services"),
        ("GCP", "Google Cloud Platform"),
        ("Golang", "Go"),
    ],
)
def test_curated_aliases_match_bidirectionally(alias_a: str, alias_b: str):
    m1, miss1, s1 = analyze_skill_keywords([alias_a], f"Experience with {alias_b} required.")
    assert m1 == [alias_a]
    assert miss1 == []
    assert s1 == 100

    m2, miss2, s2 = analyze_skill_keywords([alias_b], f"Experience with {alias_a} required.")
    assert m2 == [alias_b]
    assert miss2 == []
    assert s2 == 100


# ---------------------------------------------------------------------------
# 2. Canonical deduplication & proportional scoring
# ---------------------------------------------------------------------------


def test_multiple_aliases_in_jd_count_once_in_denominator():
    jd = "Need JavaScript (JS), PostgreSQL / Postgres, and React.js (ReactJS) plus Docker."
    matched, missing, score = analyze_skill_keywords(["JS", "Postgres", "React"], jd)
    assert matched == ["JS", "React", "Postgres"]
    assert missing == ["Docker"]
    assert score == 75  # 3 / 4 unique canonical skills


def test_duplicate_aliases_in_candidate_profile_receive_no_duplicate_credit():
    jd = "Must know PostgreSQL and Python."
    matched, missing, score = analyze_skill_keywords(["Postgres", "PostgreSQL"], jd)
    assert matched == ["Postgres"]
    assert missing == ["Python"]
    assert score == 50  # 1 / 2


def test_mixed_matched_and_missing_requirements_are_disjoint_and_ordered():
    jd = "Looking for Python, K8s, TypeScript, and Redis."
    matched, missing, score = analyze_skill_keywords(["Kubernetes", "Python"], jd)
    assert matched == ["Python", "Kubernetes"]
    assert missing == ["TypeScript", "Redis"]
    assert score == 50


def test_case_and_punctuation_variations():
    jd = "Stack: (postgres), react.js/node.js, ci/cd, and rest api!"
    matched, missing, score = analyze_skill_keywords(
        ["PostgreSQL", "ReactJS", "NodeJS", "CI/CD", "RESTful APIs"],
        jd,
    )
    assert len(matched) == 5
    assert missing == []
    assert score == 100


# ---------------------------------------------------------------------------
# 3. False-positive & ambiguity safeguards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("candidate_skills", "jd_text"),
    [
        (["Java"], "Looking for JavaScript developer."),
        (["JavaScript"], "Looking for Java developer."),
        (["C"], "Looking for C++ and C# developer."),
        (["React"], "Looking for React Native mobile developer."),
        (["React"], "Looking for React-Native mobile developer."),
        (["React"], "Looking for React   Native mobile developer."),
        (["React"], "Looking for ReactJS Native mobile developer."),
        (["React Native"], "Looking for React web developer."),
        (["SQL"], "Looking for MySQL database administrator."),
        (["SQL"], "Looking for PostgreSQL database administrator."),
        (["Python"], "Looking for Django backend developer."),
        (["Docker"], "Looking for Kubernetes platform engineer."),
        (["Machine Learning"], "Looking for Deep Learning researcher."),
        (["Git"], "Looking for GitHub Actions workflow maintainer."),
        (["HTML"], "Looking for HTML5 canvas experience."),
        (["AWS"], "Looking for Azure cloud architect."),
        (["ML"], "Mix 500 mL of buffer solution."),
        (["ML"], "Dispense 500 ML of reagent, 500ML, and 10.5\u00a0ML of water."),
        (["Machine Learning"], "Add 250 ml of water."),
        (["Go"], "We go above and beyond to ship fast."),
        (["Go"], "Go ahead and Go home or Go to market or Go for it."),
        (["R"], "Toys R Us retail analytics, John R. Smith, and R&D team."),
        (["JS"], "Check app.js, app.js.map, and foojsbar."),
        (["Node.js"], "See https://example.com/node.js/docs and server.node.js."),
        (["AI"], "Email daily@ai.com or wait for details."),
        (["TS"], "See file.ts and assets/index.ts."),
        (["TS"], "Hiring Technical Support (TS) specialist."),
        (["TypeScript"], "Hiring Technical Support (TS) specialist."),
        (["C"], "Modern C++17 systems programming."),
        (["Python"], "Contact jobs@python.org for details."),
    ],
)
def test_false_positives_and_ambiguous_contexts_do_not_match(candidate_skills: list[str], jd_text: str):
    matched, _, score = analyze_skill_keywords(candidate_skills, jd_text)
    assert matched == []
    assert score == 0 or all(m not in candidate_skills for m in matched)


def test_react_and_react_native_separately_and_together():
    m_rn, miss_rn, s_rn = analyze_skill_keywords(["React"], "Build apps with React Native.")
    assert m_rn == []
    assert miss_rn == ["React Native"]
    assert s_rn == 0

    m_both, miss_both, s_both = analyze_skill_keywords(
        ["React"],
        "Build web with React and mobile with React Native.",
    )
    assert m_both == ["React"]
    assert miss_both == ["React Native"]
    assert s_both == 50

    m_hyphen, miss_hyphen, s_hyphen = analyze_skill_keywords(
        ["React Native"],
        "Looking for React-Native developer.",
    )
    assert m_hyphen == ["React Native"]
    assert miss_hyphen == []
    assert s_hyphen == 100


def test_url_filtering_preserves_valid_skills_outside_urls():
    jd = "See https://example.com/node.js/docs for Node.js and Python."
    matched, missing, score = analyze_skill_keywords(["Node.js", "Python"], jd)
    assert matched == ["Python", "Node.js"]
    assert missing == []
    assert score == 100


def test_legitimate_go_and_r_technical_uses_match():
    assert skill_term_in_text("Go", "Build Go-based services and Golang APIs.") is True
    assert skill_term_in_text("Go", "Experience with Go programming language.") is True
    assert skill_term_in_text("R", "Data science in Python, R, and SQL.") is True
    assert skill_term_in_text("R", "Strong R programming background.") is True


def test_mixed_skill_scenario_prevents_denominator_inflation():
    # Incorrectly treating React == React Native or ML == 500 ML would distort score.
    jd = "Require React Native, JavaScript (JS), and prepare 500 ML sample."
    matched, missing, score = analyze_skill_keywords(["React", "JS", "ML"], jd)
    assert matched == ["JS"]
    assert missing == ["React Native"]
    assert score == 50


# ---------------------------------------------------------------------------
# 4. Custom skills, empty inputs, and immutability
# ---------------------------------------------------------------------------


def test_unknown_custom_candidate_skills_and_empty_inputs():
    matched, missing, score = analyze_skill_keywords(["Terraform", "Snowflake"], "Need Terraform and Docker.")
    assert matched == ["Terraform"]
    assert missing == ["Docker"]
    assert score == 50

    assert analyze_skill_keywords([], "Need Python and Docker.") == ([], ["Python", "Docker"], 0)
    assert analyze_skill_keywords(["Python"], "") == ([], [], 0)
    assert analyze_skill_keywords(["Python"], "   \n  ") == ([], [], 0)


def test_input_immutability():
    skills = ["Postgres", "JS", "K8s"]
    snapshot = deepcopy(skills)
    analyze_skill_keywords(skills, "Need PostgreSQL, JavaScript, and Kubernetes.")
    assert skills == snapshot


# ---------------------------------------------------------------------------
# 5. Integration with gemini_service, PR #2 grounding, PR #3 repair, & v4 cache
# ---------------------------------------------------------------------------


def test_detect_canonical_skills_in_parse_job_description_fallback(monkeypatch):
    gemini_service = _gs()
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: None)

    parsed = gemini_service.parse_job_description(
        "Backend Engineer\nMust know Postgres, K8s, TS, and React Native."
    )
    validated = ParseJobResponse.model_validate(parsed)
    assert validated.ai_mode == "template_fallback"
    assert validated.key_skills == ["TypeScript", "React Native", "PostgreSQL", "Kubernetes"]


def test_tailor_resume_preserves_valid_gemini_score_and_repairs_malformed_keywords(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 88,
            "matched_keywords": ["Postgres", 123],  # malformed -> alias-aware deterministic repair
            "missing_keywords": [],
            "tailored_headline": "Backend Engineer",
            "tailored_summary": "Experienced with Postgres and K8s.",
            "highlighted_skills": ["Postgres", "PostgreSQL", "K8s", "Docker"],
            "tailored_experiences": [],
            "recommendations": [],
        },
    )

    profile = _make_profile(skills=["Postgres", "K8s"])
    skills_snapshot = deepcopy(profile.skills)

    result = gemini_service.tailor_resume(
        profile,
        "Acme",
        "Platform Engineer",
        "Need PostgreSQL, Kubernetes, and Docker.",
    )
    validated = TailorResumeResponse.model_validate(result)
    assert validated.ai_mode == "gemini"
    assert validated.match_score == 88  # valid Gemini score preserved
    assert validated.matched_keywords == ["Postgres", "K8s"]
    assert validated.missing_keywords == ["Docker"]
    # PR #2: highlighted_skills preserves stored candidate skills only (never injects PostgreSQL/Docker)
    assert validated.highlighted_skills == ["Postgres", "K8s"]
    assert profile.skills == skills_snapshot


def test_registry_integrity_and_idempotency():
    canonicals = [spec.canonical.lower() for spec in CANONICAL_SKILL_SPECS]
    assert len(canonicals) == len(set(canonicals))
    seen_aliases: set[str] = set()
    for spec in CANONICAL_SKILL_SPECS:
        assert canonicalize_skill(spec.canonical) == spec.canonical
        for alias in spec.aliases:
            key = alias.lower()
            assert key not in seen_aliases
            seen_aliases.add(key)
            assert canonicalize_skill(alias) == spec.canonical
            assert canonicalize_skill(canonicalize_skill(alias)) == spec.canonical
    assert "Python" in COMMON_TECH_KEYWORDS
    assert "JavaScript" in COMMON_TECH_KEYWORDS


def test_multiword_skills_with_newlines_and_tabs():
    jd = "Looking for Machine\n  Learning and Natural\tLanguage Processing engineers."
    matched, missing, score = analyze_skill_keywords(["ML", "NLP"], jd)
    assert matched == ["ML", "NLP"]
    assert missing == []
    assert score == 100


def test_scoring_invariants_disjoint_and_bounded():
    jd = "Require Python, JavaScript (JS), PostgreSQL (Postgres), React/React Native, and Docker."
    matched, missing, score = analyze_skill_keywords(["JS", "Postgres", "PostgreSQL", "React", "CustomX"], jd)
    matched_canonicals = {canonicalize_skill(m).lower() for m in matched}
    missing_canonicals = {canonicalize_skill(m).lower() for m in missing}
    assert matched_canonicals.isdisjoint(missing_canonicals)
    assert len(matched_canonicals | missing_canonicals) == 6
    assert 0 <= score <= 100
    assert score == round(100 * len(matched) / (len(matched) + len(missing)))


def test_tailor_resume_uses_v4_cache_key_and_ignores_stale_v3_entries(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    seen_keys: list[str] = []

    def fake_get_json(key: str):
        seen_keys.append(key)
        return None

    monkeypatch.setattr(gemini_service.cache_client, "get_json", fake_get_json)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: None)

    profile = _make_profile(skills=["Postgres", "K8s"])
    result = gemini_service.tailor_resume(profile, "Acme", "Platform Engineer", "Need PostgreSQL and Kubernetes.")

    assert len(seen_keys) == 1
    assert seen_keys[0].startswith("tailor:v5:")
    v4_key = seen_keys[0].replace("tailor:v5:", "tailor:v4:", 1)
    gemini_service.cache_client._memory_store[v4_key] = '{"ai_mode": "gemini", "match_score": 0}'

    # Re-running still misses stale v3 and uses v4 deterministic alias-aware fallback
    result_again = gemini_service.tailor_resume(
        profile,
        "Acme",
        "Platform Engineer",
        "Need PostgreSQL and Kubernetes.",
    )
    assert result_again["ai_mode"] == "template_fallback"
    assert result_again["match_score"] == 100
    assert result_again["matched_keywords"] == ["Postgres", "K8s"]
    assert result_again["missing_keywords"] == []
