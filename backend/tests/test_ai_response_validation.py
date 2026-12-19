import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.schemas import (
    AnswerQuestionResponse,
    ColdEmailResponse,
    CoverLetterResponse,
    ParseJobResponse,
    TailorResumeResponse,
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
        "summary": "Built reliable distributed systems.",
        "skills": ["Python", "FastAPI", "PostgreSQL"],
        "experiences": [
            {
                "id": "exp-1",
                "company": "Acme Corp",
                "title": "Software Engineer",
                "location": "Remote",
                "start_date": "2022-01",
                "end_date": "Present",
                "bullets": ["Built backend APIs in Python and FastAPI."],
            }
        ],
        "education": [],
        "projects": [],
        "custom_qa": [],
        "years_of_experience": 5,
    }
    defaults.update(overrides)
    return UserProfile(**defaults)


def _mock_gemini_response(monkeypatch, *, text=None, exc: Exception | None = None):
    gemini_service = _gs()
    class FakeModels:
        def generate_content(self, **kwargs):
            if exc is not None:
                raise exc
            return SimpleNamespace(text=text)

    class FakeClient:
        def __init__(self, *, api_key, http_options=None):
            self.api_key = api_key
            self.http_options = http_options
            self.models = FakeModels()

    monkeypatch.setattr(
        gemini_service,
        "get_settings",
        lambda: Settings(gemini_api_key="test-key", gemini_model="gemini-3.8-flash"),
    )
    monkeypatch.setattr(gemini_service.genai, "Client", FakeClient)


# ---------------------------------------------------------------------------
# 1. JSON parsing & extraction tests
# ---------------------------------------------------------------------------


def test_extract_json_block_accepts_plain_and_fenced_json():
    gemini_service = _gs()
    assert gemini_service._extract_json_block('{"role_title": "Engineer"}') == {
        "role_title": "Engineer"
    }
    assert gemini_service._extract_json_block('\ufeff\u00a0{"role_title": "Engineer"}\u2003') == {
        "role_title": "Engineer"
    }
    assert gemini_service._extract_json_block('```json\n{"role_title": "Engineer"}\n```') == {
        "role_title": "Engineer"
    }
    assert gemini_service._extract_json_block('```JSON\n{"role_title": "Engineer"}\n```') == {
        "role_title": "Engineer"
    }


def test_extract_json_block_recovers_single_object_with_surrounding_prose():
    gemini_service = _gs()
    fenced_with_prose = (
        "Here is the structured output:\n"
        "```json\n"
        '{"company": "Acme", "role_title": "Backend Engineer"}\n'
        "```\n"
        "Let me know if you need anything else."
    )
    assert gemini_service._extract_json_block(fenced_with_prose) == {
        "company": "Acme",
        "role_title": "Backend Engineer",
    }

    raw_with_prose = 'Sure! {"company": "Acme", "role_title": "Backend Engineer"} Hope that helps.'
    assert gemini_service._extract_json_block(raw_with_prose) == {
        "company": "Acme",
        "role_title": "Backend Engineer",
    }


def test_extract_json_block_handles_braces_escaped_quotes_and_fences_in_strings():
    gemini_service = _gs()
    payload = {
        "tailored_summary": 'Built "quoted" services {v1} with ```code``` blocks.',
        "nested": {"inner": "val } with { braces", "items": [1, 2, {"k": "v"}]},
    }
    raw = f'Result:\n```json\n{json.dumps(payload)}\n```\nDone.'
    assert gemini_service._extract_json_block(raw) == payload

    raw_no_outer_fence = f'Result: {json.dumps({"a": "```json\n{fake}```", "b": 2})}'
    assert gemini_service._extract_json_block(raw_no_outer_fence) == {
        "a": "```json\n{fake}```",
        "b": 2,
    }


