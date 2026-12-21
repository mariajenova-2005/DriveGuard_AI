import time

from fastapi.testclient import TestClient

from backend.main import create_app
from config import Settings


def make_client(tmp_path):
    s = Settings()
    s.database_url = f"sqlite:///{tmp_path/'t.db'}"
    s.target_fps = 30
    return TestClient(create_app(s))


def test_simulated_session_end_to_end(tmp_path):
    with make_client(tmp_path) as c:
        assert c.get("/api/health").json()["status"] == "ok"
        cfg = c.get("/api/config").json()
        assert set(cfg["weights"]) >= {"drowsiness", "lane"}
        r = c.post("/api/session/start", json={"mode": "simulate", "driver_name": "Test"})
        assert r.status_code == 200 and r.json()["running"]
        assert c.post("/api/session/start", json={"mode": "simulate"}).status_code == 409
        with c.websocket_connect("/ws") as ws:
            msgs = [ws.receive_json() for _ in range(3)]
        tel = msgs[-1]
        assert {"signals", "risk", "prediction", "explanation", "alert"} <= set(tel)
        time.sleep(1.5)
        cur = c.get("/api/session/current").json()
        assert cur["latest"]["risk"]["level"] in ("LOW", "MODERATE", "HIGH", "CRITICAL")
        c.post("/api/session/stop")
        sid = r.json()["session_id"]
        assert c.get(f"/api/sessions/{sid}").json()["samples"] >= 1
        assert "risk" in c.get(f"/api/sessions/{sid}/export.csv").text
        assert c.get("/api/sessions").json()[0]["id"] == sid


def test_bad_mode(tmp_path):
    with make_client(tmp_path) as c:
        assert c.post("/api/session/start", json={"mode": "nope"}).status_code == 400


def test_browser_mode_drowsiness_from_ear_stream(tmp_path):
    """The browser sends EAR/MAR/head pose; the server turns a 2.5 s eye closure into a drowsiness alarm."""
    import time as _t
    with make_client(tmp_path) as c:
        assert c.post("/api/browser/obs", json={"present": True}).status_code == 409
        assert c.post("/api/session/start", json={"mode": "browser", "driver_name": "T"}).status_code == 200
        def feed(ear, secs, mar=0.2):
            end = _t.time() + secs
            while _t.time() < end:
                assert c.post("/api/browser/obs", json={"present": True, "ear": ear, "mar": mar, "yaw": 0, "pitch": 0}).status_code == 200
                _t.sleep(0.05)
        feed(0.28, 6.0)
        tel = c.get("/api/session/current").json()["latest"]
        assert tel["signals"]["drowsiness"] < 0.2 and tel["gesture"]["tracking"]["ok"]
        feed(0.05, 3.0)
        tel = c.get("/api/session/current").json()["latest"]
        assert tel["signals"]["drowsiness"] > 0.7 and tel["details"]["eye_closed_s"] > 1.5
        assert tel["risk"]["score"] > 15
        c.post("/api/session/stop")
