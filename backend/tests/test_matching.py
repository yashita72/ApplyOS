from types import SimpleNamespace

import pytest

from app.services import gemini_service
from app.services.gemini_service import _keyword_analysis, tailor_resume


def _make_profile(skills: list[str] | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        first_name="Alex",
        last_name="Morgan",
        full_name="Alex Morgan",
        email="alex.morgan@applyos.dev",
        phone="555-0100",
        location="San Francisco, CA",
        headline="Software Engineer",
        summary="Builds reliable backend systems.",
        work_authorization="Authorized to work",
        years_of_experience=5,
        experiences=[
            {
                "id": "exp-1",
                "company": "Example Corp",
                "title": "Senior Software Engineer",
                "location": "Remote",
                "start_date": "2022-01",
                "end_date": "Present",
                "bullets": ["Built FastAPI services."],
            }
        ],
        education=[],
        skills=skills if skills is not None else [],
        projects=[],
        custom_qa=[],
    )


@pytest.mark.parametrize("jd", ["", "   ", "\n\t  "])
def test_empty_or_whitespace_job_description_returns_zero_without_fake_matches(jd: str):
    matched, missing, score = _keyword_analysis(["Python", "FastAPI"], jd)
    assert matched == []
    assert missing == []
    assert score == 0


def test_unrecognized_job_description_returns_zero_without_fake_matches():
    matched, missing, score = _keyword_analysis(
        ["Python", "FastAPI", "PostgreSQL"],
        "Seeking a collaborative leader with strong communication and stakeholder management skills.",
    )
    assert matched == []
    assert missing == []
    assert score == 0


@pytest.mark.parametrize("skills", [[], ["", "   ", "\t"]])
def test_empty_or_blank_candidate_skills_scores_zero_when_jd_has_keywords(skills: list[str]):
    matched, missing, score = _keyword_analysis(
        skills,
        "Build services using Python, FastAPI, and PostgreSQL.",
    )
    assert matched == []
    assert missing == ["Python", "FastAPI", "PostgreSQL"]
    assert score == 0


def test_zero_partial_and_complete_keyword_coverage():
    jd = "Looking for Python, FastAPI, PostgreSQL, and Docker."

    m0, miss0, s0 = _keyword_analysis(["Ruby"], jd)
    assert m0 == []
    assert miss0 == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert s0 == 0

    m50, miss50, s50 = _keyword_analysis(["Python", "FastAPI"], jd)
    assert m50 == ["Python", "FastAPI"]
    assert miss50 == ["PostgreSQL", "Docker"]
    assert s50 == 50

    m100, miss100, s100 = _keyword_analysis(["Python", "FastAPI", "PostgreSQL", "Docker"], jd)
    assert m100 == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert miss100 == []
    assert s100 == 100


def test_case_insensitive_whitespace_and_duplicate_normalization():
    jd = "We use python, PYTHON, FastAPI, and fastapi in production."
    skills = ["  python  ", "Python", "", "  ", "fastapi", "FASTAPI", "Rust", "rust"]

    matched, missing, score = _keyword_analysis(skills, jd)

    assert matched == ["python", "fastapi"]
    assert missing == []
    assert score == 100
    assert len({k.lower() for k in matched}) == len(matched)
    assert {k.lower() for k in matched}.isdisjoint({k.lower() for k in missing})


def test_deterministic_output_ordering():
    jd = "Requirements: Docker, Python, PostgreSQL, CustomSkill."
    skills = ["CustomSkill", "PostgreSQL", "Python"]

    first = _keyword_analysis(skills, jd)
    second = _keyword_analysis(skills, jd)

    assert first == second
    assert first == (["Python", "PostgreSQL", "CustomSkill"], ["Docker"], 75)


def test_prevents_substring_false_positives():
    jd = "We are looking for a great developer to maintain Google email workflows."
    matched, missing, score = _keyword_analysis(["Go", "R", "AI"], jd)

    assert matched == []
    assert missing == []
    assert score == 0


