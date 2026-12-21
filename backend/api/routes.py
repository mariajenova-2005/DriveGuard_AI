from __future__ import annotations

import asyncio
import csv
import io

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from backend.database import crud
from config import FEATURE_LABELS, FEATURE_NAMES

router = APIRouter(prefix="/api")


class StartRequest(BaseModel):
    mode: str = "simulate"                # simulate | camera | browser
    driver_name: str = "Driver"
    driver_source: str | None = None      # camera index, file or URL
    road_source: str | None = None


def rt(request: Request):
    return request.app.state.runtime


@router.get("/health")
def health(request: Request):
    return {"status": "ok", "session": rt(request).status()}


@router.get("/config")
def config(request: Request):
    s = request.app.state.settings
    from risk_engine.prediction import BASELINE_PATH, LSTM_PATH
    return {
        "weights": s.risk.weights, "interaction_gain": s.risk.interaction_gain,
        "thresholds": {"low_max": s.risk.low_max, "moderate_max": s.risk.moderate_max, "high_max": s.risk.high_max},
        "features": [{"key": k, "label": FEATURE_LABELS[k]} for k in FEATURE_NAMES],
        "prediction": {"horizon_s": s.prediction.horizon_s, "seq_len": s.prediction.seq_len,
                       "lstm_available": LSTM_PATH.exists(), "baseline_available": BASELINE_PATH.exists()},
        "defaults": {"driver_source": s.driver_source, "road_source": s.road_source},
    }


@router.post("/session/start")
def start(req: StartRequest, request: Request):
    runtime = rt(request)
    try:
        return runtime.start(req.mode, req.driver_name, req.driver_source, req.road_source)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))
    except (ValueError, ImportError) as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"{type(exc).__name__}: {exc}")


@router.post("/session/stop")
def stop(request: Request):
    return rt(request).stop()


@router.get("/session/current")
def current(request: Request):
    runtime = rt(request)
    return {**runtime.status(), "latest": runtime.latest}


@router.get("/sessions")
def sessions():
    return crud.list_sessions()


@router.get("/sessions/{sid}")
def session_detail(sid: int):
    row = crud.session_summary(sid)
    if not row:
        raise HTTPException(404, "Session not found")
    return row


@router.get("/sessions/{sid}/timeline")
def session_timeline(sid: int, limit: int = 2000):
    return crud.timeline(sid, limit)


@router.get("/sessions/{sid}/alerts")
def session_alerts(sid: int):
    return crud.alerts_for(sid)


@router.get("/sessions/{sid}/export.csv")
def export_csv(sid: int):
    rows = crud.timeline(sid, 100000)
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=[k for k in rows[0] if k != "reasons"])
        w.writeheader()
        for r in rows:
            w.writerow({k: v for k, v in r.items() if k != "reasons"})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=session_{sid}.csv"})


@router.get("/stream/{which}.mjpg")
async def stream(which: str, request: Request):
    if which not in ("driver", "road"):
        raise HTTPException(404)
    runtime = rt(request)

    async def gen():
        last = None
        while not await request.is_disconnected():
            jpg = runtime.frame(which)
            if jpg is not None and jpg is not last:
                last = jpg
                yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n"
            await asyncio.sleep(0.06)

    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@router.post("/gesture/{name}")
def gesture(name: str, request: Request):
    """Manual gesture trigger (click / keyboard fallback, also used in simulated mode)."""
    import time
    r = rt(request)
    eng = getattr(r, "engine", None)
    if eng is None or not r.running:
        raise HTTPException(409, "no active session")
    if not eng.gestures.inject(name, time.time()):
        raise HTTPException(404, "unknown gesture")
    return {"ok": True}


class BrowserObs(BaseModel):
    present: bool = False
    ear: float | None = None
    mar: float | None = None
    yaw: float | None = None
    pitch: float | None = None
    roll: float | None = None
    engine: str | None = None


@router.post("/browser/obs")
def browser_obs(obs: BrowserObs, request: Request):
    """Face measurements from the browser webcam tracker (MediaPipe JS / face-api), ~15 per second."""
    r = rt(request)
    if not r.running or r.mode != "browser":
        raise HTTPException(409, "no browser session running")
    r.ingest(obs.model_dump())
    return {"ok": True}


_MODEL_NAMES = {"face_landmarker.task", "hand_landmarker.task"}


@router.get("/models/{name}")
def model_file(name: str):
    """Serves the MediaPipe model files to the browser tracker. A missing face model is downloaded on demand (server side)."""
    from fastapi.responses import FileResponse
    from config import MODELS_DIR
    if name not in _MODEL_NAMES:
        raise HTTPException(404)
    path = MODELS_DIR / name
    if not path.exists() or path.stat().st_size < 1_000_000:
        try:
            if name == "face_landmarker.task":
                from computer_vision.driver_detection import ensure_face_model
                ensure_face_model(str(path))
            else:
                from computer_vision.gesture import ensure_hand_model
                ensure_hand_model(str(path))
        except Exception as exc:
            raise HTTPException(404, f"{name} not available: {exc}")
    return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": "public, max-age=86400"})


@router.get("/diagnostics")
def diagnostics(request: Request, cameras: int = 0):
    """Checklist used by the dashboard's 'Check my setup' button."""
    import platform
    import sys
    from config import MODELS_DIR
    out = {"python": sys.version.split()[0], "platform": platform.platform()}
    for mod in ("cv2", "mediapipe", "numpy", "torch", "ultralytics"):
        try:
            m = __import__(mod); out[mod] = getattr(m, "__version__", "ok")
        except Exception as exc:
            out[mod] = f"MISSING ({type(exc).__name__})"
    out["models"] = {n: (MODELS_DIR / n).exists() and (MODELS_DIR / n).stat().st_size for n in ("face_landmarker.task", "hand_landmarker.task")}
    if cameras and not (rt(request).running and rt(request).mode == "camera"):
        import cv2
        from pipeline.sources import open_camera
        found = []
        for i in range(3):
            try:
                cap, be = open_camera(i, warmup_frames=15); ok, fr = cap.read(); cap.release()
                found.append({"index": i, "ok": True, "backend": be, "size": None if fr is None else list(fr.shape[1::-1])})
            except Exception as exc:
                found.append({"index": i, "ok": False, "error": str(exc)[:160]})
        out["cameras"] = found
    return out
