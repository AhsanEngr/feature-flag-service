from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional, Any
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag, Rule, Clause, FlagPrerequisite, AuditLog
from app.metrics import metrics
import re
import json
def _audit(db: Session, subject_type: str, subject_key: str, action: str, diff: dict):
    db.add(AuditLog(subject_type=subject_type, subject_key=subject_key, action=action, diff=json.dumps(diff)))
    db.commit()
    metrics.inc("audits_total", 1)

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
    start_at: Optional[str] = None  # ISO8601
    end_at: Optional[str] = None    # ISO8601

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
        metrics.inc("admin_writes_total", 1)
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
        # parse schedule if provided
        from datetime import datetime
        if payload.start_at:
            try:
                row.start_at = datetime.fromisoformat(payload.start_at)
            except Exception:
                pass
        if payload.end_at:
            try:
                row.end_at = datetime.fromisoformat(payload.end_at)
            except Exception:
                pass
        db.add(row)
        db.commit()
        db.refresh(row)
        _audit(db, "flag", f"{env.key}:{row.key}", "create", {
            "enabled": row.enabled, "default_value": row.default_value
        })
        metrics.inc("admin_writes_total", 1)
        return FlagOut(
            environment=env.key,
            key=row.key,
            name=row.name,
            enabled=row.enabled,
            default_value=row.default_value,
            version=row.version,
        )

class FlagUpdate(BaseModel):
    name: Optional[str] = None
    enabled: Optional[bool] = None
    default_value: Optional[bool] = None
    start_at: Optional[str] = None
    end_at: Optional[str] = None

@router.patch("/flags/{environment}/{flag_key}", response_model=FlagOut)
def update_flag(environment: str, flag_key: str, payload: FlagUpdate):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        row = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not row:
            raise HTTPException(status_code=404, detail="Flag not found")
        changed: Dict[str, Any] = {}
        if payload.name is not None and payload.name != row.name:
            changed["name"] = payload.name
            row.name = payload.name
        if payload.enabled is not None and bool(payload.enabled) != bool(row.enabled):
            changed["enabled"] = bool(payload.enabled)
            row.enabled = bool(payload.enabled)
        if payload.default_value is not None and bool(payload.default_value) != bool(row.default_value):
            changed["default_value"] = bool(payload.default_value)
            row.default_value = bool(payload.default_value)
        # Bump version if any updatable field was provided (even if value equals current),
        # while keeping empty-body (true noop) as no-bump.
        # schedule changes; detect explicit field presence via model_fields_set (pydantic v2)
        fields_set = getattr(payload, "model_fields_set", set())
        provided_any = (
            (payload.name is not None) or
            (payload.enabled is not None) or
            (payload.default_value is not None) or
            ("start_at" in fields_set) or
            ("end_at" in fields_set)
        )
        if "start_at" in fields_set:
            from datetime import datetime
            try:
                new_start = datetime.fromisoformat(payload.start_at) if payload.start_at else None
            except Exception:
                new_start = None
            if new_start != getattr(row, "start_at", None):
                row.start_at = new_start
                changed["start_at"] = payload.start_at
        if "end_at" in fields_set:
            from datetime import datetime
            try:
                new_end = datetime.fromisoformat(payload.end_at) if payload.end_at else None
            except Exception:
                new_end = None
            if new_end != getattr(row, "end_at", None):
                row.end_at = new_end
                changed["end_at"] = payload.end_at
        if provided_any:
            if changed:
                row.version = int(row.version) + 1
                db.commit()
                _audit(db, "flag", f"{env.key}:{row.key}", "update", changed)
            else:
                # Provided fields but values unchanged: still bump version to reflect an admin update attempt
                row.version = int(row.version) + 1
                db.commit()
                _audit(db, "flag", f"{env.key}:{row.key}", "update", {"noop_same_values": True})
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
        metrics.inc("admin_writes_total", 1)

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
        metrics.inc("admin_writes_total", 1)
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

