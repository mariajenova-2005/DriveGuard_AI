"""Standalone webcam test for hand tracking + gestures (independent of the dashboard).
    python scripts/try_hands.py [camera_index]      -- press q to quit
"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cv2
from computer_vision.gesture import CONNECTIONS, GESTURE_INFO, GestureController, HandTracker
from config import MODELS_DIR

cam = cv2.VideoCapture(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
ht, gc = HandTracker(str(MODELS_DIR / "hand_landmarker.task")), GestureController()
gc.set_status(True, "ready")
while True:
    ok, f = cam.read()
    if not ok:
        break
    t = time.time(); lm = ht.process(f, t); h, w = f.shape[:2]
    gc.update(t, lm, w / h); st = gc.state(t)
    if lm is not None:
        pts = [(int(x * w), int(y * h)) for x, y in lm]
        for a, b in CONNECTIONS: cv2.line(f, pts[a], pts[b], (247, 92, 168), 2)
        for p in pts: cv2.circle(f, p, 4, (255, 255, 255), -1)
    names = ["Thumb", "Index", "Middle", "Ring", "Pinky"]
    up = ", ".join(n for n, v in zip(names, st["fingers"]) if v) if lm is not None else "no hand"
    cv2.putText(f, f"fingers up: {up}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, .7, (0, 255, 255), 2)
    cv2.putText(f, f"gesture: {st['current'] and GESTURE_INFO[st['current']][1]}", (10, 55), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 255, 0), 2)
    if st["event"]: cv2.putText(f, f"EVENT: {st['event']['action']}", (10, 90), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 120, 255), 2)
    cv2.imshow("hand test (q to quit)", f)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break
