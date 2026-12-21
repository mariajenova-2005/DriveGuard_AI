"""Driver profile (no login): ONE local profile with vehicle details, emergency contact, documents
(RC book, licence, ...) and emergency alerts. Documents are sent as base64 data-URLs and stored in the database."""
from __future__ import annotations

import base64
import json
import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, select
from sqlalchemy.orm import Mapped, mapped_column

from backend import notify
from backend.database.models import Base
from backend.database.session import get_session

FIELDS = ["full_name", "phone", "dob", "blood_group", "address", "license_number", "license_expiry",
          "vehicle_number", "vehicle_model", "vehicle_type", "ec_name", "ec_relation", "ec_phone", "ec_email"]
KINDS = {"rc_book", "driving_license", "vehicle_photo", "insurance", "other"}


def _s(n=160):
    return mapped_column(String(n), default="")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True, default="driver@local")
    salt: Mapped[str] = mapped_column(String(32), default="")
    pw_hash: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    full_name: Mapped[str] = _s(); phone: Mapped[str] = _s(30); dob: Mapped[str] = _s(20)
    blood_group: Mapped[str] = _s(8); address: Mapped[str] = _s(300)
    license_number: Mapped[str] = _s(40); license_expiry: Mapped[str] = _s(20)
    vehicle_number: Mapped[str] = _s(20); vehicle_model: Mapped[str] = _s(80); vehicle_type: Mapped[str] = _s(30)
    ec_name: Mapped[str] = _s(); ec_relation: Mapped[str] = _s(40); ec_phone: Mapped[str] = _s(30); ec_email: Mapped[str] = _s()


class UserDoc(Base):
    __tablename__ = "user_docs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(160), default="")
    mime: Mapped[str] = mapped_column(String(60), default="image/jpeg")
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EmergencyEvent(Base):
    __tablename__ = "emergency_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(String(200), default="")
    results: Mapped[str] = mapped_column(String(1500), default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Profile(BaseModel):
    full_name: str = ""; phone: str = ""; dob: str = ""; blood_group: str = ""; address: str = ""
    license_number: str = ""; license_expiry: str = ""
    vehicle_number: str = ""; vehicle_model: str = ""; vehicle_type: str = ""
    ec_name: str = ""; ec_relation: str = ""; ec_phone: str = ""; ec_email: str = ""


class DocIn(BaseModel):
    kind: str
    filename: str = ""
    data_url: str


class EmergencyIn(BaseModel):
    reason: str = "Emergency"
    lat: float | None = None
    lng: float | None = None
    risk: float | None = None
    simulated: bool = False       # demo mode: log only, send nothing
    test: bool = False


BLOOD = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}
TYPES = {"Car", "Bike", "Van", "Truck", "Bus", "Other"}
NAME = r"[A-Za-z][A-Za-z .'-]{1,59}"


def _phone(v: str) -> str | None:
    v = re.sub(r"[\s\-().]", "", v or "")
    if re.fullmatch(r"\d{10}", v): v = "+91" + v                # 10 digits -> India
    elif re.fullmatch(r"91\d{10}", v): v = "+" + v
    elif re.fullmatch(r"\d{11,15}", v): v = "+" + v
    return v if re.fullmatch(r"\+\d{10,15}", v) else None