def test_punctuation_containing_and_overlapping_skills():
    jd = "Experience with C++, C#, .NET, Next.js, and CI/CD pipelines."

    # Overlapping base skills should not falsely match C++ / C# / Next.js / .NET
    m_overlap, _, s_overlap = _keyword_analysis(["C", "JS", "Net"], jd)
    assert m_overlap == []
    assert s_overlap == 0

    # Exact punctuation-containing skills should match accurately
    m_exact, miss_exact, s_exact = _keyword_analysis(["C++", "C#", ".NET", "Next.js", "CI/CD"], jd)
    assert m_exact == ["Next.js", "CI/CD", "C++", "C#", ".NET"]
    assert miss_exact == []
    assert s_exact == 100

    # Domain-like text should not match .NET
    m_domain, _, s_domain = _keyword_analysis([".NET"], "Visit our portal at example.net for details.")
    assert m_domain == []
    assert s_domain == 0


def test_overlapping_and_sentence_punctuated_skills():
    jd = "Looking for JavaScript, PostgreSQL, (Python), FastAPI/Docker, and Go-based services."
    matched, missing, score = _keyword_analysis(["Java", "SQL", "Python", "FastAPI", "Go"], jd)

    assert matched == ["Python", "FastAPI", "Go"]
    assert missing == ["JavaScript", "PostgreSQL", "Docker"]
    assert score == 50


@pytest.mark.parametrize("valid_score,expected", [(0, 0), (100, 100), (73, 73), (73.0, 73), ("88", 88)])
def test_tailor_resume_accepts_valid_gemini_scores(monkeypatch, valid_score, expected):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda key, val, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda prompt: {
            "match_score": valid_score,
            "matched_keywords": ["Python"],
            "missing_keywords": [],
            "tailored_headline": "Backend Engineer",
            "tailored_summary": "Experienced Python engineer.",
            "highlighted_skills": ["Python"],
            "tailored_experiences": [],
            "recommendations": [],
        },
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == expected


@pytest.mark.parametrize(
    "invalid_score",
    [
        None,
        True,
        False,
        -1,
        101,
        85.5,
        float("nan"),
        float("inf"),
        float("-inf"),
        "85%",
        "85.5",
        "eighty",
        "",
        "9" * 5000,
        10**100,
        -10**100,
        [],
        {},
    ],
)
def test_tailor_resume_rejects_invalid_gemini_scores_and_uses_deterministic_fallback(
    monkeypatch, invalid_score
):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    saved_cache: dict[str, dict] = {}
    monkeypatch.setattr(
        gemini_service.cache_client,
        "set_json",
        lambda key, val, ttl_seconds=1800: saved_cache.__setitem__(key, val),
    )

    payload = {
        "matched_keywords": ["Python"],
        "missing_keywords": ["Docker"],
        "tailored_headline": "Backend Engineer",
        "tailored_summary": "Experienced Python engineer.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": [],
    }
    if invalid_score is not None:
        payload["match_score"] = invalid_score

    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda prompt: payload)

    profile = _make_profile(["Python"])
    # 1 of 2 detected keywords (Python, Docker) -> deterministic score 50
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == 50
    assert result["tailored_summary"] == "Experienced Python engineer."
    assert len(saved_cache) == 1
    cached_key, cached_val = next(iter(saved_cache.items()))
    assert cached_key.startswith("tailor:v5:")
    assert cached_val["match_score"] == 50


def test_tailor_resume_validates_cached_scores_on_read(monkeypatch):
    cached_payload = {
        "ai_mode": "gemini",
        "match_score": True,
        "matched_keywords": ["Python"],
        "missing_keywords": ["Docker"],
        "tailored_headline": "Backend Engineer",
        "tailored_summary": "Cached summary.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": [],
        "skill_gap_analysis": {"score_source": "deterministic_fallback"},
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: cached_payload)

    def fail_if_called(_prompt):
        raise AssertionError("Gemini should not be called on cache hit")

    monkeypatch.setattr(gemini_service, "_call_gemini_json", fail_if_called)

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["tailored_summary"] == "Cached summary."
    assert result["match_score"] == 50