@pytest.mark.parametrize(
    "bad_input",
    [
        None,
        12345,
        "",
        "   \n\t  ",
        "not json at all",
        '{"role_title": "Engineer"',  # truncated
        '{"outer": {"inner": "ok"}, broken}',  # malformed outer with valid nested
        '{"a": 1} {"b": 2}',  # multiple objects
        '{"a": 1} {"b": ',  # valid object followed by truncated second
        '{"a": 1} {broken}',  # valid object followed by malformed second
        '{"a": 1} ' + ("{" * 500),  # trailing unclosed braces
        'First:\n```json\n{"a": 1}\n```\nSecond:\n{"b": 2}',  # multiple objects
        '```json\n{"a": 1}\n```\n```json\n{"b": 2}\n```',  # multiple fenced blocks
        '```json\n{"a": 1}\n```\nNote: {"b": 2}',  # fenced + outside JSON
        '```json\n{"a": 1}',  # unclosed fence
        '```python\n{"a": 1}\n```',  # unsupported fence language
        '["tailored_summary"]',  # root array
        '[{"a": 1}, {"b": 2}]',  # root array with objects
        'Here is an array: [{"a": 1}]',  # prose + root array
        '"just a string"',  # root string
        '"{\\"a\\": 1}"',  # JSON string containing serialized object
        "123",  # root number
        '123 {"a": 1}',  # scalar followed by object
        "true",  # root boolean
        'true {"a": 1}',  # boolean followed by object
        "null",  # root null
        '{"match_score": NaN}',
        '{"match_score": Infinity}',
        '{"match_score": -Infinity}',
        '{"nested": {"val": 1e999}}',  # exponent overflow -> inf
        '{"a": ' + ("9" * 5000) + "}",  # integer digit limit
        '{"a": 1, "a": 2}',  # duplicate keys
        '{"outer": {"k": 1, "k": 2}}',  # nested duplicate keys
    ],
)
def test_extract_json_block_rejects_invalid_and_ambiguous_inputs(bad_input):
    gemini_service = _gs()
    with pytest.raises((ValueError, json.JSONDecodeError)):
        gemini_service._extract_json_block(bad_input)


def test_call_gemini_json_handles_empty_whitespace_non_string_and_exceptions(monkeypatch, caplog):
    gemini_service = _gs()
    for bad_text in (None, "", "   \n  ", 123, ["not", "str"]):
        _mock_gemini_response(monkeypatch, text=bad_text)
        assert gemini_service._call_gemini_json("prompt") is None

    # Missing .text attribute or .text property raising ValueError (e.g. blocked candidate)
    class NoTextResponse:
        pass

    class BlockedResponse:
        @property
        def text(self):
            raise ValueError("Response blocked by safety filters")

    class FakeModels:
        def __init__(self, resp):
            self._resp = resp
            self.calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            return self._resp

    for resp_obj in (NoTextResponse(), BlockedResponse()):
        fake_models = FakeModels(resp_obj)
        monkeypatch.setattr(
            gemini_service,
            "get_settings",
            lambda: Settings(gemini_api_key="test-key", gemini_model="gemini-3.8-flash"),
        )
        monkeypatch.setattr(gemini_service.genai, "Client", lambda *, api_key: SimpleNamespace(models=fake_models))
        assert gemini_service._call_gemini_json("sensitive candidate secret") is None
        assert fake_models.calls == 1
        assert gemini_service._call_gemini_text("sensitive candidate secret") is None
        assert fake_models.calls == 2
        assert "sensitive candidate secret" not in caplog.text

    _mock_gemini_response(monkeypatch, exc=TimeoutError("timed out"))
    assert gemini_service._call_gemini_json("prompt") is None


# ---------------------------------------------------------------------------
# 2. Field validation helper tests
# ---------------------------------------------------------------------------


def test_string_validation_helpers():
    gemini_service = _gs()
    assert gemini_service._require_non_empty_str("  hello\nworld  ") == "hello\nworld"
    for invalid in (None, "", "   \n\t ", True, False, 123, 45.6, ["a"], {"a": 1}):
        assert gemini_service._require_non_empty_str(invalid) is None
        assert gemini_service._coerce_str(invalid, default="fallback") == "fallback"


def test_string_list_validation_helpers():
    gemini_service = _gs()
    assert gemini_service._coerce_str_list([" Python ", "", "  ", 123, None, "FastAPI"]) == [
        "Python",
        "FastAPI",
    ]
    assert gemini_service._coerce_str_list([]) == []
    for non_list in (None, "Python", 123, True, {"a": 1}):
        assert gemini_service._coerce_str_list(non_list) == []
        assert gemini_service._parse_strict_str_list(non_list) is None

    assert gemini_service._parse_strict_str_list([]) == []
    assert gemini_service._parse_strict_str_list([" Python ", "FastAPI"]) == ["Python", "FastAPI"]
    assert gemini_service._parse_strict_str_list(["Python", 123]) is None
    assert gemini_service._parse_strict_str_list(["Python", None]) is None


