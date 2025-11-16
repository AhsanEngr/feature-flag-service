from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional
from sqlalchemy.orm import Session
from app.storage.session import get_session, init_db
from app.storage.models import Environment, Flag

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

