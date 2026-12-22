// "Vercel-only" mode: the whole DriveGuard backend running inside the browser.
// A port of the Python drowsiness / distraction / risk / alert / explanation / gesture logic, plus a tiny
// virtual server (an axios adapter) so the dashboard code is identical online and offline.
// Profile + documents are stored in this browser (localStorage).
import axios from 'axios'

const env = import.meta.env.VITE_STANDALONE
export const LOCAL = env === '1' || (env !== '0' && !import.meta.env.VITE_API_URL && typeof location !== 'undefined' &&
  /\.vercel\.app$|\.netlify\.app$|\.github\.io$/.test(location.hostname))

const clip01 = (x) => Math.min(1, Math.max(0, x))
const pct = (arr, p) => { const a = [...arr].sort((x, y) => x - y); const i = (a.length - 1) * p / 100, lo = Math.floor(i), hi = Math.ceil(i); return a[lo] + (a[hi] - a[lo]) * (i - lo) }
const median = (a) => pct(a, 50)
const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0)
const NAMES = ['drowsiness', 'distraction', 'phone', 'lane', 'proximity', 'closing_speed']
const LABELS = { drowsiness: 'Drowsiness', distraction: 'Driver distraction', phone: 'Phone usage', lane: 'Lane deviation', proximity: 'Vehicle proximity', closing_speed: 'Closing speed' }
const W = { drowsiness: 0.25, distraction: 0.20, phone: 0.15, lane: 0.20, proximity: 0.20 }
const LEVELS = ['LOW', 'MODERATE', 'HIGH', 'CRITICAL']
const levelFor = (s) => (s <= 30 ? 'LOW' : s <= 50 ? 'MODERATE' : s <= 75 ? 'HIGH' : 'CRITICAL')
const rank = (l) => LEVELS.indexOf(l)

// ---------------------------------------------------------------- drowsiness (port of computer_vision/drowsiness.py)
class Drowsy {
  constructor() { this.calib = 5; this.ratio = 0.72; this.minClosed = 0.12; this.yawnMar = 0.6; this.yawnMin = 1.0; this.win = 10; this.reset() }
  reset() {
    this.t0 = null; this.open = []; this.base = 0.30; this.base0 = null; this.closedSince = null; this.hist = []
    this.yawnSince = null; this.yawns = []; this.blinks = []; this.micro = []; this.yawnCounted = false; this.last = null
  }
  get thr() { return Math.max(this.minClosed, this.ratio * this.base) }
  get calibrating() { return this.t0 !== null && (this.last || 0) - this.t0 < this.calib }
  update(t, ear, mar) {
    if (ear == null) return this.score(t, 0, false, false, false)
    if (this.t0 === null) this.t0 = t
    this.last = t
    const calibrating = t - this.t0 < this.calib
    if (ear > 0.10 && (calibrating || ear >= this.thr)) {
      this.open.push([t, ear]); while (this.open.length && t - this.open[0][0] > 60) this.open.shift()
      if (this.open.length >= 8) {
        let b = pct(this.open.map((o) => o[1]), calibrating ? 70 : 75)
        if (!calibrating && this.base0 !== null) b = Math.max(b, 0.8 * this.base0)
        this.base = b
      }
    }
    if (!calibrating && this.base0 === null && this.open.length >= 8) this.base0 = this.base
    const learned = this.base0 !== null
    const closed = ear < (learned ? this.thr : this.minClosed)
    const prev = this.closedSince
    if (closed) this.closedSince = prev ?? t
    else {
      this.closedSince = null
      if (prev !== null && learned) { const d = t - prev; if (d >= 0.5) this.micro.push(t); else if (d >= 0.04) this.blinks.push(t) }
    }
    const closedS = this.closedSince === null ? 0 : t - this.closedSince
    const yawning = mar != null && mar > this.yawnMar
    if (yawning) {
      this.yawnSince = this.yawnSince ?? t
      if (t - this.yawnSince >= this.yawnMin && !this.yawnCounted) { this.yawns.push(t); this.yawnCounted = true }
    } else { this.yawnSince = null; this.yawnCounted = false }
    return this.score(t, closedS, closed, yawning && this.yawnSince !== null && t - this.yawnSince >= this.yawnMin, true, ear, mar)
  }
  score(t, closedS, closed, yawning, face, ear = null, mar = null) {
    this.hist.push([t, closed]); while (this.hist.length && t - this.hist[0][0] > this.win) this.hist.shift()
    while (this.yawns.length && t - this.yawns[0] > 60) this.yawns.shift()
    while (this.blinks.length && t - this.blinks[0] > 60) this.blinks.shift()
    while (this.micro.length && t - this.micro[0] > 120) this.micro.shift()
    const perclos = mean(this.hist.map((h) => (h[1] ? 1 : 0)))
    const cs = clip01(closedS / 1.5), ps = clip01(perclos / 0.35), ys = clip01((this.yawns.length + (yawning ? 1 : 0)) / 3)
    const score = clip01(Math.max(cs, 0.55 * ps + 0.25 * ys + 0.20 * cs))
    const r = (x, k = 3) => (x == null ? null : +x.toFixed(k))
    return [score, { ear: r(ear), mar: r(mar), ear_threshold: r(this.thr), eye_closed_s: r(closedS, 2), perclos: r(perclos), yawning: !!yawning,
      yawns_60s: this.yawns.length, baseline_ear: r(this.base), calibrating: !!this.calibrating, blinks_per_min: this.blinks.length, microsleeps: this.micro.length }]
  }
}

