"""
Auth routes — stubbed (development mode).
Auth is disabled in the frontend during development.
Full JWT implementation is in git history; re-enable when ready.
"""
from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["Authentication"])

DEV_USER = {
    "id": "dev-user",
    "email": "dev@nexusai.local",
    "full_name": "Dev User",
    "role": "admin",
    "is_active": True,
    "is_verified": True,
}


@router.get("/me")
async def me():
    return DEV_USER


@router.post("/health")
async def auth_health():
    return {"status": "auth_disabled_in_dev"}
