from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.schemas import (
    ApplicationResponse,
    SkillGapAnalysis,
    SkillMatchEvidence,
    TailorResumeResponse,
)
from app.services.skill_matching import (
    analyze_skill_keywords,
    analyze_skill_keywords_with_evidence,
)


def _gs():
    from app.services import gemini_service

    return gemini_service


def _make_profile(skills=None, experiences=None):
    from app.models import UserProfile

    return UserProfile(
        id=1,
        first_name="Alex",
        last_name="Morgan",
        full_name="Alex Morgan",
        email="alex@example.com",
        phone="555-0100",
        location="San Francisco, CA",
        headline="Backend Engineer",
        summary="Builds reliable Python services.",
        skills=list(skills) if skills is not None else ["Python", "JS", "Postgres"],
        experiences=experiences
        if experiences is not None
        else [
            {
                "id": "exp-1",
                "company": "Acme Corp",
                "title": "Software Engineer",
                "location": "Remote",
                "start_date": "2022-01",
                "end_date": "Present",
                "bullets": ["Built Python APIs."],
            }
        ],
        education=[],
        projects=[],
        custom_qa=[],
        years_of_experience=4,
    )


def test_exact_and_canonical_equivalence_evidence_with_mixed_gaps():
    profile_skills = ["Python", "JS", "Postgres"]
    jd = "Looking for Python, JavaScript, PostgreSQL, and Docker."

    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(profile_skills, jd)

    assert matched == ["Python", "JS", "Postgres"]
    assert missing == ["Docker"]
    assert score == 75
    assert evidence["detected_skill_count"] == 4
    assert evidence["matched_skill_count"] == 3
    assert evidence["missing_skill_count"] == 1
    assert evidence["deterministic_coverage_pct"] == 75
    assert evidence["has_evidence"] is True

    items = {item["canonical_id"]: item for item in evidence["items"]}
    assert items["python"]["match_type"] == "exact"
    assert items["python"]["detected_jd_terms"] == ["Python"]
    assert items["python"]["profile_evidence"] == "Python"
    assert items["python"]["guidance"] is None

    assert items["javascript"]["match_type"] == "canonical_equivalence"
    assert items["javascript"]["detected_jd_terms"] == ["JavaScript"]
    assert items["javascript"]["profile_evidence"] == "JS"

    assert items["postgresql"]["match_type"] == "canonical_equivalence"
    assert items["postgresql"]["detected_jd_terms"] == ["PostgreSQL"]
    assert items["postgresql"]["profile_evidence"] == "Postgres"

    assert items["docker"]["match_type"] == "no_profile_evidence"
    assert items["docker"]["detected_jd_terms"] == ["Docker"]
    assert items["docker"]["profile_evidence"] is None
    assert (
        items["docker"]["guidance"]
        == "No matching Docker skill was found in your profile's listed skills."
    )


def test_exact_match_normalizes_whitespace_and_case():
    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(
        ["REST APIs"],
        "Experience designing rest   apis at scale.",
    )
    assert matched == ["REST APIs"]
    assert missing == []
    assert score == 100
    item = evidence["items"][0]
    assert item["detected_jd_terms"] == ["rest   apis"]
    assert item["profile_evidence"] == "REST APIs"
    assert item["match_type"] == "exact"


def test_rejected_ambiguity_occurrences_excluded_from_evidence():
    jd = (
        "Visit https://github.com/org/python-react-ml-go for details. "
        "Lab uses 500 mL flasks, Technical Support (TS), R&D, and React Native. "
        "Let's go ahead with Python."
    )
    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(
        ["Python", "TypeScript", "Machine Learning", "Go", "R", "React"],
        jd,
    )
    assert matched == ["Python"]
    assert missing == ["React Native"]
    assert score == 50
    assert evidence["detected_skill_count"] == 2
    item_names = [item["canonical_name"] for item in evidence["items"]]
    assert "Python" in item_names
    assert "React Native" in item_names
    assert "React" not in item_names


