import math

import cv2
import numpy as np
import pytest

from alerts.alert_manager import AlertManager
from computer_vision.distraction import DistractionEstimator
from computer_vision.driver_detection import _POSE_MODEL, head_pose
from computer_vision.drowsiness import DrowsinessEstimator, eye_aspect_ratio
from computer_vision.lane_detection import LaneDetector
from computer_vision.object_detection import SimpleTracker
from computer_vision.phone_detection import PhoneUsageEstimator
from explainability.explainer import explain_now
from pipeline.signals import Detection, Signals
from risk_engine.feature_fusion import FeatureFusion
from risk_engine.prediction import RiskPredictor, window_features, window_features_batch
from risk_engine.risk_score import RiskEngine, level_for


# ---------------------------------------------------------------- risk engine
def test_doc_example_is_critical():
    a = RiskEngine().assess(Signals(drowsiness=.7, distraction=.65, phone=.8, lane=.6, proximity=.85))
    assert 79 <= a.score <= 84 and a.level == "CRITICAL"
    assert a.interaction_bonus > 0


def test_levels_and_zero():
    e = RiskEngine()
    assert e.assess(Signals()).score == 0 and e.assess(Signals()).level == "LOW"
    assert [level_for(s) for s in (10, 30, 31, 50, 51, 75, 76, 100)] == \
        ["LOW", "LOW", "MODERATE", "MODERATE", "HIGH", "HIGH", "CRITICAL", "CRITICAL"]


def test_context_interaction_beats_sum_of_parts():
    e = RiskEngine()
    driver_only = e.assess(Signals(distraction=.8)).score
    road_only = e.assess(Signals(proximity=.8)).score
    both = e.assess(Signals(distraction=.8, proximity=.8)).score
    assert both > driver_only + road_only - 1e-6 + 0.0


def test_contributions_sum_to_score():
    a = RiskEngine().assess(Signals(drowsiness=.3, lane=.4, proximity=.2))
    assert sum(a.contributions.values()) + a.interaction_bonus == pytest.approx(a.score, abs=1e-3)


def test_vectorised_matches_single():
    e = RiskEngine()
    X = np.random.RandomState(0).rand(50, 6).astype(np.float32)
    v = e.score_array(X)
    assert np.allclose(v, [e.assess(Signals.from_array(x)).score for x in X], atol=1e-3)


def test_fusion_attack_faster_than_decay():
    f = FeatureFusion()
    for i in range(10):
        s = f.update_raw({"distraction": 1.0}, i * 0.066)
    high = s.distraction
    s = f.update_raw({"distraction": 0.0}, 11 * 0.066)
    assert high > 0.85 and s.distraction > 0.75   # decays slowly


# ---------------------------------------------------------------- drowsiness
def test_ear_open_vs_closed():
    open_eye = [(0, 0), (1, -1), (2, -1), (3, 0), (2, 1), (1, 1)]
    closed = [(0, 0), (1, -.1), (2, -.1), (3, 0), (2, .1), (1, .1)]
    assert eye_aspect_ratio(open_eye) > 0.3 > eye_aspect_ratio(closed)


def test_microsleep_raises_drowsiness():
    d = DrowsinessEstimator(calib_s=2)
    t = 0.0
    for _ in range(60):
        t += 0.05
        s, _ = d.update(t, 0.30, 0.2)
    assert s < 0.1
    for _ in range(40):                       # 2 s eyes closed
        t += 0.05
        s, det = d.update(t, 0.08, 0.2)
    assert s > 0.9 and det["eye_closed_s"] > 1.5


def test_yawns_counted_once_each():
    d = DrowsinessEstimator(calib_s=1)
    t = 0.0
    for _ in range(20):
        t += 0.05; d.update(t, 0.3, 0.2)
    for _ in range(40):                       # 2 s yawn
        t += 0.05; _, det = d.update(t, 0.3, 0.8)
    assert det["yawns_60s"] == 1


# ---------------------------------------------------------------- distraction
def test_glance_forgiven_long_look_away_penalised():
    d = DistractionEstimator(calib_s=1)
    t = 0.0
    for _ in range(30):
        t += 0.05; d.update(t, 0.0, 0.0)
    for _ in range(10):                        # 0.5 s glance
        t += 0.05; s, _ = d.update(t, 40.0, 0.0)
    assert s < 0.3
    for _ in range(80):                        # 4 s looking away
        t += 0.05; s, det = d.update(t, 40.0, 0.0)
    assert s > 0.9 and det["off_road_s"] > 3


