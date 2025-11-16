from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag, Rule, Clause, FlagPrerequisite, AuditLog
import re
import json
def _audit(db: Session, subject_type: str, subject_key: str, action: str, diff: dict):
    db.add(AuditLog(subject_type=subject_type, subject_key=subject_key, action=action, diff=json.dumps(diff)))
    db.commit()

router = APIRouter()

class EnvironmentCreate(BaseModel):
    key: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)

class EnvironmentOut(BaseModel):
    key: str
    name: str
    class Config:
        from_attributes = True

class FlagCreate(BaseModel):
    environment: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    key: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = False
    default_value: Optional[bool] = False

class FlagOut(BaseModel):
    environment: str
    key: str
    name: str
    enabled: bool
    default_value: Optional[bool]
    version: int
    class Config:
        from_attributes = True

@router.post("/environments", response_model=EnvironmentOut)
def create_environment(payload: EnvironmentCreate):
    init_db()
    with get_session() as db:  # type: Session
        exists = db.query(Environment).filter(Environment.key == payload.key).first()
        if exists:
            raise HTTPException(status_code=409, detail="Environment already exists")
        env = Environment(key=payload.key, name=payload.name)
        db.add(env)
        db.commit()
        db.refresh(env)
        _audit(db, "environment", env.key, "create", {"name": env.name})
        return env

@router.get("/environments", response_model=List[EnvironmentOut])
def list_environments():
    init_db()
    with get_session() as db:
        rows = db.query(Environment).order_by(Environment.key.asc()).all()
        return rows