class ExportClause(BaseModel):
    attribute: str
    op: str
    values: List[Any] = []
    case_sensitive: bool = False

class ExportRule(BaseModel):
    variation_when_matched: bool
    percentage_rollout: int | None = None
    clauses: List[ExportClause] = []

class ExportFlag(BaseModel):
    key: str
    name: str
    enabled: bool
    default_value: Optional[bool]
    salt: Optional[str] = None
    rules: List[ExportRule] = []
    prerequisites: List["PrereqOut"] = []

class ExportEnv(BaseModel):
    key: str
    name: str
    flags: List[ExportFlag] = []

class ExportOut(BaseModel):
    environments: List[ExportEnv]

@router.get("/export", response_model=ExportOut)
def export_config(environment: Optional[str] = None):
    init_db()
    with get_session() as db:
        env_q = db.query(Environment)
        if environment:
            env_q = env_q.filter(Environment.key == environment)
        envs = env_q.all()
        out_envs: List[dict] = []
        for e in envs:
            flags = db.query(Flag).filter(Flag.environment_id == e.id).all()
            flag_items: List[dict] = []
            for f in flags:
                rules = db.query(Rule).filter(Rule.flag_id == f.id).all()
                prereqs = db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == f.id).all()
                rule_items = []
                for r in rules:
                    clauses = db.query(Clause).filter(Clause.rule_id == r.id).all()
                    rule_items.append({
                        "variation_when_matched": r.variation_when_matched,
                        "percentage_rollout": r.percentage_rollout,
                        "clauses": [{
                            "attribute": c.attribute,
                            "op": c.op,
                            "values": json.loads(c.values),
                            "case_sensitive": bool(c.case_sensitive),
                        } for c in clauses]
                    })
                flag_items.append({
                    "key": f.key,
                    "name": f.name,
                    "enabled": f.enabled,
                    "default_value": f.default_value,
                    "salt": getattr(f, "salt", None),
                    "rules": rule_items,
                    "prerequisites": [{
                        "required_flag_key": p.required_flag_key, "required_value": p.required_value
                    } for p in prereqs]
                })
            out_envs.append({"key": e.key, "name": e.name, "flags": flag_items})
        return {"environments": out_envs}

class ImportClause(BaseModel):
    attribute: str
    op: str
    values: List[Any] = []
    case_sensitive: bool = False

class ImportRule(BaseModel):
    variation_when_matched: bool
    percentage_rollout: int | None = None
    clauses: List[ImportClause] = []

class ImportPrereq(BaseModel):
    required_flag_key: str
    required_value: bool

class ImportFlag(BaseModel):
    key: str
    name: str
    enabled: bool
    default_value: Optional[bool] = None
    salt: Optional[str] = None
    rules: List[ImportRule] = []
    prerequisites: List[ImportPrereq] = []

class ImportEnv(BaseModel):
    key: str
    name: str
    flags: List[ImportFlag] = []

class ImportIn(BaseModel):
    environments: List[ImportEnv]

