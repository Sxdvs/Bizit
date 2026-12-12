from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import now, uid


class SmartProject(Base):
    __tablename__ = 'smart_projects'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True)


class ProfileVersion(Base):
    """Trusted adapter input. The public, self-declared profile cannot verify a provider."""
    __tablename__ = 'smart_profile_versions'
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    profile_hash: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(80))
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    available_until: Mapped[datetime] = mapped_column(DateTime)
    capacity: Mapped[int]
    opt_in: Mapped[bool]
    checks: Mapped[dict] = mapped_column(JSON)


class QuoteVersion(Base):
    __tablename__ = 'smart_quote_versions'
    __table_args__ = (
        ForeignKeyConstraint(['provider_id', 'profile_version'],
                             ['smart_profile_versions.provider_id', 'smart_profile_versions.version']),
    )
    project_id: Mapped[str] = mapped_column(ForeignKey('smart_projects.project_id', ondelete='CASCADE'), primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    passport_version: Mapped[int]
    profile_version: Mapped[int]
    price_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    duration_days: Mapped[int]
    valid_until: Mapped[datetime] = mapped_column(DateTime)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class FeatureSnapshot(Base):
    __tablename__ = 'smart_feature_snapshots'
    __table_args__ = (UniqueConstraint('run_id', 'provider_id', 'profile_version', 'quote_version'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    run_id: Mapped[str] = mapped_column(ForeignKey('match_runs.id', ondelete='CASCADE'), index=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    profile_version: Mapped[int]
    quote_version: Mapped[int]
    eligible_rank: Mapped[int]
    trace: Mapped[dict] = mapped_column(JSON)


class Command(Base):
    __tablename__ = 'smart_commands'
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    operation: Mapped[str] = mapped_column(String(36), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Event(Base):
    __tablename__ = 'smart_outbox'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    business_key: Mapped[str] = mapped_column(String(150), unique=True)
    event_type: Mapped[str] = mapped_column(String(48))
    aggregate_id: Mapped[str] = mapped_column(String(36))
    aggregate_version: Mapped[int]
    actor_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(36))
    causation_id: Mapped[str] = mapped_column(String(36))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    fields: Mapped[dict] = mapped_column(JSON)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Dispatch(Base):
    __tablename__ = 'smart_dispatches'
    __table_args__ = (UniqueConstraint('project_id', 'generation'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey('smart_projects.project_id', ondelete='CASCADE'), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey('match_runs.id'))
    generation: Mapped[int]
    state: Mapped[str] = mapped_column(String(24), default='SEARCHING', index=True)
    reason: Mapped[str | None] = mapped_column(String(36), nullable=True)
    scope: Mapped[str] = mapped_column(Text)
    search_until: Mapped[datetime] = mapped_column(DateTime)


class Offer(Base):
    __tablename__ = 'smart_offers'
    __table_args__ = (UniqueConstraint('dispatch_id', 'snapshot_id'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    dispatch_id: Mapped[str] = mapped_column(ForeignKey('smart_dispatches.id'), index=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey('smart_feature_snapshots.id'))
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    state: Mapped[str] = mapped_column(String(24), default='PENDING')
    version: Mapped[int] = mapped_column(default=1)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Assignment(Base):
    """Dispatch provenance for the existing Deal, which owns chat and execution state."""
    __tablename__ = 'smart_assignments'
    id: Mapped[str] = mapped_column(ForeignKey('deals.id'), primary_key=True)
    dispatch_id: Mapped[str] = mapped_column(ForeignKey('smart_dispatches.id'), unique=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey('smart_offers.id'), unique=True)
    provider_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PaymentObservation(Base):
    __tablename__ = 'smart_payment_observations'
    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey('smart_assignments.id'), index=True)
    terms_version: Mapped[int]
    sequence: Mapped[int]
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    effect: Mapped[str] = mapped_column(String(24))
    amount_minor: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Dispute(Base):
    __tablename__ = 'smart_disputes'
    assignment_id: Mapped[str] = mapped_column(ForeignKey('smart_assignments.id'), primary_key=True)
    terms_version: Mapped[int]
    pilot_id: Mapped[str] = mapped_column(ForeignKey('pilots.id'))
    opened_by: Mapped[str] = mapped_column(ForeignKey('users.id'))
    details: Mapped[dict] = mapped_column(JSON)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    resolution: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class DisputeArchive(Base):
    __tablename__ = 'smart_dispute_archive'
    assignment_id: Mapped[str] = mapped_column(ForeignKey('smart_assignments.id'), primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON)


class Feedback(Base):
    __tablename__ = 'smart_feedback'
    assignment_id: Mapped[str] = mapped_column(ForeignKey('smart_assignments.id'), primary_key=True)
    role: Mapped[str] = mapped_column(String(12), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    details: Mapped[dict] = mapped_column(JSON)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class FeedbackDecision(Base):
    __tablename__ = 'smart_feedback_decisions'
    __table_args__ = (
        ForeignKeyConstraint(['assignment_id', 'role', 'feedback_version'],
                             ['smart_feedback.assignment_id', 'smart_feedback.role', 'smart_feedback.version']),
    )
    assignment_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    role: Mapped[str] = mapped_column(String(12), primary_key=True)
    feedback_version: Mapped[int] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    decision: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Outcome(Base):
    __tablename__ = 'smart_outcomes'
    head: Mapped[str] = mapped_column(String(20), primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey('smart_feature_snapshots.id'))
    value: Mapped[int]
    outcome_at: Mapped[datetime] = mapped_column(DateTime)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ShadowVersion(Base):
    __tablename__ = 'smart_shadow_versions'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent: Mapped[str] = mapped_column(String(48))
    cutoff: Mapped[datetime] = mapped_column(DateTime)
    report: Mapped[dict] = mapped_column(JSON)