@router.post("/flags", response_model=FlagOut)
def create_flag(payload: FlagCreate):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == payload.environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        exists = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == payload.key).first()
        if exists:
            raise HTTPException(status_code=409, detail="Flag already exists")
        row = Flag(
            environment_id=env.id,
            key=payload.key,
            name=payload.name,
            enabled=payload.enabled,
            default_value=bool(payload.default_value) if payload.default_value is not None else False,
            version=1,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        _audit(db, "flag", f"{env.key}:{row.key}", "create", {
            "enabled": row.enabled, "default_value": row.default_value
        })
        return FlagOut(
            environment=env.key,
            key=row.key,
            name=row.name,
            enabled=row.enabled,
            default_value=row.default_value,
            version=row.version,
        )

@router.get("/flags", response_model=List[FlagOut])
def list_flags(environment: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            return []
        rows = db.query(Flag).filter(Flag.environment_id == env.id).order_by(Flag.key.asc()).all()
        out: List[FlagOut] = []
        for r in rows:
            out.append(FlagOut(
                environment=env.key,
                key=r.key,
                name=r.name,
                enabled=r.enabled,
                default_value=r.default_value,
                version=r.version,
            ))
        return out

@router.get("/flags/{environment}/{flag_key}", response_model=FlagOut)
def get_flag(environment: str, flag_key: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        row = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not row:
            raise HTTPException(status_code=404, detail="Flag not found")
        return FlagOut(
            environment=env.key,
            key=row.key,
            name=row.name,
            enabled=row.enabled,
            default_value=row.default_value,
            version=row.version,
        )

class ClauseIn(BaseModel):
    attribute: str = Field(min_length=1, max_length=100, pattern="^[A-Za-z0-9_.-]+$")
    op: str = Field(pattern="^(eq|ne|in|nin|regex)$")
    values: List[str] = Field(min_items=1, max_items=100)
    case_sensitive: bool = False

class RuleCreate(BaseModel):
    variation_when_matched: bool
    clauses: List[ClauseIn] = Field(min_items=1, max_items=20)
    percentage_rollout: int | None = Field(default=None, ge=0, le=100)

class ClauseOut(BaseModel):
    attribute: str
    op: str
    values: List[str]
    case_sensitive: bool

class RuleOut(BaseModel):
    id: int
    order_index: int
    variation_when_matched: bool
    clauses: List[ClauseOut]
    percentage_rollout: int | None = None

def _normalize_values(values: List[str], case_sensitive: bool) -> List[str]:
    return values if case_sensitive else [v.lower() for v in values]

@router.post("/flags/{environment}/{flag_key}/rules", response_model=RuleOut)
def create_rule(environment: str, flag_key: str, payload: RuleCreate):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")

        current_max = db.query(Rule).filter(Rule.flag_id == flag.id).order_by(Rule.order_index.desc()).first()
        next_index = (current_max.order_index + 1) if current_max else 0
        rule = Rule(
            flag_id=flag.id,
            order_index=next_index,
            variation_when_matched=payload.variation_when_matched,
            percentage_rollout=payload.percentage_rollout,
        )
        db.add(rule)
        db.flush()

        for c in payload.clauses:
            vals = list(c.values)
            # Validate regex patterns if requested
            if c.op == "regex":
                for pat in vals:
                    if not isinstance(pat, str) or len(pat) > 512:
                        raise HTTPException(status_code=422, detail="Invalid regex pattern length")
                    try:
                        flags = 0 if c.case_sensitive else re.IGNORECASE
                        re.compile(pat, flags=flags)
                    except re.error as e:
                        raise HTTPException(status_code=422, detail=f"Invalid regex pattern: {pat}")
                values = vals  # store as-is for regex
            else:
                values = _normalize_values(vals, c.case_sensitive)
            db.add(Clause(
                rule_id=rule.id,
                attribute=c.attribute,
                op=c.op,
                values=json.dumps(values),
                case_sensitive=c.case_sensitive,
            ))
        db.commit()
        db.refresh(rule)
        _audit(db, "rule", f"{env.key}:{flag.key}#{rule.id}", "create", {
            "variation_when_matched": rule.variation_when_matched,
            "percentage_rollout": rule.percentage_rollout
        })

        clauses_out: List[ClauseOut] = []
        for c in db.query(Clause).filter(Clause.rule_id == rule.id).all():
            clauses_out.append(ClauseOut(attribute=c.attribute, op=c.op, values=json.loads(c.values), case_sensitive=c.case_sensitive))

        return RuleOut(
            id=rule.id,
            order_index=rule.order_index,
            variation_when_matched=rule.variation_when_matched,
            clauses=clauses_out,
            percentage_rollout=rule.percentage_rollout,
        )

class PrereqCreate(BaseModel):
    required_flag_key: str = Field(min_length=1, max_length=100, pattern="^[a-z0-9_-]+$")
    required_value: bool = True

class PrereqOut(BaseModel):
    required_flag_key: str
    required_value: bool

@router.post("/flags/{environment}/{flag_key}/prerequisites", response_model=PrereqOut)
def create_prerequisite(environment: str, flag_key: str, payload: PrereqCreate):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        db.add(FlagPrerequisite(flag_id=flag.id, required_flag_key=payload.required_flag_key, required_value=payload.required_value))
        db.commit()
        _audit(db, "prerequisite", f"{env.key}:{flag.key}", "create", {
            "required_flag_key": payload.required_flag_key, "required_value": payload.required_value
        })
        return PrereqOut(required_flag_key=payload.required_flag_key, required_value=payload.required_value)

@router.get("/flags/{environment}/{flag_key}/prerequisites", response_model=List[PrereqOut])
def list_prerequisites(environment: str, flag_key: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        pres = db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == flag.id).all()
        return [PrereqOut(required_flag_key=p.required_flag_key, required_value=bool(p.required_value)) for p in pres]

class AuditOut(BaseModel):
    subject_type: str
    subject_key: str
    action: str
    actor: str
    diff: dict
    created_at: str

@router.get("/audits", response_model=List[AuditOut])
def list_audits(subject_type: str | None = None, subject_key: str | None = None, limit: int = 50):
    init_db()
    with get_session() as db:
        q = db.query(AuditLog).order_by(AuditLog.created_at.desc())
        if subject_type:
            q = q.filter(AuditLog.subject_type == subject_type)
        if subject_key:
            q = q.filter(AuditLog.subject_key == subject_key)
        rows = q.limit(max(1, min(200, limit))).all()
        out: List[AuditOut] = []
        for r in rows:
            out.append(AuditOut(
                subject_type=r.subject_type,
                subject_key=r.subject_key,
                action=r.action,
                actor=r.actor,
                diff=json.loads(r.diff or "{}"),
                created_at=r.created_at.isoformat() if r.created_at else ""
            ))
        return out

@router.get("/flags/{environment}/{flag_key}/rules", response_model=List[RuleOut])
def list_rules(environment: str, flag_key: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        rules = db.query(Rule).filter(Rule.flag_id == flag.id).order_by(Rule.order_index.asc()).all()
        out: List[RuleOut] = []
        for r in rules:
            clauses_out: List[ClauseOut] = []
            for c in db.query(Clause).filter(Clause.rule_id == r.id).all():
                clauses_out.append(ClauseOut(attribute=c.attribute, op=c.op, values=json.loads(c.values), case_sensitive=c.case_sensitive))
            out.append(RuleOut(
                id=r.id,
                order_index=r.order_index,
                variation_when_matched=r.variation_when_matched,
                clauses=clauses_out,
                percentage_rollout=r.percentage_rollout,
            ))
        return out