def test_missing_face_counts_as_distraction():
    d = DistractionEstimator()
    t = 0.0
    for _ in range(100):
        t += 0.05; s, det = d.update(t, None, None)
    assert s > 0.5 and not det["face_present"]


# ---------------------------------------------------------------- phone
def test_phone_near_face_while_moving():
    p = PhoneUsageEstimator()
    t, face = 0.0, (200, 100, 320, 260)
    ph = [Detection("cell phone", 0.8, (300, 150, 340, 230))]
    for _ in range(60):
        t += 0.05; s, det = p.update(t, ph, face, True)
    assert s > 0.8 and det["phone_near_face"]
    p2 = PhoneUsageEstimator()
    for _ in range(60):
        t += 0.05; s2, _ = p2.update(t, ph, face, False)
    assert s2 < s * 0.6                         # parked: much lower


# ---------------------------------------------------------------- head pose
def _project(yaw_deg, pitch_deg, w=640, h=480):
    yaw, pitch = math.radians(yaw_deg), math.radians(pitch_deg)
    Ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    R = Ry @ Rx
    rvec, _ = cv2.Rodrigues(R)
    cam = np.array([[w, 0, w / 2], [0, w, h / 2], [0, 0, 1.0]])
    pts, _ = cv2.projectPoints(_POSE_MODEL, rvec, np.array([0, 0, 900.0]), cam, np.zeros(4))
    return pts[:, 0, :]


def test_head_pose_recovers_yaw_and_pitch():
    y0, p0, _ = head_pose(_project(0, 0), 640, 480)
    assert abs(y0) < 2 and abs(p0) < 2
    y, p, _ = head_pose(_project(30, 0), 640, 480)
    y2, _, _ = head_pose(_project(-30, 0), 640, 480)
    assert abs(abs(y) - 30) < 4 and y * y2 < 0          # symmetric, opposite signs
    _, p_up, _ = head_pose(_project(0, 20), 640, 480)
    _, p_dn, _ = head_pose(_project(0, -20), 640, 480)
    assert abs(abs(p_up) - 20) < 4 and p_up * p_dn < 0


# ---------------------------------------------------------------- lane
def _road(shift=0, w=640, h=360):
    img = np.full((h, w, 3), (70, 70, 70), np.uint8)
    hor = int(0.55 * h)
    cv2.line(img, (int(0.15 * w - shift), h), (int(0.46 * w - shift * .1), hor), (255, 255, 255), 6)
    cv2.line(img, (int(0.85 * w - shift), h), (int(0.54 * w - shift * .1), hor), (255, 255, 255), 6)
    return img


def test_lane_offset_sign_and_risk():
    ld = LaneDetector()
    centred = ld.detect(_road(0), 0.0)
    assert centred.detected and abs(centred.offset) < 0.15
    ld2 = LaneDetector()
    drift_left_lines = ld2.detect(_road(-120), 0.0)     # lines move right => car is left of centre? sign check
    ld3 = LaneDetector()
    drift_right_lines = ld3.detect(_road(120), 0.0)
    assert drift_left_lines.offset * drift_right_lines.offset < 0
    assert ld3.risk(drift_right_lines) > ld.risk(centred)


# ---------------------------------------------------------------- tracker
def test_tracker_keeps_ids():
    tr = SimpleTracker()
    a = tr.update([Detection("car", .9, (100, 100, 200, 200))], 0.0)[0].track_id
    b = tr.update([Detection("car", .9, (104, 102, 206, 204))], 0.1)[0].track_id
    assert a == b


# ---------------------------------------------------------------- prediction
def test_window_feature_batch_matches_single():
    rng = np.random.RandomState(1)
    W, R = rng.rand(4, 20, 6).astype(np.float32), (rng.rand(4, 20) * 100).astype(np.float32)
    B = window_features_batch(W, R)
    for i in range(4):
        assert np.allclose(B[i], window_features(W[i], R[i]), atol=1e-4)


