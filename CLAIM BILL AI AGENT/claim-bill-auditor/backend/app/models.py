"""SQLAlchemy ORM models for policies, claims, and human-in-the-loop audit logs."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class PolicyRecord(Base):
    """Stores metadata for an ingested insurance policy PDF and its YAML config."""

    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    policy_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    source_filename: Mapped[str] = mapped_column(String(255))
    yaml_config_path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class ClaimRecord(Base):
    """Stores uploaded claim files, extracted data, rule outputs, and AI/human decisions."""

    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    claim_code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    policy_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    file_paths_json: Mapped[str] = mapped_column(Text, default="[]")
    claim_data_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule_results_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, onupdate=_utc_now)

    audit_logs: Mapped[list["AuditLogRecord"]] = relationship(back_populates="claim", cascade="all, delete-orphan")


class AuditLogRecord(Base):
    """Immutable log of AI recommendations and human reviewer approvals or overrides."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    actor_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    previous_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    final_decision: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    claim: Mapped[ClaimRecord] = relationship(back_populates="audit_logs")