def test_multiple_jd_aliases_and_multiple_candidate_aliases_no_double_credit():
    profile_skills = ["PostgreSQL", "Postgres", "K8s"]
    jd = "Must know Postgres, PostgreSQL, and Kubernetes."

    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(profile_skills, jd)

    assert matched == ["PostgreSQL", "K8s"]
    assert missing == []
    assert score == 100
    assert evidence["detected_skill_count"] == 2
    assert evidence["matched_skill_count"] == 2

    items = {item["canonical_id"]: item for item in evidence["items"]}
    assert items["postgresql"]["detected_jd_terms"] == ["PostgreSQL", "Postgres"]
    assert items["postgresql"]["profile_evidence"] == "PostgreSQL"
    assert items["postgresql"]["profile_aliases"] == ["PostgreSQL", "Postgres"]
    assert items["postgresql"]["match_type"] == "exact"

    assert items["kubernetes"]["detected_jd_terms"] == ["Kubernetes"]
    assert items["kubernetes"]["profile_evidence"] == "K8s"
    assert items["kubernetes"]["match_type"] == "canonical_equivalence"


def test_classification_consistent_with_displayed_profile_evidence():
    # Candidate lists ["JS", "JavaScript"], JD mentions "JavaScript".
    # Legacy matched_keywords keeps first normalized label ("JS"), profile_aliases exposes both,
    # and match_type is "exact" because an approved candidate alias matches the JD term.
    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(
        ["JS", "JavaScript"],
        "Looking for JavaScript experience.",
    )
    assert matched == ["JS"]
    assert missing == []
    assert score == 100
    item = evidence["items"][0]
    assert item["profile_evidence"] == "JS"
    assert item["profile_aliases"] == ["JS", "JavaScript"]
    assert item["detected_jd_terms"] == ["JavaScript"]
    assert item["match_type"] == "exact"

    m2, _, _, ev2 = analyze_skill_keywords_with_evidence(
        ["Postgres", "PostgreSQL"],
        "PostgreSQL",
    )
    assert m2 == ["Postgres"]
    assert ev2["items"][0]["match_type"] == "exact"
    assert ev2["items"][0]["profile_aliases"] == ["Postgres", "PostgreSQL"]

    m3, _, _, ev3 = analyze_skill_keywords_with_evidence(
        ["ML", "Machine Learning"],
        "ML and Machine Learning",
    )
    assert m3 == ["ML"]
    assert ev3["items"][0]["match_type"] == "exact"
    assert ev3["items"][0]["detected_jd_terms"] == ["Machine Learning", "ML"]


def test_rejected_followed_by_accepted_same_skill_in_jd():
    jd = (
        "See https://example.com/python/ml/ts/react and 500 mL reagent, "
        "Technical Support (TS), and React Native. "
        "Accepted requirements: Python, ML, TypeScript, React."
    )
    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(
        ["Python", "Machine Learning", "TypeScript", "React"],
        jd,
    )
    assert set(matched) == {"Python", "Machine Learning", "TypeScript", "React"}
    assert missing == ["React Native"]
    assert score == 80
    items = {item["canonical_id"]: item for item in evidence["items"]}
    assert items["python"]["detected_jd_terms"] == ["Python"]
    assert items["machine learning"]["detected_jd_terms"] == ["ML"]
    assert items["typescript"]["detected_jd_terms"] == ["TypeScript"]
    assert items["react"]["detected_jd_terms"] == ["React"]


def test_unknown_custom_skills_and_immutability():
    profile_skills = ["Terraform", "Python"]
    snapshot = deepcopy(profile_skills)
    jd = "Build infra with Terraform, Python, and Docker."

    matched, missing, score, evidence = analyze_skill_keywords_with_evidence(profile_skills, jd)

    assert profile_skills == snapshot
    assert matched == ["Python", "Terraform"]
    assert missing == ["Docker"]
    assert score == 67
    assert [i["canonical_name"] for i in evidence["items"]] == ["Python", "Docker", "Terraform"]
    assert evidence["items"][2]["match_type"] == "exact"


def test_empty_and_zero_evidence_vs_zero_matches():
    # Empty JD -> no evidence
    m1, miss1, s1, ev1 = analyze_skill_keywords_with_evidence(["Python"], "   ")
    assert (m1, miss1, s1) == ([], [], 0)
    assert ev1["has_evidence"] is False
    assert ev1["detected_skill_count"] == 0
    assert ev1["deterministic_coverage_pct"] == 0

    # Non-technical JD -> no evidence
    m2, miss2, s2, ev2 = analyze_skill_keywords_with_evidence(
        ["Python"], "Seeking a strong communicator and team leader."
    )
    assert (m2, miss2, s2) == ([], [], 0)
    assert ev2["has_evidence"] is False
    assert ev2["detected_skill_count"] == 0

    # Empty profile with technical JD -> has_evidence=True, 0% coverage
    m3, miss3, s3, ev3 = analyze_skill_keywords_with_evidence([], "Need Python and Docker.")
    assert (m3, miss3, s3) == ([], ["Python", "Docker"], 0)
    assert ev3["has_evidence"] is True
    assert ev3["detected_skill_count"] == 2
    assert ev3["matched_skill_count"] == 0
    assert ev3["missing_skill_count"] == 2
    assert ev3["deterministic_coverage_pct"] == 0


