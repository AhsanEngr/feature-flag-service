from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag

router = APIRouter()

class EvaluateRequest(BaseModel):
    environment: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    flag: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    userKey: str = Field(min_length=1, max_length=200)
    attributes: Dict[str, Any] = {}

class EvaluateResponse(BaseModel):
    value: Optional[bool] = None
    reason: str
    matched: bool
    version: int

@router.post("/evaluate", response_model=EvaluateResponse)
def evaluate(payload: EvaluateRequest):
    """
    Base evaluation: returns default_value and reason.
    Advanced matching and rollouts are added in later tasks.
    """
    init_db()
    with get_session() as db:  # type: Session
        env = db.query(Environment).filter(Environment.key == payload.environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == payload.flag).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")

        if not flag.enabled:
            return EvaluateResponse(value=flag.default_value, reason="flag_disabled", matched=False, version=flag.version)

        # No rules yet; default behavior
        return EvaluateResponse(value=flag.default_value, reason="default", matched=False, version=flag.version)