// ---------------------------------------------------------------- distraction (computer_vision/distraction.py)
class Distract {
  constructor() { this.yawLim = 25; this.pDown = 20; this.pUp = 25; this.grace = 0.8; this.full = 3.5; this.calib = 5; this.reset() }
  reset() { this.t0 = null; this.cal = []; this.yaw0 = 0; this.pitch0 = 0; this.offSince = null; this.gapSince = null }
  update(t, yaw, pitch) {
    const face = yaw != null
    if (this.t0 === null) this.t0 = t
    let dy = 0, dp = 0, excess = 0, off = true
    if (face) {
      if (t - this.t0 < this.calib && Math.abs(yaw) < 20 && Math.abs(pitch) < 20) {
        this.cal.push([yaw, pitch])
        if (this.cal.length >= 10) { this.yaw0 = median(this.cal.map((c) => c[0])); this.pitch0 = median(this.cal.map((c) => c[1])) }
      }
      dy = yaw - this.yaw0; dp = pitch - this.pitch0
      excess = Math.max(Math.abs(dy) / this.yawLim, dp < 0 ? -dp / this.pDown : dp / this.pUp)
      off = excess > 1
    }
    if (off) { this.offSince = this.offSince ?? t; this.gapSince = null }
    else if (this.offSince !== null) {
      this.gapSince = this.gapSince ?? t
      if (t - this.gapSince > 0.25) { this.offSince = null; this.gapSince = null }
    }
    const offS = this.offSince === null ? 0 : t - this.offSince
    let score
    if (offS <= this.grace) score = face ? 0.25 * clip01(excess) : 0
    else { score = clip01(0.35 + 0.65 * (offS - this.grace) / (this.full - this.grace)); if (!face) score = Math.min(score, 0.85) }
    return [score, { yaw: +dy.toFixed(1), pitch: +dp.toFixed(1), off_road_s: +offS.toFixed(2), face_present: !!face }]
  }
}

// ---------------------------------------------------------------- explanations (explainability/explainer.py)
function detailText(name, d) {
  if (name === 'drowsiness') {
    if ((d.eye_closed_s || 0) > 0.4) return `Eyes closed for ${d.eye_closed_s.toFixed(1)} s`
    if (d.yawning) return 'Yawning'
    return `Eye closure ${(100 * (d.perclos || 0)).toFixed(0)}% of the last 10 s`
  }
  if (name === 'distraction') return d.face_present === false ? 'Face not visible' : `Looking away for ${(d.off_road_s || 0).toFixed(1)} s (head turned ${Math.abs(d.yaw || 0).toFixed(0)}°)`
  if (name === 'phone') return 'Phone in hand'
  return ''
}
const CAUSE = { phone: 'Put the phone down.', drowsiness: 'You look drowsy. Consider taking a break.', distraction: 'Eyes on the road.',
  lane: 'You are drifting out of your lane.', proximity: 'Vehicle ahead is too close. Slow down.', closing_speed: 'You are closing in fast. Slow down.', interaction: 'Focus on the road now.' }