def _date(v: str) -> date | None:
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def clean_profile(p: Profile) -> dict:
    """Validate + normalise. Raises HTTP 400 listing every problem."""
    d = {f: getattr(p, f).strip() for f in FIELDS}
    err = []
    if not re.fullmatch(NAME, d["full_name"]): err.append("Full name: 2-60 letters (spaces . ' - allowed)")
    ph = _phone(d["phone"])
    if not ph: err.append("Phone: with country code, e.g. +919876543210 (10-digit Indian numbers are accepted as +91)")
    d["phone"] = ph or d["phone"]
    if d["dob"]:
        b = _date(d["dob"]); t = date.today()
        if not b or b > t or (t.year - b.year - ((t.month, t.day) < (b.month, b.day))) < 18:
            err.append("Date of birth: YYYY-MM-DD, driver must be 18 or older")
    if d["blood_group"] and d["blood_group"] not in BLOOD: err.append("Blood group: one of A+, A-, B+, B-, AB+, AB-, O+, O-")
    if d["license_number"]:
        d["license_number"] = re.sub(r"[\s-]", "", d["license_number"]).upper()
        if not re.fullmatch(r"[A-Z]{2}\d{2}(19|20)\d{2}\d{7}", d["license_number"]):
            err.append("Licence number: state code + RTO + year + 7 digits, e.g. TN0720110012345")
    if d["license_expiry"] and not _date(d["license_expiry"]): err.append("Licence expiry: YYYY-MM-DD")
    if d["vehicle_number"]:
        d["vehicle_number"] = re.sub(r"[\s-]", "", d["vehicle_number"]).upper()
        if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}|\d{2}BH\d{4}[A-Z]{2}", d["vehicle_number"]):
            err.append("Vehicle number: e.g. TN01AB1234 (or 22BH1234AB)")
    if d["vehicle_type"] and d["vehicle_type"] not in TYPES: err.append("Vehicle type: Car, Bike, Van, Truck, Bus or Other")
    if len(d["vehicle_model"]) > 80 or len(d["address"]) > 300: err.append("Vehicle model max 80 characters, address max 300")
    if not re.fullmatch(NAME, d["ec_name"]): err.append("Emergency contact name: 2-60 letters")
    ep = _phone(d["ec_phone"])
    if not ep: err.append("Emergency contact phone: with country code, e.g. +919876543210")
    elif ep == ph: err.append("Emergency contact phone must be different from your own")
    d["ec_phone"] = ep or d["ec_phone"]
    if d["ec_relation"] and not re.fullmatch(r"[A-Za-z .'-]{2,40}", d["ec_relation"]): err.append("Relationship: letters only, e.g. Mother")
    if d["ec_email"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", d["ec_email"]): err.append("Emergency contact email: name@example.com")
    if err:
        raise HTTPException(400, " | ".join(err))
    return d


def _public(u: User) -> dict:
    return {"id": u.id, **{f: getattr(u, f) for f in FIELDS}}


def current_user() -> User:
    """No login: the app has one local driver profile (created empty on first use)."""
    with get_session() as db:
        u = db.scalar(select(User).order_by(User.id))
        if not u:
            u = User(email="driver@local")
            db.add(u); db.commit(); db.refresh(u)
        return u


router = APIRouter(prefix="/api/account")


@router.get("/me")
def me(user: User = Depends(current_user)):
    return _public(user)


@router.put("/me")
def update_me(body: Profile, user: User = Depends(current_user)):
    clean = clean_profile(body)
    with get_session() as db:
        u = db.get(User, user.id)
        for f, v in clean.items():
            setattr(u, f, v)
        db.commit()
        return _public(u)


@router.get("/docs")
def list_docs(user: User = Depends(current_user)):
    with get_session() as db:
        rows = db.scalars(select(UserDoc).where(UserDoc.user_id == user.id).order_by(UserDoc.id.desc())).all()
        return [{"id": d.id, "kind": d.kind, "filename": d.filename, "mime": d.mime,
                 "size": len(d.data), "created_at": d.created_at.isoformat()} for d in rows]


@router.post("/docs")
def upload_doc(body: DocIn, user: User = Depends(current_user)):
    m = re.match(r"^data:(image/[\w.+-]+|application/pdf);base64,(.+)$", body.data_url, re.S)
    if body.kind not in KINDS or not m:
        raise HTTPException(400, "Unsupported document")
    data = base64.b64decode(m.group(2))
    if len(data) > 8_000_000:
        raise HTTPException(413, "File too large (max 8 MB)")
    with get_session() as db:
        # one file per document type: a new upload replaces the old one
        for old in db.scalars(select(UserDoc).where(UserDoc.user_id == user.id, UserDoc.kind == body.kind)).all():
            db.delete(old)
        d = UserDoc(user_id=user.id, kind=body.kind, filename=body.filename[:150] or body.kind, mime=m.group(1), data=data)
        db.add(d); db.commit()
        return {"id": d.id}


@router.get("/docs/{doc_id}/file")
def get_doc(doc_id: int, download: int = 0, user: User = Depends(current_user)):
    with get_session() as db:
        d = db.get(UserDoc, doc_id)
        if not d or d.user_id != user.id:
            raise HTTPException(404, "Not found")
        ext = "pdf" if d.mime == "application/pdf" else d.mime.split("/")[1].replace("jpeg", "jpg")
        headers = {"Content-Disposition": f'{"attachment" if download else "inline"}; filename="{d.kind}_{d.id}.{ext}"'}
        return Response(d.data, media_type=d.mime, headers=headers)


@router.delete("/docs/{doc_id}")
def delete_doc(doc_id: int, user: User = Depends(current_user)):
    with get_session() as db:
        d = db.get(UserDoc, doc_id)
        if not d or d.user_id != user.id:
            raise HTTPException(404, "Not found")
        db.delete(d); db.commit()
    return {"ok": True}


@router.get("/notify-status")
def notify_status():
    return notify.channels()


@router.post("/emergency")
def emergency(body: EmergencyIn, user: User = Depends(current_user)):
    """Alert the driver's emergency contact (e-mail / SMS / WhatsApp, whichever are configured)."""
    if not (user.ec_phone or user.ec_email):
        raise HTTPException(400, "No emergency contact saved. Add one in Profile.")
    loc = f"https://maps.google.com/?q={body.lat},{body.lng}" if body.lat is not None and body.lng is not None else "not available"
    tag = "TEST - " if body.test else ""
    who = user.full_name or "The driver"
    long_body = (f"{tag}DriveGuard AI EMERGENCY ALERT\n\n{who} may need urgent help.\nReason: {body.reason}\n"
                 f"Time: {datetime.now().strftime('%d %b %Y %H:%M:%S')}\nVehicle: {user.vehicle_number or 'n/a'} {user.vehicle_model}\n"
                 f"Blood group: {user.blood_group or 'n/a'}\nDriver phone: {user.phone}\nLocation: {loc}\n\n"
                 "Please call the driver now. If there is no answer, call emergency services (112).")
    short = f"{tag}EMERGENCY: {who} may have had an accident ({body.reason}). Vehicle {user.vehicle_number or 'n/a'}. Location: {loc}. Call now or dial 112. - DriveGuard AI"
    results = ([{"channel": "simulation", "ok": True, "detail": "Simulation only - nothing was sent"}] if body.simulated
               else notify.send_all(user.ec_phone, user.ec_email, f"{tag}EMERGENCY: {who} needs help", long_body, short))
    with get_session() as db:
        db.add(EmergencyEvent(user_id=user.id, reason=(tag + body.reason)[:200], results=json.dumps(results)[:1500])); db.commit()
    return {"sent": any(r["ok"] for r in results), "contact": user.ec_name, "results": results}


@router.get("/emergency/log")
def emergency_log(user: User = Depends(current_user)):
    with get_session() as db:
        rows = db.scalars(select(EmergencyEvent).where(EmergencyEvent.user_id == user.id).order_by(EmergencyEvent.id.desc()).limit(20)).all()
        return [{"id": r.id, "reason": r.reason, "results": json.loads(r.results), "at": r.created_at.isoformat()} for r in rows]
