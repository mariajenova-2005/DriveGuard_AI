"""Live face / drowsiness test, independent of the dashboard.

    python scripts/try_face.py [camera_index]        (press q to quit)

Shows your webcam with all 478 face landmark points, the eye outlines (green = open, red = closed),
EAR, PERCLOS, blink rate, yawns and the drowsiness score. If something fails it prints exactly what to fix.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cv2

from computer_vision.driver_detection import DriverAnalyzer, FaceTracker
from computer_vision.overlay import draw_face
from config import Settings
from pipeline.sources import open_camera

idx = int(sys.argv[1]) if len(sys.argv) > 1 else 0
print(f"[1/3] opening camera {idx} ...")
try:
    cap, backend = open_camera(idx)
except RuntimeError as exc:
    sys.exit(f"FAILED: {exc}")
print(f"      OK (backend {backend})")
print("[2/3] loading face model (downloads ~4 MB the first time) ...")
try:
    face = FaceTracker(Settings().vision.face_model_path)
except Exception as exc:
    sys.exit(f"FAILED: {exc}\n      Download the file manually from\n      https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task\n"
             f"      and save it as {Settings().vision.face_model_path}")
print("      OK")
print("[3/3] running - look at the camera, keep eyes open for 5 s (calibration), then close them for 2 s. Press q to quit.")
analyzer, t0 = DriverAnalyzer(), time.time()
while True:
    ok, frame = cap.read()
    if not ok:
        print("camera stopped delivering frames"); break
    t = time.time() - t0
    obs = face.process(frame, t)
    res = analyzer.update(t, obs, [], True)
    det = {**res.details, "ear": res.details.get("ear")}
    draw_face(frame, obs, det)
    bar = int(res.drowsiness * 200)
    cv2.rectangle(frame, (10, frame.shape[0] - 30), (210, frame.shape[0] - 14), (60, 40, 80), -1)
    cv2.rectangle(frame, (10, frame.shape[0] - 30), (10 + bar, frame.shape[0] - 14), (60, 60, 255) if res.drowsiness > .5 else (120, 220, 120), -1)
    cv2.putText(frame, f"drowsiness {res.drowsiness:.2f}" + ("  *** DROWSY ***" if res.drowsiness > .5 else ""), (220, frame.shape[0] - 16),
                cv2.FONT_HERSHEY_SIMPLEX, .6, (60, 60, 255) if res.drowsiness > .5 else (240, 240, 240), 2)
    cv2.imshow("DriveGuard face test (q to quit)", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break
cap.release(); cv2.destroyAllWindows()