const TREND = { drowsiness: 'Drowsiness is building', distraction: 'Attention is drifting off the road', phone: 'Phone use is starting', lane: 'Vehicle is drifting in the lane', proximity: 'Gap to the vehicle ahead is shrinking', closing_speed: 'Closing speed is increasing' }

// ---------------------------------------------------------------- the whole pipeline
class Engine {
  constructor() { this.reset() }
  reset() {
    this.dz = new Drowsy(); this.ds = new Distract()
    this.state = Object.fromEntries(NAMES.map((n) => [n, 0])); this.lastT = null
    this.feats = []; this.risks = []; this.lastSample = null; this.pred = null
    this.level = 'LOW'; this.pending = null; this.lastFire = {}; this.alertId = 0; this.alert = { level: 'LOW', kind: 'none', message: 'Driver attentive.', speak: '', id: 0, fired: false, reasons: [] }
    this.fpsT = null; this.fps = 0
  }
  fuse(raw, t) {
    const dt = this.lastT === null ? 0.066 : Math.max(1e-3, Math.min(1, t - this.lastT)); this.lastT = t
    for (const n of NAMES) {
      const x = raw[n] || 0, cur = this.state[n], tau = x > cur ? 0.30 : 1.20
      this.state[n] = cur + (1 - Math.exp(-dt / tau)) * (x - cur)
    }
    return Object.fromEntries(NAMES.map((n) => [n, clip01(this.state[n])]))
  }
  step(t, obs, gesture, engineName) {
    const face = !!obs.present
    const [dzS, dzD] = this.dz.update(t, face ? obs.ear : null, face ? obs.mar : null)
    const [dsS, dsD] = this.ds.update(t, face && obs.yaw != null ? obs.yaw : null, face && obs.pitch != null ? obs.pitch : null)
    const details = { ...dzD, ...dsD, phone_conf: 0, phone_held_s: 0, phone_near_face: false, ego_moving: true, lane_detected: false, cv_engine: engineName || 'browser' }
    const sig = this.fuse({ drowsiness: dzS, distraction: dsS }, t)
    // risk
    const contrib = {}; let base = 0
    for (const n of NAMES) if (W[n]) { contrib[n] = 100 * W[n] * sig[n]; base += contrib[n] }
    const impair = Math.max(sig.drowsiness, sig.distraction, sig.phone), hazard = Math.max(sig.lane, sig.proximity)
    let bonus = (impair >= 0.5 && hazard >= 0.5) ? 0.12 * Math.min(impair, hazard) : 0
    // safety floor: sustained eye closure / micro-sleep must never read as a 'low' risk
    const floor = sig.drowsiness >= 0.5 ? 30 + 100 * (sig.drowsiness - 0.5) : 0
    const score = Math.max(100 * clip01(base / 100 + bonus), Math.min(90, floor)), level = levelFor(score)
    const risk = { score: +score.toFixed(2), level, interaction_bonus: +(Math.max(0, score - Math.min(100, base))).toFixed(2), contributions: Object.fromEntries(Object.entries(contrib).map(([k, v]) => [k, +v.toFixed(2)])) }
    // explanation
    const total = base + risk.interaction_bonus
    let expl = Object.entries(contrib).filter(([, p]) => p >= 3).map(([n, p]) => ({ feature: n, label: LABELS[n], points: +p.toFixed(1), share: total > 0 ? +(p / total).toFixed(3) : 0, detail: detailText(n, details) }))
    expl.sort((a, b) => b.points - a.points); expl = expl.slice(0, 4)
    // prediction (trend model, sampled at 2 Hz)
    if (this.lastSample === null || t - this.lastSample >= 0.5) {
      this.lastSample = t; this.feats.push(NAMES.map((n) => sig[n])); this.risks.push(score)
      if (this.feats.length > 20) { this.feats.shift(); this.risks.shift() }
      const ready = this.feats.length >= 5
      let p = score
      if (ready) {
        const y = this.risks.slice(-8), n = y.length, xm = (n - 1) / 2, ym = mean(y)
        let num = 0, den = 0; y.forEach((v, i) => { num += (i - xm) * (v - ym); den += (i - xm) ** 2 }); const m = den ? num / den : 0
        p = y[n - 1] + m * 6
      }
      p = Math.min(100, Math.max(0, p)); const delta = p - score
      this.pred = { predicted_score: +p.toFixed(2), predicted_level: levelFor(p), delta: +delta.toFixed(2), horizon_s: 3, trend: delta > 5 ? 'rising' : delta < -5 ? 'falling' : 'stable', backend: 'trend', ready, reasons: [] }
      if (this.pred.trend === 'rising' && this.feats.length >= 6) {
        const a = this.feats[this.feats.length - 6], b = this.feats[this.feats.length - 1]
        this.pred.reasons = NAMES.map((n, i) => ({ n, rise: b[i] - a[i], cur: b[i] })).filter((r) => r.rise >= 0.12 && r.cur >= 0.2).sort((x, y) => y.rise - x.rise).slice(0, 3)
          .map((r) => ({ feature: r.n, label: TREND[r.n], rise: +r.rise.toFixed(2) }))
      }
    }
    const pred = { ...(this.pred || { predicted_score: score, predicted_level: level, delta: 0, horizon_s: 3, trend: 'stable', backend: 'trend', ready: false, reasons: [] }) }
    pred.delta = +(pred.predicted_score - score).toFixed(2)
    // alerts
    const alert = this.alerts(t, level, expl, pred)
    if (this.fpsT !== null) { const inst = 1 / Math.max(1e-3, t - this.fpsT); this.fps = this.fps === 0 ? inst : 0.9 * this.fps + 0.1 * inst }
    this.fpsT = t
    return { t: +(Date.now() / 1000).toFixed(3), mode: 'browser', fps: +this.fps.toFixed(1), signals: Object.fromEntries(NAMES.map((n) => [n, +sig[n].toFixed(4)])), details,
      risk, prediction: pred, explanation: expl, alert, gesture }
  }
  alerts(t, raw, expl, pred) {
    const prev = this.level
    if (raw === this.level) this.pending = null
    else {
      if (!this.pending || this.pending[0] !== raw) this.pending = [raw, t]
      if (t - this.pending[1] >= (rank(raw) > rank(this.level) ? 0.4 : 1.5)) { this.level = raw; this.pending = null }
    }
    const level = this.level, cause = expl[0]?.feature
    const reasons = expl.slice(0, 3).map((e) => e.label + (e.detail ? `: ${e.detail}` : ''))
    let st = { level, kind: level !== 'LOW' ? this.alert.kind : 'none', message: this.alert.message, speak: '', id: this.alertId, fired: false, reasons }
    const fire = (key, lv, kind, message, speak, rs) => { this.alertId++; this.lastFire[key] = t; return { level: lv, kind, message, speak, id: this.alertId, fired: true, reasons: rs } }
    if (level === 'LOW') {
      st.message = 'Driver attentive.'; st.kind = 'none'
      if (pred.ready && ['HIGH', 'CRITICAL'].includes(pred.predicted_level) && pred.delta >= 10 && t - (this.lastFire.PREDICTIVE ?? -1e9) >= 15) {
        const text = 'Early warning: risk is rising. Stay alert.'
        st = fire('PREDICTIVE', 'LOW', 'predictive', text, text, (pred.reasons || []).map((r) => r.label).slice(0, 3).length ? pred.reasons.map((r) => r.label).slice(0, 3) : reasons)
      }
    } else {
      let text
      if (level === 'MODERATE') text = 'Please pay attention to the road.'
      else {
        let c = CAUSE[cause] || (level === 'HIGH' ? 'Driver distraction detected.' : 'Please focus on the road.')
        if (level === 'HIGH') c = c[0].toLowerCase() + c.slice(1)
        text = (level === 'HIGH' ? 'Warning: ' : 'Critical risk! ') + c
      }
      st.message = text; st.kind = 'level'
      const cool = { MODERATE: 20, HIGH: 8, CRITICAL: 4 }[level]
      if (rank(level) > rank(prev) || t - (this.lastFire[level] ?? -1e9) >= cool) st = fire(level, level, 'level', text, text, reasons)
    }
    this.alert = st
    return st
  }
}