def test_legacy_analyze_skill_keywords_matches_with_evidence_outputs():
    fixtures = [
        (["Python", "JS"], "Python and JavaScript and Docker"),
        ([], "FastAPI"),
        (["Go", "R"], "Go to work on R&D"),
    ]
    for skills, jd in fixtures:
        legacy = analyze_skill_keywords(skills, jd)
        m, miss, score, _ = analyze_skill_keywords_with_evidence(skills, jd)
        assert legacy == (m, miss, score)


def test_schema_validators_enforce_invariants():
    with pytest.raises(ValidationError):
        SkillMatchEvidence(
            canonical_id="docker",
            canonical_name="Docker",
            detected_jd_terms=["Docker"],
            profile_evidence="Docker",
            match_type="no_profile_evidence",
        )

    with pytest.raises(ValidationError):
        SkillMatchEvidence(
            canonical_id="python",
            canonical_name="Python",
            detected_jd_terms=[],
            profile_evidence="Python",
            match_type="exact",
        )

    with pytest.raises(ValidationError):
        SkillMatchEvidence(
            canonical_id="javascript",
            canonical_name="JavaScript",
            detected_jd_terms=["JavaScript"],
            profile_evidence="JS",
            profile_aliases=["JS"],
            match_type="exact",
        )

    with pytest.raises(ValidationError):
        SkillMatchEvidence(
            canonical_id="docker",
            canonical_name="Docker",
            detected_jd_terms=["Docker"],
            profile_evidence=None,
            profile_aliases=["Docker"],
            match_type="no_profile_evidence",
        )

    with pytest.raises(ValidationError):
        SkillMatchEvidence(
            canonical_id="postgresql",
            canonical_name="PostgreSQL",
            detected_jd_terms=["PostgreSQL"],
            profile_evidence="Postgres",
            profile_aliases=["PostgreSQL"],
            match_type="canonical_equivalence",
        )

    with pytest.raises(ValidationError):
        SkillGapAnalysis(
            detected_skill_count=2,
            matched_skill_count=1,
            missing_skill_count=0,
            deterministic_coverage_pct=50,
            has_evidence=True,
            score_source="gemini",
            items=[
                SkillMatchEvidence(
                    canonical_id="python",
                    canonical_name="Python",
                    detected_jd_terms=["Python"],
                    profile_evidence="Python",
                    match_type="exact",
                )
            ],
        )

    with pytest.raises(ValidationError):
        SkillGapAnalysis(
            detected_skill_count=2,
            matched_skill_count=2,
            missing_skill_count=0,
            deterministic_coverage_pct=100,
            has_evidence=True,
            score_source="gemini",
            items=[
                SkillMatchEvidence(
                    canonical_id="python",
                    canonical_name="Python",
                    detected_jd_terms=["Python"],
                    profile_evidence="Python",
                    match_type="exact",
                ),
                SkillMatchEvidence(
                    canonical_id="python",
                    canonical_name="Python",
                    detected_jd_terms=["Python"],
                    profile_evidence="Python",
                    match_type="exact",
                ),
            ],
        )