@pytest.mark.parametrize("backend", ["auto", "baseline", "trend"])
def test_predictor_backends_sane(backend):
    from config import PredictionConfig
    eng = RiskEngine()

    def run(sig, n=30):
        p = RiskPredictor(PredictionConfig(backend=backend))
        f = sig.to_array()
        pred, t = None, 0.0
        for _ in range(n):
            t += 0.5
            pred = p.update(t, f, float(eng.score_array(f[None])[0]))
        return pred

    calm = run(Signals(distraction=.05))
    danger = run(Signals(drowsiness=.9, distraction=.9, phone=.9, lane=.9, proximity=.9, closing_speed=.8))
    assert calm.ready and danger.ready
    assert 0 <= calm.predicted_score < 25
    assert danger.predicted_score > 60 and danger.predicted_level in ("HIGH", "CRITICAL")


def test_trend_backend_extrapolates_a_rising_ramp():
    from config import PredictionConfig
    p = RiskPredictor(PredictionConfig(backend="trend"))
    eng = RiskEngine()
    t = 0.0
    for i in range(12):
        f = Signals(distraction=i / 20, proximity=i / 20).to_array()
        t += 0.5
        pred = p.update(t, f, float(eng.score_array(f[None])[0]))
    assert p.backend == "trend" and pred.predicted_score > pred.current_score and pred.trend == "rising"


def test_predictor_not_ready_early_and_never_crashes_on_reset():
    p = RiskPredictor()
    pred = p.update(0.0, np.zeros(6, np.float32), 5.0)
    assert not pred.ready and pred.predicted_score == 5.0
    p.reset()


# ---------------------------------------------------------------- alerts
def _assess(sig):
    return RiskEngine().assess(sig)


def test_alert_wording_matches_cause_and_cooldown():
    am = AlertManager()
    sig = Signals(phone=1.0, distraction=.8, lane=.9, proximity=.9)
    a = _assess(sig)
    ex = explain_now(a, {})
    t, fired = 0.0, []
    for _ in range(400):                        # 20 s at 20 Hz
        t += 0.05
        st = am.update(t, a, ex)
        if st.fired:
            fired.append((round(t, 1), st.level, st.message))
    assert fired[0][1] in ("HIGH", "CRITICAL")
    assert any("phone" in m.lower() or "critical" in m.lower() for _, _, m in fired)
    assert len(fired) <= 8                       # cooldown stops spamming


def test_low_is_silent_and_predictive_fires_once():
    from risk_engine.prediction import Prediction
    am = AlertManager()
    low = _assess(Signals(distraction=.1))
    pred = Prediction(70.0, 20.0, 3.0, "lstm", True, "rising", "HIGH")
    t, n = 0.0, 0
    for _ in range(100):
        t += 0.05
        st = am.update(t, low, [], pred)
        n += st.fired
        assert st.level == "LOW"
    assert n == 1 and st.message


def test_hysteresis_prevents_flicker():
    am = AlertManager()
    hi, lo = _assess(Signals(drowsiness=1, distraction=1, phone=1, lane=1, proximity=1)), _assess(Signals())
    t = 0.0
    for _ in range(30):
        t += 0.05; am.update(t, hi, explain_now(hi, {}))
    assert am.level == "CRITICAL"
    for _ in range(10):                          # 0.5 s of calm must not drop the alert
        t += 0.05; am.update(t, lo, [])
    assert am.level == "CRITICAL"
    for _ in range(50):
        t += 0.05; am.update(t, lo, [])
    assert am.level == "LOW"


def test_drowsiness_adapts_to_narrow_eyes_and_counts_blinks():
    d = DrowsinessEstimator(calib_s=3)
    t = 0.0
    for i in range(100):                       # narrow-eyed driver: open EAR only 0.19, with normal blinks
        t += 0.05; d.update(t, 0.07 if i % 30 == 0 else 0.19, 0.2)
    s, det = d.update(t + 0.05, 0.19, 0.2)
    assert s < 0.15 and abs(det["baseline_ear"] - 0.19) < 0.02       # open eyes are NOT mistaken for closed
    assert det["blinks_per_min"] >= 2
    for _ in range(50):                        # eyes shut for 2.5 s
        t += 0.05; s, det = d.update(t, 0.05, 0.2)
    assert s > 0.9
    t += 0.05; _, det = d.update(t, 0.19, 0.2)
    assert det["microsleeps"] == 1