// ---------------------------------------------------------------- gesture actions (computer_vision/gesture.py GestureController)
const G_INFO = { thumbs_up: ['👍', 'Thumbs up'], open_palm: ['✋', 'Open palm'], wave: ['👋', 'Wave'], one_finger: ['☝️', 'One finger'], two_fingers: ['✌️', 'Two fingers'], pinch: ['🤏', 'Pinch'] }
class Gestures {
  constructor() { this.reset() }
  reset() { this.silencedUntil = 0; this.ackUntil = 0; this.cool = 0; this.emergency = false; this.detail = false; this.muted = false; this.event = null; this.id = 0 }
  fire(name, source = 'camera') {
    const t = Date.now() / 1000; if (t < this.cool) return; this.cool = t + 1.5
    let action = ''
    if (name === 'thumbs_up') { this.ackUntil = t + 30; action = 'Warning acknowledged' }
    else if (name === 'open_palm') { this.silencedUntil = t + 60; action = 'Alerts silenced for 60 seconds' }
    else if (name === 'wave') { this.emergency = true; this.silencedUntil = 0; action = 'Emergency mode activated' }
    else if (name === 'one_finger') { this.detail = !this.detail; action = 'Detailed view ' + (this.detail ? 'on' : 'off') }
    else if (name === 'two_fingers') { if (this.emergency) { this.emergency = false; action = 'Emergency cancelled' } else action = 'Confirmed' }
    else if (name === 'pinch') { this.muted = !this.muted; action = 'Voice ' + (this.muted ? 'muted' : 'on') }
    this.id++; const [icon, label] = G_INFO[name]
    this.event = { id: this.id, name, icon, label, action, source }
  }
  state() {
    const t = Date.now() / 1000
    return { current: null, progress: 0, event: this.event, silenced: t < this.silencedUntil, silence_left: Math.max(0, Math.round(this.silencedUntil - t)), acknowledged: t < this.ackUntil,
      emergency: this.emergency, detail: this.detail, voice_muted: this.muted, tracking: { ok: true, msg: 'browser hand tracking', hand: false }, fingers: [] }
  }
}