# ---------------------------------------------------------------------------
# 3. Feature-level tests: tailor_resume, parse_job_description, cold_email, text ops
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_payload",
    [
        None,
        "tailored_summary",
        ["tailored_summary"],
        123,
        {"tailored_summary": None},
        {"tailored_summary": "   \n  "},
        {"tailored_summary": {"text": "nested"}},
        {"tailored_summary": ["line1"]},
        {"tailored_summary": 42},
        {"tailored_summary": True},
    ],
)
def test_tailor_resume_falls_back_on_malformed_root_or_summary(monkeypatch, bad_payload):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: bad_payload)
    profile = _make_profile()

    result = gemini_service.tailor_resume(profile, "Acme", "Backend Engineer", "Need Python and Docker.")
    validated = TailorResumeResponse.model_validate(result)
    assert validated.ai_mode == "template_fallback"
    assert validated.match_score == 50
    assert validated.matched_keywords == ["Python"]
    assert validated.missing_keywords == ["Docker"]


def test_tailor_resume_repairs_malformed_optional_fields_and_keyword_evidence(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 82,
            "matched_keywords": ["Python", 123, None],  # malformed -> recompute
            "missing_keywords": "Docker",  # string instead of list -> recompute
            "tailored_headline": {"bad": "dict"},  # invalid -> profile headline default
            "tailored_summary": "  Line 1\nLine 2  ",
            "highlighted_skills": ["FastAPI", "Kubernetes", 99],
            "tailored_experiences": "bad",
            "recommendations": ["Quantify impact", None, 42, "  "],
        },
    )
    profile = _make_profile()
    result = gemini_service.tailor_resume(profile, "Acme", "Backend Engineer", "Need Python and Docker.")
    validated = TailorResumeResponse.model_validate(result)

    assert validated.ai_mode == "gemini"
    assert validated.match_score == 82
    assert validated.matched_keywords == ["Python"]
    assert validated.missing_keywords == ["Docker"]
    assert validated.tailored_headline == "Senior Software Engineer"
    assert validated.tailored_summary == "Line 1\nLine 2"
    assert validated.highlighted_skills == ["FastAPI"]
    assert validated.recommendations == ["Quantify impact"]
    assert validated.tailored_experiences[0].bullets == ["Built backend APIs in Python and FastAPI."]


def test_tailor_resume_recomputes_both_keyword_lists_when_only_one_is_malformed(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 82,
            "matched_keywords": ["Python", 123],  # malformed
            "missing_keywords": ["Python"],  # contradictory/stale if kept alone
            "tailored_headline": "Backend Engineer",
            "tailored_summary": "Strong backend match.",
            "highlighted_skills": ["Python"],
            "tailored_experiences": [],
            "recommendations": [],
        },
    )
    profile = _make_profile()
    result = gemini_service.tailor_resume(profile, "Acme", "Backend Engineer", "Need Python and Docker.")
    validated = TailorResumeResponse.model_validate(result)
    assert validated.match_score == 82
    assert validated.matched_keywords == ["Python"]
    assert validated.missing_keywords == ["Docker"]


def test_tailor_resume_preserves_valid_empty_keyword_lists(monkeypatch):
    gemini_service = _gs()
    gemini_service.cache_client._memory_store.clear()
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "match_score": 100,
            "matched_keywords": ["Python", "FastAPI"],
            "missing_keywords": [],
            "tailored_headline": "Senior Python Engineer",
            "tailored_summary": "Strong match for the role.",
            "highlighted_skills": ["Python", "FastAPI"],
            "tailored_experiences": [],
            "recommendations": [],
        },
    )
    profile = _make_profile()
    result = gemini_service.tailor_resume(profile, "Acme", "Backend Engineer", "Need Python and FastAPI.")
    validated = TailorResumeResponse.model_validate(result)
    assert validated.ai_mode == "gemini"
    assert validated.match_score == 100
    assert validated.matched_keywords == ["Python", "FastAPI"]
    assert validated.missing_keywords == []


@pytest.mark.parametrize(
    "bad_payload",
    [
        None,
        "role_title",
        ["role_title"],
        {"role_title": None, "company": "Acme"},
        {"role_title": "   ", "company": "Acme"},
        {"role_title": {"title": "SWE"}},
        {"role_title": 123},
    ],
)
def test_parse_job_description_falls_back_on_invalid_root_or_role_title(monkeypatch, bad_payload):
    gemini_service = _gs()
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: bad_payload)
    result = gemini_service.parse_job_description("Backend Engineer at Stripe\nPython, FastAPI, Remote")
    validated = ParseJobResponse.model_validate(result)
    assert validated.ai_mode == "template_fallback"
    assert validated.role_title


