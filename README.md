# DriveGuard AI

**A context-aware predictive computer-vision system for real-time driver risk assessment and adaptive safety intervention.**

Most driver-monitoring systems do *detection → alarm*. DriveGuard AI does

> multi-modal detection → context fusion → dynamic risk → **future** risk prediction → explainable decision → adaptive alert

It watches the **driver** (drowsiness, distraction, phone use), the **road** (lane position, vehicles, pedestrians, traffic controls) and the **context** (distance, closing speed, durations) and fuses them into one 0–100 risk score. An LSTM forecasts that score a few seconds ahead, every alert says *why* it fired, and the wording and urgency adapt to the situation.

---

## Quick start (no camera needed)

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt                          # torch/ultralytics are big; see "Lighter install" below
uvicorn backend.main:app --port 8000
```

Open **http://localhost:8000**, choose *Simulated drive*, press **Start session**. A 100-second scripted drive plays (attentive → distracted → phone + drifting → car ahead braking → drowsy → combined danger → recovery) so you can see every feature: the risk gauge with its 3-second forecast marker, signal bars, the "why" panel, the timeline, and spoken alerts (tick *Speak alerts in the browser*).

The dashboard is pre-built in `frontend/dist`, so Node is only needed if you want to edit the UI:

```bash
scripts/run_dev.sh        # API on :8000 + Vite hot-reload on :5173
```

### Real cameras or video files

```bash
python scripts/download_models.py       # one-off: MediaPipe face model + YOLO weights (needs internet)
uvicorn backend.main:app --port 8000
```

In the dashboard choose *Cameras or video files*: driver camera `0` (or a `.mp4`), road camera optional. Or set `DRIVER_SOURCE` / `ROAD_SOURCE` in `.env` and `AUTOSTART=camera`. Testing on a parked-car video? set `EGO_MOVING=always`.

### Lighter install (CPU only)

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

### Docker (app + PostgreSQL)

```bash
docker compose up --build        # http://localhost:8000, starts in simulated mode
```

Webcams can be passed to the container on Linux only; on Windows/macOS run natively or mount video files (see comments in `docker-compose.yml`).

---

## How it works

```
 driver cam ─► MediaPipe face landmarks ─► EAR / MAR / head pose ─┐
             └► YOLO 'cell phone'  ───────────────────────────────┤
                                                                  ├► FeatureFusion ─► RiskEngine ─► score, level
 road cam ──► lane (Canny+Hough) ────────────────────────────────┤        (smoothing)   (weights +      │
             └► YOLO vehicles/people/lights ─► tracker ─► distance, │                       interaction)   ▼
                closing speed, time-to-collision ───────────────────┘                          RiskPredictor (LSTM @2 Hz)
                                                                                                        │
                       Dashboard ◄─ WebSocket ◄─ Telemetry ◄─ AlertManager ◄─ Explainer ◄──────────────┘
                       PostgreSQL / SQLite ◄─ session log