// ---------------------------------------------------------------- virtual server
const store = {
  get(k, d) { try { const v = localStorage.getItem('dg_' + k); return v ? JSON.parse(v) : d } catch { return d } },
  set(k, v) { try { localStorage.setItem('dg_' + k, JSON.stringify(v)); return true } catch { return false } },
}
const listeners = new Set()
export const localTelemetry = { subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn) } }
const emit = (m) => listeners.forEach((f) => f(m))

const S = { running: false, mode: null, driver: '', sid: 0, error: null, obs: null, obsAt: 0, timer: null, eng: new Engine(), gest: new Gestures(), start: 0, peak: 0, sum: 0, n: 0, alerts: 0, lastAlertId: 0 }

function tick() {
  if (!S.running || !S.obs) return
  const t = performance.now() / 1000
  const obs = Date.now() - S.obsAt < 1500 ? S.obs : { present: false }
  const tel = S.eng.step(t, obs, S.gest.state(), S.obs.engine)
  tel.gesture = { ...S.gest.state() }
  S.peak = Math.max(S.peak, tel.risk.score); S.sum += tel.risk.score; S.n++
  if (tel.alert.fired && tel.alert.id !== S.lastAlertId) { S.alerts++; S.lastAlertId = tel.alert.id }
  emit(tel)
}
function startSession(body) {
  stopSession(true)
  S.eng.reset(); S.gest.reset(); S.obs = null; S.error = null; S.sid = Date.now() % 1e9
  S.running = true; S.mode = body.mode === 'simulate' ? 'browser' : 'browser'; S.driver = body.driver_name || 'Driver'
  S.start = Date.now(); S.peak = S.sum = S.n = S.alerts = 0; S.lastAlertId = 0
  S.timer = setInterval(tick, 100)
  return { ok: true, session_id: S.sid }
}
function stopSession(silent) {
  if (!S.running) return { ok: true }
  clearInterval(S.timer); S.running = false
  const rows = store.get('sessions', [])
  rows.unshift({ id: S.sid, driver: S.driver, started_at: new Date(S.start).toISOString().slice(0, 19), max_risk: +S.peak.toFixed(1), avg_risk: +(S.n ? S.sum / S.n : 0).toFixed(1), alerts: S.alerts })
  store.set('sessions', rows.slice(0, 20))
  if (!silent) emit({ event: 'stopped', session_id: S.sid, error: null })
  return { ok: true }
}