def test_tailor_resume_normalizes_valid_cached_score_to_int(monkeypatch):
    cached_payload = {
        "ai_mode": "gemini",
        "match_score": 73.0,
        "matched_keywords": ["Python"],
        "missing_keywords": [],
        "tailored_headline": "Backend Engineer",
        "tailored_summary": "Cached summary.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": [],
        "skill_gap_analysis": {"score_source": "gemini"},
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: cached_payload)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: (_ for _ in ()).throw(AssertionError("Gemini should not be called on cache hit")),
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python.")

    assert isinstance(result["match_score"], int)
    assert result["match_score"] == 73


def test_invalid_gemini_score_replaces_contradictory_keywords_but_preserves_content(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda key, val, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: {
            "match_score": 150,
            "matched_keywords": ["Go", "Rust"],
            "missing_keywords": [],
            "tailored_headline": "AI Backend Engineer",
            "tailored_summary": "Gemini tailored summary.",
            "highlighted_skills": ["Python"],
            "tailored_experiences": [],
            "recommendations": ["Add metrics."],
        },
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == 50
    assert result["matched_keywords"] == ["Python"]
    assert result["missing_keywords"] == ["Docker"]
    assert result["tailored_headline"] == "AI Backend Engineer"
    assert result["tailored_summary"] == "Gemini tailored summary."
    assert result["recommendations"] == ["Add metrics."]


def test_missing_gemini_score_replaces_contradictory_keywords_but_preserves_content(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda key, val, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: {
            "matched_keywords": ["Java"],
            "missing_keywords": ["Kubernetes"],
            "tailored_headline": "Platform Engineer",
            "tailored_summary": "Gemini summary without score.",
            "highlighted_skills": ["Python"],
            "tailored_experiences": [],
            "recommendations": ["Highlight FastAPI."],
        },
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == 50
    assert result["matched_keywords"] == ["Python"]
    assert result["missing_keywords"] == ["Docker"]
    assert result["tailored_summary"] == "Gemini summary without score."
    assert result["recommendations"] == ["Highlight FastAPI."]


def test_invalid_cached_score_repairs_contradictory_keywords_and_preserves_content(monkeypatch):
    cached_payload = {
        "ai_mode": "gemini",
        "match_score": "invalid",
        "matched_keywords": ["Go", "Rust"],
        "missing_keywords": [],
        "tailored_headline": "Cached Headline",
        "tailored_summary": "Cached summary.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": ["Cached tip."],
        "skill_gap_analysis": {"score_source": "deterministic_fallback"},
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: cached_payload)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: (_ for _ in ()).throw(AssertionError("Gemini should not be called on cache hit")),
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == 50
    assert result["matched_keywords"] == ["Python"]
    assert result["missing_keywords"] == ["Docker"]
    assert result["tailored_headline"] == "Cached Headline"
    assert result["tailored_summary"] == "Cached summary."
    assert result["recommendations"] == ["Cached tip."]


def test_valid_gemini_response_preserves_ai_keywords_and_score(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda key, val, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: {
            "match_score": 91,
            "matched_keywords": ["Python", "Distributed Systems"],
            "missing_keywords": ["Rust"],
            "tailored_headline": "Staff Engineer",
            "tailored_summary": "Strong systems background.",
            "highlighted_skills": ["Python"],
            "tailored_experiences": [],
            "recommendations": ["Keep concise."],
        },
    )

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "gemini"
    assert result["match_score"] == 91
    assert result["matched_keywords"] == ["Python", "Distributed Systems"]
    assert result["missing_keywords"] == ["Rust"]


@pytest.mark.parametrize(
    "unusable_cache",
    [
        {"tailored_summary": "incomplete"},
        {"ai_mode": "unknown", "tailored_headline": "H", "tailored_summary": "S"},
        {
            "ai_mode": "gemini",
            "tailored_headline": "H",
            "tailored_summary": None,
            "matched_keywords": [],
            "missing_keywords": [],
            "highlighted_skills": [],
            "tailored_experiences": [],
            "recommendations": [],
        },
        ["not", "a", "dict"],
    ],
)
def test_unusable_cached_payload_treated_as_cache_miss(monkeypatch, unusable_cache):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: unusable_cache)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _prompt: None)

    profile = _make_profile(["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "template_fallback"
    assert result["match_score"] == 50
    assert result["matched_keywords"] == ["Python"]
    assert result["missing_keywords"] == ["Docker"]
