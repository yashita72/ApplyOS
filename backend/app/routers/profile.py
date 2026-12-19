from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ResumeContext, UserProfile
from app.schemas import ProfileBase, ProfileResponse, ResumeUploadResponse
from app.services.resume_service import MAX_RESUME_PDF_BYTES, extract_resume_context

router = APIRouter(prefix="/api/profile", tags=["Profile Vault"])


def get_or_create_profile(db: Session) -> UserProfile:
    profile = db.query(UserProfile).first()
    if not profile:
        profile = UserProfile()
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


@router.get("", response_model=ProfileResponse)
def read_profile(db: Session = Depends(get_db)) -> UserProfile:
    return get_or_create_profile(db)


@router.put("", response_model=ProfileResponse)
def update_profile(payload: ProfileBase, db: Session = Depends(get_db)) -> UserProfile:
    profile = get_or_create_profile(db)
    data = payload.model_dump()
    if not data.get("full_name") and (data.get("first_name") or data.get("last_name")):
        data["full_name"] = f"{data.get('first_name', '')} {data.get('last_name', '')}".strip()
    elif data.get("full_name") and not data.get("first_name"):
        parts = data["full_name"].split(None, 1)
        data["first_name"] = parts[0]
        data["last_name"] = parts[1] if len(parts) > 1 else ""

    for key, value in data.items():
        setattr(profile, key, value)

    db.commit()
    db.refresh(profile)
    return profile


@router.post("/resume", response_model=ResumeUploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ResumeUploadResponse:
    file_name = file.filename or ""
    if not file_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF resume.")
    content = await file.read(MAX_RESUME_PDF_BYTES + 1)
    await file.close()
    if len(content) > MAX_RESUME_PDF_BYTES:
        raise HTTPException(status_code=413, detail="Resume PDF must be 10 MB or smaller.")

    try:
        extracted_text, skills = extract_resume_context(content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    context = db.get(ResumeContext, 1)
    if context is None:
        context = ResumeContext(id=1)
        db.add(context)
    context.file_name = file_name[:255]
    context.extracted_text = extracted_text
    context.skills_tags = skills
    db.commit()
    return ResumeUploadResponse(file_name=context.file_name, extracted_skills=skills)