// ---- profile / documents
const FIELDS = ['full_name', 'phone', 'dob', 'blood_group', 'address', 'license_number', 'license_expiry', 'vehicle_number', 'vehicle_model', 'vehicle_type', 'ec_name', 'ec_relation', 'ec_phone', 'ec_email']
const NAME = /^[A-Za-z][A-Za-z .'-]{1,59}$/
const phoneN = (v) => { v = (v || '').replace(/[\s\-().]/g, ''); if (/^\d{10}$/.test(v)) v = '+91' + v; else if (/^91\d{10}$/.test(v)) v = '+' + v; else if (/^\d{11,15}$/.test(v)) v = '+' + v; return /^\+\d{10,15}$/.test(v) ? v : null }
const validDate = (v) => /^\d{4}-\d{2}-\d{2}$/.test(v) && !isNaN(Date.parse(v))
function cleanProfile(p) {
  const d = {}; FIELDS.forEach((f) => { d[f] = String(p[f] ?? '').trim() }); const err = []
  if (!NAME.test(d.full_name)) err.push("Full name: 2-60 letters (spaces . ' - allowed)")
  const ph = phoneN(d.phone); if (!ph) err.push('Phone: with country code, e.g. +919876543210 (10-digit Indian numbers are accepted as +91)'); d.phone = ph || d.phone
  if (d.dob) { const b = new Date(d.dob), n = new Date(); const age = n.getFullYear() - b.getFullYear() - ((n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) ? 1 : 0)
    if (!validDate(d.dob) || b > n || age < 18) err.push('Date of birth: YYYY-MM-DD, driver must be 18 or older') }
  if (d.blood_group && !['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].includes(d.blood_group)) err.push('Blood group: one of A+, A-, B+, B-, AB+, AB-, O+, O-')
  if (d.license_number) { d.license_number = d.license_number.replace(/[\s-]/g, '').toUpperCase(); if (!/^[A-Z]{2}\d{2}(19|20)\d{2}\d{7}$/.test(d.license_number)) err.push('Licence number: state code + RTO + year + 7 digits, e.g. TN0720110012345') }
  if (d.license_expiry && !validDate(d.license_expiry)) err.push('Licence expiry: YYYY-MM-DD')
  if (d.vehicle_number) { d.vehicle_number = d.vehicle_number.replace(/[\s-]/g, '').toUpperCase(); if (!/^([A-Z]{2}\d{2}[A-Z]{1,3}\d{4}|\d{2}BH\d{4}[A-Z]{2})$/.test(d.vehicle_number)) err.push('Vehicle number: e.g. TN01AB1234 (or 22BH1234AB)') }
  if (d.vehicle_type && !['Car', 'Bike', 'Van', 'Truck', 'Bus', 'Other'].includes(d.vehicle_type)) err.push('Vehicle type: Car, Bike, Van, Truck, Bus or Other')
  if (d.vehicle_model.length > 80 || d.address.length > 300) err.push('Vehicle model max 80 characters, address max 300')
  if (!NAME.test(d.ec_name)) err.push('Emergency contact name: 2-60 letters')
  const ep = phoneN(d.ec_phone); if (!ep) err.push('Emergency contact phone: with country code, e.g. +919876543210'); else if (ep === ph) err.push('Emergency contact phone must be different from your own'); d.ec_phone = ep || d.ec_phone
  if (d.ec_relation && !/^[A-Za-z .'-]{2,40}$/.test(d.ec_relation)) err.push('Relationship: letters only, e.g. Mother')
  if (d.ec_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(d.ec_email)) err.push('Emergency contact email: name@example.com')
  if (err.length) throw httpErr(400, err.join(' | '))
  return d
}
const httpErr = (status, detail) => Object.assign(new Error(detail), { status, detail })
const dataUrlToBlob = (u) => { const [h, b] = u.split(','); const mime = /:(.*?);/.exec(h)[1]; const bin = atob(b); const a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return new Blob([a], { type: mime }) }

function route(method, url, body) {
  const path = url.split('?')[0].replace(/^\/api/, '')
  let m
  if (path === '/session/current' && method === 'get') return { running: S.running, mode: S.mode, driver: S.driver, session_id: S.sid, error: S.error, latest: null }
  if (path === '/session/start') return startSession(body || {})
  if (path === '/session/stop') return stopSession()
  if (path === '/sessions') return store.get('sessions', [])
  if (path === '/browser/obs') {
    if (!S.running) throw httpErr(409, 'No browser session is running')
    S.obs = body; S.obsAt = Date.now(); return { ok: true }
  }
  if ((m = /^\/gesture\/(\w+)$/.exec(path))) { if (!G_INFO[m[1]]) throw httpErr(404, 'Unknown gesture'); S.gest.cool = 0; S.gest.fire(m[1], body === undefined ? 'camera' : 'manual'); return { ok: true } }
  if (path === '/account/me') {
    if (method === 'put') { const d = cleanProfile(body || {}); store.set('profile', d); return { id: 1, ...d } }
    return { id: 1, ...Object.fromEntries(FIELDS.map((f) => [f, ''])), ...store.get('profile', {}) }
  }
  if (path === '/account/docs' && method === 'get') return store.get('docs', []).map(({ data_url, ...r }) => ({ ...r, size: Math.round(data_url.length * 0.75) }))
  if (path === '/account/docs' && method === 'post') {
    if (!/^data:(image\/[\w.+-]+|application\/pdf);base64,/.test(body?.data_url || '')) throw httpErr(400, 'Unsupported document')
    if (body.data_url.length > 3_000_000) throw httpErr(413, 'File too large for browser storage (max about 2 MB). Use a smaller photo.')
    const docs = store.get('docs', []).filter((d) => d.kind !== body.kind)
    const id = Date.now(); docs.unshift({ id, kind: body.kind, filename: (body.filename || body.kind).slice(0, 150), mime: /^data:([^;]+)/.exec(body.data_url)[1], data_url: body.data_url, created_at: new Date().toISOString() })
    if (!store.set('docs', docs)) throw httpErr(413, 'Browser storage is full. Delete a document or use a smaller photo.')
    return { id }
  }
  if ((m = /^\/account\/docs\/(\d+)\/file$/.exec(path))) { const d = store.get('docs', []).find((x) => x.id === +m[1]); if (!d) throw httpErr(404, 'Not found'); return dataUrlToBlob(d.data_url) }
  if ((m = /^\/account\/docs\/(\d+)$/.exec(path)) && method === 'delete') { store.set('docs', store.get('docs', []).filter((x) => x.id !== +m[1])); return { ok: true } }
  if (path === '/account/notify-status') return { email: false, sms: false, whatsapp: false, local: true }
  if (path === '/account/emergency/log') return store.get('elog', [])
  if (path === '/account/emergency' && method === 'post') {
    const p = store.get('profile', {}); if (!p.ec_phone && !p.ec_email) throw httpErr(400, 'Save an emergency contact in your profile first')
    const tel = (p.ec_phone || '').replace(/\D/g, '')
    const text = `EMERGENCY: ${p.full_name || 'The driver'} may have had an accident (${body.reason}). Vehicle ${p.vehicle_number || '-'}.` + (body.lat != null ? ` Location: https://maps.google.com/?q=${body.lat},${body.lng}` : '')
    const results = [
      { channel: 'whatsapp', ok: false, detail: 'tap to send', url: `https://wa.me/${tel}?text=${encodeURIComponent(text)}` },
      { channel: 'sms', ok: false, detail: 'tap to send', url: `sms:${p.ec_phone}?body=${encodeURIComponent(text)}` },
      { channel: 'call', ok: false, detail: 'tap to call', url: `tel:${p.ec_phone}` }]
    if (!body.test && !body.simulated) store.set('elog', [{ id: Date.now(), reason: body.reason, results, at: new Date().toISOString().slice(0, 19) }, ...store.get('elog', [])].slice(0, 20))
    return { sent: false, contact: p.ec_name, results, local: true }
  }
  throw httpErr(404, 'Not available in the online version: ' + path)
}

if (LOCAL) {
  axios.defaults.adapter = (config) => new Promise((resolve, reject) => {
    const method = (config.method || 'get').toLowerCase()
    let body = config.data; if (typeof body === 'string') { try { body = JSON.parse(body) } catch { /* keep */ } }
    const url = (config.url || '').replace(/^https?:\/\/[^/]+/, '')
    setTimeout(() => {
      try {
        const data = route(method, url, body)
        resolve({ data, status: 200, statusText: 'OK', headers: {}, config, request: {} })
      } catch (e) {
        reject(Object.assign(new Error(e.detail || e.message), { config, response: { status: e.status || 500, data: { detail: e.detail || e.message }, headers: {}, config } }))
      }
    }, 0)
  })
}