def test_parse_job_description_sanitizes_optional_fields_and_key_skills(monkeypatch):
    gemini_service = _gs()
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {
            "company": None,
            "role_title": "  Staff Engineer  ",
            "location": ["SF"],
            "work_mode": 123,
            "salary_range": {"min": 100},
            "key_skills": ["Python", None, 42, "  FastAPI  "],
        },
    )
    result = gemini_service.parse_job_description("Staff Engineer\nPython FastAPI")
    validated = ParseJobResponse.model_validate(result)
    assert validated.ai_mode == "gemini"
    assert validated.company == "Unknown Company"
    assert validated.role_title == "Staff Engineer"
    assert validated.location == "Remote"
    assert validated.work_mode == "Hybrid"
    assert validated.salary_range == ""
    assert validated.key_skills == ["Python", "FastAPI"]


@pytest.mark.parametrize(
    "bad_payload",
    [
        None,
        "subject",
        ["subject", "body"],
        {"subject": "   ", "body": "Hello"},
        {"subject": "Hello", "body": "   \n  "},
        {"subject": 123, "body": True},
        {"subject": {"s": "Hi"}, "body": ["line1"]},
    ],
)
def test_generate_cold_email_falls_back_on_invalid_fields(monkeypatch, bad_payload):
    gemini_service = _gs()
    monkeypatch.setattr(gemini_service, "_call_gemini_json", lambda _p: bad_payload)
    profile = _make_profile()
    result = gemini_service.generate_cold_email(profile, "Stripe", "SWE", "Python, FastAPI")
    validated = ColdEmailResponse.model_validate(result)
    assert validated.ai_mode == "template_fallback"
    assert validated.subject.strip()
    assert validated.body.strip()


def test_generate_cold_email_preserves_valid_multiline_body(monkeypatch):
    gemini_service = _gs()
    multiline_body = "Hi Jordan,\n\nI built Python APIs at Acme.\n\nBest,\nAlex"
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: {"subject": "  SWE @ Stripe  ", "body": f"  {multiline_body}  "},
    )
    profile = _make_profile()
    result = gemini_service.generate_cold_email(profile, "Stripe", "SWE", "Python")
    validated = ColdEmailResponse.model_validate(result)
    assert validated.ai_mode == "gemini"
    assert validated.subject == "SWE @ Stripe"
    assert validated.body == multiline_body


def test_text_operations_fallback_and_preserve_valid_and_vault_match(monkeypatch):
    gemini_service = _gs()
    profile = _make_profile()

    for bad_text in (None, "", "   \n  ", 123):
        _mock_gemini_response(monkeypatch, text=bad_text)
        cl = gemini_service.generate_cover_letter(profile, "Acme", "SWE", "Python")
        assert CoverLetterResponse.model_validate(cl).ai_mode == "template_fallback"

        ans = gemini_service.answer_application_question(profile, "Why do you want to work here?")
        assert AnswerQuestionResponse.model_validate(ans).ai_mode == "template_fallback"

    _mock_gemini_response(monkeypatch, text="  Dear Team,\n\nExcited to apply.\n\nBest,\nAlex  ")
    cl_ok = gemini_service.generate_cover_letter(profile, "Acme", "SWE", "Python")
    assert CoverLetterResponse.model_validate(cl_ok).ai_mode == "gemini"
    assert "\n\n" in cl_ok["cover_letter_text"]

    # Vault match still takes precedence without calling Gemini
    _mock_gemini_response(monkeypatch, exc=AssertionError("Gemini should not be called for vault_match"))
    vault = gemini_service.answer_application_question(profile, "Will you require visa sponsorship?")
    assert AnswerQuestionResponse.model_validate(vault).ai_mode == "vault_match"


# ---------------------------------------------------------------------------
# 4. Cache validation & persistence regression tests
# ---------------------------------------------------------------------------