```

### 1. Context-aware risk fusion — `risk_engine/risk_score.py`

Six signals, each normalised to 0–1: `drowsiness, distraction, phone, lane, proximity, closing_speed`.

```
base  = 0.25·drowsiness + 0.20·distraction + 0.15·phone + 0.20·lane + 0.20·proximity
bonus = 0.12 · min(worst driver-state signal, worst road-hazard signal)   # only if both ≥ 0.5
risk  = 100 · clip(base + bonus)
```

The bonus is the "context" part: an impaired driver meeting a hazard is more dangerous than the sum of the parts. Your example (70 / 65 / 80 / 60 / 85 %) gives **81 → CRITICAL**. Levels: 0–30 LOW, 31–50 MODERATE, 51–75 HIGH, 76–100 CRITICAL. All weights and thresholds are in `config.py`.

How each signal is computed (all interpretable, no black box):

| Signal | Method | File |
|---|---|---|
| Drowsiness | EAR below a per-driver calibrated threshold → continuous closure time, PERCLOS over 10 s, yawns from MAR | `computer_vision/drowsiness.py` |
| Distraction | Head yaw/pitch (solvePnP on 6 landmarks) vs. calibrated neutral; glances < 0.8 s forgiven, score grows with time looking away; no face = distracted | `distraction.py`, `driver_detection.py` |
| Phone | YOLO "cell phone", boosted when near the face, discounted when the car is stationary | `phone_detection.py` |
| Lane | Canny → ROI → Hough → line fit; normalised offset from lane centre plus drift rate | `lane_detection.py` |
| Proximity / closing speed | YOLO + IoU tracker; pinhole distance `f·H/h`; least-squares closing speed; time-to-collision; only vehicles in the ego corridor count | `road_analysis.py` |

### 2. Predictive risk analysis — `risk_engine/prediction.py`, `models/lstm/`

The predictor samples the six signals at 2 Hz, keeps 10 s of history and forecasts the fused risk **3 s ahead**. Backends, best available first: **LSTM** → Random-forest baseline → linear trend.

Pretrained weights are included. Held-out results (17,250 windows from 30 unseen episodes, `docs/metrics.json`):

| Model | MAE (risk pts) | RMSE | R² | HIGH+ recall / precision |
|---|---|---|---|---|
| Persistence (risk stays the same) | 7.99 | 11.46 | 0.669 | 0.63 / 0.64 |
| Linear trend | 10.16 | 14.32 | 0.483 | 0.76 / 0.55 |
| Random forest (window statistics) | 6.41 | 8.97 | 0.797 | 0.60 / 0.80 |
| **LSTM (2×64)** | **5.45** | **7.96** | **0.840** | 0.68 / 0.82 |

> **Read this honestly.** These numbers come from *synthetic* driving episodes (`training/synthetic_data.py`) with hand-designed causal structure (distraction → lane drift, impaired drivers brake late, …). They prove the pipeline works and that the LSTM beats naive baselines *on that data*. They are **not** evidence about real roads. For your report, retrain on real sessions (below) and report those.

Retrain / reproduce:

```bash
python -m training.train_models --episodes 240 --epochs 20        # synthetic, ~4 min on CPU
python -m training.export_sessions --out datasets/sessions.npz    # from sessions logged by the dashboard
python -m training.train_models --data datasets/sessions.npz      # real data
```

### 3. Adaptive & explainable alerts — `alerts/`, `explainability/`

| Level | Behaviour |
|---|---|
| LOW | Silent. Dashboard: "Driver attentive." |
| MODERATE | Gentle voice, 20 s cooldown: *"Please pay attention to the road."* (`SPEAK_MODERATE=0` for visual only) |
| HIGH | *"Warning: put the phone down."* — wording follows the **dominant cause** (phone, drowsiness, lane, proximity, …), 8 s cooldown |
| CRITICAL | *"Critical risk! Vehicle ahead is too close. Slow down."* 4 s cooldown, escalation speaks immediately |
| Early warning | Risk still low but forecast to reach HIGH: *"Early warning: risk is rising."* |

Hysteresis (0.4 s to escalate, 1.5 s to de-escalate) prevents flicker.

**Explanations.** Every frame the dashboard shows the top contributors with live measurements ("Eyes closed for 1.4 s", "Car 12 m ahead, collision in 2.1 s"). Because the fusion model is additive, these contributions are *exactly* its SHAP values, so they are faithful by construction and cost nothing to compute. For the learned forecaster, `python -m explainability.shap_analysis` runs `shap.TreeExplainer` on the random-forest surrogate and writes `docs/shap_global.png`. (The current fused risk dominates it, which is expected, since future risk is mostly current risk plus change.) The dashboard also lists *which signals are rising* when the forecast is worse than now.

---

## API

| Method & path | Purpose |
|---|---|
| `POST /api/session/start` | `{mode: "simulate"\|"camera", driver_name, driver_source?, road_source?}` |
| `POST /api/session/stop` · `GET /api/session/current` | control / status + latest telemetry |
| `GET /api/sessions` · `/api/sessions/{id}` · `/timeline` · `/alerts` · `/export.csv` | history |
| `GET /api/stream/{driver\|road}.mjpg` | annotated video |
| `GET /api/config` | weights, thresholds, model availability |
| `WS /ws` | telemetry at ~10 Hz: signals, risk, prediction, explanation, alert |

Interactive docs at `/docs`.

## Project structure

```
backend/          FastAPI app, REST routes, WebSocket manager, SQLAlchemy models/CRUD, pipeline runtime thread
computer_vision/  drowsiness, distraction, phone, lane, YOLO detector + tracker, driver/road analysers
risk_engine/      feature fusion, risk score, temporal prediction
models/           lstm/ (model + weights), risk_model/ (RF baseline), yolo/ (drop best.pt here)
explainability/   live explainer, offline SHAP analysis
alerts/           adaptive alert manager (+ optional pyttsx3 speaker)
pipeline/         engine (one step of the whole system), simulator, threaded frame sources, shared types
training/         synthetic episodes, model training/comparison, export of logged sessions
frontend/         React + Vite + Recharts dashboard (built copy in frontend/dist)
tests/            30 tests
config.py         every tunable in one place
```

## Tests

```bash
pytest -q
```

Covers the risk maths, all estimators (synthetic EAR/pose/lane inputs), head-pose recovery from projected 3-D points, tracker, predictor backends, alert cooldown/hysteresis, the road+driver chain with fake detectors, and a full API + WebSocket session.

## Calibration (do this before trusting camera mode)

* **Distance:** set `road_focal_ratio` in `config.py` (focal length ≈ ratio × frame width; 0.87 assumes a 60° horizontal FOV). Put a car at a known distance, adjust until the dashboard agrees. Monocular distance is an *estimate*; expect ±15–20 %.
* **Lane:** the road camera must be mounted centrally; otherwise set `CAMERA_OFFSET_PX`. The Hough method needs visible, reasonably marked lanes.
* **Driver:** first ~5 s of each session calibrate the driver's open-eye EAR and neutral head pose, so look straight ahead when you press Start.
* **Speed:** on slow CPUs raise `DETECT_EVERY_N` (YOLO every n-th frame) or use `yolov8n.pt`.
* **Fine-tuning YOLO** on your own cabin/road footage: train with Ultralytics and save the result as `models/yolo/best.pt`; it is picked up automatically (keep the COCO class ids or edit `object_detection.py`).

## Known limitations (put these in your report)

* Camera mode needs a decent frontal driver view; strong glare, sunglasses or masks degrade EAR and head pose. Phone detection depends on YOLO seeing the phone.
* "Vehicle moving" is inferred from road-video motion (or forced with `EGO_MOVING`); there is no CAN/GPS speed. Plug real speed in `RoadAnalyzer.ego` if you have it.
* Traffic lights and stop signs are detected and shown as context but do not yet change the risk score.
* The LSTM in this repo is trained on synthetic data (see above). Real-world validity needs real data and ideally a driving-simulator study.
* This is a research prototype, **not a certified safety device**.

## Suggested evaluation for the final-year report

1. **Component accuracy:** EAR/PERCLOS drowsiness vs. labelled clips (UTA-RLDD, NTHU-DDD); head-pose distraction (DMD, State Farm); lane offset vs. hand-labelled frames; YOLO distance vs. measured distance.
2. **Ablation of the fusion:** independent per-feature alarms vs. weighted sum vs. + interaction term, on recorded scenarios (false alarms/hour, time-to-alert).
3. **Prediction:** persistence vs. trend vs. RF vs. LSTM on real logged sessions; lead time of early warnings before HIGH/CRITICAL.
4. **Explanations:** SHAP global plot; a small user study on whether reasons make alerts more acceptable.
5. **Latency/FPS** on your target hardware.

## Configuration

Everything is in `config.py`; the common knobs are also environment variables — see `.env.example`.
