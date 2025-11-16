from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag, Rule, Clause
import re
import json
import hashlib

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

        # Evaluate ordered rules with eq/ne clauses
        rules = db.query(Rule).filter(Rule.flag_id == flag.id).order_by(Rule.order_index.asc()).all()
        attrs = payload.attributes or {}

        def get_attr_value(name: str) -> str | None:
            val = attrs.get(name)
            if val is None:
                return None
            return str(val)

        for rule in rules:
            clauses = db.query(Clause).filter(Clause.rule_id == rule.id).all()
            all_ok = True
            for cl in clauses:
                av = get_attr_value(cl.attribute)
                if av is None:
                    all_ok = False
                    break
                values = json.loads(cl.values)
                if not cl.case_sensitive:
                    av_cmp = av.lower()
                else:
                    av_cmp = av
                if cl.op == "eq":
                    ok = av_cmp in values
                elif cl.op == "ne":
                    ok = av_cmp not in values
                elif cl.op == "in":
                    ok = av_cmp in values
                elif cl.op == "nin":
                    ok = av_cmp not in values
                elif cl.op == "regex":
                    try:
                        flags = 0 if cl.case_sensitive else re.IGNORECASE
                        compiled = [re.compile(str(pat), flags=flags) for pat in values]
                        ok = any(rx.search(av) is not None for rx in compiled)
                    except re.error:
                        ok = False
                else:
                    ok = False
                if not ok:
                    all_ok = False
                    break
            if all_ok:
                # optional percentage rollout gate
                if rule.percentage_rollout is not None:
                    base = f"{flag.key}:{payload.userKey}:{flag.salt or ''}"
                    h = hashlib.sha256(base.encode("utf-8")).hexdigest()[:8]
                    bucket = int(h, 16) % 100
                    if bucket >= int(rule.percentage_rollout):
                        # does not pass rollout gate -> treat as no match, continue to next rule
                        continue
                return EvaluateResponse(value=bool(rule.variation_when_matched), reason="rule_match", matched=True, version=flag.version)

        return EvaluateResponse(value=flag.default_value, reason="default", matched=False, version=flag.version)

