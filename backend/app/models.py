"""PostgreSQL/PostGIS persistence. Accepted domain revisions are append-only."""
import os
import uuid
from datetime import datetime, timezone
from sqlalchemy import create_engine, String, Float, Integer, Boolean, DateTime, ForeignKey, UniqueConstraint, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from geoalchemy2 import Geometry

def now():
    return datetime.now(timezone.utc)

def uid():
    return str(uuid.uuid4())

class Base(DeclarativeBase):
    pass

class Record:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class User(Record, Base):
    __tablename__ = 'users'
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(10), default='User')
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class AuthSession(Record, Base):
    __tablename__ = 'auth_sessions'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

class ResetToken(Record, Base):
    __tablename__ = 'password_reset_tokens'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)

class Project(Record, Base):
    __tablename__ = 'projects'
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default='')
    boundary = mapped_column(Geometry('POLYGON', srid=4326), nullable=True)
    boundary_json: Mapped[dict | None] = mapped_column(JSONB)
    area_m2: Mapped[float | None] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class Network(Record, Base):
    __tablename__ = 'network_versions'
    __table_args__ = (UniqueConstraint('project_id', 'version'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    name: Mapped[str] = mapped_column(String(150))
    version: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default='DRAFT')
    payload: Mapped[dict] = mapped_column(JSONB)
    validation: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))
    source_note: Mapped[str] = mapped_column(Text, default='')
    # Schema v4: scenario effective networks are separate rows (status SCENARIO,
    # version NULL) that point back to the immutable accepted baseline (BR-1).
    parent_version_id: Mapped[str | None] = mapped_column(ForeignKey('network_versions.id'))
    origin: Mapped[str] = mapped_column(String(20), default='import', server_default='import')

class Node(Record, Base):
    __tablename__ = 'nodes'
    __table_args__ = (UniqueConstraint('network_id', 'asset_key'),)
    network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'), index=True)
    asset_key: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))
    geom = mapped_column(Geometry('POINT', srid=4326))
    invert_m: Mapped[float] = mapped_column(Float)
    max_depth_m: Mapped[float] = mapped_column(Float)
    source_label: Mapped[str] = mapped_column(String(30), default='Imported')

class Link(Record, Base):
    __tablename__ = 'links'
    __table_args__ = (UniqueConstraint('network_id', 'asset_key'),)
    network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'), index=True)
    asset_key: Mapped[str] = mapped_column(String(64))
    from_node_id: Mapped[str] = mapped_column(ForeignKey('nodes.id'))
    to_node_id: Mapped[str] = mapped_column(ForeignKey('nodes.id'))
    geom = mapped_column(Geometry('LINESTRING', srid=4326))
    properties: Mapped[dict] = mapped_column(JSONB)
    source_label: Mapped[str] = mapped_column(String(30), default='Imported')

class Catchment(Record, Base):
    __tablename__ = 'catchments'
    __table_args__ = (UniqueConstraint('network_id', 'asset_key'),)
    network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'), index=True)
    asset_key: Mapped[str] = mapped_column(String(64))
    outlet_node_id: Mapped[str] = mapped_column(ForeignKey('nodes.id'))
    geom = mapped_column(Geometry('MULTIPOLYGON', srid=4326))
    properties: Mapped[dict] = mapped_column(JSONB)
    source_label: Mapped[str] = mapped_column(String(30), default='Imported')

class Load(Record, Base):
    __tablename__ = 'load_scenarios'
    __table_args__ = (UniqueConstraint('project_id', 'revision'),)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'))
    revision: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    payload: Mapped[dict] = mapped_column(JSONB)
    digest: Mapped[str] = mapped_column(String(64))

class GenerationJob(Record, Base):
    __tablename__ = 'generation_jobs'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    name: Mapped[str] = mapped_column(String(150))
    state: Mapped[str] = mapped_column(String(20), default='QUEUED', index=True)
    stage: Mapped[str] = mapped_column(String(150), default='Queued')
    attempt: Mapped[str | None] = mapped_column(String(64))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    area_digest: Mapped[str] = mapped_column(String(64))
    boundary_json: Mapped[dict] = mapped_column(JSONB)
    config: Mapped[dict] = mapped_column(JSONB)
    network_id: Mapped[str | None] = mapped_column(ForeignKey('network_versions.id'))
    source_manifest: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)