def test_cache_validation_rejects_blank_summary_and_repairs_mixed_lists_idempotently(monkeypatch):
    gemini_service = _gs()
    profile = _make_profile()

    # Blank cached summary must be treated as unusable cache miss
    assert (
        gemini_service._is_usable_cached_tailor(
            {
                "ai_mode": "gemini",
                "match_score": 80,
                "matched_keywords": [],
                "missing_keywords": [],
                "tailored_headline": "Eng",
                "tailored_summary": "   ",
                "highlighted_skills": [],
                "tailored_experiences": [],
                "recommendations": [],
            }
        )
        is False
    )

    # Mixed-type lists in cache hit are repaired/recomputed idempotently
    cached_payload = {
        "ai_mode": "gemini",
        "match_score": 85,
        "matched_keywords": ["Python", 123],
        "missing_keywords": [None],
        "tailored_headline": "Senior Engineer",
        "tailored_summary": "Grounded summary.",
        "highlighted_skills": ["Python", "InventedSkill"],
        "tailored_experiences": [{"id": "exp-1", "company": "Wrong Co", "bullets": ["Fake."]}],
        "recommendations": ["Keep it concise", None, 42],
        "skill_gap_analysis": {"score_source": "gemini"},
    }
    monkeypatch.setattr(gemini_service.cache_client, "get_json", lambda _k: cached_payload)
    monkeypatch.setattr(
        gemini_service,
        "_call_gemini_json",
        lambda _p: (_ for _ in ()).throw(AssertionError("Should not call Gemini on usable cache hit")),
    )

    first = gemini_service.tailor_resume(profile, "Acme", "SWE", "Need Python and Docker.")
    second = gemini_service.tailor_resume(profile, "Acme", "SWE", "Need Python and Docker.")
    assert first == second
    validated = TailorResumeResponse.model_validate(first)
    assert validated.match_score == 85
    assert validated.matched_keywords == ["Python"]
    assert validated.missing_keywords == ["Docker"]
    assert validated.highlighted_skills == ["Python"]
    assert validated.recommendations == ["Keep it concise"]
    assert validated.tailored_experiences[0].bullets == ["Built backend APIs in Python and FastAPI."]
    assert cached_payload["recommendations"] == ["Keep it concise", None, 42]

    # Legitimate empty-profile template_fallback cached entry is still accepted
    empty_fallback_cache = {
        "ai_mode": "template_fallback",
        "match_score": 0,
        "matched_keywords": [],
        "missing_keywords": [],
        "tailored_headline": "",
        "tailored_summary": "",
        "highlighted_skills": [],
        "tailored_experiences": [],
        "recommendations": [],
        "skill_gap_analysis": {"score_source": "deterministic_fallback"},
    }
    assert gemini_service._is_usable_cached_tailor(empty_fallback_cache) is True


def test_invalid_ai_output_is_never_cached_or_persisted_via_endpoints(monkeypatch, tmp_path):
    from app.database import Base, get_db
    from app.models import JobApplication, OutreachEmail
    from app.routers.ai import router as ai_router

    gemini_service = _gs()

    db_file = tmp_path / "isolated_ai_test.db"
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
    test_app.dependency_overrides[get_db] = override_get_db

    gemini_service.cache_client._memory_store.clear()
    _mock_gemini_response(monkeypatch, text='{"subject": {"bad": 1}, "body": 123}')

    with TestClient(test_app) as client:
        email_res = client.post(
            "/api/ai/generate-cold-email",
            json={
                "company": "Stripe",
                "role_title": "Backend Engineer",
                "job_description": "Python FastAPI",
                "recipient_name": "Jordan",
                "recipient_email": "jordan@stripe.example",
                "save_draft": True,
            },
        )
        assert email_res.status_code == 200
        email_data = email_res.json()
        assert email_data["ai_mode"] == "template_fallback"
        assert "{'bad': 1}" not in email_data["subject"]
        assert email_data["draft_id"] is not None

        with TestingSessionLocal() as db:
            saved_draft = db.get(OutreachEmail, email_data["draft_id"])
            assert saved_draft is not None
            assert saved_draft.subject == email_data["subject"]
            assert saved_draft.body == email_data["body"]

        # Invalid resume JSON response must fall back and not poison cache
        _mock_gemini_response(monkeypatch, text='["tailored_summary"]')
        resume_res = client.post(
            "/api/ai/tailor-resume",
            json={
                "company": "Stripe",
                "role_title": "Backend Engineer",
                "job_description": "Need Python and Docker.",
            },
        )
        assert resume_res.status_code == 200
        resume_data = resume_res.json()
        assert resume_data["ai_mode"] == "template_fallback"
        assert len(gemini_service.cache_client._memory_store) == 0

        # Invalid resume output with application_id persists safe fallback, never raw malformed data
        with TestingSessionLocal() as db:
            job_app = JobApplication(
                company="Stripe",
                role_title="Backend Engineer",
                job_description="Need Python and Docker.",
            )
            db.add(job_app)
            db.commit()
            db.refresh(job_app)
            app_id = job_app.id

        app_resume_res = client.post("/api/ai/tailor-resume", json={"application_id": app_id})
        assert app_resume_res.status_code == 200
        app_resume_data = app_resume_res.json()
        assert app_resume_data["ai_mode"] == "template_fallback"
        with TestingSessionLocal() as db:
            persisted_app = db.get(JobApplication, app_id)
            assert persisted_app is not None
            assert persisted_app.match_score == app_resume_data["match_score"] == 0
            assert persisted_app.missing_keywords == ["Python", "Docker"]
            assert persisted_app.tailored_resume["ai_mode"] == "template_fallback"

    test_engine.dispose()
