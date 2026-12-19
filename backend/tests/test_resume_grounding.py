from copy import deepcopy
from types import SimpleNamespace

import pytest

from app.schemas import TailorResumeResponse
from app.services import gemini_service
from app.services.gemini_service import (
    _ground_highlighted_skills,
    _sanitize_tailored_experiences,
    tailor_resume,
)


def _make_profile(
    *,
    headline: str = "Backend Engineer",
    summary: str = "Built APIs and data pipelines.",
    skills: list[str] | None = None,
    experiences: list[dict] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        first_name="Alex",
        last_name="Morgan",
        full_name="Alex Morgan",
        email="alex.morgan@applyos.dev",
        phone="555-0100",
        location="San Francisco, CA",
        headline=headline,
        summary=summary,
        work_authorization="Authorized to work",
        years_of_experience=4,
        experiences=experiences if experiences is not None else [],
        education=[],
        skills=skills if skills is not None else [],
        projects=[],
        custom_qa=[],
    )


def _base_ai_payload(**overrides) -> dict:
    payload = {
        "ai_mode": "gemini",
        "match_score": 85,
        "matched_keywords": ["Python"],
        "missing_keywords": [],
        "tailored_headline": "Backend Engineer",
        "tailored_summary": "Grounded summary.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": ["Keep bullets concise."],
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Skill grounding
# ---------------------------------------------------------------------------


def test_ground_skills_filters_invented_preserves_canonical_casing_and_ai_order():
    profile_skills = ["  Python  ", "FastAPI", "PostgreSQL", "python"]
    ai_skills = ["Kubernetes", "postgresql", "Rust", "  PYTHON ", "postgresql"]

    result = _ground_highlighted_skills(ai_skills, profile_skills)

    assert result == ["PostgreSQL", "Python"]


@pytest.mark.parametrize(
    "raw_skills",
    [None, "Python", 123, {"skill": "Python"}, [], ["", "   ", None, 42, True]],
)
def test_ground_skills_handles_missing_malformed_and_unsupported_values_with_fallback(raw_skills):
    profile_skills = [f"Skill{i}" for i in range(15)]
    result = _ground_highlighted_skills(raw_skills, profile_skills)

    assert result == [f"Skill{i}" for i in range(12)]


def test_ground_skills_mixed_types_keeps_valid_supported_entries():
    profile_skills = ["Python", "Docker"]
    ai_skills = [None, 42, "  docker ", "Go", "PYTHON"]

    result = _ground_highlighted_skills(ai_skills, profile_skills)

    assert result == ["Docker", "Python"]


def test_ground_skills_returns_empty_when_profile_has_no_skills():
    assert _ground_highlighted_skills(["Python", "Kubernetes"], []) == []
    assert _ground_highlighted_skills(["Python"], ["", "   "]) == []


# ---------------------------------------------------------------------------
# Experience anchoring & sanitization
# ---------------------------------------------------------------------------


def test_sanitize_experiences_accepts_refined_bullets_when_metadata_matches_or_omitted():
    original = [
        {
            "id": "exp-1",
            "company": "Acme Corp",
            "title": "Junior Engineer",
            "location": "Remote",
            "start_date": "2023-01",
            "end_date": "Present",
            "bullets": ["Built internal tools."],
            "extra_field": "keep-me",
        }
    ]
    original_snapshot = deepcopy(original)

    ai_exps = [
        {
            "id": "exp-1",
            "company": "  acme corp ",
            "title": "junior engineer",
            "location": "",
            "bullets": ["  Refined internal FastAPI tooling.  ", "Improved test reliability."],
        }
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert original == original_snapshot
    assert result == [
        {
            "id": "exp-1",
            "company": "Acme Corp",
            "title": "Junior Engineer",
            "location": "Remote",
            "start_date": "2023-01",
            "end_date": "Present",
            "bullets": ["Refined internal FastAPI tooling.", "Improved test reliability."],
            "extra_field": "keep-me",
        }
    ]
    assert result[0] is not original[0]


@pytest.mark.parametrize(
    "contradiction",
    [
        {"company": "Google"},
        {"title": "Staff Engineer"},
        {"location": "New York, NY"},
        {"start_date": "2019-01"},
        {"end_date": "2024-01"},
        {"company": 123},
    ],
)
def test_sanitize_experiences_rejects_bullets_on_contradictory_or_malformed_metadata(contradiction):
    original = [
        {
            "id": "exp-1",
            "company": "Acme Corp",
            "title": "Junior Engineer",
            "location": "Remote",
            "start_date": "2023-01",
            "end_date": "Present",
            "bullets": ["Original bullet."],
        }
    ]
    ai_item = {"id": "exp-1", "bullets": ["Potentially misattributed achievement."], **contradiction}

    result = _sanitize_tailored_experiences([ai_item], original)

    assert result[0]["bullets"] == ["Original bullet."]
    assert result[0]["company"] == "Acme Corp"
    assert result[0]["title"] == "Junior Engineer"


def test_sanitize_experiences_rejects_mixed_id_and_company_title_duplicates():
    original = [{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Original."]}]
    ai_exps = [
        {"id": "exp-1", "bullets": ["Matched by ID."]},
        {"company": "Acme", "title": "Eng", "bullets": ["Matched by company/title."]},
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert result[0]["bullets"] == ["Original."]


def test_sanitize_experiences_rejects_unknown_ids_even_if_company_title_match():
    original = [
        {
            "id": "exp-1",
            "company": "Acme Corp",
            "title": "Engineer",
            "location": "SF",
            "start_date": "2022-01",
            "end_date": "Present",
            "bullets": ["Original bullet."],
        }
    ]
    ai_exps = [
        {
            "id": "exp-999",
            "company": "Acme Corp",
            "title": "Engineer",
            "bullets": ["Should be rejected because ID is unknown."],
        }
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert result[0]["bullets"] == ["Original bullet."]


def test_sanitize_experiences_handles_duplicate_original_ids_conservatively():
    original = [
        {
            "id": "dup-id",
            "company": "Alpha",
            "title": "Role A",
            "bullets": ["Original A."],
        },
        {
            "id": "dup-id",
            "company": "Beta",
            "title": "Role B",
            "bullets": ["Original B."],
        },
    ]
    ai_exps = [{"id": "dup-id", "bullets": ["Ambiguous update."]}]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert [e["bullets"] for e in result] == [["Original A."], ["Original B."]]


def test_sanitize_experiences_matches_missing_id_by_unique_company_title_only():
    original = [
        {
            "id": "",
            "company": "Acme Corp",
            "title": "Backend Engineer",
            "location": "Remote",
            "start_date": "2022-01",
            "end_date": "2024-01",
            "bullets": ["Original backend bullet."],
        },
        {
            "id": "",
            "company": "Beta Inc",
            "title": "Analyst",
            "location": "NYC",
            "start_date": "2020-01",
            "end_date": "2021-12",
            "bullets": ["Original analyst bullet 1."],
        },
        {
            "id": "",
            "company": "Beta Inc",
            "title": "Analyst",
            "location": "Boston",
            "start_date": "2018-01",
            "end_date": "2019-12",
            "bullets": ["Original analyst bullet 2."],
        },
    ]
    ai_exps = [
        {
            "company": "  acme corp ",
            "title": "backend engineer",
            "bullets": ["Refined backend bullet."],
        },
        {
            "company": "Beta Inc",
            "title": "Analyst",
            "bullets": ["Ambiguous company/title should be ignored."],
        },
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert result[0]["bullets"] == ["Refined backend bullet."]
    assert result[1]["bullets"] == ["Original analyst bullet 1."]
    assert result[2]["bullets"] == ["Original analyst bullet 2."]


def test_sanitize_experiences_preserves_order_and_drops_fabricated_or_omitted_entries():
    original = [
        {"id": "exp-1", "company": "First", "title": "Eng 1", "bullets": ["B1"]},
        {"id": "exp-2", "company": "Second", "title": "Eng 2", "bullets": ["B2"]},
    ]
    # Reordered, exp-1 omitted, extra fabricated exp-3 added
    ai_exps = [
        {"id": "exp-3", "company": "FakeCo", "title": "CTO", "bullets": ["Fake"]},
        {"id": "exp-2", "company": "Second", "title": "Eng 2", "bullets": ["Refined B2"]},
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert len(result) == 2
    assert [e["id"] for e in result] == ["exp-1", "exp-2"]
    assert result[0]["bullets"] == ["B1"]
    assert result[1]["bullets"] == ["Refined B2"]


def test_sanitize_experiences_rejects_duplicate_ai_entries_for_same_record():
    original = [{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Original."]}]
    ai_exps = [
        {"id": "exp-1", "bullets": ["First AI version."]},
        {"id": "exp-1", "bullets": ["Duplicate AI version."]},
    ]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert result[0]["bullets"] == ["Original."]


@pytest.mark.parametrize(
    "bad_bullets",
    [None, "single string", [], ["", "   "], ["Valid", "   "], ["Valid", 123]],
)
def test_sanitize_experiences_falls_back_on_malformed_or_empty_bullets(bad_bullets):
    original = [{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Original."]}]
    ai_exps = [{"id": "exp-1", "bullets": bad_bullets}]

    result = _sanitize_tailored_experiences(ai_exps, original)

    assert result[0]["bullets"] == ["Original."]


def test_sanitize_experiences_handles_malformed_ai_containers_and_empty_originals():
    assert _sanitize_tailored_experiences([{"id": "exp-1", "company": "Fake", "title": "Fake"}], []) == []
    original = [{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Original."]}]
    assert _sanitize_tailored_experiences(None, original)[0]["bullets"] == ["Original."]
    assert _sanitize_tailored_experiences(["not-a-dict", 42], original)[0]["bullets"] == ["Original."]


# ---------------------------------------------------------------------------
# Truthful deterministic fallback
# ---------------------------------------------------------------------------


def test_fallback_empty_profile_produces_no_fabricated_qualifications(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _prompt: None)

    profile = _make_profile(headline="", summary="", skills=[], experiences=[])
    result = tailor_resume(profile, "Acme", "Product Manager", "Lead product strategy.")

    assert result["ai_mode"] == "template_fallback"
    assert "Software Engineer" not in result["tailored_summary"]
    assert "modern software engineering" not in result["tailored_summary"]
    assert "hands-on strength" not in result["tailored_summary"]
    assert "  " not in result["tailored_summary"]
    assert result["tailored_summary"] == "Applying for Product Manager at Acme."
    assert result["tailored_headline"] == "Target Role: Product Manager"
    assert result["highlighted_skills"] == []
    assert result["tailored_experiences"] == []


def test_fallback_partial_and_non_engineering_profile_is_truthful(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _prompt: None)

    profile = _make_profile(
        headline="Operations Coordinator",
        summary="",
        skills=["Excel", "SQL"],
        experiences=[],
    )
    result = tailor_resume(profile, "", "Operations Analyst", "Need SQL and Excel.")

    assert "Software Engineer" not in result["tailored_summary"]
    assert "hands-on strength" not in result["tailored_summary"]
    assert result["tailored_summary"] == (
        "Operations Coordinator applying for Operations Analyst. "
        "Listed profile skills: SQL, Excel."
    )
    assert result["tailored_headline"] == "Operations Coordinator | SQL · Excel"


# ---------------------------------------------------------------------------
# Cache grounding, version isolation & stale profile protection
# ---------------------------------------------------------------------------


def test_cached_response_grounds_skills_experiences_and_repairs_score(monkeypatch):
    profile = _make_profile(
        skills=["Python"],
        experiences=[
            {
                "id": "exp-1",
                "company": "Acme Corp",
                "title": "Junior Engineer",
                "location": "Remote",
                "start_date": "2023-01",
                "end_date": "Present",
                "bullets": ["Original bullet."],
            }
        ],
    )
    cached_payload = _base_ai_payload(
        match_score="bad-score",
        matched_keywords=["Kubernetes"],
        missing_keywords=[],
        highlighted_skills=["Kubernetes", "python", "Rust"],
        skill_gap_analysis={"score_source": "deterministic_fallback"},
        tailored_experiences=[
            {
                "id": "exp-1",
                "company": "FakeCo",
                "title": "VP Engineering",
                "location": "NYC",
                "start_date": "2015-01",
                "end_date": "Present",
                "bullets": ["Refined grounded bullet."],
            },
            {
                "id": "exp-99",
                "company": "Invented",
                "title": "CTO",
                "bullets": ["Invented."],
            },
        ],
    )
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: cached_payload)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: (_ for _ in ()).throw(AssertionError("Gemini should not be called on cache hit")),
    )

    profile_snapshot = deepcopy(profile.experiences)
    result_first = tailor_resume(profile, "Target", "Backend Engineer", "Need Python and Docker.")
    result_second = tailor_resume(profile, "Target", "Backend Engineer", "Need Python and Docker.")

    assert profile.experiences == profile_snapshot
    assert result_first == result_second
    validated = TailorResumeResponse.model_validate(result_first)
    assert validated.match_score == 50
    assert validated.matched_keywords == ["Python"]
    assert validated.missing_keywords == ["Docker"]
    assert validated.highlighted_skills == ["Python"]
    assert [e.model_dump() for e in validated.tailored_experiences] == [
        {
            "id": "exp-1",
            "company": "Acme Corp",
            "title": "Junior Engineer",
            "location": "Remote",
            "start_date": "2023-01",
            "end_date": "Present",
            "bullets": ["Original bullet."],
        }
    ]


def test_cache_key_uses_v4_and_changes_on_all_relevant_profile_updates(monkeypatch):
    seen_keys: list[str] = []
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: seen_keys.append(key) or None)
    monkeypatch.setattr(
        gemini_service.cache_client,
        "set_json",
        lambda key, val, ttl_seconds=1800: None,
    )
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _prompt: _base_ai_payload())

    base_exp = [{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Built APIs."]}]
    variants = [
        _make_profile(headline="Eng", summary="S1", skills=["Python"], experiences=base_exp),
        _make_profile(headline="Senior Eng", summary="S1", skills=["Python"], experiences=base_exp),
        _make_profile(headline="Eng", summary="S2", skills=["Python"], experiences=base_exp),
        _make_profile(headline="Eng", summary="S1", skills=["Python", "FastAPI"], experiences=base_exp),
        _make_profile(
            headline="Eng",
            summary="S1",
            skills=["Python"],
            experiences=[{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Built FastAPI."]}],
        ),
    ]

    for p in variants:
        tailor_resume(p, "Acme", "Engineer", "Need Python.")

    assert len(seen_keys) == len(variants)
    assert all(k.startswith("tailor:v5:") for k in seen_keys)
    assert len(set(seen_keys)) == len(variants)


def test_tailor_resume_validates_against_schema_even_with_malformed_gemini_fields(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda key, val, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _prompt: _base_ai_payload(
            highlighted_skills="Python",
            tailored_experiences={"id": "exp-1", "bullets": ["bad"]},
        ),
    )

    profile = _make_profile(
        skills=["Python"],
        experiences=[{"id": "exp-1", "company": "Acme", "title": "Eng", "bullets": ["Built APIs."]}],
    )
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python.")

    validated = TailorResumeResponse.model_validate(result)
    assert validated.highlighted_skills == ["Python"]
    assert validated.tailored_experiences[0].bullets == ["Built APIs."]


def test_malformed_cached_payload_falls_back_safely(monkeypatch):
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda key: {"ai_mode": "gemini", "tailored_summary": "x"})
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _prompt: None)

    profile = _make_profile(skills=["Python"])
    result = tailor_resume(profile, "Acme", "Engineer", "Need Python and Docker.")

    assert result["ai_mode"] == "template_fallback"
    assert result["match_score"] == 50
    assert result["highlighted_skills"] == ["Python"]