def test_gemini_valid_score_coexists_with_deterministic_coverage_and_ignores_ai_metadata(monkeypatch):
    gemini_service = _gs()
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda _k, _v, ttl_seconds=1800: None)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 85,
            "matched_keywords": ["Python", "JS", "Postgres"],
            "missing_keywords": ["Docker"],
            "tailored_headline": "Senior Backend Engineer",
            "tailored_summary": "Strong backend fit.",
            "highlighted_skills": ["Python", "Postgres", "InventedSkill"],
            "tailored_experiences": [
                {"id": "exp-1", "company": "FakeCo", "bullets": ["Fake bullet."]}
            ],
            "recommendations": ["Highlight Docker exposure."],
            "skill_gap_analysis": {
                "detected_skill_count": 99,
                "score_source": "deterministic_fallback",
                "items": [],
            },
        },
    )

    profile = _make_profile(["Python", "JS", "Postgres"])
    result = gemini_service.tailor_resume(
        profile, "Acme", "Backend", "Python, JavaScript, PostgreSQL, Docker"
    )
    validated = TailorResumeResponse.model_validate(result)
    assert validated.match_score == 85
    assert validated.skill_gap_analysis is not None
    assert validated.skill_gap_analysis.score_source == "gemini"
    assert validated.skill_gap_analysis.deterministic_coverage_pct == 75
    assert validated.skill_gap_analysis.detected_skill_count == 4
    # PR #2 grounding preserved
    assert validated.highlighted_skills == ["Python", "Postgres"]
    assert validated.tailored_experiences[0].company == "Acme Corp"
    assert validated.tailored_experiences[0].bullets == ["Built Python APIs."]


def test_gemini_equal_score_invalid_score_and_malformed_keywords_provenance(monkeypatch):
    gemini_service = _gs()
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda _k, _v, ttl_seconds=1800: None)
    profile = _make_profile(["Python", "JS", "Postgres"])
    jd = "Python, JavaScript, PostgreSQL, Docker"

    # 1. Valid Gemini score equal to deterministic coverage (75) -> still "gemini"
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 75,
            "matched_keywords": ["Python"],
            "missing_keywords": ["Docker"],
            "tailored_summary": "Valid summary.",
        },
    )
    res_equal = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert res_equal["skill_gap_analysis"]["score_source"] == "gemini"

    # 2. Invalid Gemini score -> deterministic_fallback
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 150,
            "matched_keywords": ["Python"],
            "missing_keywords": ["Docker"],
            "tailored_summary": "Valid summary.",
        },
    )
    res_invalid = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert res_invalid["match_score"] == 75
    assert res_invalid["skill_gap_analysis"]["score_source"] == "deterministic_fallback"

    # 3. Valid Gemini score + malformed keyword lists -> gemini provenance, repaired keywords
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 88,
            "matched_keywords": "not-a-list",
            "missing_keywords": [123],
            "tailored_summary": "Valid summary.",
        },
    )
    res_malformed_kw = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert res_malformed_kw["match_score"] == 88
    assert res_malformed_kw["skill_gap_analysis"]["score_source"] == "gemini"
    assert res_malformed_kw["matched_keywords"] == ["Python", "JS", "Postgres"]
    assert res_malformed_kw["missing_keywords"] == ["Docker"]

    # 4. Template fallback -> deterministic_fallback
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: None)
    res_fallback = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert res_fallback["ai_mode"] == "template_fallback"
    assert res_fallback["skill_gap_analysis"]["score_source"] == "deterministic_fallback"


def test_v5_cache_hits_provenance_validation_reconstruction_and_idempotency(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    profile = _make_profile(["Python"])
    jd = "Need Python and Docker."

    # 1. Valid v5 cache hit with malformed explanation data reconstructs from trusted inputs without Gemini call
    malformed_expl_cache = {
        "ai_mode": "gemini",
        "match_score": 90,
        "matched_keywords": ["Python"],
        "missing_keywords": ["Docker"],
        "tailored_headline": "Backend Engineer",
        "tailored_summary": "Cached summary.",
        "highlighted_skills": ["Python"],
        "tailored_experiences": [],
        "recommendations": [],
        "skill_gap_analysis": {
            "score_source": "gemini",
            "deterministic_coverage_pct": 999,
            "items": "corrupted",
        },
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: malformed_expl_cache)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: (_ for _ in ()).throw(AssertionError("Gemini must not be called on valid v5 cache hit")),
    )
    first = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    second = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert first == second
    assert first["match_score"] == 90
    assert first["skill_gap_analysis"]["score_source"] == "gemini"
    assert first["skill_gap_analysis"]["deterministic_coverage_pct"] == 50
    assert len(first["skill_gap_analysis"]["items"]) == 2

    # 2. Contradictory deterministic score in v5 cache is recomputed to deterministic coverage
    det_cache = {
        **malformed_expl_cache,
        "match_score": 99,
        "skill_gap_analysis": {"score_source": "deterministic_fallback"},
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: det_cache)
    res_det = gemini_service.tailor_resume(profile, "Acme", "SWE", jd)
    assert res_det["match_score"] == 50
    assert res_det["skill_gap_analysis"]["score_source"] == "deterministic_fallback"

    # 3. Missing, invalid, or contradictory provenance in cache is rejected and regenerated
    for bad_cache in [
        {**malformed_expl_cache, "skill_gap_analysis": None},
        {**malformed_expl_cache, "skill_gap_analysis": {"score_source": "unknown"}},
        {
            **malformed_expl_cache,
            "ai_mode": "template_fallback",
            "skill_gap_analysis": {"score_source": "gemini"},
        },
    ]:
        assert gemini_service._is_usable_cached_tailor(bad_cache) is False


