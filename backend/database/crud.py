from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select

from backend.database.models import AlertRecord, DriveSession, TelemetryRecord
from backend.database.session import get_session


def create_session(driver: str, mode: str) -> int:
    with get_session() as db:
        row = DriveSession(driver=driver or "Driver", mode=mode)
        db.add(row)
        db.commit()
        return row.id


def end_session(session_id: int):
    with get_session() as db:
        row = db.get(DriveSession, session_id)
        if row and row.ended_at is None:
            row.ended_at = datetime.utcnow()
            db.commit()


def log_telemetry(session_id: int, tel: dict):
    s, r, p, a = tel["signals"], tel["risk"], tel["prediction"], tel["alert"]
    with get_session() as db:
        db.add(TelemetryRecord(
            session_id=session_id, drowsiness=s["drowsiness"], distraction=s["distraction"], phone=s["phone"],
            lane=s["lane"], proximity=s["proximity"], closing_speed=s["closing_speed"],
            risk_score=r["score"], risk_level=r["level"], predicted_score=p["predicted_score"],
            alert_generated=a["message"] if a["level"] != "LOW" or a["kind"] == "predictive" else "",
            risk_reason=[e["label"] for e in tel["explanation"]]))
        db.commit()


def log_alert(session_id: int, alert: dict):
    with get_session() as db:
        db.add(AlertRecord(session_id=session_id, level=alert["level"], kind=alert["kind"],
                           message=alert["message"], reasons=alert.get("reasons", [])))
        db.commit()


def list_sessions(limit: int = 50) -> list[dict]:
    with get_session() as db:
        rows = db.scalars(select(DriveSession).order_by(DriveSession.id.desc()).limit(limit)).all()
        out = []
        for r in rows:
            mx, avg, n = db.execute(select(func.max(TelemetryRecord.risk_score), func.avg(TelemetryRecord.risk_score),
                                           func.count(TelemetryRecord.id)).where(TelemetryRecord.session_id == r.id)).one()
            alerts = db.scalar(select(func.count(AlertRecord.id)).where(AlertRecord.session_id == r.id))
            out.append({"id": r.id, "driver": r.driver, "mode": r.mode, "started_at": r.started_at.isoformat(),
                        "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                        "max_risk": round(mx or 0, 1), "avg_risk": round(avg or 0, 1), "samples": n, "alerts": alerts})
        return out


def session_summary(session_id: int) -> dict | None:
    rows = [s for s in list_sessions(1000) if s["id"] == session_id]
    if not rows:
        return None
    s = rows[0]
    with get_session() as db:
        levels = db.execute(select(TelemetryRecord.risk_level, func.count(TelemetryRecord.id))
                            .where(TelemetryRecord.session_id == session_id).group_by(TelemetryRecord.risk_level)).all()
    s["time_in_level"] = {lvl: n for lvl, n in levels}
    return s


def timeline(session_id: int, limit: int = 2000) -> list[dict]:
    with get_session() as db:
        rows = db.scalars(select(TelemetryRecord).where(TelemetryRecord.session_id == session_id)
                          .order_by(TelemetryRecord.id).limit(limit)).all()
        return [{"ts": r.ts.isoformat(), "risk": r.risk_score, "level": r.risk_level, "predicted": r.predicted_score,
                 "drowsiness": r.drowsiness, "distraction": r.distraction, "phone": r.phone, "lane": r.lane,
                 "proximity": r.proximity, "closing_speed": r.closing_speed, "reasons": r.risk_reason} for r in rows]


def alerts_for(session_id: int) -> list[dict]:
    with get_session() as db:
        rows = db.scalars(select(AlertRecord).where(AlertRecord.session_id == session_id)
                          .order_by(AlertRecord.id)).all()
        return [{"ts": r.ts.isoformat(), "level": r.level, "kind": r.kind, "message": r.message,
                 "reasons": r.reasons} for r in rows]