class Run(Record, Base):
    __tablename__ = 'simulation_runs'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'))
    load_id: Mapped[str] = mapped_column(ForeignKey('load_scenarios.id'))
    state: Mapped[str] = mapped_column(String(20), default='QUEUED', index=True)
    progress: Mapped[float] = mapped_column(Float, default=0)
    attempt: Mapped[str | None] = mapped_column(String(64))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manifest: Mapped[dict] = mapped_column(JSONB)
    summary: Mapped[dict | None] = mapped_column(JSONB)
    result_key: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    # Schema v4: scenario runs record the revision they came from and the
    # baseline version they share with comparable runs (BR-7).
    scenario_revision_id: Mapped[str | None] = mapped_column(ForeignKey('scenario_revisions.id'))
    baseline_version_id: Mapped[str | None] = mapped_column(ForeignKey('network_versions.id'))

class CatalogueVersion(Record, Base):
    """Published, immutable intervention catalogue (FR-27). Edits create a new version."""
    __tablename__ = 'catalogue_versions'
    version_no: Mapped[int] = mapped_column(Integer, unique=True)
    currency: Mapped[str] = mapped_column(String(3))
    cost_year: Mapped[int] = mapped_column(Integer)
    author_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'))
    content_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default='PUBLISHED')
    note: Mapped[str] = mapped_column(Text, default='')

class CatalogueItem(Record, Base):
    __tablename__ = 'catalogue_items'
    __table_args__ = (UniqueConstraint('catalogue_version_id', 'type_code'),)
    catalogue_version_id: Mapped[str] = mapped_column(ForeignKey('catalogue_versions.id'), index=True)
    type_code: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(80))
    target_kind: Mapped[str] = mapped_column(String(20))
    parameters: Mapped[list] = mapped_column(JSONB)
    unit_cost: Mapped[float | None] = mapped_column(Float)
    cost_unit: Mapped[str] = mapped_column(String(20))
    cost_basis: Mapped[str] = mapped_column(String(40))
    source_note: Mapped[str] = mapped_column(Text)

class Scenario(Record, Base):
    __tablename__ = 'scenarios'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    baseline_version_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'))
    name: Mapped[str] = mapped_column(String(120))
    current_revision: Mapped[int] = mapped_column(Integer, default=1)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class ScenarioRevision(Record, Base):
    """Frozen, ordered intervention list. Each apply/remove creates a new revision."""
    __tablename__ = 'scenario_revisions'
    __table_args__ = (UniqueConstraint('scenario_id', 'revision'),)
    scenario_id: Mapped[str] = mapped_column(ForeignKey('scenarios.id'), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    catalogue_version_id: Mapped[str] = mapped_column(ForeignKey('catalogue_versions.id'))
    effective_network_id: Mapped[str] = mapped_column(ForeignKey('network_versions.id'))
    interventions: Mapped[list] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))
    author_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'))

class Comparison(Record, Base):
    __tablename__ = 'comparisons'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    baseline_run_id: Mapped[str] = mapped_column(ForeignKey('simulation_runs.id'))
    scenario_run_ids: Mapped[list] = mapped_column(JSONB)
    manifest: Mapped[dict] = mapped_column(JSONB)

class Artifact(Record, Base):
    __tablename__ = 'artifacts'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id'), index=True)
    original_name: Mapped[str] = mapped_column(String(150))
    storage_key: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))

class Audit(Record, Base):
    __tablename__ = 'audit_events'
    actor_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'))
    project_id: Mapped[str | None] = mapped_column(ForeignKey('projects.id'), index=True)
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)

DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql+psycopg://127.0.0.1:5432/gauge')
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

def get_db():
    with SessionLocal() as session:
        yield session