@router.post("/import")
def import_config(payload: ImportIn):
    init_db()
    with get_session() as db:
        for e in payload.environments:
            env = db.query(Environment).filter(Environment.key == e.key).first()
            if not env:
                env = Environment(key=e.key, name=e.name)
                db.add(env); db.commit(); db.refresh(env)
            else:
                env.name = e.name; db.commit()
            for f in e.flags:
                row = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == f.key).first()
                if not row:
                    row = Flag(environment_id=env.id, key=f.key, name=f.name,
                               enabled=f.enabled, default_value=bool(f.default_value) if f.default_value is not None else False)
                    db.add(row); db.commit(); db.refresh(row)
                else:
                    row.name = f.name; row.enabled = f.enabled; row.default_value = bool(f.default_value) if f.default_value is not None else False
                    db.commit()
                if getattr(f, "salt", None):
                    try:
                        setattr(row, "salt", f.salt)
                        db.commit()
                    except Exception:
                        pass
                for r in f.rules:
                    exists = db.query(Rule).filter(Rule.flag_id == row.id, Rule.variation_when_matched == r.variation_when_matched, Rule.percentage_rollout == r.percentage_rollout).first()
                    if not exists:
                        rule = Rule(flag_id=row.id, variation_when_matched=r.variation_when_matched, percentage_rollout=r.percentage_rollout)
                        db.add(rule); db.commit(); db.refresh(rule)
                        for c in r.clauses:
                            db.add(Clause(rule_id=rule.id, attribute=c.attribute, op=c.op, values=json.dumps(c.values), case_sensitive=getattr(c, "case_sensitive", False)))
                        db.commit()
                for p in f.prerequisites:
                    exists_p = db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == row.id, FlagPrerequisite.required_flag_key == p.required_flag_key, FlagPrerequisite.required_value == p.required_value).first()
                    if not exists_p:
                        db.add(FlagPrerequisite(flag_id=row.id, required_flag_key=p.required_flag_key, required_value=p.required_value))
                        db.commit()
        return {"ok": True}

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

@router.delete("/flags/{environment}/{flag_key}/rules/{rule_id}")
def delete_rule(environment: str, flag_key: str, rule_id: int):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        rule = db.query(Rule).filter(Rule.flag_id == flag.id, Rule.id == rule_id).first()
        if not rule:
            raise HTTPException(status_code=404, detail="Rule not found")
        db.query(Clause).filter(Clause.rule_id == rule.id).delete()
        db.delete(rule)
        db.commit()
        _audit(db, "rule", f"{env.key}:{flag.key}#{rule_id}", "delete", {})
        return {"ok": True}

@router.delete("/flags/{environment}/{flag_key}/prerequisites/{required_flag_key}")
def delete_prerequisite(environment: str, flag_key: str, required_flag_key: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        deleted = db.query(FlagPrerequisite).filter(
            FlagPrerequisite.flag_id == flag.id, FlagPrerequisite.required_flag_key == required_flag_key
        ).delete()
        if not deleted:
            raise HTTPException(status_code=404, detail="Prerequisite not found")
        db.commit()
        _audit(db, "prerequisite", f"{env.key}:{flag.key}", "delete", {"required_flag_key": required_flag_key})
        metrics.inc("admin_writes_total", 1)
        return {"ok": True}

@router.delete("/flags/{environment}/{flag_key}")
def delete_flag(environment: str, flag_key: str):
    init_db()
    with get_session() as db:
        env = db.query(Environment).filter(Environment.key == environment).first()
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        flag = db.query(Flag).filter(Flag.environment_id == env.id, Flag.key == flag_key).first()
        if not flag:
            raise HTTPException(status_code=404, detail="Flag not found")
        # cascade: delete clauses -> rules -> prerequisites -> flag
        rule_ids = [r.id for r in db.query(Rule).filter(Rule.flag_id == flag.id).all()]
        if rule_ids:
            db.query(Clause).filter(Clause.rule_id.in_(rule_ids)).delete(synchronize_session=False)
            db.query(Rule).filter(Rule.id.in_(rule_ids)).delete(synchronize_session=False)
        db.query(FlagPrerequisite).filter(FlagPrerequisite.flag_id == flag.id).delete(synchronize_session=False)
        db.delete(flag)
        db.commit()
        _audit(db, "flag", f"{env.key}:{flag_key}", "delete", {})
        metrics.inc("admin_writes_total", 1)
        return {"ok": True}

class MetricsOut(BaseModel):
    evaluations_total: int
    admin_writes_total: int
    audits_total: int

@router.get("/metrics", response_model=MetricsOut)
def get_metrics():
    data = metrics.get_all()
    return MetricsOut(
        evaluations_total=int(data.get("evaluations_total", 0)),
        admin_writes_total=int(data.get("admin_writes_total", 0)),
        audits_total=int(data.get("audits_total", 0)),
    )
