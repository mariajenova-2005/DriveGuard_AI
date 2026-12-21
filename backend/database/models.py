from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class DriveSession(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    driver: Mapped[str] = mapped_column(String(80), default="Driver")
    mode: Mapped[str] = mapped_column(String(16), default="simulate")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    records: Mapped[list["TelemetryRecord"]] = relationship(back_populates="session", cascade="all, delete-orphan")
    alerts: Mapped[list["AlertRecord"]] = relationship(back_populates="session", cascade="all, delete-orphan")


class TelemetryRecord(Base):
    __tablename__ = "telemetry"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    drowsiness: Mapped[float] = mapped_column(Float, default=0)
    distraction: Mapped[float] = mapped_column(Float, default=0)
    phone: Mapped[float] = mapped_column(Float, default=0)
    lane: Mapped[float] = mapped_column(Float, default=0)
    proximity: Mapped[float] = mapped_column(Float, default=0)
    closing_speed: Mapped[float] = mapped_column(Float, default=0)
    risk_score: Mapped[float] = mapped_column(Float, default=0)
    risk_level: Mapped[str] = mapped_column(String(12), default="LOW")
    predicted_score: Mapped[float] = mapped_column(Float, default=0)
    alert_generated: Mapped[str] = mapped_column(String(200), default="")
    risk_reason: Mapped[list] = mapped_column(JSON, default=list)
    session: Mapped[DriveSession] = relationship(back_populates="records")


class AlertRecord(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    level: Mapped[str] = mapped_column(String(12))
    kind: Mapped[str] = mapped_column(String(12))
    message: Mapped[str] = mapped_column(String(200))
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    session: Mapped[DriveSession] = relationship(back_populates="alerts")
