"""Adaptive alert manager.

* Level-appropriate wording, tailored to the dominant cause.
* Hysteresis: a level must persist briefly before escalating, and longer before
  de-escalating, so the driver is not spammed by flicker.
* Cooldowns per level; escalation always speaks immediately.
* Predictive early warning when risk is forecast to climb while still low.
"""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field

from config import AlertConfig, LEVELS
from risk_engine.prediction import Prediction
from risk_engine.risk_score import RiskAssessment, level_rank

_CAUSE_PHRASE = {
    "phone": "Put the phone down.",
    "drowsiness": "You look drowsy. Consider taking a break.",
    "distraction": "Eyes on the road.",
    "lane": "You are drifting out of your lane.",
    "proximity": "Vehicle ahead is too close. Slow down.",
    "closing_speed": "You are closing in fast. Slow down.",
    "interaction": "Focus on the road now.",
}

_LEVEL_TEXT = {
    "MODERATE": "Please pay attention to the road.",
    "HIGH": "Warning: {cause}",
    "CRITICAL": "Critical risk! {cause}",
}

_DEFAULT_CAUSE = {"HIGH": "Driver distraction detected.", "CRITICAL": "Please focus on the road."}


@dataclass
class AlertState:
    level: str = "LOW"
    kind: str = "none"                # none | level | predictive
    message: str = "Driver attentive."
    speak: str = ""                   # text to speak; empty = stay silent
    alert_id: int = 0                 # increments each time a new alert fires
    fired: bool = False               # True only on the frame a new alert fires
    reasons: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"level": self.level, "kind": self.kind, "message": self.message,
                "speak": self.speak, "id": self.alert_id, "fired": self.fired,
                "reasons": self.reasons}


class _Speaker:
    """Non-blocking offline TTS (pyttsx3) on its own thread."""

    def __init__(self):
        self.q: "queue.Queue[str]" = queue.Queue(maxsize=3)
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str):
        try:
            self.q.put_nowait(text)
        except queue.Full:
            pass

    def _run(self):
        try:
            import pyttsx3
            engine = pyttsx3.init()
        except Exception as exc:
            print(f"[alerts] pyttsx3 unavailable: {exc}")
            return
        while True:
            engine.say(self.q.get())
            engine.runAndWait()


class AlertManager:
    def __init__(self, cfg: AlertConfig | None = None):
        self.cfg = cfg or AlertConfig()
        self._speaker = _Speaker() if self.cfg.server_tts else None
        self.reset()

    def reset(self):
        self.level = "LOW"
        self._pending = None            # (level, since)
        self._last_fire = {}            # key -> t
        self._id = 0
        self._state = AlertState()

    def _fire(self, key, t, level, kind, message, speak, reasons) -> AlertState:
        self._id += 1
        self._last_fire[key] = t
        if speak and self._speaker:
            self._speaker.say(speak)
        return AlertState(level, kind, message, speak, self._id, True, reasons)

    def _stable_level(self, raw: str, t: float) -> str:
        if raw == self.level:
            self._pending = None
            return self.level
        if self._pending is None or self._pending[0] != raw:
            self._pending = (raw, t)
        need = self.cfg.raise_after_s if level_rank(raw) > level_rank(self.level) else self.cfg.lower_after_s
        if t - self._pending[1] >= need:
            self.level, self._pending = raw, None
        return self.level

    def update(self, t: float, assessment: RiskAssessment, explanation: list,
               prediction: Prediction | None = None) -> AlertState:
        prev = self.level
        level = self._stable_level(assessment.level, t)
        cause = explanation[0]["feature"] if explanation else None
        reasons = [e["label"] + (f": {e['detail']}" if e.get("detail") else "") for e in explanation[:3]]

        state = AlertState(level=level, kind=self._state.kind if level != "LOW" else "none",
                           message=self._state.message, speak="", alert_id=self._id,
                           fired=False, reasons=reasons)

        if level == "LOW":
            state.message = "Driver attentive."
            state.kind = "none"
            # Predictive early warning: still low now, but the forecast climbs.
            if (prediction and prediction.ready and prediction.predicted_level in ("HIGH", "CRITICAL")
                    and prediction.delta >= self.cfg.predictive_delta):
                if t - self._last_fire.get("PREDICTIVE", -1e9) >= self.cfg.cooldown_s["PREDICTIVE"]:
                    text = "Early warning: risk is rising. Stay alert."
                    state = self._fire("PREDICTIVE", t, "LOW", "predictive", text, text,
                                       [r["label"] for r in (prediction.reasons or [])][:3] or reasons)
        else:
            phrase = _CAUSE_PHRASE.get(cause) if cause else None
            if level == "MODERATE":
                text = _LEVEL_TEXT["MODERATE"]
            else:
                cause_text = phrase or _DEFAULT_CAUSE[level]
                if level == "HIGH":
                    cause_text = cause_text[0].lower() + cause_text[1:]
                text = _LEVEL_TEXT[level].format(cause=cause_text)
            state.message = text
            state.kind = "level"
            escalated = level_rank(level) > level_rank(prev)
            due = t - self._last_fire.get(level, -1e9) >= self.cfg.cooldown_s[level]
            if escalated or due:
                voiced = level != "MODERATE" or self.cfg.speak_moderate
                state = self._fire(level, t, level, "level", text, text if voiced else "", reasons)
        self._state = state
        return state
