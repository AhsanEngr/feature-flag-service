from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag, Rule, Clause, FlagPrerequisite
from app.metrics import metrics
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

        # scheduling window check: active when (start_at is None or now >= start_at) and (end_at is None or now < end_at)
        from datetime import datetime
        now = datetime.utcnow()
        active_window = True
        if getattr(flag, "start_at", None) is not None and now < flag.start_at:  # type: ignore
            active_window = False
        if getattr(flag, "end_at", None) is not None and now >= flag.end_at:  # type: ignore
            active_window = False
        if not flag.enabled or not active_window:
            reason = "flag_disabled" if not flag.enabled else "scheduled_window_inactive"
            return EvaluateResponse(value=flag.default_value, reason=reason, matched=False, version=flag.version)

        # Evaluate prerequisites first (depth-limited, cycle-protected)
        MAX_DEPTH = 3

        def eval_flag(flag_key: str, depth: int, visited: set[str]) -> bool:
            if depth > MAX_DEPTH or flag_key in visited:
                return False
            visited.add(flag_key)
            # load flag
            f = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
            if not f or not f.enabled:
                return False
            # prerequisites for f
            pres = db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == f.id).all()
            for pr in pres:
                req_ok = eval_flag(pr.required_flag_key, depth + 1, visited)
                if req_ok != bool(pr.required_value):
                    return False
            # if no rules on prereq flag, use default behavior
            rs = db.query(Rule).filter(Rule.flag_id == f.id).order_by(Rule.order_index.asc()).all()
            if not rs:
                return f.default_value
            # quickly evaluate rules for prereq flag using current attributes
            for r in rs:
                cls = db.query(Clause).filter(Clause.rule_id == r.id).all()
                ok_all = True
                for cl in cls:
                    av = payload.attributes.get(cl.attribute)
                    if av is None:
                        ok_all = False
                        break
                    vals = json.loads(cl.values)
                    av_cmp = av if cl.case_sensitive else str(av).lower()
                    if cl.op == "eq":
                        ok = av_cmp in vals
                    elif cl.op == "ne":
                        ok = av_cmp not in vals
                    elif cl.op == "in":
                        ok = av_cmp in vals
                    elif cl.op == "nin":
                        ok = av_cmp not in vals
                    elif cl.op == "regex":
                        try:
                            flags = 0 if cl.case_sensitive else re.IGNORECASE
                            compiled = [re.compile(str(p), flags=flags) for p in vals]
                            ok = any(rx.search(str(av)) is not None for rx in compiled)
                        except re.error:
                            ok = False
                    else:
                        ok = False
                    if not ok:
                        ok_all = False
                        break
                if ok_all:
                    return bool(r.variation_when_matched)
            return f.default_value

        # Check prerequisites for target flag
        prereqs = db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == flag.id).all()
        for pr in prereqs:
            result = eval_flag(pr.required_flag_key, 1, set())
            if result != bool(pr.required_value):
                return EvaluateResponse(value=flag.default_value, reason="prerequisite_not_met", matched=False, version=flag.version)

        # Evaluate ordered rules with clauses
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
                metrics.inc("evaluations_total", 1)
                return EvaluateResponse(value=bool(rule.variation_when_matched), reason="rule_match", matched=True, version=flag.version)

        metrics.inc("evaluations_total", 1)
        return EvaluateResponse(value=flag.default_value, reason="default", matched=False, version=flag.version)

class BulkEvaluateRequest(BaseModel):
    environment: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    userKey: str = Field(min_length=1, max_length=200)
    attributes: Dict[str, Any] = {}
    flags: List[str] = Field(min_length=1)

class BulkEvaluateItem(BaseModel):
    flag: str
    value: Optional[bool] = None
    reason: str
    matched: bool
    version: int

class BulkEvaluateResponse(BaseModel):
    results: List[BulkEvaluateItem]

@router.post("/evaluate/bulk", response_model=BulkEvaluateResponse)
def bulk_evaluate(payload: BulkEvaluateRequest):
    init_db()
    if not payload.flags:
        raise HTTPException(status_code=422, detail="flags must be non-empty")
    results: List[BulkEvaluateItem] = []
    for fk in payload.flags:
        single = EvaluateRequest(environment=payload.environment, flag=fk, userKey=payload.userKey, attributes=payload.attributes)
        try:
            res = evaluate(single)
            results.append(BulkEvaluateItem(flag=fk, value=res.value, reason=res.reason, matched=res.matched, version=res.version))
        except HTTPException as e:
            if e.status_code == 404:
                # unknown env/flag -> respond with default semantics
                # Try to read default if possible; otherwise value stays None
                with get_session() as db:  # type: Session
                    env = db.query(Environment).filter(Environment.key == payload.environment).first()
                    if env:
                        f = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == fk).first()
                        if f:
                            results.append(BulkEvaluateItem(flag=fk, value=f.default_value, reason="not_found", matched=False, version=f.version))
                            continue
                results.append(BulkEvaluateItem(flag=fk, value=None, reason="not_found", matched=False, version=0))
            else:
                raise
    return BulkEvaluateResponse(results=results)