def test_v4_cache_entries_are_ignored_and_v5_is_used(monkeypatch):
    gemini_service = _gs()
    seen_keys: list[str] = []

    def fake_get_json(key: str):
        seen_keys.append(key)
        return None

    monkeypatch.setattr(gemini_service.cache_client, "get_json", fake_get_json)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: None)

    profile = _make_profile(["Postgres"])
    gemini_service.tailor_resume(profile, "Acme", "SWE", "Need PostgreSQL.")
    assert len(seen_keys) == 1
    assert seen_keys[0].startswith("tailor:v5:")


def test_api_tailor_resume_serialization_and_legacy_application_compatibility(monkeypatch, tmp_path):
    from app.database import Base, get_db
    from app.models import JobApplication
    from app.routers.ai import router as ai_router
    from app.routers.applications import router as apps_router

    gemini_service = _gs()
    db_file = tmp_path / "isolated_pr5.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app = FastAPI()
    test_app.include_router(ai_router)
    test_app.include_router(apps_router)
    test_app.dependency_overrides[get_db] = override_get_db

    with TestingSessionLocal() as db:
        db.add(_make_profile(["Python", "JS"]))
        legacy_app = JobApplication(
            company="LegacyCo",
            role_title="Engineer",
            job_description="Need Python and Docker.",
            match_score=50,
            missing_keywords=["Docker"],
            tailored_resume={
                "ai_mode": "template_fallback",
                "match_score": 50,
                "matched_keywords": ["Python"],
                "missing_keywords": ["Docker"],
                "tailored_headline": "Engineer",
                "tailored_summary": "Legacy summary.",
                "highlighted_skills": ["Python"],
                "tailored_experiences": [],
                "recommendations": [],
            },
        )
        db.add(legacy_app)
        db.commit()
        legacy_id = legacy_app.id

    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: None)
    monkeypatch.setattr(gemini_service.cache_client, "set_json", lambda _k, _v, ttl_seconds=1800: None)
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: None)

    client = TestClient(test_app)

    # Legacy application record without skill_gap_analysis remains readable
    legacy_resp = client.get(f"/api/applications/{legacy_id}")
    assert legacy_resp.status_code == 200
    assert ApplicationResponse.model_validate(legacy_resp.json()).tailored_resume["match_score"] == 50

    # Tailor endpoint returns full skill_gap_analysis and persists to application
    from app.routers.pdf import router as pdf_router

    test_app.include_router(pdf_router)
    create_resp = client.post(
        "/api/applications",
        json={
            "company": "Acme",
            "role_title": "Full-Stack Engineer",
            "job_description": "Seeking Python, JavaScript, and Docker.",
        },
    )
    assert create_resp.status_code == 201
    app_id = create_resp.json()["id"]

    tailor_resp = client.post(
        "/api/ai/tailor-resume",
        json={"application_id": app_id},
    )
    assert tailor_resp.status_code == 200
    body = tailor_resp.json()
    validated = TailorResumeResponse.model_validate(body)
    assert validated.skill_gap_analysis is not None
    assert validated.skill_gap_analysis.deterministic_coverage_pct == 67
    assert validated.skill_gap_analysis.score_source == "deterministic_fallback"

    # Persisted application includes skill_gap_analysis in tailored_resume
    persisted = client.get(f"/api/applications/{app_id}").json()
    assert persisted["tailored_resume"]["skill_gap_analysis"]["deterministic_coverage_pct"] == 67

    # PDF generation ignores skill_gap_analysis safely
    pdf_resp = client.get(f"/api/pdf/resume/{app_id}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")
